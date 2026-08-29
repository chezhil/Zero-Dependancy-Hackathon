"""Person 1 — recursive directory walk. Reads no file content.

The filter here is deliberately name-based only. A "sniff the first bytes"
check would be more accurate, but opening candidate files during the walk
would defeat the design the whole pipeline is built on: ``sync.classify``
decides what changed from ``FileMeta`` alone, so an unchanged file is never
opened at all. Extension guessing that is occasionally wrong is a cheaper
mistake than reading every file on every run.
"""

import os
from pathlib import Path

from .types import FileMeta

#: Directory names pruned from the walk entirely — VCS metadata, caches, and
#: dependency trees that are never interesting search results.
SKIP_DIRS = frozenset({
    "__pycache__", "node_modules", "venv", ".venv", "dist", "build",
    "target", "site-packages", ".git", ".hg", ".svn", ".tox", ".eggs",
})

#: File names that are binary or machine-generated regardless of suffix.
SKIP_FILES = frozenset({".DS_Store", "Thumbs.db", "index.db"})

#: Suffixes we treat as binary. Anything not listed is assumed text-like, so
#: extensionless files that matter — Makefile, LICENSE, Dockerfile — are kept.
BINARY_SUFFIXES = frozenset({
    # images / video / audio
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".tif",
    ".tiff", ".svgz", ".mp3", ".wav", ".flac", ".ogg", ".mp4", ".m4a",
    ".mov", ".avi", ".mkv", ".webm",
    # archives
    ".zip", ".gz", ".bz2", ".xz", ".tar", ".tgz", ".7z", ".rar", ".jar",
    # compiled / linked objects
    ".pyc", ".pyo", ".pyd", ".so", ".dylib", ".dll", ".exe", ".o", ".a",
    ".class", ".wasm", ".bin",
    # documents and fonts that are really containers
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    # local datastores
    ".db", ".sqlite", ".sqlite3", ".dat", ".pkl", ".npy",
})


def is_text_like(name: str) -> bool:
    """Decide from the file *name* alone whether it is worth indexing."""
    if name in SKIP_FILES:
        return False
    return Path(name).suffix.lower() not in BINARY_SUFFIXES


def walk(root: Path) -> list[FileMeta]:
    """Recursively collect text-like files under *root* as path + mtime.

    Must not open or read any file: only ``path`` and ``os.path.getmtime``.
    That is what lets ``sync.classify`` skip unchanged files without ever
    touching their contents.

    Paths are resolved to absolute form so that indexing ``.`` and then
    updating ``/full/path`` describe the same documents rather than looking
    like a wholesale delete-and-re-add. Results are sorted, which keeps a
    rebuilt index byte-comparable against the previous one.
    """
    base = Path(root).resolve()
    found: list[FileMeta] = []

    for dirpath, dirnames, filenames in os.walk(base):
        # Prune in place so os.walk never descends into skipped trees.
        dirnames[:] = [
            d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
        ]
        for name in filenames:
            if not is_text_like(name):
                continue
            full = os.path.join(dirpath, name)
            try:
                mtime = os.path.getmtime(full)
            except OSError:
                # Broken symlink, or the file vanished between listing and
                # stat. Not indexable, not worth failing the whole walk over.
                continue
            found.append(FileMeta(path=full, mtime=mtime))

    found.sort(key=lambda meta: meta.path)
    return found
