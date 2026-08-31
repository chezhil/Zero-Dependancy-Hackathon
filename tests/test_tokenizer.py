"""Unittest cases for the crawler, the tokenizer and the command line."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import cli, crawler
from src.tokenizer import STOP_WORDS, tokenize, tokenize_text
from src.types import SearchResult, SyncPlan


class TokenizerTestCase(unittest.TestCase):
    """Shared scratch directory; each test writes the files it needs."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        # macOS hands out /var/... which resolves to /private/var/...; the
        # crawler resolves its paths, so expectations have to resolve too.
        self.root = Path(self._tmp.name).resolve()

    def write(self, name: str, content: str = "", *, binary: bytes | None = None) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if binary is not None:
            path.write_bytes(binary)
        else:
            path.write_text(content, encoding="utf-8")
        return path


class TestTokenizer(TokenizerTestCase):
    def test_empty_file_yields_no_tokens(self) -> None:
        path = self.write("empty.txt", "")

        doc = tokenize(str(path))

        self.assertEqual(doc.tokens, [])
        self.assertEqual(doc.raw_text, "")
        self.assertEqual(doc.path, str(path))
        self.assertEqual(doc.mtime, os.path.getmtime(path))

    def test_punctuation_dropped_and_case_folded(self) -> None:
        path = self.write("mixed.txt", "Hello, WORLD! It's a Fine_Day (really).")

        terms = [token.term for token in tokenize(str(path)).tokens]

        # Lowercased, punctuation gone, underscores kept as word characters,
        # and the apostrophe splits "it's" into two candidate terms.
        self.assertEqual(terms, ["hello", "world", "s", "fine_day", "really"])

    def test_stop_words_are_stripped(self) -> None:
        path = self.write("stops.txt", "the quick brown fox is on the log")

        terms = [token.term for token in tokenize(str(path)).tokens]

        self.assertEqual(terms, ["quick", "brown", "fox", "log"])
        self.assertTrue(STOP_WORDS.isdisjoint(terms))

    def test_offsets_point_into_raw_text(self) -> None:
        path = self.write("twice.txt", "Cache the cache line, then Cache again.")

        doc = tokenize(str(path))
        cache_tokens = [token for token in doc.tokens if token.term == "cache"]

        self.assertEqual(len(cache_tokens), 3)
        # Every offset pair must slice the *raw* text back to its own term —
        # this is the contract snippets.best_snippet relies on when it
        # re-reads the file to build an excerpt.
        for token in doc.tokens:
            self.assertEqual(doc.raw_text[token.start : token.end].lower(), token.term)
        self.assertEqual(
            [(token.start, token.end) for token in cache_tokens],
            [(0, 5), (10, 15), (27, 32)],
        )

    def test_offsets_survive_a_length_changing_uppercase(self) -> None:
        # "İ".lower() is two characters, so lowercasing the document before
        # matching would shift every offset after it by one.
        path = self.write("dotted.txt", "İstanbul harbour")

        doc = tokenize(str(path))
        harbour = next(token for token in doc.tokens if token.term == "harbour")

        self.assertEqual(doc.raw_text[harbour.start : harbour.end], "harbour")

    def test_undecodable_bytes_do_not_raise(self) -> None:
        path = self.write("latin.txt", binary=b"caf\xe9 mocha")

        terms = [token.term for token in tokenize(str(path)).tokens]

        self.assertIn("mocha", terms)

    def test_non_ascii_words_are_indexed(self) -> None:
        """An ASCII-only pattern silently dropped every one of these."""
        path = self.write("world.txt", "Le café était naïve. Привет мир. Grüße.")

        terms = [token.term for token in tokenize(str(path)).tokens]

        self.assertIn("café", terms)
        self.assertIn("naïve", terms)
        self.assertIn("привет", terms)
        # casefold, not lower: German sharp s folds to "ss" so it matches
        # a query typed either way.
        self.assertIn("grüsse", terms)

    def test_offsets_hold_when_case_folding_changes_length(self) -> None:
        # "İ".casefold() is two characters. The span must still delimit the
        # original word even though the term string is longer.
        path = self.write("dotted2.txt", "İstanbul harbour")

        doc = tokenize(str(path))
        first = doc.tokens[0]

        self.assertEqual(doc.raw_text[first.start : first.end], "İstanbul")
        self.assertEqual(first.term, "İstanbul".casefold())

    def test_query_strings_go_through_the_same_rules(self) -> None:
        # ranking.search() has no file path, only a query string. Both sides
        # of the search must agree, so this is the same function.
        self.assertEqual(
            [token.term for token in tokenize_text("The Cache Line")],
            ["cache", "line"],
        )


class TestCrawler(TokenizerTestCase):
    def test_binary_files_and_skip_dirs_are_excluded(self) -> None:
        self.write("notes.txt", "keep me")
        self.write("Makefile", "all:")
        self.write("logo.png", binary=b"\x89PNG\r\n\x1a\n")
        self.write(".DS_Store", binary=b"\x00\x01")
        self.write("__pycache__/notes.cpython-314.pyc", binary=b"\x00")
        self.write(".git/config", "[core]")

        found = {Path(meta.path).name for meta in crawler.walk(self.root)}

        self.assertEqual(found, {"notes.txt", "Makefile"})

    def test_walk_reports_mtime_without_reading_anything(self) -> None:
        path = self.write("notes.txt", "keep me")

        # If the walk opened a single file this would blow up — that is the
        # design constraint the whole delta sync rests on.
        with mock.patch("builtins.open", side_effect=AssertionError("read a file")):
            found = crawler.walk(self.root)

        self.assertEqual([meta.path for meta in found], [str(path)])
        self.assertEqual(found[0].mtime, os.path.getmtime(path))

    def test_results_are_sorted_for_a_stable_index(self) -> None:
        for name in ("c.txt", "a.txt", "b/inner.txt"):
            self.write(name, "x")

        paths = [meta.path for meta in crawler.walk(self.root)]

        self.assertEqual(paths, sorted(paths))


