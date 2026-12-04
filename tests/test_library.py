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
        separated = parse_name(Path("Some.Show.S01.E02.1080p.mkv"))
        self.assertEqual((separated.kind, separated.title, separated.season, separated.episode),
                         ("tv", "Some Show", 1, 2))
        bracketed = parse_name(Path("Bracketed Show [S01E02].mkv"))
        self.assertEqual((bracketed.kind, bracketed.title, bracketed.season, bracketed.episode),
                         ("tv", "Bracketed Show", 1, 2))
        parenthesized = parse_name(Path("Parenthesized Show (1x02).mkv"))
        self.assertEqual((parenthesized.kind, parenthesized.title, parenthesized.season,
                          parenthesized.episode), ("tv", "Parenthesized Show", 1, 2))
        spelled_out = parse_name(Path("Some Show Season 1 Episode 2 - Pilot.mkv"))
        self.assertEqual((spelled_out.kind, spelled_out.title, spelled_out.season,
                          spelled_out.episode), ("tv", "Some Show", 1, 2))
        bracketed_spelled_out = parse_name(Path("Bracketed Show [Season 1 Episode 2].mkv"))
        self.assertEqual((bracketed_spelled_out.kind, bracketed_spelled_out.title,
                          bracketed_spelled_out.season, bracketed_spelled_out.episode),
                         ("tv", "Bracketed Show", 1, 2))
        for name in ("Show.S01E01-E02.mkv", "Show.S01E01E02.mkv",
                     "Show.S01E01-2.mkv", "Show.S01E01-02.mkv",
                     "Show.1x01-1x02.mkv", "Show.1x01-02.mkv",
                     "Show.S01E01.and.S01E02.mkv", "Show.1x01.and.1x02.mkv",
                     "Show Season 1 Episode 1 - Episode 2.mkv"):
            with self.subTest(name=name):
                self.assertEqual(parse_name(Path(name)).kind, "unmatched")
        self.assertEqual(parse_name(Path("1x02.mkv")).kind, "unmatched")
        self.assertEqual(parse_name(Path("Episode 2.mkv")).kind, "unmatched")
        self.assertEqual(parse_name(Path("Movie 1920x1080.mkv")).kind, "movie")

    def test_season_folder_episode_names_need_a_show_folder(self):
        episode = self.root / "Example Show" / "Season 2" / "01 - Pilot.mkv"
        episode.parent.mkdir(parents=True)
        episode.touch()
        named_folder_episode = self.root / "Named Folder Show" / "S01E02.mkv"
        named_folder_episode.parent.mkdir(parents=True)
        named_folder_episode.touch()
        season_folder_episode = self.root / "Season Folder Show" / "Season 3" / "3x04.mkv"
        season_folder_episode.parent.mkdir(parents=True)
        season_folder_episode.touch()
        numeric_season_episode = self.root / "Numeric Season Show" / "1" / "01 - Pilot.mkv"
        numeric_season_episode.parent.mkdir(parents=True)
        numeric_season_episode.touch()
        zero_padded_season_episode = self.root / "Zero Padded Season Show" / "02" / "03 - Pilot.mkv"
        zero_padded_season_episode.parent.mkdir(parents=True)
        zero_padded_season_episode.touch()
        bracketed_titleless_episode = (
            self.root / "Bracketed Titleless Show" / "[S01E02].mkv"
        )
        bracketed_titleless_episode.parent.mkdir(parents=True)
        bracketed_titleless_episode.touch()
        parenthesized_titleless_episode = (
            self.root / "Parenthesized Titleless Show" / "02" / "(1x03).mkv"
        )
        parenthesized_titleless_episode.parent.mkdir(parents=True)
        parenthesized_titleless_episode.touch()
        multi_titleless_episode = self.root / "Multi Episode Show" / "S01E01-E02.mkv"
        multi_titleless_episode.parent.mkdir(parents=True)
        multi_titleless_episode.touch()
        nested_titleless_episode = (
            self.root / "Nested Show" / "Extras" / "S01E02.mkv"
        )
        nested_titleless_episode.parent.mkdir(parents=True)
        nested_titleless_episode.touch()
        titleless_numeric_season_episode = (
            self.root / "Titleless Numeric Season Show" / "02" / "S01E02.mkv"
        )
        titleless_numeric_season_episode.parent.mkdir(parents=True)
        titleless_numeric_season_episode.touch()
        special = self.root / "Example Show" / "Season 0" / "00 - Special.mkv"
        special.parent.mkdir()
        special.touch()
        marked = self.root / "Example Show" / "Season 2" / "Episode 2 - Pilot.mkv"
        marked.touch()
        ambiguous = self.root / "Season 3" / "01 - Pilot.mkv"
        ambiguous.parent.mkdir()
        ambiguous.touch()
        numeric_ambiguous = self.root / "4" / "01 - Pilot.mkv"
        numeric_ambiguous.parent.mkdir()
        numeric_ambiguous.touch()
        numeric_titleless_ambiguous = self.root / "5" / "S01E02.mkv"
        numeric_titleless_ambiguous.parent.mkdir()
        numeric_titleless_ambiguous.touch()
        bracketed_ambiguous = self.root / "[S01E02].mkv"
        bracketed_ambiguous.touch()

        self.library.scan(self.root_id)
        rows = {row["relative_path"]: row for row in self.library.files()}
        parsed = rows["Example Show/Season 2/01 - Pilot.mkv"]
        self.assertEqual((parsed["kind"], parsed["title"], parsed["season"], parsed["episode"]),
                         ("tv", "Example Show", 2, 1))
        special_row = rows["Example Show/Season 0/00 - Special.mkv"]
        self.assertEqual((special_row["kind"], special_row["season"], special_row["episode"]),
                         ("tv", 0, 0))
        marked_row = rows["Example Show/Season 2/Episode 2 - Pilot.mkv"]
        self.assertEqual((marked_row["kind"], marked_row["title"], marked_row["season"],
                          marked_row["episode"]), ("tv", "Example Show", 2, 2))
        named_row = rows["Named Folder Show/S01E02.mkv"]
        self.assertEqual((named_row["kind"], named_row["title"], named_row["season"],
                          named_row["episode"]), ("tv", "Named Folder Show", 1, 2))
        season_named_row = rows["Season Folder Show/Season 3/3x04.mkv"]
        self.assertEqual((season_named_row["kind"], season_named_row["title"],
                          season_named_row["season"], season_named_row["episode"]),
                         ("tv", "Season Folder Show", 3, 4))
        numeric_row = rows["Numeric Season Show/1/01 - Pilot.mkv"]
        self.assertEqual((numeric_row["kind"], numeric_row["title"], numeric_row["season"],
                          numeric_row["episode"]), ("tv", "Numeric Season Show", 1, 1))
        zero_padded_row = rows["Zero Padded Season Show/02/03 - Pilot.mkv"]
        self.assertEqual((zero_padded_row["kind"], zero_padded_row["title"],
                          zero_padded_row["season"], zero_padded_row["episode"]),
                         ("tv", "Zero Padded Season Show", 2, 3))
        titleless_numeric_row = rows["Titleless Numeric Season Show/02/S01E02.mkv"]
        self.assertEqual((titleless_numeric_row["kind"], titleless_numeric_row["title"],
                          titleless_numeric_row["season"], titleless_numeric_row["episode"]),
                         ("tv", "Titleless Numeric Season Show", 1, 2))
        bracketed_titleless_row = rows["Bracketed Titleless Show/[S01E02].mkv"]
        self.assertEqual((bracketed_titleless_row["kind"], bracketed_titleless_row["title"],
                          bracketed_titleless_row["season"], bracketed_titleless_row["episode"]),
                         ("tv", "Bracketed Titleless Show", 1, 2))
        parenthesized_titleless_row = rows["Parenthesized Titleless Show/02/(1x03).mkv"]
        self.assertEqual((parenthesized_titleless_row["kind"],
                          parenthesized_titleless_row["title"],
                          parenthesized_titleless_row["season"],
                          parenthesized_titleless_row["episode"]),
                         ("tv", "Parenthesized Titleless Show", 1, 3))
        self.assertEqual(rows["Multi Episode Show/S01E01-E02.mkv"]["kind"], "unmatched")
        self.assertEqual(rows["Nested Show/Extras/S01E02.mkv"]["kind"], "unmatched")
        self.assertEqual(rows["Season 3/01 - Pilot.mkv"]["kind"], "unmatched")
        self.assertEqual(rows["4/01 - Pilot.mkv"]["kind"], "unmatched")
        self.assertEqual(rows["5/S01E02.mkv"]["kind"], "unmatched")
        self.assertEqual(rows["[S01E02].mkv"]["kind"], "unmatched")

    def test_unmatched_correction_survives_rescan_and_can_be_reset(self):
        episode = self.root / "S01E02.mkv"
        episode.touch()
        self.library.scan(self.root_id)
        file_id = self.library.files()[0]["id"]

        self.library.correct_unmatched(file_id, "tv", "Example Show", season=1, episode=2)
        corrected = self.library.files()[0]
        self.assertEqual((corrected["kind"], corrected["title"], corrected["season"],
                          corrected["episode"]), ("tv", "Example Show", 1, 2))
        self.assertEqual(corrected["parsed_kind"], "unmatched")

        self.library.scan(self.root_id)
        rescanned = self.library.files()[0]
        self.assertEqual((rescanned["kind"], rescanned["title"], rescanned["season"],
                          rescanned["episode"]), ("tv", "Example Show", 1, 2))

        self.library.reset_correction(file_id)
        restored = self.library.files()[0]
        self.assertEqual((restored["kind"], restored["title"], restored["season"],
                          restored["episode"]), ("unmatched", "S01E02", None, None))

    def test_unmatched_correction_validates_type_and_required_fields(self):
        (self.root / "S01E02.mkv").touch()
        (self.root / "Already a movie.mkv").touch()
        self.library.scan(self.root_id)
        rows = self.library.files()
        file_id = next(row["id"] for row in rows if row["kind"] == "unmatched")
        movie_id = next(row["id"] for row in rows if row["kind"] == "movie")

        invalid = (
            ("unmatched", "Show", None, None, None),
            ("tv", " ", None, 1, 2),
            ("tv", "Show", None, None, 2),
            ("tv", "Show", None, 1, -1),
            ("movie", "Film", None, 1, None),
            ("movie", "Film", None, None, 2),
        )
        for kind, title, year, season, episode in invalid:
            with self.subTest(kind=kind, title=title, year=year, season=season, episode=episode):
                with self.assertRaises(ValueError):
                    self.library.correct_unmatched(file_id, kind, title, year, season, episode)
        self.library.correct_unmatched(file_id, "tv", "Specials", season=0, episode=0)
        special = next(row for row in self.library.files() if row["id"] == file_id)
        self.assertEqual((special["kind"], special["season"], special["episode"]),
                         ("tv", 0, 0))
        self.library.correct_unmatched(file_id, "movie", "Corrected film", year=2024)
        corrected = next(row for row in self.library.files() if row["id"] == file_id)
        self.assertEqual((corrected["kind"], corrected["title"], corrected["year"]),
                         ("movie", "Corrected film", 2024))
        with self.assertRaisesRegex(ValueError, "no longer unmatched"):
            self.library.correct_unmatched(movie_id, "movie", "Wrong target")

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

    def test_missing_expected_mount_preserves_scan_records(self):
        mounted_root = self.base / "mounted"
        mounted_root.mkdir()
        with patch("plattermount.library.os.path.ismount", return_value=True):
            root_id = self.library.add_root(mounted_root)
        movie = mounted_root / "Movie.mp4"
        movie.touch()
        with patch("plattermount.library.os.path.ismount", return_value=True):
            self.library.scan(root_id)
            before = self.library.files()[0]
            self.assertTrue(available(before))

        with patch("plattermount.library.os.path.ismount", return_value=False):
            errors = self.library.scan(root_id)
            after = self.library.files()[0]
            self.assertFalse(available(after))
        self.assertTrue(any("Expected mount is not present" in error for error in errors))
        self.assertEqual((after["id"], after["present"]), (before["id"], 1))

    def test_mount_disappearing_during_scan_preserves_records(self):
        mounted_root = self.base / "mounted"
        mounted_root.mkdir()
        movie = mounted_root / "Movie.mp4"
        movie.touch()
        with patch("plattermount.library.os.path.ismount", return_value=True):
            root_id = self.library.add_root(mounted_root)
            self.library.scan(root_id)
        before = self.library.files()[0]

        movie.unlink()
        with patch("plattermount.library.os.path.ismount", side_effect=[True, False]):
            errors = self.library.scan(root_id)

        after = self.library.files()[0]
        self.assertTrue(any("Expected mount is not present" in error for error in errors))
        self.assertEqual((after["id"], after["present"]), (before["id"], 1))

    def test_removed_root_retains_records_and_can_be_restored(self):
        movie = self.root / "Movie.mp4"
        movie.touch()
        self.library.scan(self.root_id)
        original = self.library.files()[0]
        self.library.save_metadata(media_key(original),
                                   {"id": 1, "title": "Matched", "overview": "", "date": ""}, None)

        self.library.remove_root(self.root_id)
        removed = self.library.files()[0]
        self.assertEqual(removed["id"], original["id"])
        self.assertEqual(removed["present"], 0)
        self.assertFalse(available(removed))
        self.assertEqual(self.library.roots(), [])
        self.assertEqual(self.library.roots(include_removed=True)[0]["active"], 0)
        self.assertEqual(self.library.metadata()[media_key(original)]["title"], "Matched")
        with self.assertRaisesRegex(ValueError, "removed"):
            self.library.scan(self.root_id)

        self.library.restore_root(self.root_id)
        self.assertEqual(self.library.scan(self.root_id), [])
        restored = self.library.files()[0]
        self.assertEqual(restored["id"], original["id"])
        self.assertTrue(available(restored))
        self.assertEqual(self.library.metadata()[media_key(original)]["title"], "Matched")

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

    def test_mid_scan_cancellation_discards_discovered_files(self):
        (self.root / "Old.mp4").touch()
        self.library.scan(self.root_id)
        (self.root / "Old.mp4").unlink()
        (self.root / "New.mp4").touch()
        (self.root / "later").mkdir()
        cancel = threading.Event()

        with self.assertRaises(ScanCancelled):
            self.library.scan(self.root_id, cancel, lambda _: cancel.set())

        rows = self.library.files()
        self.assertEqual([(row["relative_path"], row["present"]) for row in rows],
                         [("Old.mp4", 1)])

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

    def test_relinked_root_rejects_stale_scan_results(self):
        (self.root / "Movie.mp4").touch()
        self.library.scan(self.root_id)
        original = self.library.files()[0]
        replacement = self.base / "replacement"
        replacement.mkdir()

        def relink_during_walk(root, cancel, progress):
            self.library.relink_root(self.root_id, replacement)
            return [], []

        with patch("plattermount.library.discover_files", relink_during_walk):
            with self.assertRaisesRegex(ValueError, "changed during the scan"):
                self.library.scan(self.root_id)

        row = self.library.files()[0]
        self.assertEqual((row["id"], row["present"]), (original["id"], 1))

    def test_removed_root_rejects_stale_scan_results(self):
        (self.root / "Movie.mp4").touch()
        self.library.scan(self.root_id)

        def remove_during_walk(root, cancel, progress):
            self.library.remove_root(self.root_id)
            return [("New.mp4", parse_name(Path("New.mp4")))], []

        with patch("plattermount.library.discover_files", remove_during_walk):
            with self.assertRaisesRegex(ValueError, "changed during the scan"):
                self.library.scan(self.root_id)

        rows = self.library.files()
        self.assertEqual([(row["relative_path"], row["present"]) for row in rows],
                         [("Movie.mp4", 0)])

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
