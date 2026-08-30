"""Person 2 — SQLite storage layer.

All mutations go through ``with conn:`` transactions and every query is
parameterized; no string interpolation into SQL, ever.

STUB: the schema below is frozen by the Section 1 contract sync; the
functions are Person 2's to fill in during Phase 2.
"""

import sqlite3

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
CREATE INDEX IF NOT EXISTS idx_postings_term_id ON postings(term_id);
"""


def connect(db_path: str) -> sqlite3.Connection:
    """Open a connection with foreign keys on, creating the schema if needed.

    The web layer opens a fresh connection per request thread, so this has to
    be safe to call repeatedly.
    """
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(SCHEMA)
    return conn
