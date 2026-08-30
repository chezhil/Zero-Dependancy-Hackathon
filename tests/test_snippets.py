"""Person 2 — unittest cases for excerpt selection."""

import tempfile
import time
import unittest
from pathlib import Path

from src.snippets import MAX_WINDOW, MIN_WINDOW, best_snippet, merge_spans


class TestSnippets(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, name: str, text: str) -> str:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_window_stays_within_the_documented_range(self) -> None:
        filler = "Padding sentence of no interest whatsoever. " * 12
        text = filler + "The quantum widget lives here. " + filler
        path = self.write("long.txt", text)
        start = text.index("quantum")

        window, _ = best_snippet(path, [(start, start + 7)])

        self.assertGreaterEqual(len(window), MIN_WINDOW)
        self.assertLessEqual(len(window), MAX_WINDOW + 2 * 20)  # plus word slack

    def test_window_does_not_cut_words_in_half(self) -> None:
        filler = "Padding sentence of no interest whatsoever. " * 12
        text = filler + "The quantum widget lives here. " + filler
        path = self.write("long.txt", text)
        start = text.index("quantum")

        window, _ = best_snippet(path, [(start, start + 7)])

        # Both edges land on a whole word, not mid-token.
        self.assertTrue(text.startswith(window) or window[0].isalnum())
        self.assertIn(window.split()[0], text.split())
        self.assertIn(window.split()[-1], text.split())

    def test_spans_are_relative_and_still_point_at_the_match(self) -> None:
        text = "alpha " * 30 + "needle" + " omega" * 30
        path = self.write("mid.txt", text)
        start = text.index("needle")

        window, spans = best_snippet(path, [(start, start + 6)])

        self.assertEqual(len(spans), 1)
        offset, end = spans[0]
        self.assertEqual(window[offset:end], "needle")

    def test_densest_cluster_wins_over_a_lone_match(self) -> None:
        gap = " filler" * 40
        text = "needle" + gap + "needle needle needle" + gap
        path = self.write("cluster.txt", text)
        positions = [(m, m + 6) for m in range(len(text)) if text.startswith("needle", m)]

        window, spans = best_snippet(path, positions)

        # The window should cover the three-in-a-row group, not the loner.
        self.assertGreaterEqual(len(spans), 3)

    def test_many_matches_stay_fast(self) -> None:
        """A common word in a large document produces tens of thousands of
        matches. Rescanning every match for each candidate window makes this
        quadratic and costs seconds per result; the sliding window is linear.
        """
        text = "lorem ipsum dolor sit amet needle " * 8000
        path = self.write("huge.txt", text)
        positions = [
            (index, index + 6)
            for index in range(len(text))
            if text.startswith("needle", index)
        ]
        self.assertGreater(len(positions), 5000)

        started = time.perf_counter()
        window, spans = best_snippet(path, positions)
        elapsed = time.perf_counter() - started

        self.assertLess(elapsed, 1.0, f"best_snippet took {elapsed:.2f}s")
        self.assertLessEqual(len(window), MAX_WINDOW + 40)
        self.assertTrue(all(window[start:end] == "needle" for start, end in spans))

    def test_no_matches_returns_the_head_of_the_file(self) -> None:
        path = self.write("head.txt", "first words of the document " * 10)

        window, spans = best_snippet(path, [])

        self.assertEqual(spans, [])
        self.assertTrue(window.startswith("first words"))

    def test_missing_file_degrades_instead_of_raising(self) -> None:
        self.assertEqual(best_snippet(str(self.root / "gone.txt"), [(0, 4)]), ("", []))

    def test_merge_spans_coalesces_overlaps(self) -> None:
        self.assertEqual(
            merge_spans([(10, 15), (40, 45), (12, 18)]), [(10, 18), (40, 45)]
        )


if __name__ == "__main__":
    unittest.main()
