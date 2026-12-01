import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plattermount.metadata import Credentials, TMDb
from plattermount.playback import play


class IntegrationTests(unittest.TestCase):
    def test_tmdb_search_uses_bearer_token_and_normalizes_results(self):
        body = {"results": [{"id": 42, "name": "A Show", "first_air_date": "2020-01-01",
                             "overview": "Story", "poster_path": "/abc.jpg"}]}
        def response(request, timeout):
            self.assertEqual(request.get_header("Authorization"), "Bearer secret")
            self.assertIn("search/tv?", request.full_url)
            self.assertIn("query=A+Show", request.full_url)
            self.assertEqual(timeout, 15)
            return io.BytesIO(json.dumps(body).encode())
        with patch("plattermount.metadata.urlopen", response):
            result = TMDb("secret", Path("/unused")).search("tv", "A Show")
        self.assertEqual(result[0]["title"], "A Show")
        self.assertEqual(result[0]["id"], 42)

    def test_poster_cache_and_invalid_path(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch("plattermount.metadata.urlopen", return_value=io.BytesIO(b"image")):
                path = TMDb.poster({"poster": "/abc.jpg"}, cache)
            self.assertEqual(Path(path).read_bytes(), b"image")
            with self.assertRaises(ValueError):
                TMDb.poster({"poster": "/../bad.jpg"}, cache)

    def test_credentials_fail_without_secret_tool(self):
        with patch("plattermount.metadata.shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "secret-tool"):
                Credentials().set("secret")

    def test_credentials_are_sent_on_stdin(self):
        completed = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with patch("plattermount.metadata.shutil.which", return_value="/usr/bin/secret-tool"), \
             patch("plattermount.metadata.subprocess.run", return_value=completed) as run:
            Credentials().set("secret")
        self.assertNotIn("secret", run.call_args.args[0])
        self.assertEqual(run.call_args.kwargs["input"], "secret")

    def test_player_uses_arguments_and_reports_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "A movie; not a command.mkv"
            path.touch()
            item = {"root_path": directory, "relative_path": path.name, "present": 1}
            with patch("plattermount.playback.shutil.which", return_value="/usr/bin/mpv"), \
                 patch("plattermount.playback.subprocess.Popen") as popen:
                play(item, "mpv")
            popen.assert_called_once_with(["/usr/bin/mpv", "--", str(path)], start_new_session=True)
            with patch("plattermount.playback.shutil.which", return_value=None):
                with self.assertRaisesRegex(FileNotFoundError, "not installed"):
                    play(item, "mpv")
            path.unlink()
            with self.assertRaisesRegex(FileNotFoundError, "unavailable"):
                play(item, "mpv")


if __name__ == "__main__":
    unittest.main()
