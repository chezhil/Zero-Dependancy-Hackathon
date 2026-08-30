"""Person 3 — unittest cases for the JSON search endpoint."""

import unittest
import urllib.request
import urllib.error
import threading
import json
import time
import socket

from src import server


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Bind to a random free port
        cls.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cls.sock.bind(('127.0.0.1', 0))
        cls.port = cls.sock.getsockname()[1]
        cls.sock.close()

        cls.server_thread = threading.Thread(target=server.run_server, args=(cls.port,), daemon=True)
        cls.server_thread.start()
        time.sleep(0.5)  # Wait for server to start

    def get_url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    # ── basic search ───────────────────────────────────────────────────

    def test_search_returns_json_with_marked_snippets(self) -> None:
        url = self.get_url("/api/search?q=foo")
        with urllib.request.urlopen(url) as response:
            self.assertEqual(response.status, 200)
            data = json.loads(response.read().decode('utf-8'))
            self.assertIsInstance(data, list)
            if len(data) > 0:
                self.assertIn("path", data[0])
                self.assertIn("score", data[0])
                self.assertIn("snippet_html", data[0])

    def test_search_missing_q_returns_400(self) -> None:
        url = self.get_url("/api/search")
        try:
            urllib.request.urlopen(url)
            self.fail("Expected HTTPError 400")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)
            data = json.loads(e.read().decode('utf-8'))
            self.assertIn("error", data)

    def test_concurrent_connections(self) -> None:
        url = self.get_url("/api/search?q=concurrent")
        success_count = 0
        lock = threading.Lock()

        def fetch():
            nonlocal success_count
            try:
                with urllib.request.urlopen(url) as response:
                    if response.status == 200:
                        with lock:
                            success_count += 1
            except Exception:
                pass

        threads = [threading.Thread(target=fetch) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(success_count, 10, "All 10 concurrent requests should succeed")

    # ── search filters ─────────────────────────────────────────────────

    def test_filter_by_ext(self) -> None:
        """--ext .py should return only .py paths."""
        url = self.get_url("/api/search?q=foo&ext=.py")
        with urllib.request.urlopen(url) as response:
            self.assertEqual(response.status, 200)
            data = json.loads(response.read().decode('utf-8'))
            self.assertIsInstance(data, list)
            for item in data:
                self.assertTrue(item["path"].endswith(".py"),
                                f"Expected .py path, got {item['path']}")

    def test_filter_by_ext_without_dot(self) -> None:
        """ext=py (no dot) should behave the same as ext=.py."""
        url = self.get_url("/api/search?q=foo&ext=py")
        with urllib.request.urlopen(url) as response:
            data = json.loads(response.read().decode('utf-8'))
            for item in data:
                self.assertTrue(item["path"].endswith(".py"))

    def test_filter_by_path(self) -> None:
        """--path src/ should return only paths under src/."""
        url = self.get_url("/api/search?q=foo&path=src/")
        with urllib.request.urlopen(url) as response:
            self.assertEqual(response.status, 200)
            data = json.loads(response.read().decode('utf-8'))
            self.assertIsInstance(data, list)
            for item in data:
                self.assertTrue(item["path"].startswith("src/"),
                                f"Expected src/ prefix, got {item['path']}")

    def test_filter_by_ext_and_path_combined(self) -> None:
        """Both filters together should narrow results."""
        url = self.get_url("/api/search?q=foo&ext=.md&path=src/")
        with urllib.request.urlopen(url) as response:
            data = json.loads(response.read().decode('utf-8'))
            # There are no .md files under src/ in the fake data
            self.assertEqual(len(data), 0)

    def test_filter_no_match_returns_empty_list(self) -> None:
        """An extension with no hits should return an empty list, not a 404."""
        url = self.get_url("/api/search?q=foo&ext=.xyz")
        with urllib.request.urlopen(url) as response:
            self.assertEqual(response.status, 200)
            data = json.loads(response.read().decode('utf-8'))
            self.assertEqual(data, [])


if __name__ == "__main__":
    unittest.main()
