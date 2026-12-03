"""Safe Unicode text normalization and multilingual tokenization preserving source evidence."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from src.multilingual.lang_detect import detect_language_and_script

# Matches Unicode word tokens across Latin, Indic (including combining marks), and Arabic scripts
MULTILINGUAL_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9\u0900-\u0DFF\u0600-\u06FF]+", re.UNICODE)


def normalize_unicode_text(text: str) -> str:
    """Apply lossless NFC normalization and whitespace cleanup without altering source content."""
    if not text:
        return ""
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def tokenize_multilingual(text: str) -> list[str]:
    """Tokenize Unicode text preserving non-Latin scripts as well as Latin words and numbers."""
    normalized = unicodedata.normalize("NFC", text or "")
    return MULTILINGUAL_TOKEN_PATTERN.findall(normalized)


def prepare_multilingual_page(page: dict[str, Any]) -> dict[str, Any]:
    """Attach deterministic language/script metadata to a page dict without altering original text."""
    text = str(page.get("text", ""))
    meta = detect_language_and_script(text)
    return {
        **page,
        "language": meta["language"],
        "script": meta["script"],
        "is_mixed": meta["is_mixed"],
        "language_confidence": meta["confidence"],
    }
