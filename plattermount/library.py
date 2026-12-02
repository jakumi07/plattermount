import sqlite3
import threading
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from plattermount.indexing import ScanCancelled, discover_files, parse_name
from plattermount.migrations import migrate


class EmptyScanConfirmationRequired(Exception):
    """Raised before an empty scan marks previously present files unavailable."""


class Library:
    def __init__(self, path: Path):
        self.path = path
        self._scan_guard = threading.Lock()
        self._scanning: set[int] = set()
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            migrate(db)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def roots(self) -> list[sqlite3.Row]:
        with self.connect() as db:
            return list(db.execute("SELECT * FROM roots ORDER BY path"))

    def add_root(self, path: Path) -> int:
        path = self._validate_root(path)
        with self.connect() as db:
            self._check_overlap(db, path)
            return db.execute("INSERT INTO roots(path) VALUES (?)", (str(path),)).lastrowid

    def relink_root(self, root_id: int, path: Path) -> None:
        path = self._validate_root(path)
        with self.connect() as db:
            self._check_overlap(db, path, root_id)
            cursor = db.execute("UPDATE roots SET path = ? WHERE id = ?", (str(path), root_id))
            if cursor.rowcount != 1:
                raise ValueError("Library folder no longer exists.")

    @staticmethod
    def _validate_root(path: Path) -> Path:
        path = path.expanduser().resolve()
        if not path.is_dir():
            raise ValueError("Select an existing, accessible folder.")
        return path

    @staticmethod
    def _check_overlap(db: sqlite3.Connection, path: Path, exclude: int = -1) -> None:
        for root in db.execute("SELECT id, path FROM roots WHERE id != ?", (exclude,)):
            other = Path(root["path"])
            if path == other or path in other.parents or other in path.parents:
                raise ValueError("Library folders cannot overlap.")

    def scan(self, root_id: int, cancel: threading.Event | None = None,
             progress: Callable[[int], None] | None = None,
             confirm_empty: bool = False) -> list[str]:
        """Scan one root; raises ScanCancelled without changing records if cancelled."""
        with self._scan_guard:
            if root_id in self._scanning:
                raise ValueError("This library folder is already being scanned.")
            self._scanning.add(root_id)
        try:
            return self._scan(root_id, cancel, progress, confirm_empty)
        finally:
            with self._scan_guard:
                self._scanning.discard(root_id)

    def _scan(self, root_id, cancel, progress, confirm_empty) -> list[str]:
        with self.connect() as db:
            row = db.execute("SELECT path FROM roots WHERE id = ?", (root_id,)).fetchone()
        if row is None:
            raise ValueError("Library folder no longer exists.")
        root = Path(row["path"])
        if not root.is_dir():
            return [f"Library folder is unavailable: {root}"]
        found, errors = discover_files(root, cancel, progress)
        if cancel is not None and cancel.is_set():
            raise ScanCancelled()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT path FROM roots WHERE id = ?", (root_id,)).fetchone()
            if current is None or current["path"] != str(root):
                raise ValueError("Library folder changed during the scan; scan it again.")
            if not errors:
                if not found and not confirm_empty and db.execute(
                        "SELECT 1 FROM files WHERE root_id = ? AND present = 1 LIMIT 1",
                        (root_id,)).fetchone():
                    raise EmptyScanConfirmationRequired(
                        "No video files were found. Confirm before marking existing files unavailable.")
                db.execute("UPDATE files SET present = 0 WHERE root_id = ?", (root_id,))
            db.executemany("""
                INSERT INTO files(root_id, relative_path, kind, title, year, season, episode, present)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(root_id, relative_path) DO UPDATE SET
                    kind=excluded.kind, title=excluded.title, year=excluded.year,
                    season=excluded.season, episode=excluded.episode, present=1
                """, [(root_id, rel, parsed.kind, parsed.title, parsed.year,
                       parsed.season, parsed.episode) for rel, parsed in found])
        return errors

    def files(self) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("""SELECT files.*, roots.path AS root_path FROM files
                                 JOIN roots ON roots.id = files.root_id
                                 ORDER BY title COLLATE NOCASE, season, episode, relative_path""")
            return [dict(row) for row in rows]

    def metadata(self) -> dict[str, dict]:
        with self.connect() as db:
            return {row["media_key"]: dict(row) for row in db.execute("SELECT * FROM metadata")}

    def save_metadata(self, key: str, result: dict, poster_path: str | None) -> None:
        with self.connect() as db:
            db.execute("""INSERT INTO metadata VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(media_key) DO UPDATE SET provider_id=excluded.provider_id,
                title=excluded.title, overview=excluded.overview, date=excluded.date,
                poster_path=excluded.poster_path""",
                (key, result["id"], result["title"], result["overview"], result["date"], poster_path))

    def setting(self, key: str, default: str) -> str:
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))


def media_key(item: dict) -> str:
    if item["kind"] == "tv":
        return "tv:" + item["title"].casefold()
    return f"file:{item['id']}"


def available(item: dict) -> bool:
    return bool(item["present"]) and (Path(item["root_path"]) / item["relative_path"]).is_file()
