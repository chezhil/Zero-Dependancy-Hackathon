"""Person 1 — read one file and turn it into offset-bearing tokens.

STUB: signature is frozen by the Section 1 contract sync.
"""

from .types import TokenizedDocument


def tokenize(path: str) -> TokenizedDocument:
    """Read *path*, lowercase it, and extract tokens with char offsets.

    Tokens come from ``re.findall(r'\\b[a-z0-9_]+\\b', text)`` with each
    token's ``(start, end)`` recorded, and a hardcoded English stop-word list
    stripped. ``ranking.search`` re-uses this function to tokenize the query
    string, so query and document must go through exactly the same rules.
    """
    raise NotImplementedError
