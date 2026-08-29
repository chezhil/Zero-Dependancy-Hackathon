"""Person 3 — the JSON search endpoint behind ``GET /api/search``.

STUB: signature is frozen by the Section 1 contract sync.
"""


def handle_search(query_string: str) -> tuple[int, bytes]:
    """Answer ``/api/search?q=...`` as ``(status_code, json_body)``.

    Parses ``q`` with ``urllib.parse.parse_qs``, calls ``ranking.search`` and
    then ``snippets.best_snippet`` per result, wraps the returned spans in
    ``<mark>``, and serializes with ``json.dumps``.
    """
    raise NotImplementedError
