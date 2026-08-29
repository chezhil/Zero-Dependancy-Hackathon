"""Person 1 — read one file and turn it into offset-bearing tokens.

One implementation serves both sides of search: ``tokenize`` handles a file
on disk and ``tokenize_text`` handles a bare query string. ``ranking.search``
calls the latter, so a query and a document can never be split by two
tokenizers drifting apart.
"""

import os
import re

from .types import Token, TokenizedDocument

#: Roughly the 35 most common English function words. Stripping them keeps
#: the postings table small and stops every document from matching "the".
STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can",
    "for", "from", "had", "has", "have", "he", "her", "his", "i", "if", "in",
    "is", "it", "its", "not", "of", "on", "or", "she", "that", "the", "their",
    "there", "they", "this", "to", "was", "were", "will", "with", "you",
})

#: The term pattern, matched against the text *as read* rather than against a
#: lowercased copy. ``str.lower()`` is not length-preserving for every Unicode
#: code point (U+0130 lowercases to two characters), and a single such
#: character early in a file would shift every offset after it. Matching the
#: original and lowercasing only the matched run — always ASCII, so always
#: length-preserving — keeps ``Token.start``/``end`` valid indices into
#: ``raw_text``, which is what ``snippets.best_snippet`` slices later.
#: Behaviour is otherwise identical to ``\b[a-z0-9_]+\b`` over a lowercased
#: string, including the Unicode-aware word boundaries.
_TOKEN_RE = re.compile(r"\b[A-Za-z0-9_]+\b")


def read_text(path: str) -> str:
    """Read *path* as text, tolerating files that are not clean UTF-8.

    ``snippets.best_snippet`` re-reads indexed files to build its excerpt and
    should go through this function too: newline translation and the decode
    fallback both affect character offsets, so the reader that produced the
    positions and the reader that slices them have to agree.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except UnicodeDecodeError:
        with open(path, encoding="utf-8", errors="ignore") as handle:
            return handle.read()


def tokenize_text(text: str) -> list[Token]:
    """Apply the same lowercasing, matching, and stop-word rules to raw text.

    ``tokenize`` is built on this. ``ranking.search`` calls it directly to
    tokenize a bare query string, which has no file path — query and document
    must go through one implementation, not two that can drift apart.

    Offsets are character indices into *text* exactly as passed in.
    """
    tokens: list[Token] = []
    for match in _TOKEN_RE.finditer(text):
        term = match.group().lower()
        if term in STOP_WORDS:
            continue
        tokens.append(Token(term=term, start=match.start(), end=match.end()))
    return tokens


def tokenize(path: str) -> TokenizedDocument:
    """Read *path*, lowercase it, and extract tokens with char offsets.

    Tokens carry ``(start, end)`` offsets into ``raw_text`` and a hardcoded
    English stop-word list is stripped. ``ranking.search`` re-uses
    ``tokenize_text`` to tokenize the query string, so query and document go
    through exactly the same rules.
    """
    raw_text = read_text(path)
    return TokenizedDocument(
        path=path,
        mtime=os.path.getmtime(path),
        raw_text=raw_text,
        tokens=tokenize_text(raw_text),
    )
