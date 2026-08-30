"""Person 3 — unittest cases for the JSON search endpoint.

These run against a real index rather than an empty one. An earlier version
queried a term no document contained, so the result loop never executed and
every assertion sat behind ``if len(data) > 0``; a crash in the snippet path
shipped green. Every test here now asserts on a hit that must exist.
"""

import json
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src import db, server, sync, tokenizer


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)

        cls._original_db_path = db.DB_PATH
        db.DB_PATH = str(root / "test-index.db")

        # A corpus small enough to reason about: "quantum" is rare, "index"
        # is common, and one document carries markup that must be escaped.
        (root / "rare.txt").write_text(
            "The quantum index stores a quantum posting list.", encoding="utf-8"
        )
        (root / "common.txt").write_text(
            "This index is an ordinary index of documents.", encoding="utf-8"
        )
        (root / "markup.txt").write_text(
            "A quantum <script>alert(1)</script> injection attempt.", encoding="utf-8"
        )
        # Additional corpus files for filter tests
        (root / "src").mkdir(exist_ok=True)
        (root / "src" / "module.py").write_text(
            "A quantum module with python code for indexing.", encoding="utf-8"
        )
        (root / "src" / "util.py").write_text(
            "A quantum utility with helper functions.", encoding="utf-8"
        )
        (root / "docs").mkdir(exist_ok=True)
        (root / "docs" / "guide.md").write_text(
            "A quantum guide for the search engine.", encoding="utf-8"
        )

        for path in sorted(root.rglob("*")):
            if path.is_file():
                sync.apply_added_or_modified(tokenizer.tokenize(str(path)))

        cls.port = cls._free_port()
        threading.Thread(
            target=server.run_server, args=(cls.port,), daemon=True
        ).start()
        cls._wait_for_port(cls.port)

    @classmethod
    def tearDownClass(cls) -> None:
        db.DB_PATH = cls._original_db_path
        cls._tmp.cleanup()

    @staticmethod
    def _free_port() -> int:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    @staticmethod
    def _wait_for_port(port: int, timeout: float = 5.0) -> None:
        """Poll until the listener accepts, rather than sleeping and hoping."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.1).close()
                return
            except OSError:
                time.sleep(0.02)
        raise AssertionError(f"server did not come up on port {port}")

    def get(self, path: str) -> tuple[int, bytes]:
        url = f"http://127.0.0.1:{self.port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    # ── basic search ───────────────────────────────────────────────────

    def test_search_returns_json_with_marked_snippets(self) -> None:
        status, body = self.get("/api/search?q=quantum")
        data = json.loads(body)

        self.assertEqual(status, 200)
        self.assertGreater(len(data), 0, "the corpus contains 'quantum'")
        for hit in data:
            self.assertIn("path", hit)
            self.assertIn("score", hit)
            self.assertIn("<mark>", hit["snippet_html"])
        # The match itself is marked, not the whole snippet.
        self.assertIn("<mark>quantum</mark>", data[0]["snippet_html"].lower())

    def test_snippet_html_escapes_document_markup(self) -> None:
        _, body = self.get("/api/search?q=injection")
        snippet = json.loads(body)[0]["snippet_html"]

        self.assertIn("&lt;script&gt;", snippet)
        self.assertNotIn("<script>", snippet)

    def test_rare_term_outranks_common_one(self) -> None:
        _, body = self.get("/api/search?q=quantum")
        top = json.loads(body)[0]

        self.assertTrue(top["path"].endswith("rare.txt"))
        self.assertGreater(top["score"], 0)

    def test_search_missing_q_returns_400(self) -> None:
        status, body = self.get("/api/search")

        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(body))

    def test_unknown_route_404s(self) -> None:
        self.assertEqual(self.get("/nope")[0], 404)

    def test_dashboard_is_served(self) -> None:
        status, body = self.get("/")

        self.assertEqual(status, 200)
        self.assertIn(b"<input", body)

    def test_file_paths_are_never_injected_as_html(self) -> None:
        """A file name is arbitrary text and must not reach ``innerHTML``.

        A file called ``<img src=x onerror=...>.txt`` in an indexed folder
        would otherwise run script in the dashboard. The server sends the path
        unescaped by design — the page is what must render it inertly — so the
        guard lives here, on the page source.
        """
        page = (Path(__file__).resolve().parent.parent / "static" / "index.html").read_text(
            encoding="utf-8"
        )

        self.assertIn("path.textContent = item.path", page)
        self.assertNotIn("${item.path}", page)
        # snippet_html is the one deliberate exception: api.py escaped it and
        # added the <mark> tags itself.
        self.assertEqual(page.count(".innerHTML = item.snippet_html"), 1)

    def test_concurrent_connections(self) -> None:
        with ThreadPoolExecutor(max_workers=10) as pool:
            responses = [
                future.result()
                for future in [
                    pool.submit(self.get, "/api/search?q=quantum") for _ in range(10)
                ]
            ]

        self.assertEqual([status for status, _ in responses], [200] * 10)
        for _, body in responses:
            self.assertGreater(len(json.loads(body)), 0)

    # ── search filters ─────────────────────────────────────────────────

    def names(self, query_string: str) -> list[str]:
        """Result basenames, sorted — the shape these assertions compare."""
        status, body = self.get(query_string)
        self.assertEqual(status, 200)
        return sorted(Path(hit["path"]).name for hit in json.loads(body))

    def test_filter_by_ext_names_the_expected_files(self) -> None:
        self.assertEqual(self.names("/api/search?q=quantum&ext=.py"),
                         ["module.py", "util.py"])

    def test_filter_by_ext_without_a_dot_is_the_same(self) -> None:
        self.assertEqual(self.names("/api/search?q=quantum&ext=py"),
                         self.names("/api/search?q=quantum&ext=.py"))

    def test_filter_by_path_uses_a_relative_segment(self) -> None:
        """Documents are stored by absolute path; "src" must still work.

        The previous implementation compared with str.startswith against the
        absolute path, so this returned nothing at all — and the test that
        covered it looped over an empty list, asserting nothing.
        """
        self.assertEqual(self.names("/api/search?q=quantum&path=src"),
                         ["module.py", "util.py"])
        self.assertEqual(self.names("/api/search?q=quantum&path=docs"),
                         ["guide.md"])

    def test_path_filter_respects_segment_boundaries(self) -> None:
        # "rc" is a substring of "src" but not a path segment of it.
        self.assertEqual(self.names("/api/search?q=quantum&path=rc"), [])

    def test_like_wildcards_in_a_filter_match_nothing(self) -> None:
        """An unescaped % would turn the filter into "match everything"."""
        self.assertEqual(self.names("/api/search?q=quantum&path=%"), [])
        self.assertEqual(self.names("/api/search?q=quantum&ext=%"), [])

    def test_filters_combine(self) -> None:
        self.assertEqual(self.names("/api/search?q=quantum&ext=.py&path=src"),
                         ["module.py", "util.py"])
        self.assertEqual(self.names("/api/search?q=quantum&ext=.md&path=src"), [])

    def test_filter_applies_before_the_limit(self) -> None:
        """The filter must narrow the search, not the returned page.

        Filtering the ranked list afterwards drops matches the limit had
        already cut, which is a silent wrong answer rather than an error.
        """
        everything = self.names("/api/search?q=quantum")
        filtered = self.names("/api/search?q=quantum&ext=.py")

        self.assertEqual(filtered, ["module.py", "util.py"])
        for name in filtered:
            self.assertIn(name, everything)

    def test_no_matching_extension_returns_an_empty_list(self) -> None:
        status, body = self.get("/api/search?q=quantum&ext=.xyz")

        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), [])

    # ── phrase search ──────────────────────────────────────────────────

    def test_quoted_query_requires_adjacency(self) -> None:
        loose = self.names("/api/search?q=" + urllib.parse.quote("quantum module"))
        strict = self.names("/api/search?q=" + urllib.parse.quote('"quantum module"'))

        self.assertIn("util.py", loose)      # has both words, not adjacent
        self.assertEqual(strict, ["module.py"])

    def test_phrase_order_matters(self) -> None:
        self.assertEqual(
            self.names("/api/search?q=" + urllib.parse.quote('"module quantum"')), []
        )


if __name__ == "__main__":
    unittest.main()
