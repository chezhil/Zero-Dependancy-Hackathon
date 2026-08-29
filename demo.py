import os
from src.types import TokenizedDocument, Token
from src import sync, ranking, snippets, db

# Setup temporary DB
sync.DB_PATH = "demo.db"
ranking.DB_PATH = "demo.db"
if os.path.exists("demo.db"):
    os.remove("demo.db")

conn = db.connect("demo.db")
conn.close()

# Create tiny txt files
files_content = {
    "file1.txt": "The quick brown fox jumps over the lazy dog.",
    "file2.txt": "A lazy dog sleeps all day.",
    "file3.txt": "The brown fox is very quick.",
    "file4.txt": "Dogs and foxes are animals."
}

for name, text in files_content.items():
    with open(name, "w", encoding="utf-8") as f:
        f.write(text)

# Tokenize and index
for name, text in files_content.items():
    # Use ranking's tokenizer for simplicity
    tokens = ranking.tokenize_text(text)
    doc = TokenizedDocument(
        path=name,
        mtime=os.path.getmtime(name),
        raw_text=text,
        tokens=tokens
    )
    sync.apply_added_or_modified(doc)

# Run a search
query = "lazy fox"
results = ranking.search(query)

print(f"Results for '{query}':")
for r in results:
    window, spans = snippets.best_snippet(r.path, r.match_positions)
    print(f"- {r.path} (score: {r.score:.4f})")
    print(f"  Snippet: {window}")
    print(f"  Spans: {spans}")

# Clean up
for name in files_content:
    os.remove(name)
os.remove("demo.db")
