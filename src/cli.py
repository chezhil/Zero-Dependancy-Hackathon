"""Person 1 — argparse orchestrator: index, update, search, serve.

Exit codes: 0 success, 1 no results / nothing to do, 2 bad args.
Results go to stdout; diagnostics and errors go to stderr, so the search
output stays pipeable.
"""

import argparse
import os
import sys
from pathlib import Path

from . import crawler, tokenizer
from .ranking import search as rank_search
from .server import run_server
from .snippets import best_snippet
from .sync import apply_added_or_modified, apply_removed, classify

EXIT_OK = 0
EXIT_NO_RESULTS = 1
EXIT_BAD_ARGS = 2

#: Bold yellow, then reset. Written out rather than imported from a colour
#: package — two escape sequences do not justify a dependency.
_ANSI_ON = "\033[1;33m"
_ANSI_OFF = "\033[0m"


def _use_color() -> bool:
    """Colour only for a real terminal, and never when NO_COLOR is set."""
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Sort and coalesce overlapping spans so highlights never nest."""
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return merged


def _highlight(text: str, spans: list[tuple[int, int]], color: bool) -> str:
    """Render a snippet on one line, wrapping *spans* in ANSI escapes.

    Newlines and tabs are replaced with single spaces rather than stripped:
    the substitution is length-preserving, so the spans stay aligned with the
    text they came from.
    """
    flat = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    if not color:
        return flat

    pieces: list[str] = []
    cursor = 0
    for start, end in _merge_spans(spans):
        start = max(cursor, min(start, len(flat)))
        end = max(start, min(end, len(flat)))
        pieces.append(flat[cursor:start])
        pieces.append(_ANSI_ON)
        pieces.append(flat[start:end])
        pieces.append(_ANSI_OFF)
        cursor = end
    pieces.append(flat[cursor:])
    return "".join(pieces)


def _run_sync(directory: Path) -> int:
    """Walk *directory*, ask sync what changed, and index only that.

    ``index`` and ``update`` both land here. The walk collects nothing but
    paths and mtimes; ``tokenizer.tokenize`` is called only for the paths
    ``classify`` returned as added or modified, so an unchanged file is never
    opened at all. That is the property the two-phase contract exists for.
    """
    if not directory.is_dir():
        print(f"error: not a directory: {directory}", file=sys.stderr)
        return EXIT_BAD_ARGS

    files = crawler.walk(directory)
    plan = classify(files)

    for path in plan.added + plan.modified:
        apply_added_or_modified(tokenizer.tokenize(path))
    for path in plan.removed:
        apply_removed(path)

    touched = len(plan.added) + len(plan.modified)
    if touched == 0 and not plan.removed:
        print(f"{len(files)} files scanned, nothing changed.", file=sys.stderr)
        return EXIT_NO_RESULTS

    print(
        f"{len(plan.added)} added, {len(plan.modified)} modified, "
        f"{len(plan.removed)} removed "
        f"({len(files)} scanned, {len(files) - touched} unchanged and never read)"
    )
    return EXIT_OK


def _run_search(query: str) -> int:
    """Print ranked hits with their best snippet, matches highlighted."""
    results = rank_search(query)
    if not results:
        print(f"no results for {query!r}", file=sys.stderr)
        return EXIT_NO_RESULTS

    color = _use_color()
    for result in results:
        window, spans = best_snippet(result.path, result.match_positions)
        print(f"{result.score:7.4f}  {result.path}")
        print(f"          {_highlight(window, spans, color)}")
    return EXIT_OK


def _run_serve(port: int) -> int:
    """Hand off to the web layer; Ctrl-C is a clean exit, not a traceback."""
    try:
        run_server(port)
    except KeyboardInterrupt:
        print("\nstopped.", file=sys.stderr)
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    """Assemble the four subcommands.

    argparse already exits with status 2 on an unparseable command line,
    which is exactly the code this tool documents for bad arguments.
    """
    parser = argparse.ArgumentParser(
        prog="python -m src.cli",
        description="A private, offline search engine for a folder.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("index", "Build the index from scratch"),
        ("update", "Re-sync; unchanged files are skipped without being read"),
    ):
        subcommand = subcommands.add_parser(name, help=help_text)
        subcommand.add_argument(
            "directory",
            nargs="?",
            default=Path("."),
            type=Path,
            help="Directory to index (default: the current directory)",
        )

    search_command = subcommands.add_parser(
        "search", help="Ranked hits with highlighted snippets"
    )
    search_command.add_argument("query", help="Terms to search for")

    serve_command = subcommands.add_parser("serve", help="Web dashboard")
    serve_command.add_argument(
        "--port", type=int, default=8000, help="Port to listen on (default: 8000)"
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch to the four subcommands."""
    args = build_parser().parse_args(argv)

    if args.command in ("index", "update"):
        return _run_sync(args.directory)
    if args.command == "search":
        return _run_search(args.query)
    return _run_serve(args.port)


if __name__ == "__main__":
    sys.exit(main())
