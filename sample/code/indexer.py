"""Builds the inverted index."""

def build_index(paths):
    index = {}
    for path in paths:
        for position, term in enumerate(tokenize(path)):
            index.setdefault(term, []).append((path, position))
    return index


def tokenize(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().lower().split()
