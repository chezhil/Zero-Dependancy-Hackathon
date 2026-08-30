# What we would have imported, and what we used instead

Each person adds their own entries **as they go** — this is 30% of the score
and it does not get written the night before. Empty bullets do not count;
real substitutions do.

| Would normally import | Used instead | Notes |
|---|---|---|
| _(Person 1)_ | | |
| _(Person 2)_ | | |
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

## Web Server Choices
The web server uses `http.server.ThreadingHTTPServer` which is documented as "not for production", but fulfills the zero-dependency requirement for this hackathon while correctly handling concurrent requests. For database thread-safety, since this layer only ever performs reads, the simplest and safest approach is used: opening a fresh SQLite connection per request thread.
