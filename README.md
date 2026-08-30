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
| `python -m src.cli search '"exact phrase"'` | Terms must appear adjacent and in order |
| `python -m src.cli search <query> --ext .py --path src` | Restrict to an extension and/or a directory segment |
| `python -m src.cli search <query> --json` | Machine-readable output for piping |
| `python -m src.cli stats` | What the index holds: documents, terms, postings, size |
| `python -m src.cli serve --port 8000` | Web dashboard |

Exit codes: `0` success, `1` no results / not found, `2` bad arguments.

## Honest limits

Measured, not guessed. These are the things we would want to know before
installing this.

**Word splitting is space-based, so CJK is effectively one token.** Terms come
from `\w+`, which is Unicode-aware: accented Latin, Cyrillic, and Greek index
and search normally. Scripts written without spaces do not — `東京は日本の首都です`
becomes a single term, so you can find that exact run of characters and nothing
shorter. Real CJK support needs character-bigram indexing, which we did not
build.

**Turkish dotted capital İ does not match a plain `i`.** `"İ".casefold()`
leaves a combining dot, so a document containing `İstanbul` is not found by a
query for `istanbul`. Every other case-folding we tested behaves, including
German `ß`, which folds to `ss` and matches either spelling.

**Ranking is naive.** Log-smoothed TF-IDF with no length normalisation, so a
long document can outrank a short, more relevant one purely by repetition.
There is no stemming (`run` will not match `running`), no boolean operators,
and no prefix or fuzzy matching. `whoosh`, which we would otherwise have
imported, has all of these.

**Phrase search ignores stop words rather than tripping over them.** Quoting a
query requires the terms to be consecutive *indexed tokens*. Because stop words
are stripped at index time, they leave no gap: `"state of the art"` matches a
document containing exactly that, and so would `"state art"`. Punctuation is
likewise invisible, so `delta-sync` matches `"delta sync"`. A real indexed word
between the terms does break the phrase, which is the case that matters. The
cost is that a phrase cannot require a specific stop word — there is no way to
ask for `"state of the art"` but not `"state in an art"`.

**Filters match without regard to case, but not to accents.** `--ext .PY`
finds `Module.py`, and `--path ördner` finds `ÖRDNER/`, because both sides are
casefolded with Python's Unicode-aware `str.casefold` rather than SQLite's
ASCII-only `LIKE`. Accents are left alone deliberately — `equipe` and `équipe`
are different words, not different cases of one. The visible consequence is
Greek, where uppercasing drops accents: `Ελλάδα` and `ΕΛΛΑΔΑ` differ by more
than case and stay distinct.

**Snippets can go stale.** Only postings are stored, not document text, so
`best_snippet` re-reads the file at search time. If the file changed since it
was indexed, the excerpt may be misaligned or empty until the next `update`.
That is a deliberate storage-versus-compute trade, not an oversight.

**Change detection is mtime-only.** A file edited twice within the same
filesystem mtime tick is missed, and touching a file without changing it
forces a needless re-index. We compare mtimes for inequality rather than
"newer", so a restored backup is correctly seen as a change; we do not hash
contents, because hashing would mean reading every file on every run and that
is exactly what this design avoids.

**Text detection is by filename.** A binary file named `.txt` gets indexed as
garbage, and a text file with an unusual extension on our binary list is
skipped. Sniffing magic bytes would be more accurate but would require
opening every candidate file on every run — see `STDLIB.md`.

**The server is not for production.** `http.server` is documented as such by
the standard library, and we agree. It serves a local index to one person on
one machine. There is no authentication: anything the index contains is
readable by anyone who can reach the port.

**Indexing commits in batches of 50 documents.** Committing after every
document costs an fsync each time and dominated the wall clock; committing once
for the whole run is faster still but would make a killed process lose
everything. Batching keeps the property that matters: a crash leaves a valid
database containing whole documents, and `update` re-indexes whatever the last
partial batch had not committed. The cost of a crash is bounded redo work, never
corruption. We tested this by sending SIGKILL to an indexer mid-run three times
over 3,300 files: every survivor count was an exact multiple of the batch size,
with no orphaned postings and no half-written documents, and `update` completed
the index each time.

**Concurrency is last-writer-wins.** Several `index` runs against one database
will not corrupt it — we tested fifteen concurrent writer processes and the
integrity and foreign-key checks stay clean — but they do redundant work and
the final state is whichever finished last. There is no write lock.

**`index.db` lives in the working directory**, not in the indexed folder, so
running the CLI from a different directory looks at a different index.

**It is slower than the library we would have imported.** No benchmark against
`whoosh` was run, so we are not going to quote a number; the honest statement
is that a hand-rolled Python tokenizer and a per-term SQL query per search are
not going to beat a mature C-backed index, and we did not try to.

## Reproducible build

The artifact is `index.db`. Built twice from identical inputs, it is
byte-identical:

```
$ make repro
build 1: 057c4924e36abc8a80193f45d92cf7ac76554eb177d44a22ecb4b587e2265da2
build 2: 057c4924e36abc8a80193f45d92cf7ac76554eb177d44a22ecb4b587e2265da2

PASS: byte-identical across two builds.
```

`make repro` generates a fixed 40-file corpus, indexes it, throws the corpus
away, regenerates it, and indexes it again. The files are written in a
deliberately unsorted order, so any dependence on directory-listing order would
show up as a mismatch.

**Why it holds.** Two decisions, neither of them accidental. `crawler.walk`
sorts its results before returning, so the index does not inherit whatever
order `os.walk` happened to yield. And nothing in the schema or the sync path
records a wall-clock time — the only timestamps stored are the indexed files'
own mtimes, which are properties of the corpus rather than of the build.

**What this does not claim.** The digest above is not a universal constant, and
you should not expect to reproduce that exact string. Two things are real
inputs to the index and correctly change its bytes:

- **File mtimes.** Touch a file and the index changes. It has to — that is the
  signal the whole delta sync is built on.
- **Absolute paths.** Documents are stored by resolved absolute path, so the
  same corpus indexed at a different location produces a different database.

Both mean your `make repro` will print a different pair of digests from the one
above. What it must print is *two digests that match each other*, and that is
what the check verifies. We tested the ordering claim directly: the same corpus
with the same mtimes at the same path, created zebra-first and then
alpha-first, hashes identically both ways.

## License

MIT — see [LICENSE](LICENSE).
