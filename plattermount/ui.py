import os
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from plattermount.indexing import ScanCancelled
from plattermount.library import EmptyScanConfirmationRequired, Library, available, media_key
from plattermount.metadata import Credentials, TMDb
from plattermount.paths import cache_dir, data_dir
from plattermount.playback import play


class Plattermount(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.github.jakumi07.plattermount",
                         flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.library = Library(data_dir() / "library.sqlite3")
        self.credentials = Credentials()
        self.window = None
        self.scans: dict[int, threading.Event] = {}

    def do_activate(self):
        if self.window:
            self.window.present()
            return
        self.window = Gtk.ApplicationWindow(application=self, title="Plattermount")
        self.window.set_default_size(1000, 700)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_margin_top(16)
        outer.set_margin_bottom(16)
        outer.set_margin_start(16)
        outer.set_margin_end(16)
        self.window.set_child(outer)
        header = Gtk.Box(spacing=8)
        outer.append(header)
        title = Gtk.Label(label="Plattermount", xalign=0)
        title.add_css_class("title-1")
        title.set_hexpand(True)
        header.append(title)
        self.button(header, "Library folders", self.folders)
        self.button(header, "Settings", self.settings)
        self.button(header, "About", self.about)

        controls = Gtk.Box(spacing=8)
        outer.append(controls)
        self.search = Gtk.SearchEntry(placeholder_text="Search your library")
        self.search.set_hexpand(True)
        self.search.connect("search-changed", lambda *_: self.refresh())
        controls.append(self.search)
        self.filter = Gtk.DropDown.new_from_strings(["All", "Movies", "TV shows", "Unmatched"])
        self.filter.connect("notify::selected", lambda *_: self.refresh())
        controls.append(self.filter)
        self.cancel_scan = Gtk.Button(label="Cancel scan", visible=False)
        self.cancel_scan.connect("clicked", lambda *_: [e.set() for e in self.scans.values()])
        controls.append(self.cancel_scan)

        self.status = Gtk.Label(xalign=0)
        self.status.set_wrap(True)
        outer.append(self.status)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        outer.append(scroll)
        self.grid = Gtk.FlowBox()
        self.grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.grid.set_valign(Gtk.Align.START)
        self.grid.set_max_children_per_line(8)
        self.grid.set_min_children_per_line(1)
        self.grid.set_row_spacing(12)
        self.grid.set_column_spacing(12)
        scroll.set_child(self.grid)
        attribution = Gtk.Label(label="This product uses the TMDB API but is not endorsed or certified by TMDB.",
                                xalign=0)
        attribution.add_css_class("dim-label")
        attribution.set_wrap(True)
        outer.append(attribution)
        self.refresh()
        self.window.present()

    @staticmethod
    def button(box, label, callback):
        button = Gtk.Button(label=label)
        button.connect("clicked", lambda *_: callback())
        box.append(button)
        return button

    def message(self, text, parent=None):
        dialog = Gtk.MessageDialog(transient_for=parent or self.window, modal=True,
                                   buttons=Gtk.ButtonsType.OK, text=str(text))
        dialog.connect("response", lambda dialog, _: dialog.destroy())
        dialog.present()

    def run_background(self, action, success, parent=None):
        def worker():
            try:
                result = action()
            except Exception as error:
                def failed(message=str(error)):
                    self.refresh()
                    self.message(message, parent)
                GLib.idle_add(failed)
            else:
                GLib.idle_add(success, result)
        threading.Thread(target=worker, daemon=True).start()

    def refresh(self):
        while child := self.grid.get_first_child():
            self.grid.remove(child)
        files = self.library.files()
        metadata = self.library.metadata()
        groups = {}
        for item in files:
            groups.setdefault(media_key(item), []).append(item)
        query = self.search.get_text().casefold().strip()
        selected = self.filter.get_selected()
        shown = 0
        for key, items in groups.items():
            item = items[0]
            info = metadata.get(key, {})
            title = info.get("title") or item["title"]
            if selected and item["kind"] != ("movie", "tv", "unmatched")[selected - 1]:
                continue
            if query not in (title + " " + item["title"]).casefold():
                continue
            button = Gtk.Button()
            button.set_size_request(150, -1)
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            button.set_child(content)
            poster = info.get("poster_path")
            if poster and Path(poster).is_file():
                picture = Gtk.Picture.new_for_filename(poster)
                picture.set_size_request(132, 190)
                picture.set_can_shrink(True)
                content.append(picture)
            else:
                fallback = Gtk.Label(label="No artwork")
                fallback.set_size_request(132, 190)
                fallback.add_css_class("dim-label")
                content.append(fallback)
            label = Gtk.Label(label=title, wrap=True, max_width_chars=20)
            content.append(label)
            detail = "TV show" if item["kind"] == "tv" else item["kind"].capitalize()
            if not any(available(entry) for entry in items):
                detail += " · Unavailable"
            content.append(Gtk.Label(label=detail))
            button.connect("clicked", lambda _, k=key: self.details(k))
            self.grid.append(button)
            shown += 1
        self.status.set_text(f"{shown} title{'s' if shown != 1 else ''}" if files else
                             "Your library is empty. Add a folder to get started.")

    def details(self, key):
        items = [item for item in self.library.files() if media_key(item) == key]
        if not items:
            self.message("This title is no longer in the library.")
            return
        info = self.library.metadata().get(key, {})
        item = items[0]
        dialog = Gtk.Window(title=info.get("title") or item["title"], transient_for=self.window, modal=True)
        dialog.set_default_size(520, 520)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for setter in (box.set_margin_top, box.set_margin_bottom, box.set_margin_start, box.set_margin_end):
            setter(16)
        dialog.set_child(box)
        heading = Gtk.Label(label=info.get("title") or item["title"], xalign=0, wrap=True)
        heading.add_css_class("title-1")
        box.append(heading)
        if info.get("date"):
            box.append(Gtk.Label(label=info["date"], xalign=0))
        if info.get("overview"):
            box.append(Gtk.Label(label=info["overview"], xalign=0, wrap=True))
        if item["kind"] != "unmatched":
            self.button(box, "Find or change metadata", lambda: self.match(dialog, key, item))
        scroll = Gtk.ScrolledWindow(vexpand=True)
        box.append(scroll)
        episodes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scroll.set_child(episodes)
        current_season = None
        for entry in items:
            if entry["kind"] == "tv" and entry["season"] != current_season:
                current_season = entry["season"]
                season = Gtk.Label(label=f"Season {current_season}", xalign=0)
                season.add_css_class("heading")
                episodes.append(season)
            row = Gtk.Box(spacing=8)
            episodes.append(row)
            name = Path(entry["relative_path"]).name
            if entry["kind"] == "tv":
                name = f"Episode {entry['episode']}: {name}"
            if not available(entry):
                name += " (unavailable)"
            label = Gtk.Label(label=name, xalign=0, wrap=True, hexpand=True)
            row.append(label)
            self.button(row, "Play", lambda e=entry: self.play(e, dialog))
            if entry["parsed_kind"] == "unmatched":
                self.button(row, "Edit correction", lambda e=entry: self.edit_correction(dialog, e))
        dialog.present()

    def edit_correction(self, parent, item):
        dialog = Gtk.Window(title="Correct file details", transient_for=parent, modal=True)
        dialog.set_default_size(420, 400)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for setter in (box.set_margin_top, box.set_margin_bottom, box.set_margin_start, box.set_margin_end):
            setter(16)
        dialog.set_child(box)

        kind = Gtk.DropDown.new_from_strings(["Movie", "TV show"])
        kind.set_selected(1 if item["kind"] == "tv" else 0)
        box.append(Gtk.Label(label="Type", xalign=0))
        box.append(kind)

        title = Gtk.Entry(text=item["title"], placeholder_text="Title")
        box.append(Gtk.Label(label="Title", xalign=0))
        box.append(title)

        year_label = Gtk.Label(label="Year", xalign=0)
        year = Gtk.Entry(text=str(item["year"] or ""), placeholder_text="Optional")
        box.append(year_label)
        box.append(year)
        season_label = Gtk.Label(label="Season", xalign=0)
        season = Gtk.Entry(text=str(item["season"] or ""))
        box.append(season_label)
        box.append(season)
        episode_label = Gtk.Label(label="Episode", xalign=0)
        episode = Gtk.Entry(text=str(item["episode"] or ""))
        box.append(episode_label)
        box.append(episode)

        def update_fields(*_):
            is_movie = kind.get_selected() == 0
            year_label.set_visible(is_movie)
            year.set_visible(is_movie)
            season_label.set_visible(not is_movie)
            season.set_visible(not is_movie)
            episode_label.set_visible(not is_movie)
            episode.set_visible(not is_movie)

        kind.connect("notify::selected", update_fields)
        update_fields()

        def integer_value(entry, field):
            value = entry.get_text().strip()
            if not value:
                return None
            try:
                return int(value)
            except ValueError as error:
                raise ValueError(f"{field} must be a whole number.") from error

        def reopen_details():
            dialog.destroy()
            parent.destroy()
            self.refresh()
            corrected = next((entry for entry in self.library.files()
                              if entry["id"] == item["id"]), None)
            if corrected is not None:
                self.details(media_key(corrected))

        def save():
            corrected_kind = ("movie", "tv")[kind.get_selected()]
            try:
                self.library.correct_unmatched(
                    item["id"], corrected_kind, title.get_text(),
                    year=integer_value(year, "Year") if corrected_kind == "movie" else None,
                    season=integer_value(season, "Season") if corrected_kind == "tv" else None,
                    episode=integer_value(episode, "Episode") if corrected_kind == "tv" else None,
                )
            except ValueError as error:
                self.message(error, dialog)
                return
            reopen_details()

        self.button(box, "Save correction", save)
        if item["manual_kind"] is not None:
            def reset():
                try:
                    self.library.reset_correction(item["id"])
                except ValueError as error:
                    self.message(error, dialog)
                    return
                reopen_details()
            self.button(box, "Reset to filename", reset)
        dialog.present()

    def play(self, item, parent):
        try:
            play(item, self.library.setting("player", "mpv"))
        except (OSError, ValueError) as error:
            self.message(str(error), parent)

    def choose_folder(self, parent, callback):
        chooser = Gtk.FileChooserNative(title="Choose a library folder", transient_for=parent,
                                        action=Gtk.FileChooserAction.SELECT_FOLDER,
                                        accept_label="Choose", cancel_label="Cancel")
        def selected(native, response):
            if response == Gtk.ResponseType.ACCEPT:
                path = native.get_file().get_path()
                if path:
                    callback(Path(path))
                else:
                    self.message("Choose a local folder.", parent)
            native.destroy()
        chooser.connect("response", selected)
        chooser.show()

    def scan(self, root_id, parent, confirm_empty=False):
        if root_id in self.scans:
            self.message("This library folder is already being scanned.", parent)
            return
        cancel = self.scans[root_id] = threading.Event()
        self.cancel_scan.set_visible(True)
        self.status.set_text("Scanning library folder…")

        def progress(count):
            GLib.idle_add(lambda: self.status.set_text(f"Scanning library folder… {count} files found") or False)

        def finish():
            self.scans.pop(root_id, None)
            self.cancel_scan.set_visible(bool(self.scans))
            self.refresh()

        def stop(message):
            finish()
            if message:
                self.message(message, parent)
            return False

        def complete(errors):
            stop("Scan incomplete:\n" + "\n".join(errors) if errors else None)
            return False

        def confirm_empty_scan():
            finish()
            confirmation = Gtk.MessageDialog(
                transient_for=parent or self.window, modal=True,
                buttons=Gtk.ButtonsType.YES_NO, text="No video files were found.",
                secondary_text=("Choose Yes only if you intend to mark previously indexed files unavailable. "
                                "If a drive may be disconnected, choose No and reconnect it; no changes have been made."))

            def response(widget, answer):
                widget.destroy()
                if answer == Gtk.ResponseType.YES:
                    self.scan(root_id, parent, confirm_empty=True)

            confirmation.connect("response", response)
            confirmation.present()
            return False

        def worker():
            try:
                errors = self.library.scan(root_id, cancel, progress, confirm_empty=confirm_empty)
            except ScanCancelled:
                GLib.idle_add(stop, "Scan cancelled; no changes were made.")
            except EmptyScanConfirmationRequired:
                GLib.idle_add(confirm_empty_scan)
            except Exception as error:
                GLib.idle_add(stop, str(error))
            else:
                GLib.idle_add(complete, errors)
        threading.Thread(target=worker, daemon=True).start()

    def folders(self):
        dialog = Gtk.Window(title="Library folders", transient_for=self.window, modal=True)
        dialog.set_default_size(600, 400)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for setter in (outer.set_margin_top, outer.set_margin_bottom, outer.set_margin_start, outer.set_margin_end):
            setter(16)
        dialog.set_child(outer)
        self.button(outer, "Add folder", lambda: self.choose_folder(dialog, add))
        scroll = Gtk.ScrolledWindow(vexpand=True)
        outer.append(scroll)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        scroll.set_child(rows)

        def populate():
            while child := rows.get_first_child():
                rows.remove(child)
            for root in self.library.roots(include_removed=True):
                row = Gtk.Box(spacing=8)
                rows.append(row)
                path = Path(root["path"])
                if not root["active"]:
                    text = f"{root['path']} (removed; records retained)"
                elif root["mount_expected"] and not os.path.ismount(path):
                    text = f"{root['path']} (expected mount not present)"
                else:
                    text = root["path"] + ("" if path.is_dir() else " (unavailable)")
                row.append(Gtk.Label(label=text, xalign=0, wrap=True, hexpand=True))
                if root["active"]:
                    self.button(row, "Rescan", lambda r=root["id"]: self.scan(r, dialog))
                    self.button(row, "Relink", lambda r=root: self.choose_folder(
                        dialog, lambda path: confirm_relink(r, path)))
                    self.button(row, "Remove", lambda r=root: confirm_remove(r))
                else:
                    self.button(row, "Restore", lambda r=root["id"]: restore(r))
                    self.button(row, "Relink", lambda r=root: self.choose_folder(
                        dialog, lambda path: confirm_relink(r, path)))

        def add(path):
            try:
                root_id = self.library.add_root(path)
                populate()
                self.scan(root_id, dialog)
            except (OSError, ValueError) as error:
                self.message(str(error), dialog)

        def confirm_relink(root, path):
            confirmation = Gtk.MessageDialog(
                transient_for=dialog, modal=True, buttons=Gtk.ButtonsType.YES_NO,
                text=f"Relink {root['path']} to {path}?",
                secondary_text="Existing files will be associated with the same relative paths in the new folder.")
            def response(widget, answer):
                widget.destroy()
                if answer == Gtk.ResponseType.YES:
                    try:
                        self.library.relink_root(root["id"], path)
                        populate()
                        self.scan(root["id"], dialog)
                    except (OSError, ValueError) as error:
                        self.message(str(error), dialog)
            confirmation.connect("response", response)
            confirmation.present()

        def confirm_remove(root):
            confirmation = Gtk.MessageDialog(
                transient_for=dialog, modal=True, buttons=Gtk.ButtonsType.YES_NO,
                text=f"Remove {root['path']} from the active library?",
                secondary_text=("Indexed file records and cached metadata will be retained as "
                                "unavailable. Media files are not changed; you can restore or "
                                "relink this folder later."))
            def response(widget, answer):
                widget.destroy()
                if answer == Gtk.ResponseType.YES:
                    try:
                        self.library.remove_root(root["id"])
                        populate()
                        self.refresh()
                    except ValueError as error:
                        self.message(str(error), dialog)
            confirmation.connect("response", response)
            confirmation.present()

        def restore(root_id):
            try:
                self.library.restore_root(root_id)
                populate()
                self.scan(root_id, dialog)
            except ValueError as error:
                self.message(str(error), dialog)

        populate()
        dialog.present()

    def settings(self):
        dialog = Gtk.Window(title="Settings", transient_for=self.window, modal=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for setter in (box.set_margin_top, box.set_margin_bottom, box.set_margin_start, box.set_margin_end):
            setter(16)
        dialog.set_child(box)
        box.append(Gtk.Label(label="Video player", xalign=0))
        player = Gtk.DropDown.new_from_strings(["mpv", "vlc"])
        player.set_selected(1 if self.library.setting("player", "mpv") == "vlc" else 0)
        player.connect("notify::selected", lambda widget, _: self.library.set_setting(
            "player", ("mpv", "vlc")[widget.get_selected()]))
        box.append(player)
        box.append(Gtk.Label(label="TMDb API Read Access Token", xalign=0))
        token = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Enter a new token")
        box.append(token)
        box.append(Gtk.Label(label="Stored in your desktop Secret Service, not in the library.",
                             xalign=0, wrap=True))
        def save_token():
            value = token.get_text()
            self.run_background(lambda: self.credentials.set(value),
                                lambda _: self.message("Token saved.", dialog), dialog)
        self.button(box, "Save token", save_token)
        dialog.present()

    def about(self):
        dialog = Gtk.Window(title="About Plattermount", transient_for=self.window, modal=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for setter in (box.set_margin_top, box.set_margin_bottom, box.set_margin_start, box.set_margin_end):
            setter(16)
        dialog.set_child(box)
        title = Gtk.Label(label="Plattermount")
        title.add_css_class("title-1")
        box.append(title)
        logo = Gtk.Picture.new_for_filename(str(Path(__file__).parent / "assets" / "tmdb-logo.svg"))
        logo.set_size_request(80, 60)
        logo.set_can_shrink(True)
        box.append(logo)
        box.append(Gtk.Label(label="This product uses the TMDB API but is not endorsed or certified by TMDB.",
                             wrap=True))
        box.append(Gtk.LinkButton.new_with_label("https://www.themoviedb.org", "The Movie Database"))
        dialog.present()

    def match(self, parent, key, item):
        self.status.set_text("Searching TMDb…")
        def search():
            return TMDb(self.credentials.get(), cache_dir() / "posters").search(
                item["kind"], item["title"], item["year"])
        def display(results):
            self.refresh()
            if not results:
                self.message("No TMDb matches found.", parent)
                return
            dialog = Gtk.Window(title="Select a TMDb match", transient_for=parent, modal=True)
            dialog.set_default_size(500, 400)
            scroll = Gtk.ScrolledWindow()
            dialog.set_child(scroll)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            box.set_margin_top(12)
            box.set_margin_bottom(12)
            box.set_margin_start(12)
            box.set_margin_end(12)
            scroll.set_child(box)
            for result in results[:20]:
                name = result["title"]
                if result["date"]:
                    name += f" ({result['date'][:4]})"
                self.button(box, name, lambda r=result: select(dialog, r))
            dialog.present()
        def select(dialog, result):
            dialog.destroy()
            def save_match():
                warning = None
                try:
                    poster = TMDb.poster(result, cache_dir() / "posters")
                except Exception as error:
                    poster = None
                    warning = str(error)
                self.library.save_metadata(key, result, poster)
                return warning
            def saved(warning):
                self.refresh()
                parent.destroy()
                self.details(key)
                if warning:
                    self.message(f"Metadata saved, but artwork could not be cached: {warning}")
            self.run_background(save_match, saved, parent)
        self.run_background(search, display, parent)


def main():
    return Plattermount().run()


if __name__ == "__main__":
    main()
