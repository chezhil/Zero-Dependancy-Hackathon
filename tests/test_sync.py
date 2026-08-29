"""Person 2 — unittest cases for classify / apply_*. STUB."""

import unittest
import tempfile
import os
import sqlite3
from src import sync, db
from src.types import FileMeta, TokenizedDocument, Token

class TestSync(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_db = tempfile.NamedTemporaryFile(delete=False)
        self.temp_db.close()
        # Initialize schema
        conn = db.connect(self.temp_db.name)
        conn.close()
        
        self.original_db_path = sync.DB_PATH
        sync.DB_PATH = self.temp_db.name

    def tearDown(self) -> None:
        sync.DB_PATH = self.original_db_path
        os.unlink(self.temp_db.name)

    def test_classify(self):
        # Insert a doc in DB
        conn = db.connect(sync.DB_PATH)
        conn.execute("INSERT INTO documents (path, mtime, token_count) VALUES ('doc1.txt', 100.0, 5)")
        conn.execute("INSERT INTO documents (path, mtime, token_count) VALUES ('doc2.txt', 100.0, 5)")
        conn.commit()
        conn.close()

        files = [
            FileMeta(path='doc1.txt', mtime=100.0), # Unchanged
            FileMeta(path='doc2.txt', mtime=150.0), # Modified
            FileMeta(path='doc3.txt', mtime=200.0), # Added
        ]
        
        plan = sync.classify(files)
        self.assertIn('doc3.txt', plan.added)
        self.assertIn('doc2.txt', plan.modified)
        self.assertNotIn('doc1.txt', plan.added)
        self.assertNotIn('doc1.txt', plan.modified)
        self.assertNotIn('doc1.txt', plan.removed)

    def test_unchanged_files_are_not_reread(self) -> None:
        # Same setup as test_classify but complete assertions
        conn = db.connect(sync.DB_PATH)
        conn.execute("INSERT INTO documents (path, mtime, token_count) VALUES ('doc1.txt', 100.0, 5)")
        conn.execute("INSERT INTO documents (path, mtime, token_count) VALUES ('doc2.txt', 100.0, 5)")
        conn.commit()
        conn.close()

        files = [
            FileMeta(path='doc1.txt', mtime=100.0), # Unchanged
            FileMeta(path='doc2.txt', mtime=150.0), # Modified
            FileMeta(path='doc3.txt', mtime=200.0), # Added
        ]
        
        plan = sync.classify(files)
        self.assertEqual(plan.added, ['doc3.txt'])
        self.assertEqual(plan.modified, ['doc2.txt'])
        self.assertEqual(plan.removed, [])
        # Let's add a removed one
        conn = db.connect(sync.DB_PATH)
        conn.execute("INSERT INTO documents (path, mtime, token_count) VALUES ('doc_removed.txt', 100.0, 5)")
        conn.commit()
        conn.close()
        plan2 = sync.classify(files)
        self.assertEqual(plan2.removed, ['doc_removed.txt'])

    def test_apply_added_and_removed(self):
        doc = TokenizedDocument(
            path="test.txt",
            mtime=123.0,
            raw_text="hello world hello",
            tokens=[
                Token(term="hello", start=0, end=5),
                Token(term="world", start=6, end=11),
                Token(term="hello", start=12, end=17)
            ]
        )
        sync.apply_added_or_modified(doc)
        
        conn = db.connect(sync.DB_PATH)
        cursor = conn.execute("SELECT path, mtime, token_count FROM documents")
        rows = cursor.fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0], ("test.txt", 123.0, 3))
        
        cursor = conn.execute("SELECT term FROM terms ORDER BY term")
        terms = [r[0] for r in cursor.fetchall()]
        self.assertEqual(terms, ["hello", "world"])
        
        cursor = conn.execute("SELECT term_frequency, positions_json FROM postings")
        postings = cursor.fetchall()
        self.assertEqual(len(postings), 2)
        # Verify ON DELETE CASCADE
        sync.apply_removed("test.txt")
        cursor = conn.execute("SELECT * FROM postings")
        self.assertEqual(len(cursor.fetchall()), 0)
        conn.close()
        
    def test_modified_clears_stale_postings(self):
        doc1 = TokenizedDocument(
            path="test.txt",
            mtime=123.0,
            raw_text="hello world",
            tokens=[
                Token(term="hello", start=0, end=5),
                Token(term="world", start=6, end=11)
            ]
        )
        sync.apply_added_or_modified(doc1)
        
        doc2 = TokenizedDocument(
            path="test.txt",
            mtime=124.0,
            raw_text="hello",
            tokens=[
                Token(term="hello", start=0, end=5)
            ]
        )
        sync.apply_added_or_modified(doc2)
        
        conn = db.connect(sync.DB_PATH)
        # Should only have one posting now
        cursor = conn.execute("SELECT * FROM postings")
        self.assertEqual(len(cursor.fetchall()), 1)
        conn.close()

if __name__ == "__main__":
    unittest.main()
