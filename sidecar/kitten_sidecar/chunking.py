"""Sentence-aware text splitting for chunk previews and streaming (plan.md section 5, 7)."""
from __future__ import annotations

import re

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    """Split on sentence-ending punctuation followed by whitespace. Falls back to the whole
    text as a single chunk if nothing matches (no terminal punctuation)."""
    stripped = text.strip()
    if not stripped:
        return []
    sentences = [s.strip() for s in _SENTENCE_BOUNDARY.split(stripped) if s.strip()]
    return sentences or [stripped]


def chunk_text(text: str, strategy: str) -> list[str]:
    if strategy == "none":
        stripped = text.strip()
        return [stripped] if stripped else []
    return split_sentences(text)
