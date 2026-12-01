import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

VIDEO_EXTENSIONS = {".avi", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".webm"}
EPISODE = re.compile(r"^(.*?)[ ._-]+[Ss](\d{1,2})[Ee](\d{1,3})(?:\D.*)?$")
YEAR = re.compile(r"^(.*?)\s*[\[(]((?:19|20)\d{2})[\])](?:.*)?$")


@dataclass(frozen=True)
class ParsedName:
    kind: str
    title: str
    year: int | None = None
    season: int | None = None
    episode: int | None = None


def clean_title(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace(".", " ").replace("_", " ")).strip(" -")


def parse_name(path: Path) -> ParsedName:
    stem = path.stem
    match = EPISODE.match(stem)
    if match and clean_title(match.group(1)):
        return ParsedName("tv", clean_title(match.group(1)), season=int(match.group(2)),
                          episode=int(match.group(3)))
    title = clean_title(stem)
    match = YEAR.match(title)
    if match and clean_title(match.group(1)):
        return ParsedName("movie", clean_title(match.group(1)), year=int(match.group(2)))
    # Episode-like filenames that lack a show name or use unsupported conventions
    # must not be presented as confidently identified movies.
    if not title or re.search(r"\b(?:s\d{1,2}e\d{1,3}|\d{1,2}x\d{1,3})\b", title, re.I):
        return ParsedName("unmatched", title or stem)
    return ParsedName("movie", title)


class Library:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > 1:
                raise RuntimeError("This library was created by a newer version of Plattermount.")
            if version == 0:
                db.executescript("""
                    CREATE TABLE roots (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE);
                    CREATE TABLE files (
                        id INTEGER PRIMARY KEY, root_id INTEGER NOT NULL REFERENCES roots(id),
                        relative_path TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
                        year INTEGER, season INTEGER, episode INTEGER, present INTEGER NOT NULL,
                        UNIQUE(root_id, relative_path)
                    );
                    CREATE TABLE metadata (
                        media_key TEXT PRIMARY KEY, provider_id INTEGER NOT NULL,
                        title TEXT NOT NULL, overview TEXT NOT NULL, date TEXT NOT NULL,
                        poster_path TEXT
                    );
                    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    PRAGMA user_version = 1;
                """)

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

    def scan(self, root_id: int) -> list[str]:
        with self.connect() as db:
            row = db.execute("SELECT path FROM roots WHERE id = ?", (root_id,)).fetchone()
        if row is None:
            raise ValueError("Library folder no longer exists.")
        root = Path(row["path"])
        if not root.is_dir():
            return [f"Library folder is unavailable: {root}"]
        errors: list[str] = []
        found: list[tuple[str, ParsedName]] = []

        def on_error(error: OSError) -> None:
            errors.append(str(error))

        for directory, dirs, filenames in os.walk(root, followlinks=False, onerror=on_error):
            dirs[:] = sorted(d for d in dirs if not (Path(directory) / d).is_symlink())
            for name in sorted(filenames):
                path = Path(directory) / name
                if path.suffix.lower() in VIDEO_EXTENSIONS and not path.is_symlink():
                    found.append((path.relative_to(root).as_posix(), parse_name(path)))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT path FROM roots WHERE id = ?", (root_id,)).fetchone()
            if current is None or current["path"] != str(root):
                raise ValueError("Library folder changed during the scan; scan it again.")
            if not errors:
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
