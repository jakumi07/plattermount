import os
import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plattermount.library import (
    EmptyScanConfirmationRequired, Library, available, media_key, parse_name,
)
from plattermount.indexing import ScanCancelled


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "drive"
        self.root.mkdir()
        self.library = Library(self.base / "data" / "library.db")
        self.root_id = self.library.add_root(self.root)

    def test_parse_names(self):
        self.assertEqual(parse_name(Path("Arrival (2016).mkv")).year, 2016)
        episode = parse_name(Path("Some.Show.S01E02.mkv"))
        self.assertEqual((episode.kind, episode.title, episode.season, episode.episode),
                         ("tv", "Some Show", 1, 2))
        self.assertEqual(parse_name(Path("S01E02.mkv")).kind, "unmatched")
        alt = parse_name(Path("Some Show - 1x02 - Pilot.mkv"))
        self.assertEqual((alt.kind, alt.title, alt.season, alt.episode), ("tv", "Some Show", 1, 2))
        self.assertEqual(parse_name(Path("1x02.mkv")).kind, "unmatched")
        self.assertEqual(parse_name(Path("Movie 1920x1080.mkv")).kind, "movie")

    def test_scan_disconnect_relink_and_restore(self):
        movie = self.root / "Arrival (2016).mkv"
        movie.touch()
        show = self.root / "Some.Show.S01E02.mp4"
        show.touch()
        self.assertEqual(self.library.scan(self.root_id), [])
        before = self.library.files()
        self.assertEqual({row["kind"] for row in before}, {"movie", "tv"})
        movie_row = next(row for row in before if row["kind"] == "movie")
        self.library.save_metadata(media_key(movie_row),
                                   {"id": 1, "title": "Arrival", "overview": "", "date": ""}, None)
        moved = self.base / "moved"
        self.root.rename(moved)
        self.assertTrue(self.library.scan(self.root_id))
        self.assertFalse(any(available(row) for row in self.library.files()))
        self.assertEqual(len(self.library.files()), 2)
        self.library.relink_root(self.root_id, moved)
        self.assertEqual(self.library.scan(self.root_id), [])
        after = self.library.files()
        self.assertTrue(all(available(row) for row in after))
        self.assertEqual([row["id"] for row in before], [row["id"] for row in after])
        self.assertEqual(self.library.metadata()[media_key(movie_row)]["title"], "Arrival")

    def test_missing_file_is_retained_and_can_reappear(self):
        movie = self.root / "Movie.mp4"
        movie.touch()
        self.library.scan(self.root_id)
        movie.unlink()
        with self.assertRaises(EmptyScanConfirmationRequired):
            self.library.scan(self.root_id)
        row = self.library.files()[0]
        self.assertTrue(row["present"])
        self.assertFalse(available(row))
        self.library.scan(self.root_id, confirm_empty=True)
        row = self.library.files()[0]
        self.assertEqual(row["present"], 0)
        movie.touch()
        self.library.scan(self.root_id)
        self.assertTrue(available(self.library.files()[0]))

    def test_empty_scan_without_existing_files_needs_no_confirmation(self):
        self.assertEqual(self.library.scan(self.root_id), [])
        self.assertEqual(self.library.files(), [])

    def test_incomplete_scan_preserves_unseen_entries(self):
        (self.root / "Movie.mp4").touch()
        self.library.scan(self.root_id)
        def partial_walk(root, followlinks, onerror):
            onerror(PermissionError("unreadable directory"))
            return iter([])
        with patch("plattermount.indexing.os.walk", partial_walk):
            errors = self.library.scan(self.root_id)
        self.assertTrue(errors)
        self.assertEqual(self.library.files()[0]["present"], 1)

    def test_cancelled_scan_changes_nothing(self):
        (self.root / "Movie.mp4").touch()
        self.library.scan(self.root_id)
        (self.root / "Movie.mp4").unlink()
        (self.root / "New.mp4").touch()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(ScanCancelled):
            self.library.scan(self.root_id, cancel)
        rows = self.library.files()
        self.assertEqual([(r["relative_path"], r["present"]) for r in rows], [("Movie.mp4", 1)])

    def test_scan_reports_progress(self):
        (self.root / "A.mp4").touch()
        (self.root / "B.mp4").touch()
        counts = []
        self.library.scan(self.root_id, progress=counts.append)
        self.assertEqual(counts[-1], 2)

    def test_overlapping_scan_of_same_root_is_rejected(self):
        inner = []
        def walk(root, followlinks, onerror):
            try:
                self.library.scan(self.root_id)
            except ValueError as error:
                inner.append(str(error))
            return iter([])
        with patch("plattermount.indexing.os.walk", walk):
            self.library.scan(self.root_id)
        self.assertEqual(len(inner), 1)
        self.assertEqual(self.library.scan(self.root_id), [])

    def test_reject_overlapping_roots_and_relink(self):
        nested = self.root / "nested"
        nested.mkdir()
        with self.assertRaises(ValueError):
            self.library.add_root(nested)
        other = self.base / "other"
        other.mkdir()
        other_id = self.library.add_root(other)
        with self.assertRaises(ValueError):
            self.library.relink_root(other_id, nested)

    def test_directory_symlinks_are_not_indexed(self):
        external = self.base / "outside"
        external.mkdir()
        (external / "Hidden.mp4").touch()
        os.symlink(external, self.root / "link")
        self.library.scan(self.root_id)
        self.assertEqual(self.library.files(), [])

    def test_tv_files_share_a_metadata_key(self):
        (self.root / "Some.Show.S01E01.mkv").touch()
        (self.root / "some.show.S02E02.mkv").touch()
        self.library.scan(self.root_id)
        self.assertEqual(len({media_key(row) for row in self.library.files()}), 1)


if __name__ == "__main__":
    unittest.main()
