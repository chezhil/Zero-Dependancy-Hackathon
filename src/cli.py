"""Rummage's command line: index, update, search, serve, stats.

Exit codes: 0 success, 1 no results / nothing to do, 2 bad args.
Results go to stdout; diagnostics and errors go to stderr, so the search
output stays pipeable.
"""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from . import crawler, db, tokenizer
from .ranking import StaleIndexError
from .ranking import search as rank_search
from .server import run_server
from .snippets import best_snippet, merge_spans
from .sync import Writer, classify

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
    for start, end in merge_spans(spans):
        start = max(cursor, min(start, len(flat)))
        end = max(start, min(end, len(flat)))
        pieces.append(flat[cursor:start])
        pieces.append(_ANSI_ON)
        pieces.append(flat[start:end])
        pieces.append(_ANSI_OFF)
        cursor = end
    pieces.append(flat[cursor:])
    return "".join(pieces)


def _run_sync(directory: Path, *, rebuild: bool) -> int:
    """Walk *directory*, ask sync what changed, and index only that.

    ``index`` passes ``rebuild=True`` and empties the index first, so it means
    "from scratch" as documented; ``update`` is the incremental path. The walk
    collects nothing but
    paths and mtimes; ``tokenizer.tokenize`` is called only for the paths
    ``classify`` returned as added or modified, so an unchanged file is never
    opened at all. That is the property the two-phase contract exists for.
    """
    if not directory.is_dir():
        print(f"error: not a directory: {directory}", file=sys.stderr)
        return EXIT_BAD_ARGS

    if rebuild:
        db.reset()

    files = crawler.walk(directory)
    plan = classify(files)

    touched = 0
    unreadable = 0

    # One writer for the run, committing in batches. Committing per document
    # would spend most of the wall clock in fsync.
    try:
        with Writer() as writer:
            for path in plan.added + plan.modified:
                try:
                    document = tokenizer.tokenize(path)
                except OSError as error:
                    # A permission-denied file, or one deleted between the walk
                    # and the read, must not abandon the rest of the directory.
                    print(f"warning: skipped {path}: {error.strerror}",
                          file=sys.stderr)
                    unreadable += 1
                    continue
                writer.add(document)
                touched += 1
            for path in plan.removed:
                writer.remove(path)
    except sqlite3.OperationalError as error:
        # Another writer held the database longer than the busy timeout. The
        # batch rolls back, so the index is intact and re-running finishes the
        # job; a traceback would suggest otherwise.
        print(f"error: {error}. Another index run may be in progress — "
              f"re-run to finish.", file=sys.stderr)
        return EXIT_NO_RESULTS

    if touched == 0 and not plan.removed:
        print(f"{len(files)} files scanned, nothing changed.", file=sys.stderr)
        return EXIT_NO_RESULTS

    skipped = f", {unreadable} unreadable" if unreadable else ""
    print(
        f"{len(plan.added)} added, {len(plan.modified)} modified, "
        f"{len(plan.removed)} removed "
        f"({len(files)} scanned, {len(files) - touched - unreadable} unchanged "
        f"and never read{skipped})"
    )
    return EXIT_OK


def _run_search(
    query: str,
    *,
    ext: str | None,
    path: str | None,
    as_json: bool,
) -> int:
    """Print ranked hits with their best snippet, matches highlighted."""
    try:
        results = rank_search(query, ext=ext, path=path)
    except StaleIndexError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_BAD_ARGS
    if not results:
        if not as_json:
            print(f"no results for {query!r}", file=sys.stderr)
        else:
            print("[]")
        return EXIT_NO_RESULTS

    if as_json:
        payload = []
        for result in results:
            window, spans = best_snippet(result.path, result.match_positions)
            payload.append({
                "path": result.path,
                "score": result.score,
                "snippet": window,
                "spans": [list(span) for span in merge_spans(spans)],
            })
        print(json.dumps(payload, indent=2))
        return EXIT_OK

    color = _use_color()
    for result in results:
        window, spans = best_snippet(result.path, result.match_positions)
        print(f"{result.score:7.4f}  {result.path}")
        print(f"          {_highlight(window, spans, color)}")
    return EXIT_OK


