# What we would have imported, and what we used instead

Each person adds their own entries **as they go** — this is 30% of the score
and it does not get written the night before. Empty bullets do not count;
real substitutions do.

| Would normally import | Used instead | Notes |
|---|---|---|
| _(Person 1)_ | | |
| `whoosh` / `elasticsearch` | `sqlite3` + hand-rolled inverted index | `sqlite3` is used only for raw B-tree storage. The inverted index, TF-IDF ranking, and incremental delta sync are completely hand-rolled. |
| `SQLAlchemy` / `peewee` | raw `sqlite3` driver | Used the standard library `sqlite3` with parameterized queries and explicit `with conn:` transactions instead of an ORM. |
| `numpy` / `scikit-learn` | `math` | Used `math.log` to implement log-smoothed TF-IDF scoring manually. |
| `pydantic` | `dataclasses` | We rely purely on `dataclasses` from the stdlib in `src/types.py` for shared contracts. |
| _(Person 3)_ | | |

## Storage: why `sqlite3` is not the trick

Wrapping `sqlite3` on its own does not count as building a storage engine, and
we are not claiming it does. `sqlite3` gives us raw B-tree storage and nothing
else. The inverted index, the delta sync, the TF-IDF math, and the snippet
selection are all hand-rolled here — everything about *how search works* is
our code.

## Web layer: thread safety

_TODO (Person 3): state the choice — a fresh `sqlite3` connection per request
thread (recommended; the web layer only reads), or one shared connection with
`check_same_thread=False` behind a `threading.Lock`._
