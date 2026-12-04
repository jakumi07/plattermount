import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

VIDEO_EXTENSIONS = {".avi", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".webm"}
EPISODE = re.compile(
    r"^(.*?)[ ._-]+[\[(]?[Ss](\d{1,2})[ ._-]*[Ee](\d{1,3})(?:\D.*)?$"
)
EPISODE_X = re.compile(
    r"^(.*?)[ ._-]+[\[(]?(\d{1,2})x(\d{2,3})(?!\d)(?:\D.*)?$", re.I
)
BARE_EPISODE = re.compile(
    r"^[\[(]?[Ss](\d{1,2})[ ._-]*[Ee](\d{1,3})(?:\D.*)?$"
)
BARE_EPISODE_X = re.compile(r"^[\[(]?(\d{1,2})x(\d{2,3})(?!\d)(?:\D.*)?$", re.I)
SEASON_EPISODE = re.compile(
    r"^(.*?)[ ._-]+[\[(]?season[ ._-]*(\d{1,2})[ ._-]+episode[ ._-]*(\d{1,3})(?:\D.*)?$",
    re.I,
)
SECOND_EPISODE = re.compile(
    r"^[ ._-]*(?:(?:and|to)[ ._-]*|[-+&,][ ._-]*)?"
    r"(?:[Ss]\d{1,2}[ ._-]*[Ee]|[Ee](?:pisode)?)[ ._-]*\d{1,3}(?!\d)"
    r"(?:$|[ ._-])",
    re.I,
)
SECOND_EPISODE_X = re.compile(
    r"^[ ._-]*(?:and[ ._-]*|[-+&,][ ._-]*)"
    r"(?:\d{1,2}x\d{2,3}|\d{1,2})(?!\d)(?:$|[ ._-])",
    re.I,
)
SEASON_DIRECTORY = re.compile(r"^season[ ._-]*(\d{1,2})$", re.I)
NUMBERED_SEASON_DIRECTORY = re.compile(r"^(\d{1,2})$")
NUMBERED_EPISODE = re.compile(r"^(\d{1,3})(?:[ ._-]+.*)?$")
MARKED_EPISODE = re.compile(r"^(?:episode|ep|e)[ ._-]*(\d{1,3})(?:[ ._-]+.*)?$", re.I)
YEAR = re.compile(r"^(.*?)\s*[\[(]((?:19|20)\d{2})[\])](?:.*)?$")


@dataclass(frozen=True)
class ParsedName:
    kind: str
    title: str
    year: int | None = None
    season: int | None = None
    episode: int | None = None


def clean_title(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace(".", " ").replace("_", " ")).strip(" -[(")


def _has_multiple_episodes(stem: str, match: re.Match[str]) -> bool:
    suffix = stem[match.end(match.lastindex or 0):]
    return bool(SECOND_EPISODE.match(suffix) or SECOND_EPISODE_X.match(suffix))


def parse_name(path: Path, root: Path | None = None) -> ParsedName:
    stem = path.stem
    match = EPISODE.match(stem) or EPISODE_X.match(stem) or SEASON_EPISODE.match(stem)
    if match:
        title = clean_title(match.group(1))
        if title:
            if _has_multiple_episodes(stem, match):
                return ParsedName("unmatched", clean_title(stem))
            return ParsedName("tv", title, season=int(match.group(2)),
                              episode=int(match.group(3)))
    bare_match = BARE_EPISODE.match(stem) or BARE_EPISODE_X.match(stem)
    if bare_match and root is not None:
        if _has_multiple_episodes(stem, bare_match):
            return ParsedName("unmatched", clean_title(stem))
        try:
            parts = path.relative_to(root).parts
        except ValueError:
            parts = ()
        season_folder = (len(parts) >= 2 and
                         (SEASON_DIRECTORY.fullmatch(parts[-2])
                          or NUMBERED_SEASON_DIRECTORY.fullmatch(parts[-2])))
        if season_folder and len(parts) >= 3:
            title = clean_title(parts[-3])
        elif len(parts) == 2 and not season_folder:
            title = clean_title(parts[-2])
        else:
            title = ""
        if title:
            return ParsedName("tv", title, season=int(bare_match.group(1)),
                              episode=int(bare_match.group(2)))
    if root is not None:
        try:
            relative = path.relative_to(root)
        except ValueError:
            relative = None
        if relative is not None:
            parts = relative.parts
            season_name = parts[-2] if len(parts) >= 2 else root.name
            season_match = (SEASON_DIRECTORY.fullmatch(season_name)
                            or NUMBERED_SEASON_DIRECTORY.fullmatch(season_name))
            episode_match = MARKED_EPISODE.fullmatch(stem) or NUMBERED_EPISODE.fullmatch(stem)
            if season_match and episode_match:
                show_title = clean_title(parts[-3]) if len(parts) >= 3 else ""
                if show_title:
                    return ParsedName("tv", show_title, season=int(season_match.group(1)),
                                      episode=int(episode_match.group(1)))
                return ParsedName("unmatched", clean_title(stem) or stem)
    title = clean_title(stem)
    match = YEAR.match(title)
    if match and clean_title(match.group(1)):
        return ParsedName("movie", clean_title(match.group(1)), year=int(match.group(2)))
    # Episode-like filenames that lack a show name or use unsupported conventions
    # must not be presented as confidently identified movies.
    if (not title or MARKED_EPISODE.fullmatch(stem)
            or re.search(r"\b(?:s\d{1,2}e\d{1,3}|\d{1,2}x\d{1,3})\b", title, re.I)):
        return ParsedName("unmatched", title or stem)
    return ParsedName("movie", title)


class ScanCancelled(Exception):
    """Raised when a scan is cancelled before it finished."""


def discover_files(root: Path, cancel: threading.Event | None = None,
                   progress: Callable[[int], None] | None = None
                   ) -> tuple[list[tuple[str, ParsedName]], list[str]]:
    found: list[tuple[str, ParsedName]] = []
    errors: list[str] = []

    def on_error(error: OSError) -> None:
        errors.append(str(error))

    for directory, dirs, filenames in os.walk(root, followlinks=False, onerror=on_error):
        if cancel is not None and cancel.is_set():
            raise ScanCancelled()
        dirs[:] = sorted(d for d in dirs if not (Path(directory) / d).is_symlink())
        for name in sorted(filenames):
            path = Path(directory) / name
            if path.suffix.lower() in VIDEO_EXTENSIONS and not path.is_symlink():
                found.append((path.relative_to(root).as_posix(), parse_name(path, root)))
        if progress is not None:
            progress(len(found))
    return found, errors
