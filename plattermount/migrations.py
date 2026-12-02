import sqlite3
from collections.abc import Callable


def create_v1(db: sqlite3.Connection) -> None:
    db.execute("CREATE TABLE roots (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE)")
    db.execute("""
        CREATE TABLE files (
            id INTEGER PRIMARY KEY, root_id INTEGER NOT NULL REFERENCES roots(id),
            relative_path TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
            year INTEGER, season INTEGER, episode INTEGER, present INTEGER NOT NULL,
            UNIQUE(root_id, relative_path)
        )
    """)
    db.execute("""
        CREATE TABLE metadata (
            media_key TEXT PRIMARY KEY, provider_id INTEGER NOT NULL,
            title TEXT NOT NULL, overview TEXT NOT NULL, date TEXT NOT NULL,
            poster_path TEXT
        )
    """)
    db.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")


def add_file_corrections(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE files ADD COLUMN manual_kind TEXT")
    db.execute("ALTER TABLE files ADD COLUMN manual_title TEXT")
    db.execute("ALTER TABLE files ADD COLUMN manual_year INTEGER")
    db.execute("ALTER TABLE files ADD COLUMN manual_season INTEGER")
    db.execute("ALTER TABLE files ADD COLUMN manual_episode INTEGER")


def add_root_state(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE roots ADD COLUMN mount_expected INTEGER")
    db.execute("ALTER TABLE roots ADD COLUMN active INTEGER NOT NULL DEFAULT 1")


MIGRATIONS: tuple[Callable[[sqlite3.Connection], None], ...] = (
    create_v1, add_file_corrections, add_root_state,
)


def migrate(db: sqlite3.Connection) -> None:
    db.execute("BEGIN IMMEDIATE")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise RuntimeError("This library was created by a newer version of Plattermount.")
    for index in range(version, len(MIGRATIONS)):
        MIGRATIONS[index](db)
        db.execute(f"PRAGMA user_version = {index + 1}")
