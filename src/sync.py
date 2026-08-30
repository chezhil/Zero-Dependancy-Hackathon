"""Person 2 — incremental sync: what changed, and applying the delta.
"""

import json
from .types import FileMeta, SyncPlan, TokenizedDocument
from . import db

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


def apply_added_or_modified(doc: TokenizedDocument) -> None:
    """Insert-or-replace the document row, then replace all of its postings."""
    conn = db.connect(db.DB_PATH)
    try:
        with conn:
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
                
            for term, positions in term_positions.items():
                conn.execute("INSERT OR IGNORE INTO terms (term) VALUES (?)", (term,))
                cursor = conn.execute("SELECT id FROM terms WHERE term = ?", (term,))
                term_id = cursor.fetchone()[0]
                
                conn.execute("""
                    INSERT INTO postings (term_id, doc_id, term_frequency, positions_json)
                    VALUES (?, ?, ?, ?)
                """, (term_id, doc_id, len(positions), json.dumps(positions)))
    finally:
        conn.close()


def apply_removed(path: str) -> None:
    """Delete the document row; its postings cascade."""
    conn = db.connect(db.DB_PATH)
    try:
        with conn:
            conn.execute("DELETE FROM documents WHERE path = ?", (path,))
    finally:
        conn.close()
