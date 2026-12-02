import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib, Gtk
    GTK_AVAILABLE = bool(Gtk.init_check() and Gdk.Display.get_default())
except (ImportError, ValueError):
    GTK_AVAILABLE = False


@unittest.skipUnless(GTK_AVAILABLE, "GTK 4 and a display are required")
class UITests(unittest.TestCase):
    def test_root_removal_requires_confirmation_and_retains_records(self):
        from plattermount.ui import Plattermount

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "media"
            root.mkdir()
            (root / "Film.mp4").touch()
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(Path(directory) / "data")}):
                app = Plattermount()
                app.set_application_id("io.github.jakumi07.plattermount.tests.rootremoval")
                self.assertTrue(app.register(None))
                app.activate()
                root_id = app.library.add_root(root)
                self.assertEqual(app.library.scan(root_id), [])
                app.folders()
                folders = next(window for window in Gtk.Window.list_toplevels()
                               if window.get_title() == "Library folders")

                def descendants(widget):
                    yield widget
                    child = widget.get_first_child()
                    while child is not None:
                        yield from descendants(child)
                        child = child.get_next_sibling()

                def click_button(window, label):
                    button = next(widget for widget in descendants(window.get_child())
                                  if isinstance(widget, Gtk.Button) and widget.get_label() == label)
                    button.emit("clicked")

                def confirmation():
                    return next(window for window in Gtk.Window.list_toplevels()
                                if isinstance(window, Gtk.MessageDialog))

                click_button(folders, "Remove")
                confirmation().emit("response", Gtk.ResponseType.NO)
                self.assertEqual(len(app.library.roots()), 1)

                click_button(folders, "Remove")
                confirmation().emit("response", Gtk.ResponseType.YES)
                self.assertEqual(app.library.roots(), [])
                self.assertEqual(app.library.files()[0]["present"], 0)
                click_button(folders, "Restore")
                self.assertEqual(app.library.roots()[0]["id"], root_id)

                loop = GLib.MainLoop()
                timeout_id = GLib.timeout_add_seconds(5, lambda: loop.quit())

                def wait_for_restore():
                    if app.library.files()[0]["present"]:
                        loop.quit()
                        return GLib.SOURCE_REMOVE
                    return GLib.SOURCE_CONTINUE

                GLib.timeout_add(10, wait_for_restore)
                loop.run()
                GLib.source_remove(timeout_id)
                self.assertTrue(app.library.files()[0]["present"])
                for window in list(Gtk.Window.list_toplevels()):
                    window.destroy()
                app.quit()

    def test_unmatched_file_can_be_corrected_and_reset(self):
        from plattermount.library import media_key
        from plattermount.ui import Plattermount

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "media"
            root.mkdir()
            (root / "S01E02.mkv").touch()
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(Path(directory) / "data")}):
                app = Plattermount()
                app.set_application_id("io.github.jakumi07.plattermount.tests.correction")
                self.assertTrue(app.register(None))
                app.activate()
                root_id = app.library.add_root(root)
                self.assertEqual(app.library.scan(root_id), [])
                item = app.library.files()[0]
                app.details(media_key(item))

                def descendants(widget):
                    yield widget
                    child = widget.get_first_child()
                    while child is not None:
                        yield from descendants(child)
                        child = child.get_next_sibling()

                def find_window(title):
                    return next(window for window in Gtk.Window.list_toplevels()
                                if window.get_title() == title)

                def click_button(window, label):
                    button = next(widget for widget in descendants(window.get_child())
                                  if isinstance(widget, Gtk.Button) and widget.get_label() == label)
                    button.emit("clicked")

                detail = find_window("S01E02")
                click_button(detail, "Edit correction")
                editor = find_window("Correct file details")
                controls = list(descendants(editor.get_child()))
                dropdown = next(widget for widget in controls if isinstance(widget, Gtk.DropDown))
                entries = [widget for widget in controls if isinstance(widget, Gtk.Entry)]
                dropdown.set_selected(1)
                entries[0].set_text("Example Show")
                entries[2].set_text("1")
                entries[3].set_text("2")
                click_button(editor, "Save correction")
                corrected = app.library.files()[0]
                self.assertEqual((corrected["kind"], corrected["title"],
                                  corrected["season"], corrected["episode"]),
                                 ("tv", "Example Show", 1, 2))
                self.assertTrue(corrected["manual_kind"])

                detail = find_window("Example Show")
                click_button(detail, "Edit correction")
                editor = find_window("Correct file details")
                click_button(editor, "Reset to filename")
                restored = app.library.files()[0]
                self.assertEqual((restored["kind"], restored["title"]),
                                 ("unmatched", "S01E02"))
                for window in list(Gtk.Window.list_toplevels()):
                    window.destroy()
                app.quit()

    def test_library_displays_and_groups_movies_and_episodes(self):
        from plattermount.ui import Plattermount

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "media"
            root.mkdir()
            for name in ("Film (2020).mkv", "A.Show.S01E01.mp4", "A.Show.S02E01.mp4"):
                (root / name).touch()
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(Path(directory) / "data")}):
                app = Plattermount()
                self.assertTrue(app.register(None))
                app.activate()
                root_id = app.library.add_root(root)
                self.assertEqual(app.library.scan(root_id), [])
                app.refresh()
                self.assertEqual(app.status.get_text(), "2 titles")
                app.search.set_text("Film")
                app.refresh()
                self.assertEqual(app.status.get_text(), "1 title")
                app.folders()
                app.settings()
                app.about()
                item = app.library.files()[0]
                from plattermount.library import media_key
                app.details(media_key(item))
                detail = next(window for window in Gtk.Window.list_toplevels()
                              if window.get_title() == item["title"])
                app.run_background = lambda action, success, parent=None: success(action())
                result = {"id": 42, "title": "Matched show", "overview": "", "date": "", "poster": None}
                with patch.object(app.credentials, "get", return_value="token"), \
                     patch("plattermount.ui.TMDb.search", return_value=[result]), \
                     patch("plattermount.ui.TMDb.poster", return_value=None):
                    app.match(detail, media_key(item), item)
                    matches = next(window for window in Gtk.Window.list_toplevels()
                                   if window.get_title() == "Select a TMDb match")
                    matches.get_child().get_child().get_child().get_first_child().emit("clicked")
                self.assertEqual(app.library.metadata()[media_key(item)]["title"], "Matched show")

                for media_file in root.iterdir():
                    media_file.unlink()

                def find_confirmation():
                    return next((window for window in Gtk.Window.list_toplevels()
                                 if isinstance(window, Gtk.MessageDialog)), None)

                def wait_for(predicate):
                    loop = GLib.MainLoop()
                    result = {"matched": False, "timed_out": False}

                    def check():
                        if predicate():
                            result["matched"] = True
                            loop.quit()
                            return GLib.SOURCE_REMOVE
                        return GLib.SOURCE_CONTINUE

                    def timeout():
                        result["timed_out"] = True
                        loop.quit()
                        return GLib.SOURCE_REMOVE

                    GLib.timeout_add(10, check)
                    timeout_id = GLib.timeout_add_seconds(5, timeout)
                    loop.run()
                    if not result["timed_out"]:
                        GLib.source_remove(timeout_id)
                    return result["matched"]

                app.scan(root_id, app.window)
                self.assertTrue(wait_for(find_confirmation))
                find_confirmation().emit("response", Gtk.ResponseType.NO)
                self.assertTrue(all(row["present"] for row in app.library.files()))

                app.scan(root_id, app.window)
                self.assertTrue(wait_for(find_confirmation))
                find_confirmation().emit("response", Gtk.ResponseType.YES)
                self.assertTrue(wait_for(
                    lambda: all(row["present"] == 0 for row in app.library.files())))
                for window in list(Gtk.Window.list_toplevels()):
                    if window is not app.window:
                        window.destroy()
                app.window.destroy()
                app.quit()

if __name__ == "__main__":
    unittest.main()
