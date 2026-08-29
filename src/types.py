"""Shared data contracts.

Everyone imports from here; nobody edits this file solo after the kickoff
sync without telling the other two. Every module in the pipeline speaks in
these types rather than in each other's in-progress code, which is what lets
the three workstreams proceed in parallel.

The two-phase shape (``FileMeta`` first, ``TokenizedDocument`` only later) is
deliberate: the spec requires unchanged files to be skipped immediately
without reading file contents, so the directory walk and the changed/unchanged
decision both have to complete before anything opens a file.
"""

from dataclasses import dataclass


@dataclass
class FileMeta:
    """Cheap metadata from a directory walk — no file content read yet."""
    path: str
    mtime: float


@dataclass
class Token:
    term: str   # already lowercased, stop-words already stripped
    start: int  # char offset into the document's raw text
    end: int    # exclusive


@dataclass
class TokenizedDocument:
    path: str
    mtime: float
    raw_text: str
    tokens: list[Token]


@dataclass
class SyncPlan:
    added: list[str]
    modified: list[str]
    removed: list[str]


@dataclass
class SearchResult:
    path: str
    score: float
    match_positions: list[tuple[int, int]]  # char offsets in the source file
