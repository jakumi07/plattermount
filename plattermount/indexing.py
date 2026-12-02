import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

VIDEO_EXTENSIONS = {".avi", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".webm"}
EPISODE = re.compile(r"^(.*?)[ ._-]+[Ss](\d{1,2})[ ._-]*[Ee](\d{1,3})(?:\D.*)?$")
EPISODE_X = re.compile(r"^(.*?)[ ._-]+(\d{1,2})x(\d{2,3})(?!\d)(?:\D.*)?$", re.I)
SEASON_EPISODE = re.compile(
    r"^(.*?)[ ._-]+season[ ._-]*(\d{1,2})[ ._-]+episode[ ._-]*(\d{1,3})(?:\D.*)?$", re.I
)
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
    match = EPISODE.match(stem) or EPISODE_X.match(stem) or SEASON_EPISODE.match(stem)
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
                found.append((path.relative_to(root).as_posix(), parse_name(path)))
        if progress is not None:
            progress(len(found))
    return found, errors
