import shutil
import subprocess
from pathlib import Path

from plattermount.library import available


def play(item: dict, player: str) -> None:
    if player not in {"mpv", "vlc"}:
        raise ValueError("Choose mpv or VLC in settings.")
    if not available(item):
        raise FileNotFoundError("This file is unavailable. Reconnect its drive and rescan the library.")
    executable = shutil.which(player)
    if not executable:
        raise FileNotFoundError(f"{player} is not installed or is not on PATH.")
    path = Path(item["root_path"]) / item["relative_path"]
    subprocess.Popen([executable, "--", str(path)], start_new_session=True)
