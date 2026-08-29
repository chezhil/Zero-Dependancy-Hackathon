"""Person 1 — argparse orchestrator: index, update, search, serve.

Exit codes: 0 success, 1 no results / not found, 2 bad args.

STUB: signatures are frozen by the Section 1 contract sync.
"""

import sys


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch to the four subcommands.

    ``index``/``update`` walk the tree, hand the ``FileMeta`` list to
    ``sync.classify``, tokenize only the added/modified paths, and apply the
    plan. ``search`` calls ``ranking.search`` then ``snippets.best_snippet``
    and highlights with ANSI escapes (honoring ``NO_COLOR`` and
    ``sys.stdout.isatty()``). ``serve`` calls ``server.run_server``.
    """
    raise NotImplementedError


if __name__ == "__main__":
    sys.exit(main())
