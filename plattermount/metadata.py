import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class Credentials:
    def _command(self, args: list[str], input_text: str | None = None) -> str:
        executable = shutil.which("secret-tool")
        if not executable:
            raise RuntimeError("secret-tool is unavailable. Install it and enable a Secret Service to use TMDb.")
        result = subprocess.run([executable, *args], input=input_text, text=True,
                                capture_output=True, timeout=15)
        if result.returncode:
            if args[0] == "lookup" and not result.stderr.strip():
                return ""
            raise RuntimeError(result.stderr.strip() or "The desktop Secret Service is unavailable.")
        return result.stdout.strip()

    def get(self) -> str:
        return self._command(["lookup", "application", "plattermount", "service", "tmdb"])

    def set(self, token: str) -> None:
        if not token.strip():
            raise ValueError("Enter a TMDb API Read Access Token.")
        self._command(["store", "--label=Plattermount TMDb", "application", "plattermount",
                       "service", "tmdb"], token.strip())


class TMDb:
    def __init__(self, token: str, cache: Path):
        if not token:
            raise ValueError("Add your TMDb API Read Access Token in settings first.")
        self.token = token
        self.cache = cache

    def search(self, kind: str, title: str, year: int | None = None) -> list[dict]:
        if kind not in {"movie", "tv"}:
            raise ValueError("Only movies and TV shows can be matched.")
        params = {"query": title, "include_adult": "false"}
        if year:
            params["year" if kind == "movie" else "first_air_date_year"] = str(year)
        request = Request(f"https://api.themoviedb.org/3/search/{kind}?{urlencode(params)}",
                          headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"})
        with urlopen(request, timeout=15) as response:
            payload = json.load(response)
        return [{"id": item["id"], "title": item.get("title") or item.get("name") or title,
                 "overview": item.get("overview") or "",
                 "date": item.get("release_date") or item.get("first_air_date") or "",
                 "poster": item.get("poster_path")}
                for item in payload.get("results", [])]

    @staticmethod
    def poster(result: dict, cache: Path) -> str | None:
        poster = result.get("poster")
        if not poster:
            return None
        if not re.fullmatch(r"/[A-Za-z0-9_-]+\.jpg", poster):
            raise ValueError("TMDb returned an invalid poster path.")
        cache.mkdir(parents=True, exist_ok=True)
        path = cache / poster[1:]
        with urlopen(f"https://image.tmdb.org/t/p/w342{poster}", timeout=15) as response:
            data = response.read(5_000_001)
        if len(data) > 5_000_000:
            raise ValueError("Poster exceeds the maximum download size.")
        path.write_bytes(data)
        return str(path)
