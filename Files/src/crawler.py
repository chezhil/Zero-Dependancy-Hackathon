"""Person 1 — recursive directory walk. Reads no file content.

STUB: signature is frozen by the Section 1 contract sync; the body is
Person 1's to fill in during Phase 2.
"""

from pathlib import Path

from .types import FileMeta


def walk(root: Path) -> list[FileMeta]:
    """Recursively collect text-like files under *root* as path + mtime.

    Must not open or read any file: only ``path`` and ``os.path.getmtime``.
    That is what lets ``sync.classify`` skip unchanged files without ever
    touching their contents.
    """
    raise NotImplementedError
