"""Hand-rolled log-smoothed TF-IDF ranking, filters and phrase matching.

    score(q, d) = sum over t of (1 + ln(TF_t,d)) * ln(1 + |D| / DF_t)

|D| is the total number of indexed documents, DF_t the number containing term
t, and TF_t,d the raw term frequency in document d.

The query goes through ``tokenizer.tokenize_text`` — the same function that
produced the indexed terms. A second copy of those rules here would silently
diverge the moment either stop-word list was edited.
"""

import json
import math

from . import db
from .tokenizer import tokenize_text
from .types import SearchResult


class StaleIndexError(RuntimeError):
    """Raised when the index predates a feature the query needs."""


def _like_escape(value: str) -> str:
    """Neutralise LIKE wildcards so a filter of ``%`` cannot match everything."""
    for character in ("\\", "%", "_"):
        value = value.replace(character, "\\" + character)
    return value


def _filter_clauses(
    ext: str | None, path: str | None
) -> tuple[list[str], list[str]]:
    """Build SQL predicates for the optional extension and path filters.

    These go into the postings query itself rather than filtering the ranked
    list afterwards. Filtering after the fact would silently drop matches: the
    limit would already have truncated the results before the filter ran.
    """
    clauses: list[str] = []
    params: list[str] = []

    # Both sides are casefolded, so matching is case-insensitive for every
    # alphabet rather than only for ASCII, which is all SQLite's own LIKE
    # would give us. `--ext .PY` finding `Module.py` is what people expect,
    # and the same rule then has to hold for `--path ÖRDNER`.
    if ext:
        suffix = ext if ext.startswith(".") else f".{ext}"
        clauses.append("casefold(d.path) LIKE ? ESCAPE '\\'")
        params.append(f"%{_like_escape(suffix.casefold())}")

    if path:
        # Documents are stored by resolved absolute path, so a bare "src"
        # cannot be a prefix of one. Match it as whole path *segments*:
        # "%/src/%" finds /home/me/src/cli.py and /home/me/a/src/b/x.py but
        # neither /home/me/mysrc/x.py nor /home/me/srcfoo/cli.py. Both slashes
        # are load-bearing — without the trailing one, "src" also matches every
        # directory that merely starts with those letters.
        fragment = path.replace("\\", "/").strip("/")
        if fragment:
            clauses.append("casefold(d.path) LIKE ? ESCAPE '\\'")
            params.append(f"%/{_like_escape(fragment.casefold())}/%")

    return clauses, params


def _phrase_spans(
    positions_by_term: dict[str, list[tuple[int, int, int]]], terms: list[str]
) -> list[tuple[int, int]]:
    """Return the spans of every run where *terms* appear adjacent, in order.

    Each occurrence carries its ordinal among the indexed tokens, so adjacency
    is exactly "the next term is the next token" — an integer comparison, not
    a guess about how far apart two words sit in characters. Stripped stop
    words leave no gap in the ordinals, so ``"state of the art"`` matches, and
    punctuation is irrelevant, so ``delta-sync`` matches ``"delta sync"``.
    A real indexed word between the terms shifts the ordinals and correctly
    breaks the phrase.
    """
    if not terms:
        return []

    # Index each term's occurrences by ordinal once. Scanning the list inside
    # the loops below instead makes the cost occurrences x terms x occurrences,
    # which on a document where the phrase terms are common is the difference
    # between milliseconds and seconds.
    by_ordinal = {
        term: {occurrence[2]: occurrence for occurrence in occurrences}
        for term, occurrences in positions_by_term.items()
    }

    head, *tail = terms
    found: list[tuple[int, int, int]] = []

    for occurrence in sorted(positions_by_term.get(head, [])):
        run = [occurrence]
        ordinal = occurrence[2]
        for term in tail:
            following = by_ordinal.get(term, {}).get(ordinal + 1)
            if following is None:
                run = []
                break
            run.append(following)
            ordinal = following[2]
        found.extend(run)

    return [(start, end) for start, end, _ in found]


