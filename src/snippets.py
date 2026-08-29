"""Person 2 — pick the best excerpt for a hit.

The "which snippet" decision lives here once. The CLI wraps the returned
spans in ANSI escapes and the web API wraps them in ``<mark>``; neither
re-decides the window.

STUB: signature is frozen by the Section 1 contract sync.
"""


def best_snippet(
    path: str, match_positions: list[tuple[int, int]]
) -> tuple[str, list[tuple[int, int]]]:
    """Re-read *path* and return the densest 80-120 char match window.

    Only postings are cached in the database, not raw text, so this reads the
    file again. Returns ``(window_text, spans_relative_to_window)``.
    """
    raise NotImplementedError
