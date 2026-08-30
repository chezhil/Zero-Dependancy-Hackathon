"""Person 2 — pick the best excerpt for a hit.

The "which snippet" decision lives here once. The CLI wraps the returned
spans in ANSI escapes and the web API wraps them in ``<mark>``; neither
re-decides the window.
"""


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

def best_snippet(
    path: str, match_positions: list[tuple[int, int]]
) -> tuple[str, list[tuple[int, int]]]:
    """Re-read *path* and return the densest 80-120 char match window.

    Only postings are cached in the database, not raw text, so this reads the
    file again. Returns ``(window_text, spans_relative_to_window)``.
    """
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            text = f.read()
    except FileNotFoundError:
        return "", []
        
    if not match_positions:
        window_text = text[:120]
        return window_text, []
        
    WINDOW_SIZE = 120
    best_window_start = 0
    max_matches = -1
    
    for match in match_positions:
        # Center the window around this match
        match_center = (match[0] + match[1]) // 2
        window_start = max(0, match_center - WINDOW_SIZE // 2)
        window_end = min(len(text), window_start + WINDOW_SIZE)
        
        # Adjust start if we hit the end of the file
        if window_end - window_start < WINDOW_SIZE:
            window_start = max(0, window_end - WINDOW_SIZE)
            
        # Count matches in this window
        matches_in_window = 0
        for m in match_positions:
            if m[0] >= window_start and m[1] <= window_end:
                matches_in_window += 1
                
        if matches_in_window > max_matches:
            max_matches = matches_in_window
            best_window_start = window_start
            
    window_end = min(len(text), best_window_start + WINDOW_SIZE)
    window_text = text[best_window_start:window_end]
    
    # Translate spans to be relative to the window
    relative_spans = []
    for m in match_positions:
        # Ensure we only include spans that are at least partially in the window
        # To be safe, we only highlight if the start is inside the window
        if m[0] >= best_window_start and m[0] < window_end:
            rel_start = m[0] - best_window_start
            rel_end = min(m[1] - best_window_start, WINDOW_SIZE)
            relative_spans.append((rel_start, rel_end))
            
    return window_text, relative_spans
