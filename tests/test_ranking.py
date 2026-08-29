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
        
        self.original_sync_db = sync.DB_PATH
        self.original_rank_db = ranking.DB_PATH
        sync.DB_PATH = self.temp_db.name
        ranking.DB_PATH = self.temp_db.name

    def tearDown(self) -> None:
        sync.DB_PATH = self.original_sync_db
        ranking.DB_PATH = self.original_rank_db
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

if __name__ == "__main__":
    unittest.main()
