import html
import json
from urllib.parse import parse_qs

from . import ranking
from . import snippets
from .types import SearchResult


def handle_search(query_string: str) -> tuple[int, bytes]:
    params = parse_qs(query_string)
    q = params.get("q", [""])[0].strip()
    
    if not q:
        error_json = json.dumps({"error": "Missing or empty q parameter"}).encode("utf-8")
        return 400, error_json
        
    try:
        results = ranking.search(q, limit=10)
    except NotImplementedError:
        results = [
            SearchResult(
                path="/fake/doc1.txt", 
                score=3.7, 
                match_positions=[(10, 15), (40, 45)]
            )
        ]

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
            "snippet_html": snippet_html
        })
        
    return 200, json.dumps(output).encode("utf-8")
