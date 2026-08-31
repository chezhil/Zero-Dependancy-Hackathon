import unittest

from code.indexer import build_index


class TestIndexer(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(build_index([]), {})
