# Rummage

A private, offline "Google for a folder". Point it at a directory and it builds
an inverted index, ranks results with hand-rolled TF-IDF, and serves them from
a terminal or a browser. Nothing leaves your machine, and nothing was
installed to make it work.

Python 3.14, standard library only. `requirements.txt` is empty and stays that
way — the inverted index, the TF-IDF maths, the delta sync, the phrase
matching, the HTTP server and the tokenizer are all written here.

*Rummage — verb: to search thoroughly through a place, moving its contents
about. Zero Dependency Hackathon 2026 · Track D (Data & Storage).*

**▶ [Demo video](https://drive.google.com/file/d/1sTLcMSO8NABlaVxN9ug0--6kiHaBbted/view?usp=sharing)**

```
$ make
49 added, 0 modified, 0 removed (49 scanned, 0 unchanged and never read)

$ python3.14 -m src.cli search 'inverted index'
 7.3196  /home/you/notes/STDLIB.md
          inverted index | `sqlite3` is used only for raw B-tree storage. The inverted index,
 5.5737  /home/you/notes/README.md
          It crawls a directory, builds an inverted index in SQLite, ranks results with hand-rolled
```

Matched terms come back highlighted — bold yellow in the terminal, `<mark>` in
the browser.

## Prove it has no dependencies

Five seconds, one command:

```
$ make deps
26 standard-library modules imported:
  argparse, ast, concurrent, contextlib, dataclasses, hashlib, html,
  http, importlib, io, json, math, os, pathlib, re, shutil, socket,
  sqlite3, subprocess, sys, tempfile, threading, time, traceback,
  unittest, urllib

first-party packages: src

PASS: no import resolves outside the standard library.
```

`tools/check_deps.py` parses every `.py` file in the repo, collects each
top-level import, and checks it against `sys.stdlib_module_names`. It runs as
part of `make test`, so a stray dependency fails the build rather than the
submission. The full receipt, including the suite passing under `python -S`
with site-packages disabled, is in [deps-proof.txt](deps-proof.txt).

## Install

There is nothing to install. You need Python 3.14 — `brew install python@3.14`
or `sudo apt install python3.14`. No virtualenv, no build step.

```
git clone https://github.com/chezhil/Rummage.git
cd Rummage
make            # indexes the current directory
```

## Commands

| Command | Does |
|---|---|
| `index <dir>` | Build the index from scratch |
| `update <dir>` | Re-sync; unchanged files are never opened |
| `search <query>` | Ranked hits with highlighted snippets |
| `search '"exact phrase"'` | Terms must be adjacent and in order |
| `search <q> --ext .py --path src` | Restrict to an extension and/or a directory |
| `search <q> --json` | Machine-readable output for piping |
| `stats` | What the index holds |
| `serve --port 8000` | Web dashboard |
| `<any> --db PATH` | Use a specific index file |

`make demo` runs a guided tour of all of these against a generated corpus.

All prefixed with `python3.14 -m src.cli`. Exit codes: `0` success, `1` no
results or nothing to do, `2` bad arguments. Results go to stdout, diagnostics
to stderr, so `search … --json | jq` works.

The index defaults to `./index.db`, so running from two different folders means
two different indexes. Set `RUMMAGE_DB` once and it stops mattering:

```
export RUMMAGE_DB=~/.rummage.db
python3.14 -m src.cli index ~/notes
python3.14 -m src.cli search "delta sync"     # from anywhere
```

```
$ python3.14 -m src.cli stats
index      index.db (720 KB)
documents  29
terms      2,626 unique
postings   6,811 term-document pairs
tokens     16,146 indexed (stop words already dropped)

largest documents
    2,014  README.md
    1,394  STDLIB.md
```

## Try it

There is a corpus in [`sample/`](sample) — 21 text files across four
directories, plus a PNG and a `.pyc` that should be skipped. It is written to
make each behaviour visible rather than to look realistic.

```
python3.14 -m src.cli index sample
python3.14 -m src.cli search kakapo
```

Things worth trying, and what each one shows:

| Query | What it demonstrates |
|---|---|
| `kakapo` | A rare word — planted in exactly 3 of 21 files |
| `index` | A common word, in 8 files. Note `code/indexer.py` still tops it, because it repeats the word 4 times — term frequency and rarity pull against each other, and you can watch them do it |
| `delta sync` | Both words anywhere: 9 files |
| `'"delta sync"'` | Adjacent and in order: 8. `docs/faq.md` says it backwards |
| `'"sync delta"'` | Only `docs/faq.md` — order matters |
| `'"state of the art"'` | Matches, even though `of` and `the` are never indexed |
| `grüsse` | Finds `Grüße` — Unicode case folding, not ASCII |
| `path --path utils` | Directory filter, applied in SQL before the limit |
| `--json` | Machine-readable output, for piping |

Then edit any file under `sample/` and run `update` — it will re-read that one
and skip the rest without opening them.

`make demo` does the same tour automatically against a throwaway corpus, with
a line of commentary per step, if you would rather watch than type.

## Reading the results

```
 4.0770  /home/you/notes/data/sync.log
          2026-03-11 10:04 delta sync started 2026-03-11 10:04 delta sync finished
 2.4079  /home/you/notes/docs/glossary.md
          **delta sync** — updating only what changed since last time. **inverted
```

Two lines per hit: the score and path, then the excerpt.

**The score is relative, not absolute.** It is the TF-IDF sum, so it means
only "this ranks above that". The gap above is term frequency: the first file
says `delta sync` twice, the second says it once. It is not double the score,
because the formula is `1 + ln(TF)` — the second mention counts, but less than
the first. Files the ranker genuinely cannot separate get identical scores and
are then ordered by path, so repeated runs print the same thing.

**The excerpt is the densest cluster of your terms**, about 100 characters,
extended to whole words at both ends. Newlines are flattened to spaces so each
hit stays on one line. Matched terms are bold yellow — automatically dropped
when output is not a terminal, so `--json | jq` stays clean.

**Quoting changes what is being asked.** This is the one thing worth knowing
before you start:

| Query | Means |
|---|---|
| `search delta sync` | both words appear somewhere in the file, in any order |
| `search '"delta sync"'` | the words appear adjacent, in that order |

A file containing "sync delta ordering" matches the first and not the second.
The outer single quotes are for your shell; the inner double quotes are what
the tool reads.

## How it works

```
crawler.walk ─▶ sync.classify ─▶ tokenizer.tokenize ─▶ sync.Writer ─▶ index.db
 paths+mtimes    added/modified/    only the changed     batched          │
 no file reads   removed buckets    files are opened     commits          │
                                                                          ▼
                               cli.search ◀── snippets ◀── ranking.search
```

**The walk reads no file contents.** `crawler.walk` collects nothing but paths
and mtimes. That looks like a pointless restriction until you see what it buys:
`sync.classify` can decide what changed before anything is opened, so an
unchanged file is never read on a re-run. Indexing 600 files takes 0.13s; a
re-run where nothing changed takes 0.04s. That gap is the entire reason
`FileMeta` exists as a type separate from `TokenizedDocument`.

**Every occurrence stores where it is.** A posting keeps each occurrence's
character span *and* its ordinal among the indexed tokens. The character spans
were added so snippets could highlight matches. The ordinals came later, and
they are what make phrase search exact: `"delta sync"` matches when two terms
are consecutive tokens, which is an integer comparison rather than a guess
about how far apart two words sit on the page.

**The index persists across process restarts.** One process writes `index.db`;
any later process reads it back without re-reading a single source file. That
is what makes `update` cheap and what makes `serve` able to answer immediately
on a cold start. `tests/test_sync.py` and `tests/test_ranking.py` both open a
second connection to verify committed state independently of the writer.

**`sqlite3` is doing B-tree storage and nothing else.** No ORM, no full-text
extension, no query builder. Every statement is hand-written and parameterised;
the schema is three tables and two indexes in `src/db.py`. What makes search work
is in `ranking.py` and `sync.py`, not in the database.

To be explicit, because Track D warns about exactly this: wrapping `sqlite3`
and calling it a storage engine would not count, and we are not claiming it.
`sqlite3` stores and retrieves rows. The inverted index, the posting format
with its character spans and token ordinals, the mtime delta sync, the TF-IDF
scoring, the phrase adjacency check and the snippet selection are all ours.
Delete `ranking.py`, `sync.py` and `snippets.py` and there is no search engine
left — only a table.

Layout:

```
src/     crawler  tokenizer  cli          ingestion and the command line
         db  sync  ranking  snippets      storage, delta sync, TF-IDF, excerpts
         server  api                      threaded HTTP and the JSON endpoint
static/  index.html                       one file, no framework, no build step
tests/   five suites, 78 cases
tools/   check_deps.py  repro.py          the zero-dep and determinism proofs
```

## Ranking

```
score(q, d) = Σ  (1 + ln TF(t,d)) × ln(1 + |D| / DF(t))
             t∈q
```

`TF` is how often a term appears in a document, `DF` how many documents contain
it, `|D|` the corpus size. The first factor rewards repetition with diminishing
returns; the second rewards rarity.

Isolating the second: in an eight-document corpus, with both terms appearing
exactly once, a term found in one document scores **2.1972** while one found in
all eight scores **0.6931**. Same term frequency, 3.2× the score, purely because
one is rare. That is IDF doing its job, and `tests/test_ranking.py` asserts it.

## Performance

Measured on 600 text files of roughly 20 lines each, on a laptop. Median of
five runs; a first run against a cold page cache is nearer 0.18s.

| | |
|---|---|
| Index from scratch | **0.13s** |
| Re-run, nothing changed | **0.04s** |
| Search | **0.04s** |
| Phrase search | **0.05s** |

Most of those numbers were several times worse before we profiled, and none of
the fixes were where we first looked:

- **A missing index made indexing superlinear.** Re-indexing a document deletes
  its old postings first, and `postings` had no index on `doc_id`, so every
  document scanned the whole table. On 2,000 files that was 8.5s of an
  otherwise 9.4s run. An index on `doc_id` — and dropping a separate `term_id`
  index the primary key already provided — took the same corpus to 2.4s at the
  same file size, with identical query plans for search.
- **Committing per document cost an fsync each time**, five of six seconds on
  800 files. Committing every 50 keeps crash recovery and takes it to 2.8s.
- **A term-id cache across one run** removes the insert and lookup for words
  already seen; vocabulary repeats heavily between files in a tree. 2,000 files:
  2.4s to 1.8s.
- **`best_snippet` was quadratic**, rescanning every match for every candidate
  window. A 918 KB file with 20,000 occurrences of one word took 3.84s *per
  result*; a sliding window does it in 0.002s.

Indexing 2,000 files went from 9.4s to 1.8s across those changes, and produces
byte-identical output. The intermediate figures were each measured at the point
they describe; the first and last are reproducible today. The stories are in [STDLIB.md](STDLIB.md).

## Tests

```
$ make test
Ran 78 tests in 1.28s
OK
```

`unittest`, no pytest. Beyond the happy path they cover: token offsets holding
through multibyte text and length-changing case folds, a crawler that provably
opens no files (`mock.patch` on `builtins.open`), stale postings refused rather
than answered wrongly, snippet windows on whole word boundaries, HTML escaping
of document text, ten concurrent HTTP requests, `Writer` batching, rollback
and cascade behaviour, and two query plans asserted directly — a missing index
made indexing superlinear once, and a benchmark on a small corpus would not
have caught it coming back.

Durability and concurrency were checked by hand, since they do not fit a unit
test, and re-checked after every change to the write path. SIGKILL to an
indexer mid-run over 4,000 files, three times: integrity clean, foreign keys
clean, no orphaned postings, no half-written documents, no dangling term
references, every survivor count an exact multiple of the batch size, and
`update` completed the index each time. Twelve concurrent indexer processes finish with the
database intact, no lock errors and no tracebacks. Eight reader threads
running plain, phrase and filtered queries through repeated full re-index
passes saw no failures.

## Honest limits

Measured, not guessed — the things we would want to know before installing this.

**Search quality.** Ranking is log-smoothed TF-IDF with no length
normalisation, so a long document can outrank a short, more relevant one purely
by repetition. There is no stemming (`run` will not match `running`), no
boolean operators, no prefix or fuzzy matching. `whoosh`, which we would
otherwise have imported, has all of these.

**Phrase search ignores stop words rather than tripping over them.** Quoting
requires consecutive *indexed* tokens. Stop words are stripped at index time, so
they leave no gap: `"state of the art"` matches, and so would `"state art"`.
Punctuation is likewise invisible, so `delta-sync` matches `"delta sync"`. A
real indexed word between the terms does break the phrase, which is the case
that matters. The cost is that you cannot demand a specific stop word.

**Non-space-separated scripts index as one token.** Terms come from `\w+`, which
is Unicode-aware, so accented Latin, Cyrillic and Greek work normally.
`東京は日本の首都です` becomes a single term. Real CJK support needs character-bigram
indexing, which we did not build. Separately, `"İ".casefold()` leaves a
combining dot, so `İstanbul` is not found by a query for `istanbul`.

**Filters ignore case but not accents.** `--ext .PY` finds `Module.py` and
`--path ördner` finds `ÖRDNER/`, because both sides go through Python's
`str.casefold` rather than SQLite's ASCII-only `LIKE`. Accents are deliberately
left alone — `equipe` and `équipe` are different words, not different cases of
one. Greek shows the consequence: uppercasing drops accents there, so `Ελλάδα`
and `ΕΛΛΑΔΑ` stay distinct.

**Snippets can go stale.** Only postings are stored, not document text, so
`best_snippet` re-reads the file at search time. If the file changed since
indexing, the excerpt may be misaligned or empty until the next `update`. A
deliberate storage-versus-compute trade.

**Change detection is mtime-only.** A file edited twice within one filesystem
mtime tick is missed, and touching a file without changing it forces a needless
re-index. We compare mtimes for *inequality* rather than "newer", so a restored
backup is correctly seen as a change. We do not hash contents, because that
would mean reading every file on every run — exactly what this design avoids.

**Text detection is by filename.** A binary file named `.txt` gets indexed as
garbage, and a text file with an unusual extension on our binary list is
skipped. Sniffing magic bytes would be more accurate but would require opening
every candidate file on every run.

**The server is not for production.** `http.server` says so itself, and we
agree. It serves a local index to one person on one machine. There is no
authentication: anything indexed is readable by anyone who can reach the port.

**Crashes cost bounded redo, not corruption.** Indexing commits every 50
documents. A killed process loses at most that batch, and `update` re-indexes
it. Committing per document would be safer by a hair and roughly 8× slower — 600
documents take 0.05s batched and 0.39s one at a time; committing once per run
would be faster still and would lose everything.

**Concurrency is last-writer-wins.** Several `index` runs against one database
will not corrupt it — tested up to twelve concurrent writer processes — but
they do redundant work and the final state is whichever finished last. There is
no write lock. Two specific races are handled rather than hoped about: a run
whose cached term ids are invalidated by another run resetting the index
re-resolves them instead of failing, and a writer that waits out the busy
timeout reports it and exits 1 rather than raising, since its batch rolled back
and re-running finishes the job.

**The index defaults to the working directory**, not to the indexed folder, so
running from elsewhere looks at a different index and silently finds nothing.
`--db PATH` or `RUMMAGE_DB` fixes it, but the default is still a trap the first
time. Putting the index inside the folder it describes would be the better
default; we did not want to change where files land this late.

**It is slower than the library we would have imported.** We ran no benchmark
against `whoosh`, so we will not quote a number. The honest statement is that a
hand-rolled Python tokenizer and a per-term SQL query are not going to beat a
mature C-backed index, and we did not try to.

## Reproducible build

The artifact is `index.db`. Built twice from identical inputs, it is
byte-identical:

```
$ make repro
build 1: 4a8b81ffdf2d2b98fce5fa620d7f1ab208d77ebbe77bd25daebba2cd58f21f54
build 2: 4a8b81ffdf2d2b98fce5fa620d7f1ab208d77ebbe77bd25daebba2cd58f21f54

PASS: byte-identical across two builds.
```

`make repro` generates a fixed 40-file corpus, indexes it, throws the corpus
away, regenerates it and indexes again. The files are written in a deliberately
unsorted order, so any dependence on directory-listing order would show up as a
mismatch.

**Why it holds.** `crawler.walk` sorts its results before returning, so the
index does not inherit whatever order `os.walk` happened to yield. And nothing
in the schema or the sync path records a wall-clock time — the only timestamps
stored are the indexed files' own mtimes, which are properties of the corpus
rather than of the build.

**What this does not claim.** Do not expect to reproduce that exact digest. Two
things are real inputs to the index and correctly change its bytes: **file
mtimes**, because that is the signal the delta sync runs on, and **absolute
paths**, because documents are stored by resolved path. Your `make repro` will
print a different pair — what it must print is two digests that *match each
other*, and that is what the check verifies. We tested the ordering claim
directly: the same corpus at the same path with the same mtimes, created
zebra-first and then alpha-first, hashes identically both ways.

## License

MIT — see [LICENSE](LICENSE).