def search(
    query: str,
    limit: int = 20,
    *,
    ext: str | None = None,
    path: str | None = None,
) -> list[SearchResult]:
    """Rank indexed documents against *query*, best first.

    Wrapping the query in double quotes — ``'"delta sync"'`` — requires the
    terms to appear adjacent and in order rather than merely both present.

    ``ext`` restricts results to a file extension (``".py"`` or ``"py"``) and
    ``path`` to a directory segment (``"src"``, ``"src/tests"``). Both are
    applied in SQL, before ``limit``.
    """
    # A negative limit would reach results[:limit] and quietly drop the last
    # n results instead of returning none.
    limit = max(0, limit)

    stripped = query.strip()
    phrase = len(stripped) >= 2 and stripped[0] == '"' and stripped[-1] == '"'
    if phrase:
        stripped = stripped[1:-1]

    query_tokens = tokenize_text(stripped)
    # Ordered and de-duplicated: phrase matching needs the sequence, and the
    # IN clause needs each term only once.
    ordered_terms: list[str] = []
    for token in query_tokens:
        if token.term not in ordered_terms:
            ordered_terms.append(token.term)
    phrase_terms = [token.term for token in query_tokens]

    if not ordered_terms or not db.exists():
        return []

    conn = db.connect(db.DB_PATH)
    try:
        cursor = conn.cursor()
        total_docs = cursor.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        if total_docs == 0:
            return []

        term_placeholders = ",".join("?" for _ in ordered_terms)
        cursor.execute(
            f"SELECT id, term FROM terms WHERE term IN ({term_placeholders})",
            ordered_terms,
        )
        term_to_id = {row[1]: row[0] for row in cursor.fetchall()}
        if not term_to_id:
            return []
        if phrase and len(term_to_id) < len(set(phrase_terms)):
            # A phrase needs every one of its terms; one missing ends it here.
            return []

        id_to_term = {term_id: term for term, term_id in term_to_id.items()}
        term_ids = list(term_to_id.values())
        id_placeholders = ",".join("?" for _ in term_ids)

        cursor.execute(
            f"SELECT term_id, COUNT(doc_id) FROM postings "
            f"WHERE term_id IN ({id_placeholders}) GROUP BY term_id",
            term_ids,
        )
        document_frequency = {row[0]: row[1] for row in cursor.fetchall()}

        filters, filter_params = _filter_clauses(ext, path)
        where = " AND ".join([f"p.term_id IN ({id_placeholders})", *filters])
        cursor.execute(
            f"""
            SELECT p.doc_id, p.term_id, p.term_frequency, p.positions_json, d.path
            FROM postings p
            JOIN documents d ON p.doc_id = d.id
            WHERE {where}
            """,
            [*term_ids, *filter_params],
        )

        scores: dict[str, float] = {}
        positions: dict[str, dict[str, list[tuple[int, int, int]]]] = {}
        stale = False

        for doc_id, term_id, frequency, positions_json, doc_path in cursor.fetchall():
            entries = json.loads(positions_json)
            if phrase and any(len(entry) < 3 for entry in entries):
                stale = True
            spans = [
                (entry[0], entry[1], entry[2] if len(entry) > 2 else -1)
                for entry in entries
            ]
            scores.setdefault(doc_path, 0.0)
            positions.setdefault(doc_path, {})[id_to_term[term_id]] = spans

            frequency_in_corpus = document_frequency.get(term_id, 0)
            if frequency_in_corpus > 0:
                idf = math.log(1.0 + total_docs / frequency_in_corpus)
                scores[doc_path] += (1.0 + math.log(frequency)) * idf

        if stale:
            raise StaleIndexError(
                "this index was built before phrase search and has no token "
                "ordinals; re-run `index <dir>` to rebuild it"
            )

        results: list[SearchResult] = []
        for doc_path, score in scores.items():
            by_term = positions[doc_path]
            if phrase:
                spans = _phrase_spans(by_term, phrase_terms)
                if not spans:
                    continue
            else:
                spans = [
                    (start, end)
                    for term_spans in by_term.values()
                    for start, end, _ in term_spans
                ]
            results.append(
                SearchResult(path=doc_path, score=score, match_positions=spans)
            )

        results.sort(key=lambda result: (-result.score, result.path))
        return results[:limit]
    finally:
        conn.close()
