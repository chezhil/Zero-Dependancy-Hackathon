"""Rummage: build the index twice from identical inputs and compare the bytes.

The Reproducible Build challenge asks for an artifact that is byte-identical
across two builds. Ours is ``index.db``. This script generates a fixed corpus
with fixed contents and fixed mtimes, builds an index from it twice, and prints
both SHA-256 digests.

Run it with ``make repro``. Exit status is 0 when the two builds match.
"""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / ".repro"
CORPUS = WORK / "corpus"
INDEX = WORK / "index.db"

#: A frozen mtime. Real mtimes are a genuine input to the index — touching a
#: file must change the output — so the corpus pins them to make the two runs
#: comparable rather than to hide anything.
FIXED_MTIME = 1_700_000_000

TERMS = ("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta")


def build_corpus() -> None:
    """Write a deterministic corpus: same names, bytes, and mtimes every run."""
    if CORPUS.exists():
        shutil.rmtree(CORPUS)
    CORPUS.mkdir(parents=True)
    for index in range(40):
        # Deliberately written in an order that is not sorted, so that a
        # dependence on directory-listing order would show up as a mismatch.
        name = f"doc{(index * 17) % 40:03d}.txt"
        terms = " ".join(TERMS[: (index % len(TERMS)) + 1])
        (CORPUS / name).write_text(
            f"document {index} about {terms} and some shared filler text\n" * 3,
            encoding="utf-8",
        )
        os.utime(CORPUS / name, (FIXED_MTIME, FIXED_MTIME))


def build_index() -> str:
    """Index the corpus from scratch and digest the resulting database."""
    if INDEX.exists():
        INDEX.unlink()
    # Run from the work directory so the CLI writes its index.db there,
    # leaving the repository's own index untouched.
    subprocess.run(
        [sys.executable, "-m", "src.cli", "index", str(CORPUS)],
        cwd=WORK,
        check=True,
        capture_output=True,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    return hashlib.sha256(INDEX.read_bytes()).hexdigest()


def main() -> int:
    try:
        build_corpus()
        first = build_index()
        # Regenerate the corpus from scratch between the runs: the second
        # build must not be able to lean on anything the first one left.
        build_corpus()
        second = build_index()
    finally:
        shutil.rmtree(WORK, ignore_errors=True)

    print(f"build 1: {first}")
    print(f"build 2: {second}")
    if first != second:
        print("\nFAIL: the two builds differ.")
        return 1
    print("\nPASS: byte-identical across two builds.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
