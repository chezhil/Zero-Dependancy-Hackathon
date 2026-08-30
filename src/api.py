"""Person 3 — the JSON search endpoint behind ``GET /api/search``.

Kept free of the socket so it can be unit-tested without binding a port:
``server.py`` owns the listener and hands the raw query string here.
"""

import html
import json
from urllib.parse import parse_qs

from . import ranking, snippets

#: Hits per response. The dashboard shows one page; the CLI is the tool for
#: exhaustive listings.
SEARCH_LIMIT = 10


def _mark(window: str, spans: list[tuple[int, int]]) -> str:
    """HTML-escape *window*, then wrap each matched span in ``<mark>``.

    Escaping happens per segment and before any tag is added, so a file whose
    own text contains ``<script>`` is neutralised while our deliberate markup
    survives. Spans are merged first: two query terms can match overlapping
    ranges, and a ``<mark>`` opening inside another one is invalid markup.
    """
    pieces: list[str] = []
    cursor = 0
    for start, end in snippets.merge_spans(spans):
        start = max(cursor, min(start, len(window)))
        end = max(start, min(end, len(window)))
        pieces.append(html.escape(window[cursor:start]))
        pieces.append(f"<mark>{html.escape(window[start:end])}</mark>")
        cursor = end
    pieces.append(html.escape(window[cursor:]))
    return "".join(pieces)


def handle_search(query_string: str) -> tuple[int, bytes]:
    """Answer ``GET /api/search?q=...`` as ``(status_code, json_body)``."""
    params = parse_qs(query_string)
    query = params.get("q", [""])[0].strip()
    if not query:
        error = json.dumps({"error": "Missing or empty q parameter"})
        return 400, error.encode("utf-8")

    # Filters go to the ranker, which applies them in SQL before the limit.
    # Narrowing the returned page instead would silently drop matches that
    # the limit had already cut.
    try:
        results = ranking.search(
            query,
            limit=SEARCH_LIMIT,
            ext=params.get("ext", [None])[0],
            path=params.get("path", [None])[0],
        )
    except ranking.StaleIndexError as error:
        # The index is readable but predates this query type. That is the
        # operator's problem to fix, not a server fault.
        return 409, json.dumps({"error": str(error)}).encode("utf-8")

    payload = []
    for result in results:
        window, spans = snippets.best_snippet(result.path, result.match_positions)
        payload.append({
            "path": result.path,
            "score": result.score,
            "snippet_html": _mark(window, spans),
        })
    return 200, json.dumps(payload).encode("utf-8")
