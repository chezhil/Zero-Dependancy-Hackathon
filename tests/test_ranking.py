"""Person 2 — unittest cases for TF-IDF scoring."""

import unittest
import tempfile
import os
from src import ranking, sync, db
from src.types import TokenizedDocument, Token

class TestRanking(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_db = tempfile.NamedTemporaryFile(delete=False)
        self.temp_db.close()
        # Initialize schema
        conn = db.connect(self.temp_db.name)
        conn.close()
        
        self.original_db_path = db.DB_PATH
        db.DB_PATH = self.temp_db.name

    def tearDown(self) -> None:
        db.DB_PATH = self.original_db_path
        os.unlink(self.temp_db.name)

    def test_rare_terms_outweigh_common_ones(self) -> None:
        # Common term in 3 docs, rare term in 1 doc
        common_doc1 = TokenizedDocument("d1", 1, "common", [Token("common", 0, 6)])
        common_doc2 = TokenizedDocument("d2", 1, "common", [Token("common", 0, 6)])
        rare_doc = TokenizedDocument("d3", 1, "common rare", [
            Token("common", 0, 6), Token("rare", 7, 11)
        ])
        
        sync.apply_added_or_modified(common_doc1)
        sync.apply_added_or_modified(common_doc2)
        sync.apply_added_or_modified(rare_doc)
        
        # Search for "common rare"
        results = ranking.search("common rare")
        self.assertTrue(len(results) > 0)
        # rare_doc has both, but "rare" should give it a higher score than the others which only have "common"
        # Since rare_doc has both, it should be top
        self.assertEqual(results[0].path, "d3")
        
        # Search for just "rare"
        results_rare = ranking.search("rare")
        self.assertEqual(len(results_rare), 1)
        self.assertEqual(results_rare[0].path, "d3")
        
    def test_empty_or_zero_result_query(self) -> None:
        doc = TokenizedDocument("d1", 1, "hello world", [Token("hello", 0, 5)])
        sync.apply_added_or_modified(doc)
        
        # Empty query
        res = ranking.search("")
        self.assertEqual(res, [])
        
        # Zero result query
        res = ranking.search("missing")
        self.assertEqual(res, [])

    def test_quoted_query_requires_terms_to_be_adjacent(self) -> None:
        """Adjacency is consecutive token ordinals, not proximity."""
        adjacent = TokenizedDocument(
            "adjacent.txt", 1.0, "the delta sync runs nightly",
            [Token("delta", 4, 9), Token("sync", 10, 14), Token("runs", 15, 19),
             Token("nightly", 20, 27)],
        )
        apart = TokenizedDocument(
            "apart.txt", 1.0, "delta happens before the sync",
            [Token("delta", 0, 5), Token("happens", 6, 13), Token("sync", 25, 29)],
        )
        for doc in (adjacent, apart):
            sync.apply_added_or_modified(doc)

        loose = {r.path for r in ranking.search("delta sync")}
        strict = {r.path for r in ranking.search('"delta sync"')}
        reversed_ = {r.path for r in ranking.search('"sync delta"')}

        self.assertEqual(loose, {"adjacent.txt", "apart.txt"})
        self.assertEqual(strict, {"adjacent.txt"})
        self.assertEqual(reversed_, set())

    def _index_paths(self, *paths: str) -> None:
        for path in paths:
            sync.apply_added_or_modified(TokenizedDocument(
                path, 1.0, "widget", [Token("widget", 0, 6)],
            ))

    def test_path_filter_matches_whole_segments(self) -> None:
        """"src" must not match "srcfoo" — both slashes are load-bearing.

        A pattern of "%/src%" matches any segment merely *starting* with the
        fragment, which quietly widens every path filter.
        """
        self._index_paths(
            "/home/me/src/cli.py", "/home/me/srcfoo/cli.py",
            "/home/me/mysrc/x.py", "/home/me/a/src/b/x.py",
            "/home/me/tests/src/t.py",
        )

        self.assertEqual(
            sorted(r.path for r in ranking.search("widget", path="src")),
            ["/home/me/a/src/b/x.py", "/home/me/src/cli.py",
             "/home/me/tests/src/t.py"],
        )
        self.assertEqual(
            [r.path for r in ranking.search("widget", path="srcfoo")],
            ["/home/me/srcfoo/cli.py"],
        )
        # A bare prefix of a real segment matches nothing.
        self.assertEqual(ranking.search("widget", path="s"), [])
        # Multiple segments are matched as a unit.
        self.assertEqual(
            [r.path for r in ranking.search("widget", path="tests/src")],
            ["/home/me/tests/src/t.py"],
        )

    def test_extension_filter_ignores_case(self) -> None:
        self._index_paths("/p/Report.TXT", "/p/report.txt", "/p/other.md")

        for spelling in (".txt", ".TXT", "txt", "TXT"):
            with self.subTest(ext=spelling):
                self.assertEqual(
                    sorted(r.path for r in ranking.search("widget", ext=spelling)),
                    ["/p/Report.TXT", "/p/report.txt"],
                )

    def test_path_filter_ignores_case_beyond_ascii(self) -> None:
        """SQLite's own LIKE folds ASCII only; a registered casefold does not."""
        self._index_paths("/p/ÖRDNER/a.md", "/p/ördner/b.md",
                          "/p/ПРИВЕТ/c.md", "/p/привет/d.md")

        for spelling in ("ördner", "ÖRDNER", "Ördner"):
            with self.subTest(path=spelling):
                self.assertEqual(
                    sorted(r.path for r in ranking.search("widget", path=spelling)),
                    ["/p/ÖRDNER/a.md", "/p/ördner/b.md"],
                )
        self.assertEqual(
            sorted(r.path for r in ranking.search("widget", path="ПРИВЕТ")),
            ["/p/ПРИВЕТ/c.md", "/p/привет/d.md"],
        )

    def test_casefold_unifies_the_german_sharp_s(self) -> None:
        self._index_paths("/p/STRASSE/a.md", "/p/straße/b.md")

        for spelling in ("strasse", "STRASSE", "straße"):
            with self.subTest(path=spelling):
                self.assertEqual(len(ranking.search("widget", path=spelling)), 2)

    def test_case_folding_is_not_accent_folding(self) -> None:
        """Deliberate: équipe and equipe are different words, not cases.

        Greek makes this visible — uppercasing drops the accent, so Ελλάδα and
        ΕΛΛΑΔΑ differ by more than case and correctly stay distinct.
        """
        self._index_paths("/p/Ελλάδα/a.md", "/p/ΕΛΛΑΔΑ/b.md")

        self.assertEqual([r.path for r in ranking.search("widget", path="ΕΛΛΑΔΑ")],
                         ["/p/ΕΛΛΑΔΑ/b.md"])
        self.assertEqual([r.path for r in ranking.search("widget", path="ελλάδα")],
                         ["/p/Ελλάδα/a.md"])

    def test_case_folding_does_not_defeat_wildcard_escaping(self) -> None:
        self._index_paths("/p/dir/a.md", "/p/other/b.md")

        self.assertEqual(ranking.search("widget", path="%"), [])
        self.assertEqual(ranking.search("widget", ext="%"), [])
        self.assertEqual(ranking.search("widget", path="_ir"), [])

    def test_a_negative_limit_returns_nothing(self) -> None:
        """results[:-1] would drop the last hit rather than return none."""
        for index in range(3):
            sync.apply_added_or_modified(TokenizedDocument(
                f"/tmp/n{index}.txt", 1.0, "shared", [Token("shared", 0, 6)],
            ))

        self.assertEqual(ranking.search("shared", limit=-1), [])
        self.assertEqual(ranking.search("shared", limit=0), [])
        self.assertEqual(len(ranking.search("shared", limit=2)), 2)

    def test_phrase_spans_a_stripped_stop_word(self) -> None:
        """Stop words are not indexed, so they leave no gap in the ordinals.

        Character distance cannot express this: "state" ends 8 characters
        before "art" begins. Ordinals can — they are consecutive tokens.
        """
        doc = TokenizedDocument(
            "art.txt", 1.0, "state of the art design",
            [Token("state", 0, 5), Token("art", 13, 16), Token("design", 17, 23)],
        )
        sync.apply_added_or_modified(doc)

        self.assertEqual(
            [r.path for r in ranking.search('"state of the art"')], ["art.txt"]
        )

    def test_punctuation_between_terms_does_not_break_a_phrase(self) -> None:
        doc = TokenizedDocument(
            "hyphen.txt", 1.0, "the delta-sync pipeline",
            [Token("delta", 4, 9), Token("sync", 10, 14), Token("pipeline", 15, 23)],
        )
        sync.apply_added_or_modified(doc)

        self.assertEqual(
            [r.path for r in ranking.search('"delta sync"')], ["hyphen.txt"]
        )

    def test_an_indexed_word_between_terms_breaks_the_phrase(self) -> None:
        # Same character distance as the stop-word case above, but "happens"
        # is a real token, so the ordinals are no longer consecutive.
        doc = TokenizedDocument(
            "between.txt", 1.0, "delta happens sync",
            [Token("delta", 0, 5), Token("happens", 6, 13), Token("sync", 14, 18)],
        )
        sync.apply_added_or_modified(doc)

        self.assertEqual(ranking.search('"delta sync"'), [])

    def test_stale_postings_raise_rather_than_answer_wrongly(self) -> None:
        """An index without ordinals cannot answer a phrase query at all."""
        import json as _json

        sync.apply_added_or_modified(TokenizedDocument(
            "old.txt", 1.0, "delta sync", [Token("delta", 0, 5), Token("sync", 6, 10)],
        ))
        conn = db.connect(db.DB_PATH)
        with conn:
            for term_id, doc_id, raw in conn.execute(
                "SELECT term_id, doc_id, positions_json FROM postings"
            ).fetchall():
                trimmed = _json.dumps([entry[:2] for entry in _json.loads(raw)])
                conn.execute(
                    "UPDATE postings SET positions_json = ? "
                    "WHERE term_id = ? AND doc_id = ?",
                    (trimmed, term_id, doc_id),
                )
        conn.close()

        # A plain search is unaffected; only phrase matching needs ordinals.
        self.assertEqual(len(ranking.search("delta")), 1)
        with self.assertRaises(ranking.StaleIndexError):
            ranking.search('"delta sync"')

    def test_phrase_spans_cover_only_the_phrase(self) -> None:
        doc = TokenizedDocument(
            "p.txt", 1.0, "delta sync here and delta alone later",
            [Token("delta", 0, 5), Token("sync", 6, 10), Token("here", 11, 15),
             Token("delta", 20, 25), Token("alone", 26, 31)],
        )
        sync.apply_added_or_modified(doc)

        result = ranking.search('"delta sync"')[0]

        # The lone "delta" at offset 20 is not part of any phrase run.
        self.assertEqual(sorted(result.match_positions), [(0, 5), (6, 10)])

    def test_filters_are_applied_before_the_limit(self) -> None:
        for index in range(6):
            suffix = ".py" if index % 2 else ".md"
            sync.apply_added_or_modified(TokenizedDocument(
                f"/tmp/proj/doc{index}{suffix}", 1.0, "shared term",
                [Token("shared", 0, 6), Token("term", 7, 11)],
            ))

        # limit=2 would truncate to two .md files before any filtering.
        hits = ranking.search("shared", limit=2, ext=".py")

        self.assertEqual(len(hits), 2)
        self.assertTrue(all(hit.path.endswith(".py") for hit in hits))


if __name__ == "__main__":
    unittest.main()
