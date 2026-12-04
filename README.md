# Plattermount

A lightweight, offline-first Linux desktop library for movies and TV shows on local or external drives. Plattermount indexes files and caches metadata; playback uses an installed mpv or VLC. It does not run a media server.

For proposed future development, see [ROADMAP.md](ROADMAP.md). The planned
shared foundation is described in [BASE_PLAN.md](BASE_PLAN.md).

## Requirements and running

- Python 3.10 or later, GTK 4 and PyGObject (typically the distribution's `python3-gi` and GTK 4 introspection packages).
- mpv or VLC on `PATH`.
- For optional TMDb metadata: `secret-tool` and a running desktop Secret Service, plus a TMDb API Read Access Token.

From the source directory, run `python3 -m plattermount`. Alternatively, install with `python3 -m pip install .` in an environment that can access the distribution's PyGObject packages and run `plattermount`. GTK and PyGObject are system dependencies, not bundled by pip. Run tests with `python3 -m unittest discover -s tests`.

The core tests run without GTK or a display. The GTK test requires GTK 4,
PyGObject, and a working display (or a virtual display); it is reported as
skipped when unavailable. Use `python3 -m unittest discover -s tests -v` to
see individual results and skips. Tests use temporary libraries and mock
network, Secret Service, and player processes.

## Using the library

1. Open **Library folders**, choose **Add folder**, and select a local folder. Plattermount scans recursively. Use **Rescan** to find later changes.
2. Browse or search the library. Movie names such as `Movie Name (2020).mkv` and TV names such as `Show Name S01E02.mkv`, `Show Name [S01E02].mkv`, `Show Name S01.E02.mkv`, `Show Name (1x02).mkv`, `Show Name Season 1 Episode 2.mkv`, or files in `Show Name/Season 1/` and `Show Name/1/` are recognized. Numbered episode files such as `Show Name/1/01 - Pilot.mkv` use the containing season folder as the season number and require a named show folder. Titleless episode filenames such as `S01E02.mkv` or `3x04.mkv` are recognized only inside a named show folder, including its season folders; bracketed or parenthesized markers work there too. Without that folder context, they remain unmatched. Unsupported episode naming is shown as unmatched where detectable. Multi-episode filenames remain unmatched because the library currently associates one episode with each file. Open an unmatched file and choose **Edit correction** to classify it as a movie or TV episode. Corrections persist across rescans; choose **Reset to filename** to restore the parser's result. Movie filenames without a year are treated as movie titles. Directory symlinks are not followed.
3. Optional: obtain a TMDb API Read Access Token, save it in **Settings**, and use **Find or change metadata** on a movie or show to choose a search result. Metadata and posters are cached for offline use. The token is stored in the desktop Secret Service, never in the library database. Network errors do not prevent local browsing.
4. Choose mpv or VLC in **Settings** and select **Play** on an available file.

Disconnected or missing files remain in the library and are marked unavailable. When a folder is added or relinked while it is a mountpoint, Plattermount remembers that mountpoint should remain mounted; if it is later absent, scans leave existing records unchanged and report the missing mount. This confirms only that some mount is present at that path, not that it is the same drive. Roots from older library versions have unknown mount state until relinked. If a drive mounts under a different path, use **Relink** and select the corresponding library folder; the new folder must contain files at the same relative paths. Confirm the change and let the rescan finish. Unreadable or interrupted scans preserve previous records rather than treating unseen files as removed. Use **Remove** to take a folder out of active scanning; after confirmation, its indexed records are retained as unavailable and can be restored or relinked later. Media files are never deleted.

If a successful scan finds no video files but the folder still has indexed files, Plattermount asks before marking them unavailable. Choose **No** if the drive may be disconnected; reconnect it before scanning again.

The database is stored in `$XDG_DATA_HOME/plattermount` (default `~/.local/share/plattermount`); artwork is stored in `$XDG_CACHE_HOME/plattermount` (default `~/.cache/plattermount`). Watch progress, resume, drive mounting, streaming, transcoding, and automatic metadata selection are not included.

This product uses the TMDB API but is not endorsed or certified by TMDB. The About screen uses TMDB's approved logo in the permitted black color. See [TMDb API terms](https://www.themoviedb.org/api-terms-of-use), [attribution guidelines](https://www.themoviedb.org/about/logos-attribution), and [API documentation](https://developer.themoviedb.org/docs).