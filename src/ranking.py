"""Person 2 — hand-rolled log-smoothed TF-IDF ranking.

    score(q, d) = sum over t of (1 + ln(TF_t,d)) * ln(1 + |D| / DF_t)

|D| is the total number of indexed documents, DF_t the number containing term
t, and TF_t,d the raw term frequency in document d.

STUB: signature is frozen by the Section 1 contract sync.
"""

import math
import json
import re
from .types import SearchResult, Token
from . import db

DB_PATH = "index.db"

def tokenize_text(text: str) -> list[Token]:
    stop_words = {"the", "a", "an", "and", "or", "but", "is", "are", "was", "were", 
                  "in", "on", "at", "to", "for", "of", "with", "by", "from", "as", 
                  "that", "this", "it", "be", "have", "has", "had", "not"}
    text = text.lower()
    tokens = []
    for match in re.finditer(r'\b[a-z0-9_]+\b', text):
        term = match.group()
        if term not in stop_words:
            tokens.append(Token(term=term, start=match.start(), end=match.end()))
    return tokens

# No import from .tokenizer yet, we use the local one for now.

def search(query: str, limit: int = 20) -> list[SearchResult]:
    """Rank indexed documents against *query*, best first.

    The query is tokenized with ``tokenizer.tokenize``'s rules rather than a
    second copy of them.
    """
    query_tokens = tokenize_text(query)
    query_terms = list(set(t.term for t in query_tokens))
    
    if not query_terms:
        return []
        
    conn = db.connect(DB_PATH)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM documents")
        total_docs = cursor.fetchone()[0]
        
        if total_docs == 0:
            return []
            
        placeholders = ",".join("?" for _ in query_terms)
        cursor.execute(f"SELECT id, term FROM terms WHERE term IN ({placeholders})", query_terms)
        term_to_id = {row[1]: row[0] for row in cursor.fetchall()}
        
        if not term_to_id:
            return []
            
        term_ids = list(term_to_id.values())
        id_placeholders = ",".join("?" for _ in term_ids)
        
        # Get DF for query terms
        cursor.execute(f"SELECT term_id, COUNT(doc_id) FROM postings WHERE term_id IN ({id_placeholders}) GROUP BY term_id", term_ids)
        df = {row[0]: row[1] for row in cursor.fetchall()}
        
        # Get TF and positions for matching documents
        cursor.execute(f"""
            SELECT p.doc_id, p.term_id, p.term_frequency, p.positions_json, d.path
            FROM postings p
            JOIN documents d ON p.doc_id = d.id
            WHERE p.term_id IN ({id_placeholders})
        """, term_ids)
        
        doc_scores = {}
        doc_positions = {}
        
        for row in cursor.fetchall():
            doc_id, term_id, tf, positions_json, path = row
            positions = json.loads(positions_json)
            positions = [tuple(p) for p in positions]
            
            if path not in doc_scores:
                doc_scores[path] = 0.0
                doc_positions[path] = []
                
            term_df = df.get(term_id, 0)
            if term_df > 0:
                idf = math.log(1.0 + total_docs / term_df)
                tf_weight = 1.0 + math.log(tf)
                doc_scores[path] += tf_weight * idf
                
            doc_positions[path].extend(positions)
            
        results = [SearchResult(path=p, score=s, match_positions=doc_positions[p]) for p, s in doc_scores.items()]
        results.sort(key=lambda x: x.score, reverse=True)
        return results[:limit]
        
    finally:
        conn.close()
