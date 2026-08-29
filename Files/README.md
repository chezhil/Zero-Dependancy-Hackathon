# Zero-Dependency Local Search Engine

A private, offline "Google for a folder". It crawls a directory, builds an
inverted index in SQLite, ranks results with hand-rolled TF-IDF, syncs
incrementally via mtime, and serves results through a threaded HTTP
dashboard. Python 3.14, standard library only — `requirements.txt` is empty.

**Status: Phase 1 (contract sync).** `src/types.py` is frozen; every other
module is a stub that raises `NotImplementedError`. Nothing runs end to end
yet.

## Run

```
make          # index the current directory
make test     # unittest discover
```

## Commands

| Command | Does |
|---|---|
| `python -m src.cli index <dir>` | Build the index from scratch |
| `python -m src.cli update <dir>` | Re-sync; unchanged files are skipped without being read |
| `python -m src.cli search <query>` | Ranked hits with highlighted snippets |
| `python -m src.cli serve --port 8000` | Web dashboard |

Exit codes: `0` success, `1` no results / not found, `2` bad arguments.

## Honest limits

_TODO (Phase 4): what it does badly, what it is slower at than the library
we would normally have imported, and where the ranking is naive._
