"""SQLite storage layer: schema, connections, and index statistics.

All mutations go through ``with conn:`` transactions and every query is
parameterized; no string interpolation into SQL, ever.

The schema below is frozen by the Section 1 contract sync.
"""

import os
import sqlite3

#: Where the index lives. Every module reaches it as ``db.DB_PATH`` rather than
#: keeping its own copy, so the sync layer and the search layer cannot drift
#: onto different files. The default is relative to the working directory,
#: which makes ``rummage`` in two different folders mean two different indexes;
#: set ``RUMMAGE_DB`` or pass ``--db`` to point somewhere fixed instead.
DB_PATH = os.environ.get("RUMMAGE_DB", "index.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT UNIQUE NOT NULL,
    mtime REAL NOT NULL,
    token_count INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS terms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    term TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS postings (
    term_id INTEGER NOT NULL,
    doc_id INTEGER NOT NULL,
    term_frequency INTEGER NOT NULL,
    positions_json TEXT,
    PRIMARY KEY (term_id, doc_id),
    FOREIGN KEY (term_id) REFERENCES terms(id) ON DELETE CASCADE,
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_terms_term ON terms(term);

-- Re-indexing a document deletes its postings first. Without this index that
-- is a full scan of the postings table, which grows with the corpus and makes
-- indexing superlinear: 2,000 files took 8.5s, and 2.3s with it.
CREATE INDEX IF NOT EXISTS idx_postings_doc_id ON postings(doc_id);

-- The PRIMARY KEY (term_id, doc_id) already gives SQLite an index whose
-- leading column is term_id, so a separate one was pure overhead on every
-- insert. Dropped explicitly so databases built before this change lose it
-- too. EXPLAIN QUERY PLAN confirms both search queries now use the primary
-- key's index with the same plan and the same timings.
DROP INDEX IF EXISTS idx_postings_term_id;
"""


def _casefold(value: object) -> object:
    """``str.casefold`` exposed to SQL, for case-insensitive path matching.

    SQLite's own ``LIKE`` and ``LOWER`` fold ASCII only, so ``CAFÉ`` would not
    match ``café`` and ``ÖRDNER`` would not match ``ördner``. Registering
    Python's Unicode-aware casefold gives one rule for every alphabet without
    reaching for the ICU extension, which is not part of the standard library.
    """
    return value.casefold() if isinstance(value, str) else value


def connect(db_path: str) -> sqlite3.Connection:
    """Open a connection with foreign keys on, creating the schema if needed.

    The web layer opens a fresh connection per request thread, so this has to
    be safe to call repeatedly.
    """
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    # Writers hold the database for the length of a batch. The default busy
    # timeout is five seconds, which several `index` runs against one database
    # can exhaust; waiting is almost always better than failing, since the
    # other writer is about to commit.
    conn.execute("PRAGMA busy_timeout = 30000;")
    conn.executescript(SCHEMA)
    # Same input, same output, no side effects — telling SQLite so lets it
    # cache and reorder calls.
    conn.create_function("casefold", 1, _casefold, deterministic=True)
    return conn


def exists(db_path: str | None = None) -> bool:
    """Whether an index file is actually there.

    ``connect`` creates the database if it is missing, which is right for the
    write path and wrong for the read path: running ``search`` or ``stats`` in
    a directory that was never indexed should report that, not leave an empty
    database behind.
    """
    return os.path.exists(db_path or DB_PATH)


def reset(db_path: str | None = None) -> None:
    """Empty the index so ``cli index`` can rebuild from scratch.

    ``update`` is the incremental path and leaves existing rows alone; this is
    what makes ``index`` mean what the README says it means. The three deletes
    run in one transaction, so a crash midway cannot leave a half-cleared
    index behind.
    """
    conn = connect(db_path or DB_PATH)
    try:
        with conn:
            conn.execute("DELETE FROM postings")
            conn.execute("DELETE FROM documents")
            conn.execute("DELETE FROM terms")
    finally:
        conn.close()


def stats(db_path: str | None = None) -> dict[str, object]:
    """Summarise what the index actually holds.

    Exists so the storage layer is inspectable rather than an opaque file:
    ``cli stats`` prints this. Counts come from the tables themselves, and the
    size from the database file on disk.
    """
    target = db_path or DB_PATH
    if not exists(target):
        return {
            "db_path": target, "db_bytes": 0, "documents": 0, "terms": 0,
            "postings": 0, "tokens": 0, "largest": [], "most_common_terms": [],
        }
    conn = connect(target)
    try:
        cursor = conn.cursor()
        documents = cursor.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        terms = cursor.execute("SELECT COUNT(*) FROM terms").fetchone()[0]
        postings = cursor.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
        tokens = cursor.execute(
            "SELECT COALESCE(SUM(token_count), 0) FROM documents"
        ).fetchone()[0]
        largest = cursor.execute(
            "SELECT path, token_count FROM documents "
            "ORDER BY token_count DESC, path ASC LIMIT 5"
        ).fetchall()
        common = cursor.execute(
            "SELECT t.term, COUNT(p.doc_id) AS document_count "
            "FROM terms t JOIN postings p ON p.term_id = t.id "
            "GROUP BY t.id ORDER BY document_count DESC, t.term ASC LIMIT 5"
        ).fetchall()
    finally:
        conn.close()

    return {
        "db_path": target,
        "db_bytes": os.path.getsize(target) if os.path.exists(target) else 0,
        "documents": documents,
        "terms": terms,
        "postings": postings,
        "tokens": tokens,
        "largest": [(row[0], row[1]) for row in largest],
        "most_common_terms": [(row[0], row[1]) for row in common],
    }
