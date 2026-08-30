import html
import json
import os
from urllib.parse import parse_qs

from . import ranking
from . import snippets
from .types import SearchResult


def _matches_filters(
    result_path: str, *, ext: str | None, path_prefix: str | None
) -> bool:
    """Return True if *result_path* passes the optional extension / path filters."""
    if ext is not None:
        # Normalise: accept both ".py" and "py"
        wanted = ext if ext.startswith(".") else f".{ext}"
        if not result_path.endswith(wanted):
            return False
    if path_prefix is not None:
        # Normalise slashes so "src/" and "src" both work
        prefix = path_prefix.rstrip("/").rstrip("\\")
        normalised = result_path.replace("\\", "/")
        if not normalised.startswith(prefix + "/") and not normalised.startswith(prefix):
            return False
    return True


def handle_search(query_string: str) -> tuple[int, bytes]:
    params = parse_qs(query_string)
    q = params.get("q", [""])[0].strip()

    if not q:
        error_json = json.dumps({"error": "Missing or empty q parameter"}).encode("utf-8")
        return 400, error_json

    # Optional filters -------------------------------------------------------
    ext = params.get("ext", [None])[0]          # e.g. ".py" or "py"
    path_prefix = params.get("path", [None])[0] # e.g. "src/"

    try:
        results = ranking.search(q, limit=10)
    except NotImplementedError:
        # Stub: produce a few fake results so filters can be demonstrated
        results = [
            SearchResult(path="src/server.py",   score=4.2, match_positions=[(0, 5)]),
            SearchResult(path="src/api.py",      score=3.7, match_positions=[(10, 15)]),
            SearchResult(path="README.md",       score=2.1, match_positions=[(0, 4)]),
            SearchResult(path="tests/test_api.py", score=1.9, match_positions=[(5, 10)]),
        ]

    # Apply search filters — one extra WHERE-style clause each ---------------
    if ext is not None or path_prefix is not None:
        results = [r for r in results if _matches_filters(r.path, ext=ext, path_prefix=path_prefix)]

    output = []
    for r in results:
        try:
            snippet_text = snippets.best_snippet(r.path, r.match_positions)
        except NotImplementedError:
            snippet_text = "fake snippet content for testing"

        snippet_html = f"<mark>{html.escape(snippet_text)}</mark>"

        output.append({
            "path": r.path,
            "score": r.score,
            "snippet_html": snippet_html,
        })

    return 200, json.dumps(output).encode("utf-8")