class TestCli(TokenizerTestCase):
    def test_unreadable_file_does_not_abandon_the_run(self) -> None:
        """One permission-denied file must not cost the whole directory."""
        self.write("readable-a.txt", "alpha content")
        self.write("readable-b.txt", "beta content")
        locked = self.write("locked.txt", "secret")
        if os.name == "nt":
            import subprocess
            subprocess.run(["icacls", str(locked), "/deny", "*S-1-1-0:(R)"], capture_output=True)
            self.addCleanup(subprocess.run, ["icacls", str(locked), "/remove:d", "*S-1-1-0"], capture_output=True)
        else:
            os.chmod(locked, 0o000)
            self.addCleanup(os.chmod, locked, 0o644)

        indexed: list[str] = []

        class RecordingWriter:
            def __enter__(inner):
                return inner

            def __exit__(inner, *exc: object) -> None:
                return None

            def add(inner, doc: object) -> None:
                indexed.append(doc.path)

            def remove(inner, path: str) -> None:
                pass

        with mock.patch.object(cli, "classify", side_effect=lambda files: SyncPlan(
            added=[meta.path for meta in files], modified=[], removed=[]
        )), mock.patch.object(cli, "Writer", RecordingWriter), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            exit_code = cli._run_sync(self.root, rebuild=False)

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            sorted(Path(p).name for p in indexed),
            ["readable-a.txt", "readable-b.txt"],
        )

    def test_out_of_range_port_is_a_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            cli.build_parser().parse_args(["serve", "--port", "99999"])

        self.assertEqual(caught.exception.code, 2)

    def test_json_output_is_machine_readable(self) -> None:
        results = [SearchResult(path="/x/a.txt", score=2.5, match_positions=[(0, 4)])]
        captured = io.StringIO()

        with mock.patch.object(cli, "rank_search", return_value=results), \
                mock.patch.object(
                    cli, "best_snippet", return_value=("test window", [(0, 4)])
                ), contextlib.redirect_stdout(captured):
            exit_code = cli._run_search("test", ext=None, path=None, as_json=True)

        payload = json.loads(captured.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload[0]["path"], "/x/a.txt")
        self.assertEqual(payload[0]["snippet"], "test window")
        self.assertEqual(payload[0]["spans"], [[0, 4]])

    def test_json_output_stays_valid_when_there_are_no_results(self) -> None:
        captured = io.StringIO()
        with mock.patch.object(cli, "rank_search", return_value=[]), \
                contextlib.redirect_stdout(captured):
            exit_code = cli._run_search("nope", ext=None, path=None, as_json=True)

        self.assertEqual(exit_code, 1)
        self.assertEqual(json.loads(captured.getvalue()), [])

    def test_stats_reports_an_empty_index_without_crashing(self) -> None:
        with mock.patch.object(
            cli.db, "stats",
            return_value={"db_path": "index.db", "db_bytes": 0, "documents": 0,
                          "terms": 0, "postings": 0, "tokens": 0,
                          "largest": [], "most_common_terms": []},
        ), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli._run_stats(), 1)

    def test_stats_prints_the_index_summary(self) -> None:
        captured = io.StringIO()
        with mock.patch.object(
            cli.db, "stats",
            return_value={"db_path": "index.db", "db_bytes": 4096, "documents": 3,
                          "terms": 40, "postings": 90, "tokens": 120,
                          "largest": [("/x/big.txt", 80)],
                          "most_common_terms": [("alpha", 3)]},
        ), contextlib.redirect_stdout(captured):
            self.assertEqual(cli._run_stats(), 0)

        output = captured.getvalue()
        self.assertIn("documents  3", output)
        self.assertIn("40 unique", output)
        self.assertIn("/x/big.txt", output)
        self.assertIn("alpha", output)

    def test_db_option_overrides_the_index_location(self) -> None:
        """Without this, the tool only works from the directory it lives in."""
        original = cli.db.DB_PATH
        self.addCleanup(setattr, cli.db, "DB_PATH", original)
        elsewhere = str(self.root / "chosen.db")

        args = cli.build_parser().parse_args(["stats", "--db", elsewhere])
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            cli.main(["stats", "--db", elsewhere])

        self.assertEqual(args.db, elsewhere)
        self.assertEqual(cli.db.DB_PATH, elsewhere)

    def test_db_option_is_accepted_by_every_subcommand(self) -> None:
        parser = cli.build_parser()
        for argv in (["index", ".", "--db", "x.db"], ["update", ".", "--db", "x.db"],
                     ["search", "q", "--db", "x.db"], ["stats", "--db", "x.db"],
                     ["serve", "--db", "x.db"]):
            with self.subTest(argv=argv):
                self.assertEqual(parser.parse_args(argv).db, "x.db")

    def test_exit_codes(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli._run_sync(self.root / "nope", rebuild=False), 2)
            with mock.patch.object(cli, "rank_search", return_value=[]):
                self.assertEqual(
                    cli._run_search("nothing", ext=None, path=None, as_json=False), 1
                )


if __name__ == "__main__":
    unittest.main()
