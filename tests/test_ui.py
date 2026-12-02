import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, Gtk
    GTK_AVAILABLE = bool(Gtk.init_check() and Gdk.Display.get_default())
except (ImportError, ValueError):
    GTK_AVAILABLE = False


@unittest.skipUnless(GTK_AVAILABLE, "GTK 4 and a display are required")
class UITests(unittest.TestCase):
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
                for window in list(Gtk.Window.list_toplevels()):
                    if window is not app.window:
                        window.destroy()
                app.window.destroy()
                app.quit()


if __name__ == "__main__":
    unittest.main()
