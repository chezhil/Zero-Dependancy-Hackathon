"""Build a small sample corpus, index it, and run a guided tour of searches.

Run it with ``make demo``. Everything lives under ``.demo/`` and touches
neither your own index nor the repository, so it is safe to run at any time.

The corpus is written to make each behaviour visible rather than to look
realistic: one word planted in exactly three files, a phrase planted forwards
in several files and backwards in one, a phrase separated by stop words, a
file of non-English text, a binary file, and a cache directory that should be
skipped entirely.
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / ".demo"
CORPUS = DEMO / "corpus"

FILES = {
    "notes/architecture.md": """# Architecture notes

The storage layer keeps an inverted index on disk. We chose a delta sync over
a full rebuild because most files never change between runs.

The ranking model is state of the art for something this small: TF-IDF with
log smoothing. Nothing exotic, but it behaves predictably.
""",
    "notes/meeting.md": """# Meeting notes

We discussed the delta sync and agreed the crawler must not read file
contents. Someone mentioned kakapo as a codename. Nobody objected.
""",
    "notes/ideas.txt": """Half-formed ideas

Search the whole laptop, not one folder. The delta sync already helps a lot.
""",
    "docs/getting-started.md": """# Getting started

Run the delta sync once to build your first index. After that, a delta sync
takes almost no time, because unchanged files are skipped.
""",
    "docs/glossary.md": """# Glossary

**delta sync** - updating only what changed since last time.
**kakapo** - a large flightless parrot. Planted here on purpose.
""",
    "docs/faq.md": """# FAQ

**How does sync delta ordering work?** The words are reversed here
deliberately, so a phrase search for the other order will not match.
""",
    "code/indexer.py": '''"""Builds the inverted index."""


def build_index(paths):
    index = {}
    for path in paths:
        for position, term in enumerate(tokenize(path)):
            index.setdefault(term, []).append((path, position))
    return index
''',
    "code/utils/paths.py": '''"""Path helpers, nested one level down."""

from pathlib import Path


def is_text_like(name):
    return Path(name).suffix not in {".png", ".zip"}
''',
    "recipes/cafe-notes.md": """# Cafe notes

Le café était très bon. Naïve of me to expect otherwise.
Привет from the corner table. 東京 next time. Grüße from the barista.
""",
    "recipes/bread.txt": """Simple bread

Flour, water, salt, yeast. Mix, rest, fold, prove, bake.
""",
    "data/inventory.csv": """item,quantity,location
flour,4,pantry
kakapo plush,1,desk
""",
}


def build_corpus() -> None:
    if DEMO.exists():
        shutil.rmtree(DEMO)
    for name, content in FILES.items():
        path = CORPUS / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    # Neither of these should end up in the index.
    (CORPUS / "docs" / "diagram.png").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)))
    (CORPUS / "__pycache__").mkdir()
    (CORPUS / "__pycache__" / "stale.pyc").write_bytes(b"\x00\x01\x02")


def cli(*args: str) -> str:
    """Run the CLI inside .demo so it writes its index there, not yours."""
    result = subprocess.run(
        [sys.executable, "-m", "src.cli", *args],
        cwd=DEMO, capture_output=True, text=True,
        env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin"},
    )
    return (result.stdout + result.stderr).rstrip()


def _quoted(argument: str) -> str:
    """Show the command as you would have to type it, quotes included."""
    return f"'{argument}'" if " " in argument or '"' in argument else argument


def show(title: str, explanation: str, *args: str) -> None:
    print(f"\n\033[1m{title}\033[0m" if sys.stdout.isatty() else f"\n{title}")
    print(f"  {explanation}")
    print(f"  $ python -m src.cli {' '.join(_quoted(a) for a in args)}")
    for line in cli(*args).splitlines():
        # Paths are absolute in real output; trimmed here so the tour reads.
        print(f"      {line.replace(str(CORPUS) + '/', '')}")


def main() -> int:
    build_corpus()
    print(f"Sample corpus: {CORPUS} — {len(FILES)} text files, "
          "one PNG, one __pycache__ directory.")

    show("1. Index it",
         "The PNG and __pycache__ are filtered out, so 11 files are indexed.",
         "index", "corpus")

    show("2. A rare word scores high",
         "'kakapo' appears in 3 of 11 files.",
         "search", "kakapo")

    show("3. A common word scores low",
         "'index' is everywhere, so finding it says less. Compare the scores.",
         "search", "index")

    show("4. Two words, anywhere",
         "faq.md is included: it says 'sync delta', but both words are present.",
         "search", "delta sync")

    show("5. The same words as a phrase",
         "Quoted means adjacent and in order, so faq.md drops out.",
         "search", '"delta sync"')

    show("6. ...and the reverse phrase finds only faq.md",
         "Order matters.",
         "search", '"sync delta"')

    show("7. A phrase across stop words",
         "'of' and 'the' are never indexed, yet the phrase still matches.",
         "search", '"state of the art"')

    show("8. Narrowing by extension and directory",
         "Filters run in SQL, before the result limit.",
         "search", "path", "--path", "utils")

    show("9. Non-English text",
         "'grusse' would not match; 'grüsse' does, because ss and ß fold together.",
         "search", "grüsse")

    (CORPUS / "notes" / "ideas.txt").write_text(
        "Half-formed ideas\n\nA kakapo-themed release name.\n", encoding="utf-8")
    show("10. Re-sync after editing one file",
         "Ten files are skipped without being opened. That is the whole design.",
         "update", "corpus")

    print(f"\nThe corpus is still at {CORPUS} if you want to poke at it.")
    print("Remove it with: make clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