def _run_stats() -> int:
    """Report what the index holds, so the storage layer is not a black box."""
    summary = db.stats()
    if not summary["documents"]:
        print(f"no index at {summary['db_path']} — run `index <dir>` first",
              file=sys.stderr)
        return EXIT_NO_RESULTS

    print(f"index      {summary['db_path']} ({summary['db_bytes'] / 1024:.0f} KB)")
    print(f"documents  {summary['documents']:,}")
    print(f"terms      {summary['terms']:,} unique")
    print(f"postings   {summary['postings']:,} term-document pairs")
    print(f"tokens     {summary['tokens']:,} indexed (stop words already dropped)")
    if summary["largest"]:
        print("\nlargest documents")
        for doc_path, count in summary["largest"]:
            print(f"  {count:>7,}  {doc_path}")
    if summary["most_common_terms"]:
        print("\nmost widespread terms")
        for term, count in summary["most_common_terms"]:
            print(f"  {count:>7,}  {term}")
    return EXIT_OK


def _run_serve(port: int) -> int:
    """Hand off to the web layer; Ctrl-C is a clean exit, not a traceback."""
    try:
        run_server(port)
    except KeyboardInterrupt:
        print("\nstopped.", file=sys.stderr)
    except OSError as error:
        print(f"error: cannot listen on port {port}: {error.strerror}",
              file=sys.stderr)
        return EXIT_BAD_ARGS
    return EXIT_OK


def _port(value: str) -> int:
    """An argparse type that rejects out-of-range ports before bind() does."""
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"port must be 0-65535, got {port}")
    return port


def build_parser() -> argparse.ArgumentParser:
    """Assemble the four subcommands.

    argparse already exits with status 2 on an unparseable command line,
    which is exactly the code this tool documents for bad arguments.
    """
    parser = argparse.ArgumentParser(
        prog="python -m src.cli",
        description="Rummage: a private, offline search engine for a folder.",
    )
    # Shared by every subcommand, so `search foo --db /path` reads naturally
    # rather than forcing the option before the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db",
        metavar="PATH",
        help="Index file to use (default: $RUMMAGE_DB, else ./index.db)",
    )

    subcommands = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("index", "Build the index from scratch"),
        ("update", "Re-sync; unchanged files are skipped without being read"),
    ):
        subcommand = subcommands.add_parser(name, help=help_text, parents=[common])
        subcommand.add_argument(
            "directory",
            nargs="?",
            default=Path("."),
            type=Path,
            help="Directory to index (default: the current directory)",
        )

    search_command = subcommands.add_parser(
        "search", help="Ranked hits with highlighted snippets", parents=[common]
    )
    search_command.add_argument(
        "query",
        help='Terms to search for. Wrap in double quotes for an exact phrase: '
             '\'"delta sync"\'',
    )
    search_command.add_argument(
        "--ext", help="Only match files with this extension (e.g. .py)"
    )
    search_command.add_argument(
        "--path", help="Only match files under this directory segment (e.g. src)"
    )
    search_command.add_argument(
        "--json", action="store_true", dest="as_json",
        help="Emit results as JSON instead of highlighted text",
    )

    subcommands.add_parser(
        "stats", help="Report what the index contains", parents=[common]
    )

    serve_command = subcommands.add_parser(
        "serve", help="Web dashboard", parents=[common]
    )
    serve_command.add_argument(
        "--port", type=_port, default=8000, help="Port to listen on (default: 8000)"
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch to the four subcommands."""
    args = build_parser().parse_args(argv)

    # Every module reads db.DB_PATH at call time, so setting it here is enough.
    if args.db:
        db.DB_PATH = args.db

    if args.command in ("index", "update"):
        return _run_sync(args.directory, rebuild=args.command == "index")
    if args.command == "search":
        return _run_search(
            args.query, ext=args.ext, path=args.path, as_json=args.as_json
        )
    if args.command == "stats":
        return _run_stats()
    return _run_serve(args.port)


if __name__ == "__main__":
    sys.exit(main())
