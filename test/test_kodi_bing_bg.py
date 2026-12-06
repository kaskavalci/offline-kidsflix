import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

LIB_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "kodi", "service.kidsflix.status", "resources", "lib")
)
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from pollers import fetch_bing_background, format_bing_caption, latest_cached_bing_background, read_bing_caption


class _FakeResponse:
    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestBingBackground(unittest.TestCase):
    def test_fetch_bing_background_downloads_caches_and_cleans_stale(self):
        with tempfile.TemporaryDirectory() as bg_dir:
            stale = os.path.join(bg_dir, "bing_20261205.jpg")
            with open(stale, "wb") as fh:
                fh.write(b"old-image")

            archive_payload = json.dumps(
                {
                    "images": [
                        {
                            "startdate": "20261206",
                            "title": "A snowy fairytale",
                            "copyright": "Fisherman's Bastion, Budapest, Hungary (© Janos Gaspar/Getty Images)",
                            "url": "/th?id=OHR.Test_EN-US1234_1920x1080.jpg",
                        }
                    ]
                }
            ).encode("utf-8")

            requested_urls = []

            def fake_urlopen(req, timeout=8.0):
                requested_urls.append(req.full_url)
                if "HPImageArchive.aspx" in req.full_url:
                    return _FakeResponse(archive_payload)
                return _FakeResponse(b"new-jpeg-data")

            with patch("pollers.urllib.request.urlopen", side_effect=fake_urlopen):
                out_path = fetch_bing_background(bg_dir, mkt="en-US")

            self.assertEqual(out_path, os.path.join(bg_dir, "bing_20261206.jpg"))
            self.assertTrue(os.path.isfile(out_path))
            with open(out_path, "rb") as fh:
                self.assertEqual(fh.read(), b"new-jpeg-data")
            self.assertFalse(os.path.exists(stale))
            self.assertEqual(len(requested_urls), 2)
            self.assertEqual(
                requested_urls[1],
                "https://www.bing.com/th?id=OHR.Test_EN-US1234_1920x1080.jpg",
            )
            self.assertEqual(
                read_bing_caption(out_path),
                "A snowy fairytale · Fisherman's Bastion, Budapest, Hungary",
            )

            # Second call on the same day should reuse the cached file without downloading image bytes again.
            requested_urls.clear()
            with patch("pollers.urllib.request.urlopen", side_effect=fake_urlopen):
                cached_path = fetch_bing_background(bg_dir, mkt="en-US")

            self.assertEqual(cached_path, out_path)
            self.assertEqual(len(requested_urls), 1)

    def test_latest_cached_bing_background_picks_newest_non_empty(self):
        with tempfile.TemporaryDirectory() as bg_dir:
            self.assertIsNone(latest_cached_bing_background(bg_dir))
            empty = os.path.join(bg_dir, "bing_20261206.jpg")
            with open(empty, "wb") as fh:
                fh.write(b"")
            valid = os.path.join(bg_dir, "bing_20261205.jpg")
            with open(valid, "wb") as fh:
                fh.write(b"valid")
            self.assertEqual(latest_cached_bing_background(bg_dir), valid)


if __name__ == "__main__":
    unittest.main()
