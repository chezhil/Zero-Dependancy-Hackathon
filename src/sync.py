"""Incremental sync: what changed, and applying the delta.
"""

import json
import sqlite3
from . import db
from .types import FileMeta, SyncPlan, TokenizedDocument

#: How many terms to resolve to ids per SELECT. SQLite caps the number of
#: host parameters in one statement; staying well under it keeps the batch
#: safe on every build without querying the limit at runtime.
_ID_LOOKUP_CHUNK = 500

#: Documents per transaction when indexing a directory. See ``Writer``.
COMMIT_EVERY = 50

def classify(files: list[FileMeta]) -> SyncPlan:
    """Diff the on-disk walk against the ``documents`` table by path + mtime.

    Reads no file content — that is the whole point of taking ``FileMeta``
    rather than ``TokenizedDocument`` here.
    """
    conn = db.connect(db.DB_PATH)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT path, mtime FROM documents")
        db_files = {row[0]: row[1] for row in cursor.fetchall()}
    finally:
        conn.close()

    disk_files = {f.path: f.mtime for f in files}

    added = []
    modified = []
    removed = []

    for path, mtime in disk_files.items():
        if path not in db_files:
            added.append(path)
        elif mtime != db_files[path]:
            # Compared with != rather than >. A file restored from a backup,
            # a git checkout, or `cp -p` gets an mtime *older* than the one
            # indexed; treating that as unchanged would leave the index
            # serving text the file no longer contains.
            modified.append(path)

    for path in db_files:
        if path not in disk_files:
            removed.append(path)

    return SyncPlan(added=added, modified=modified, removed=removed)


def _write_document(
    conn: sqlite3.Connection,
    doc: TokenizedDocument,
    known_term_ids: dict[str, int] | None = None,
) -> None:
    """Replace *doc*'s row and all of its postings on an open connection.

    Takes the connection rather than opening one so a caller indexing a whole
    directory can group many documents into one transaction.

    *known_term_ids* is an optional cache of term to id, carried across the
    documents of one indexing run. Vocabulary repeats heavily between files in
    the same tree, so after the first few documents most terms are already
    known and neither the insert nor the lookup has to run for them. Terms are
    never deleted while a run is in progress, so a cached id cannot go stale.
    """
    # Upsert the documents row
    conn.execute("""
        INSERT INTO documents (path, mtime, token_count)
        VALUES (?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET
            mtime=excluded.mtime,
            token_count=excluded.token_count
    """, (doc.path, doc.mtime, len(doc.tokens)))

    # Delete old postings explicitly
    cursor = conn.execute("SELECT id FROM documents WHERE path = ?", (doc.path,))
    doc_id = cursor.fetchone()[0]

    conn.execute("DELETE FROM postings WHERE doc_id = ?", (doc_id,))

    # Aggregate tokens. Each occurrence records its character span
    # and its ordinal among the tokens we kept. The ordinal is what
    # makes phrase matching exact: two terms are adjacent when their
    # ordinals differ by one, regardless of how much punctuation or
    # how many stripped stop words sit between them in the raw text.
    term_positions = {}
    for ordinal, token in enumerate(doc.tokens):
        term = token.term
        if term not in term_positions:
            term_positions[term] = []
        term_positions[term].append([token.start, token.end, ordinal])

    # Three statements per term — insert, look up, insert — is three round
    # trips through the SQL layer for every distinct word in every document.
    # Batched, it is a handful of statements per document regardless of
    # vocabulary size, and terms already seen this run cost nothing at all.
    term_ids = {} if known_term_ids is None else known_term_ids
    unknown = [term for term in term_positions if term not in term_ids]
    if unknown:
        conn.executemany(
            "INSERT OR IGNORE INTO terms (term) VALUES (?)",
            [(term,) for term in unknown],
        )
        for offset in range(0, len(unknown), _ID_LOOKUP_CHUNK):
            chunk = unknown[offset:offset + _ID_LOOKUP_CHUNK]
            placeholders = ",".join("?" for _ in chunk)
            term_ids.update(conn.execute(
                f"SELECT term, id FROM terms WHERE term IN ({placeholders})",
                chunk,
            ).fetchall())

    conn.executemany(
        "INSERT INTO postings (term_id, doc_id, term_frequency, positions_json)"
        " VALUES (?, ?, ?, ?)",
        [
            (term_ids[term], doc_id, len(positions), json.dumps(positions))
            for term, positions in term_positions.items()
        ],
    )


def _delete_document(conn: sqlite3.Connection, path: str) -> None:
    """Remove *path*'s row; its postings cascade."""
    conn.execute("DELETE FROM documents WHERE path = ?", (path,))


class Writer:
    """Applies a run of changes, committing every *commit_every* documents.

    Committing after each document costs an fsync each time, which dominates
    indexing: 800 documents spend five of their six seconds there. Committing
    once for the whole run is far faster but throws away the property that
    makes a crash survivable — a killed process would lose everything rather
    than everything since the last commit.

    Batching keeps both. A crash still leaves a valid database containing
    whole documents, and ``update`` re-indexes whatever the last partial
    batch had not committed. The cost of a crash is bounded redo work, not
    corruption and not the whole run.

    Writes are not thread-safe; one Writer belongs to one indexing run.
    """

    def __init__(self, commit_every: int = COMMIT_EVERY) -> None:
        self._commit_every = max(1, commit_every)
        self._pending = 0
        self._conn: sqlite3.Connection | None = None
        #: term -> id, accumulated across this run. See ``_write_document``.
        self._term_ids: dict[str, int] = {}

    def __enter__(self) -> "Writer":
        self._conn = db.connect(db.DB_PATH)
        self._conn.execute("BEGIN")
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        assert self._conn is not None
        try:
            if exc_type is None:
                self._conn.commit()
            else:
                self._conn.rollback()
        finally:
            self._conn.close()
            self._conn = None

    def _tick(self) -> None:
        assert self._conn is not None
        self._pending += 1
        if self._pending >= self._commit_every:
            self._conn.commit()
            self._conn.execute("BEGIN")
            self._pending = 0

    def add(self, doc: TokenizedDocument) -> None:
        assert self._conn is not None
        try:
            _write_document(self._conn, doc, self._term_ids)
        except sqlite3.IntegrityError:
            # A second `index` run against the same database resets it, which
            # deletes the terms this run has cached ids for and the document
            # row just written. The cached id then points at nothing and the
            # posting insert trips the foreign key. Drop the cache, which
            # forces every id to be resolved from the database again, and
            # write the document once more. Concurrent indexing is still
            # last-writer-wins — this only stops it being last-writer-wins
            # with a traceback.
            self._term_ids.clear()
            _write_document(self._conn, doc, self._term_ids)
        self._tick()

    def remove(self, path: str) -> None:
        assert self._conn is not None
        _delete_document(self._conn, path)
        self._tick()


def apply_added_or_modified(doc: TokenizedDocument) -> None:
    """Insert-or-replace the document row, then replace all of its postings."""
    conn = db.connect(db.DB_PATH)
    try:
        with conn:
            _write_document(conn, doc)
    finally:
        conn.close()


def apply_removed(path: str) -> None:
    """Delete the document row; its postings cascade."""
    conn = db.connect(db.DB_PATH)
    try:
        with conn:
            _delete_document(conn, path)
    finally:
        conn.close()
