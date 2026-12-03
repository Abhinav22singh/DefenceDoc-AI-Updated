"""Offline Unicode-aware multilingual text processing and script/language detection."""

from src.multilingual.lang_detect import detect_language_and_script, detect_script
from src.multilingual.multilingual_text import (
    normalize_unicode_text,
    prepare_multilingual_page,
    tokenize_multilingual,
)

__all__ = [
    "detect_language_and_script",
    "detect_script",
    "normalize_unicode_text",
    "prepare_multilingual_page",
    "tokenize_multilingual",
]
