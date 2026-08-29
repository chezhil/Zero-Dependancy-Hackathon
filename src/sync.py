"""Person 2 — incremental sync: what changed, and applying the delta.

STUB: signatures are frozen by the Section 1 contract sync.
"""

from .types import FileMeta, SyncPlan, TokenizedDocument


def classify(files: list[FileMeta]) -> SyncPlan:
    """Diff the on-disk walk against the ``documents`` table by path + mtime.

    Reads no file content — that is the whole point of taking ``FileMeta``
    rather than ``TokenizedDocument`` here.
    """
    raise NotImplementedError


def apply_added_or_modified(doc: TokenizedDocument) -> None:
    """Insert-or-replace the document row, then replace all of its postings."""
    raise NotImplementedError


def apply_removed(path: str) -> None:
    """Delete the document row; its postings cascade."""
    raise NotImplementedError
