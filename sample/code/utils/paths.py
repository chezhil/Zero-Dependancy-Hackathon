"""Path helpers. Nested one level down, for --path demos."""

from pathlib import Path


def is_text_like(name):
    return Path(name).suffix not in {".png", ".jpg", ".zip"}
