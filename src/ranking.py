"""Person 2 — hand-rolled log-smoothed TF-IDF ranking.

    score(q, d) = sum over t of (1 + ln(TF_t,d)) * ln(1 + |D| / DF_t)

|D| is the total number of indexed documents, DF_t the number containing term
t, and TF_t,d the raw term frequency in document d.

STUB: signature is frozen by the Section 1 contract sync.
"""

from .types import SearchResult


def search(query: str, limit: int = 20) -> list[SearchResult]:
    """Rank indexed documents against *query*, best first.

    The query is tokenized with ``tokenizer.tokenize``'s rules rather than a
    second copy of them.
    """
    raise NotImplementedError
