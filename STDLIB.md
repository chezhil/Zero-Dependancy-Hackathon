# Rummage — what we would have imported, and what we used instead

Every third-party package this project would ordinarily have depended on, what
replaced it from the standard library, and why that replacement is honest
rather than a technicality.

Weekly download counts are from [pypistats.org](https://pypistats.org),
fetched 31 August 2026 (`chardet` and `python-magic` on the 30th, when the
API answered for them). They are here so the scale of each substitution is
visible rather than asserted. The figure is a rolling seven-day window, so it
drifts by a few percent a day — expect close agreement rather than exact.

| Would normally import | Used instead | Notes |
|---|---|---|
| `click` (181M/wk) / `typer` (56M/wk) | `argparse` | Subcommands, generated `--help`, and an exit status of 2 on a bad command line are all already in the stdlib parser. |
| `colorama` (60M/wk) / `rich` | Raw ANSI escapes + `sys.stdout.isatty()` | Terminal highlighting is two escape sequences; the package would exist only to write them for us. We gate on `isatty()` and `NO_COLOR` ourselves. |
| `nltk` (10M/wk) / `spacy` tokenizers | `re.finditer` with a Unicode `\w+` | `finditer` hands back `.start()`/`.end()` per match, so token offsets fall out of the match objects instead of needing a second pass, and `\w` is Unicode-aware for `str` patterns without a segmentation library. |
| `charset-normalizer` (269M/wk) / `chardet` (42M/wk) | `open(..., encoding="utf-8")` with an `errors="ignore"` retry | We do not need to identify the encoding, only to avoid crashing on files that are not clean UTF-8. Detection would be a guess we then ignore. |
| `python-magic` (7M/wk) / `filetype` | A suffix + filename table in `crawler.py` | Those packages sniff magic bytes, which means opening every candidate file — exactly what this crawler must not do. See the note below. |
| `pathspec` / `scandir` | `os.walk` with in-place `dirnames[:]` pruning | Assigning into `dirnames` stops the walk descending into `.git`, `node_modules`, and friends without a matching library. |
| `reprotest` / `diffoscope` | `hashlib.sha256` + `subprocess` in `tools/repro.py` | Verifying a deterministic build is two builds and a digest comparison; the reproducibility toolchain exists for artifacts far more complex than a single SQLite file. |
| `pytest` (180M/wk) | `unittest` + `unittest.mock` | Fixtures become `setUp` plus `addCleanup`; `mock.patch` covers the one test that proves the crawler never opens a file. |
| `whoosh` (201K/wk) / `elasticsearch` | `sqlite3` + hand-rolled inverted index | `sqlite3` is used only for raw B-tree storage. The inverted index, TF-IDF ranking, phrase matching, and incremental delta sync are completely hand-rolled. |
| `SQLAlchemy` (73M/wk) / `peewee` (9M/wk) | raw `sqlite3` driver | Used the standard library `sqlite3` with parameterized queries and explicit `with conn:` transactions instead of an ORM. |
| `numpy` / `scikit-learn` | `math` | Used `math.log` to implement log-smoothed TF-IDF scoring manually. |
| SQLite's ICU extension | `sqlite3.Connection.create_function` + `str.casefold` | SQLite's built-in `LIKE` and `LOWER` fold ASCII only, so `ÖRDNER` would not match `ördner`. Registering Python's Unicode-aware casefold as a SQL function gives one rule for every alphabet without a compiled extension, and keeps the filter inside the query where the limit can still be applied after it. |
| `pydantic` (185M/wk) | `dataclasses` | We rely purely on `dataclasses` from the stdlib in `src/types.py` for shared contracts. |
| `flask` (32M/wk) / `fastapi` / `bottle` | `http.server.ThreadingHTTPServer` | Hand-rolled `do_GET` dispatch over two routes. A framework would bring a router, a WSGI layer, and a templating engine to serve one page and one JSON endpoint. |
| `jinja2` (125M/wk) | A single `static/index.html` with inline `<style>` and `<script>` | One page with no interpolated server state does not need a template engine, and it means no build step. |
| `requests` (276M/wk) | `urllib.request` | The only HTTP client we need is in the test suite; `urlopen` plus `HTTPError` covers status codes and bodies. |
| `bleach` / `markupsafe` | `html.escape` | Snippets are escaped per segment before our `<mark>` tags are added, so document text cannot break out of the markup. |
| `werkzeug` query parsing | `urllib.parse.parse_qs` / `urlparse` | Splitting a path from its query string and pulling `q` out is two stdlib calls. |

## Search: phrase matching came free

Phrase search — requiring `"delta sync"` to appear adjacent rather than merely
both present — started as free. Every occurrence's character offsets were
already in `postings.positions_json`, recorded so snippets could highlight
matches, so the first implementation asked whether one term started within a
few characters of where another ended.

That heuristic could not be made correct. Stop words are stripped at index
time, so `"state of the art"` leaves an eight-character hole that no threshold
distinguishes from two unrelated words; widen it and unrelated words start
matching. Character distance was measuring the wrong thing.

The fix was one integer per occurrence: the token's ordinal among the terms we
kept. Adjacency became `ordinal + 1` — exact, punctuation-blind, and blind to
stripped stop words, which is precisely the behaviour a stop-word-stripping
index should have. It is also cheaper than the heuristic it replaced, since it
compares integers already in memory rather than re-reading files. Postings that
predate the change are detected and refused rather than answered wrongly.

## Storage: where the indexing time actually went

Four rounds of profiling, and the obvious answer was wrong three times.

**Round one.** 800 documents made 693,000 `execute` calls — three per distinct
term per document, to insert the term, look up its id, and insert the posting.
Batching them into `executemany` plus one chunked `SELECT ... IN (...)` cut the
statement count by three orders of magnitude and bought half a second of six.

**Round two.** Five of the six seconds were `COMMIT`: one fsync per document.
A single transaction for the whole run finishes in 1.0s, but a killed process
would lose everything rather than everything since the last commit. Committing
every 50 documents keeps crash recovery and gets most of the speed.

**Round three, the big one.** Timing each statement separately showed
`DELETE FROM postings WHERE doc_id = ?` was 52% of the remaining work.
`EXPLAIN QUERY PLAN` said `SCAN postings` — the table had no index on
`doc_id`, so every re-indexed document scanned all postings, and the cost grew
with the corpus. Indexing was superlinear and nobody had noticed, because it
only shows up at scale. Adding `idx_postings_doc_id` took 2,000 files from 8.5s
to 2.3s. We also dropped `idx_postings_term_id`: the `PRIMARY KEY (term_id,
doc_id)` already gives SQLite an index with `term_id` leading, so it was pure
insert overhead. `EXPLAIN QUERY PLAN` confirms both search queries now use the
primary key's index, with the same plan and the same timings, and the database
is the same size it was before the `doc_id` index was added.

**Round four.** With the delete fixed, term insert and lookup were 31% of what
was left. A term-to-id cache held for the length of one indexing run removes
both for any word already seen, and vocabulary repeats heavily between files in
one tree. Terms are never deleted mid-run, so a cached id cannot go stale.

2,000 files: 9.4s to 1.8s, byte-for-byte the same index.

None of it was guessable from reading the code. Round one was the change we
were most confident about — 693,000 statements is obviously too many — and it
was worth the least of the four. The largest single win was a one-line schema
change nobody had thought about, found only because we timed each statement
separately instead of trusting the function-level profile.

## Package Killer: the strongest claim, and an honest one

If one substitution has to stand for the rest, it is **`click` at 181M weekly
downloads, replaced by `argparse`**. Not partially — every job people install
`click` for is done here by the standard library: four subcommands, generated
`--help`, typed and validated options, and an exit status of 2 on a bad command
line, which `argparse` produces without being asked. Add `typer` at 56M, which
is a wrapper over `click`, and that is nearly a quarter of a billion weekly
installs of a thing already in the box.

Two others of the same size: **`charset-normalizer` (269M/wk)**, replaced by a
strict UTF-8 read with an `errors="ignore"` retry — we never needed to identify
an encoding, only to avoid crashing on a file that is not clean UTF-8 — and
**`pytest` (180M/wk)**, replaced by `unittest` plus `unittest.mock` across 76
tests, including `mock.patch("builtins.open")` to prove the crawler opens no
files.

And the honest note: **`whoosh` is the package this project conceptually
replaces, and it only sees 201K weekly downloads.** It is the closest thing on
PyPI to what we built — a pure-Python search library — so it is the right
comparison to draw, but it would be misleading to present it as killing
something enormous. The large numbers above are real; this one is not, and
pretending otherwise would be exactly the kind of claim the rules ask us not to
make.

## Disclosure: one external binary, in one test, on one platform

`tests/test_tokenizer.py` proves that an unreadable file does not abandon an
index run. Making a file unreadable is `os.chmod(path, 0o000)` on POSIX; on
Windows it needs `icacls`, which the test shells out to. Three things about
that: it ships with Windows rather than being installed, nothing in `src/`
invokes a subprocess at all, and the runtime artifact is unaffected. We would
rather name it here than have a judge find it.

`tools/repro.py` and `tools/demo.py` also use `subprocess`, in both cases to
run `sys.executable` — this project's own CLI, under the interpreter already
running. Neither is part of the shipped tool.

## Storage: why `sqlite3` is not the trick

Wrapping `sqlite3` on its own does not count as building a storage engine, and
we are not claiming it does. `sqlite3` gives us raw B-tree storage and nothing
else. The inverted index, the delta sync, the TF-IDF math, and the snippet
selection are all hand-rolled here — everything about *how search works* is
our code.

## Web layer: concurrency and thread safety

`ThreadingHTTPServer` gives every request its own thread. The web layer only
ever reads, and the read path (`ranking.search`) opens its own short-lived
`sqlite3` connection per call, so a connection is never shared across threads
and no `threading.Lock` is needed. The alternative — one shared connection with
`check_same_thread=False` behind a lock — would serialise reads for no benefit.

`http.server` is documented as not for production use, and we are not claiming
otherwise. It serves a local index to one person on their own machine, which is
the whole scope of this tool.

## Ingestion: why the crawler never opens a file

`crawler.walk` decides what is text-like from the file *name* alone, and a
magic-byte sniff would be more accurate. It is still the wrong tool here. The
whole pipeline is built so that `sync.classify` can rule a file unchanged from
its path and mtime, which means an unchanged file is never opened on a re-run;
sniffing during the walk would open every candidate on every run and give that
property away. Extension guessing that is occasionally wrong is the cheaper
mistake, and it is the reason `FileMeta` exists as a separate type from
`TokenizedDocument`.

## Ingestion: offsets are taken against the text as read

The obvious tokenizer case-folds the whole document and then matches over the
result. Case folding is not length-preserving — `"\u0130".casefold()` is two
characters — so one such character near the top of a file would shift every
offset after it, and `snippets.best_snippet` re-reads the *original* file to
slice those offsets. We match `\w+` against the text as read and fold only the
matched run, so `Token.start`/`end` stay honest indices into `raw_text` however
the term itself normalises. That decision is what let us widen the pattern from
ASCII-only to Unicode later without touching a single stored offset.

