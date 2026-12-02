import os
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

    def roots(self, include_removed: bool = False) -> list[sqlite3.Row]:
        with self.connect() as db:
            query = "SELECT * FROM roots"
            if not include_removed:
                query += " WHERE active = 1"
            return list(db.execute(query + " ORDER BY path"))

    def add_root(self, path: Path) -> int:
        path = self._validate_root(path)
        with self.connect() as db:
            existing = db.execute("SELECT id, active FROM roots WHERE path = ?",
                                  (str(path),)).fetchone()
            if existing:
                if existing["active"]:
                    raise ValueError("This library folder is already registered.")
                db.execute("UPDATE roots SET active = 1 WHERE id = ?", (existing["id"],))
                return existing["id"]
            self._check_overlap(db, path)
            return db.execute("INSERT INTO roots(path, mount_expected) VALUES (?, ?)",
                              (str(path), int(os.path.ismount(path)))).lastrowid

    def relink_root(self, root_id: int, path: Path) -> None:
        path = self._validate_root(path)
        with self.connect() as db:
            self._check_overlap(db, path, root_id)
            cursor = db.execute("""UPDATE roots SET path = ?, mount_expected = ?, active = 1
                                   WHERE id = ?""",
                                (str(path), int(os.path.ismount(path)), root_id))
            if cursor.rowcount != 1:
                raise ValueError("Library folder no longer exists.")

    def remove_root(self, root_id: int) -> None:
        with self.connect() as db:
            cursor = db.execute("UPDATE roots SET active = 0 WHERE id = ? AND active = 1",
                                (root_id,))
            if cursor.rowcount != 1:
                raise ValueError("Library folder is no longer active.")
            db.execute("UPDATE files SET present = 0 WHERE root_id = ?", (root_id,))

    def restore_root(self, root_id: int) -> None:
        with self.connect() as db:
            cursor = db.execute("UPDATE roots SET active = 1 WHERE id = ? AND active = 0",
                                (root_id,))
            if cursor.rowcount != 1:
                raise ValueError("Removed library folder no longer exists.")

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
            row = db.execute("SELECT path, mount_expected, active FROM roots WHERE id = ?",
                             (root_id,)).fetchone()
        if row is None:
            raise ValueError("Library folder no longer exists.")
        if not row["active"]:
            raise ValueError("Library folder has been removed.")
        root = Path(row["path"])
        if row["mount_expected"] and not os.path.ismount(root):
            return [f"Expected mount is not present: {root}"]
        if not root.is_dir():
            return [f"Library folder is unavailable: {root}"]
        found, errors = discover_files(root, cancel, progress)
        if cancel is not None and cancel.is_set():
            raise ScanCancelled()
        if row["mount_expected"] and not os.path.ismount(root):
            return [f"Expected mount is not present: {root}"]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT path, mount_expected, active FROM roots WHERE id = ?",
                                 (root_id,)).fetchone()
            if current is None or not current["active"] or current["path"] != str(root):
                raise ValueError("Library folder changed during the scan; scan it again.")
            if current["mount_expected"] and not os.path.ismount(root):
                return [f"Expected mount is not present: {root}"]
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
            rows = db.execute("""SELECT files.id, files.root_id, files.relative_path,
                                 COALESCE(files.manual_kind, files.kind) AS kind,
                                 COALESCE(files.manual_title, files.title) AS title,
                                 COALESCE(files.manual_year, files.year) AS year,
                                 COALESCE(files.manual_season, files.season) AS season,
                                 COALESCE(files.manual_episode, files.episode) AS episode,
                                 files.kind AS parsed_kind, files.title AS parsed_title,
                                 files.year AS parsed_year, files.season AS parsed_season,
                                 files.episode AS parsed_episode, files.manual_kind,
                                 files.manual_title, files.manual_year, files.manual_season,
                                 files.manual_episode, files.present, roots.path AS root_path,
                                 roots.active AS root_active,
                                 roots.mount_expected AS mount_expected
                                 FROM files
                                 JOIN roots ON roots.id = files.root_id
                                 ORDER BY COALESCE(files.manual_title, files.title) COLLATE NOCASE,
                                          COALESCE(files.manual_season, files.season),
                                          COALESCE(files.manual_episode, files.episode),
                                          files.relative_path""")
            return [dict(row) for row in rows]

    def correct_unmatched(self, file_id: int, kind: str, title: str,
                          year: int | None = None, season: int | None = None,
                          episode: int | None = None) -> None:
        title = title.strip()
        if kind not in ("movie", "tv"):
            raise ValueError("Choose Movie or TV show.")
        if not title:
            raise ValueError("Title cannot be empty.")
        if kind == "movie":
            if season is not None or episode is not None:
                raise ValueError("Movie corrections cannot include a season or episode.")
            if year is not None and (isinstance(year, bool) or not isinstance(year, int)):
                raise ValueError("Year must be a whole number.")
        else:
            if year is not None:
                raise ValueError("TV corrections cannot include a year.")
            if (isinstance(season, bool) or not isinstance(season, int) or season < 0
                    or isinstance(episode, bool) or not isinstance(episode, int) or episode < 0):
                raise ValueError("TV corrections need a season and episode (both 0 or greater).")
        with self.connect() as db:
            cursor = db.execute("""UPDATE files SET manual_kind = ?, manual_title = ?,
                                   manual_year = ?, manual_season = ?, manual_episode = ?
                                   WHERE id = ? AND kind = 'unmatched'""",
                                 (kind, title, year, season, episode, file_id))
            if cursor.rowcount != 1:
                raise ValueError("This file is no longer unmatched.")

    def reset_correction(self, file_id: int) -> None:
        with self.connect() as db:
            cursor = db.execute("""UPDATE files SET manual_kind = NULL, manual_title = NULL,
                                   manual_year = NULL, manual_season = NULL, manual_episode = NULL
                                   WHERE id = ? AND manual_kind IS NOT NULL""", (file_id,))
            if cursor.rowcount != 1:
                raise ValueError("This file has no manual correction to reset.")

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
    root = Path(item["root_path"])
    if not item["present"] or not item.get("root_active", 1):
        return False
    if item.get("mount_expected") and not os.path.ismount(root):
        return False
    return (root / item["relative_path"]).is_file()
