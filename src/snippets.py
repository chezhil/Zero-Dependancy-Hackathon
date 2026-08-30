"""Person 2 — pick the best excerpt for a hit.

The "which snippet" decision lives here once. The CLI wraps the returned
spans in ANSI escapes and the web API wraps them in ``<mark>``; neither
re-decides the window.
"""

from .tokenizer import read_text


def merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Sort and coalesce overlapping spans.

    A document can match several query terms whose offsets overlap. Both
    output layers need them disjoint before wrapping — ANSI escapes and
    ``<mark>`` tags both break if a highlight opens inside another one.
    """
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return merged

#: The excerpt is sized in this range: tight enough to read at a glance, wide
#: enough to carry context around the match.
MIN_WINDOW = 80
MAX_WINDOW = 120

#: How far past the window edge we will run to finish a word rather than cut
#: it in half. Bounded so a file with no whitespace cannot drag in the world.
WORD_SLACK = 20


def _snap_start(text: str, index: int) -> int:
    """Walk *index* left to the start of the word it lands inside."""
    limit = max(0, index - WORD_SLACK)
    while index > limit and not text[index - 1].isspace():
        index -= 1
    return index


def _snap_end(text: str, index: int) -> int:
    """Walk *index* right to the end of the word it lands inside."""
    limit = min(len(text), index + WORD_SLACK)
    while index < limit and not text[index].isspace():
        index += 1
    return index


def best_snippet(
    path: str, match_positions: list[tuple[int, int]]
) -> tuple[str, list[tuple[int, int]]]:
    """Re-read *path* and return the densest match window, 80-120 chars.

    Only postings are cached in the database, not raw text, so this reads the
    file again — a deliberate storage-versus-compute trade, documented in the
    README. Returns ``(window_text, spans_relative_to_window)``.

    Reading goes through ``tokenizer.read_text`` so that the reader which
    produced these offsets and the reader slicing them cannot disagree about
    newline translation or the decode fallback.
    """
    try:
        text = read_text(path)
    except OSError:
        # Indexed, then deleted or locked before the search. A hit with no
        # excerpt beats losing the whole result page.
        return "", []

    if not match_positions:
        end = _snap_end(text, min(len(text), MAX_WINDOW))
        return text[:end], []

    # Densest cluster, found with a sliding window over the sorted matches.
    # Counting each candidate window by rescanning every match instead makes
    # this quadratic: a common word in a large document can reach tens of
    # thousands of matches, where the rescan costs seconds per result.
    ordered = sorted(match_positions)
    best_count, first, last = 0, 0, 1
    trailing = 0
    for leading, (span_start, _) in enumerate(ordered):
        reach = span_start + MAX_WINDOW
        trailing = max(trailing, leading)
        while trailing < len(ordered) and ordered[trailing][1] <= reach:
            trailing += 1
        if trailing - leading > best_count:
            best_count, first, last = trailing - leading, leading, trailing

    # A single match wider than the window covers nothing; show it anyway.
    best_covered = ordered[first:last] or [ordered[0]]

    # Tighten to what the cluster actually spans, then grow back to the
    # minimum width so a lone short match still arrives with context.
    low = min(span[0] for span in best_covered)
    high = max(span[1] for span in best_covered)
    if high - low < MIN_WINDOW:
        padding = (MIN_WINDOW - (high - low)) // 2
        low = max(0, low - padding)
        high = min(len(text), low + MIN_WINDOW)
        low = max(0, high - MIN_WINDOW)
    if high - low > MAX_WINDOW:
        high = low + MAX_WINDOW

    low = _snap_start(text, low)
    high = _snap_end(text, min(high, len(text)))

    window = text[low:high]
    spans = [
        (span[0] - low, min(span[1], high) - low)
        for span in match_positions
        if low <= span[0] < high
    ]
    return window, spans
