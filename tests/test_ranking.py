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
        """Only character offsets are stored, so adjacency is a gap check."""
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
