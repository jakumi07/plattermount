import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from plattermount.library import Library
from plattermount.migrations import add_file_corrections, add_root_state, create_v1


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "library.db"

    def test_new_database_has_current_schema(self):
        Library(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 3)
            tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            columns = {row[1] for row in db.execute("PRAGMA table_info(files)")}
            root_columns = {row[1] for row in db.execute("PRAGMA table_info(roots)")}
        self.assertEqual(tables, {"roots", "files", "metadata", "settings"})
        self.assertTrue({"manual_kind", "manual_title", "manual_year",
                         "manual_season", "manual_episode"} <= columns)
        self.assertTrue({"mount_expected", "active"} <= root_columns)

    def test_existing_v1_database_preserves_user_data(self):
        with closing(sqlite3.connect(self.path)) as db, db:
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
                INSERT INTO roots VALUES (7, '/original/drive');
                INSERT INTO files VALUES (12, 7, 'Film.mkv', 'movie', 'Film', NULL, NULL, NULL, 0);
                INSERT INTO metadata VALUES ('file:12', 42, 'Matched', 'Overview', '2020', '/poster.jpg');
                INSERT INTO settings VALUES ('player', 'vlc');
                PRAGMA user_version = 1;
            """)
        library = Library(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 3)
        self.assertEqual(library.files()[0]["id"], 12)
        self.assertEqual(library.files()[0]["present"], 0)
        self.assertEqual(library.metadata()["file:12"]["title"], "Matched")
        self.assertEqual(library.setting("player", "mpv"), "vlc")
        self.assertEqual(library.roots()[0]["path"], "/original/drive")
        self.assertIsNone(library.roots()[0]["mount_expected"])
        self.assertEqual(library.roots()[0]["active"], 1)

    def test_successful_upgrade_advances_version_and_preserves_data(self):
        library = Library(self.path)
        library.set_setting("player", "vlc")

        def upgrade(db):
            db.execute("CREATE TABLE example (value TEXT)")
            db.execute("INSERT INTO example VALUES ('upgraded')")

        with patch("plattermount.migrations.MIGRATIONS",
                   (create_v1, add_file_corrections, add_root_state, upgrade)):
            Library(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 4)
            self.assertEqual(db.execute("SELECT value FROM example").fetchone()[0], "upgraded")
            self.assertEqual(db.execute(
                "SELECT value FROM settings WHERE key = 'player'").fetchone()[0], "vlc")

    def test_failed_upgrade_rolls_back_schema_data_and_version(self):
        library = Library(self.path)
        library.set_setting("player", "vlc")

        def fail(db):
            db.execute("CREATE TABLE example (value TEXT)")
            db.execute("UPDATE settings SET value = 'mpv' WHERE key = 'player'")
            raise RuntimeError("migration failed")

        with patch("plattermount.migrations.MIGRATIONS",
                   (create_v1, add_file_corrections, add_root_state, fail)):
            with self.assertRaisesRegex(RuntimeError, "migration failed"):
                Library(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertIsNone(db.execute(
                "SELECT name FROM sqlite_master WHERE name = 'example'").fetchone())
            self.assertEqual(db.execute(
                "SELECT value FROM settings WHERE key = 'player'").fetchone()[0], "vlc")

    def test_failed_fresh_creation_rolls_back_all_migrations(self):
        def fail(db):
            raise RuntimeError("migration failed")

        with patch("plattermount.migrations.MIGRATIONS", (create_v1, fail)):
            with self.assertRaisesRegex(RuntimeError, "migration failed"):
                Library(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertIsNone(db.execute(
                "SELECT name FROM sqlite_master WHERE name = 'roots'").fetchone())

    def test_newer_database_is_rejected_without_modification(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE future (value TEXT)")
            db.execute("INSERT INTO future VALUES ('kept')")
            db.execute("PRAGMA user_version = 99")
        with self.assertRaisesRegex(RuntimeError, "newer version"):
            Library(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 99)
            self.assertEqual(db.execute("SELECT value FROM future").fetchone()[0], "kept")


if __name__ == "__main__":
    unittest.main()
