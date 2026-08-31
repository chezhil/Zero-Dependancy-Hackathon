import unittest

from code.ranker import score


class TestRanker(unittest.TestCase):
    def test_rare_beats_common(self):
        self.assertGreater(score(1, 1, 100), score(1, 100, 100))
