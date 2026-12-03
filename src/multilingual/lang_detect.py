"""Deterministic Unicode-range script detection and conservative language heuristics."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

# Unicode codepoint ranges for supported scripts
SCRIPT_RANGES: tuple[tuple[str, int, int], ...] = (
    ("Latin", 0x0041, 0x024F),
    ("Devanagari", 0x0900, 0x097F),
    ("Bengali", 0x0980, 0x09FF),
    ("Gurmukhi", 0x0A00, 0x0A7F),
    ("Gujarati", 0x0A80, 0x0AFF),
    ("Tamil", 0x0B80, 0x0BFF),
    ("Telugu", 0x0C00, 0x0C7F),
    ("Kannada", 0x0C80, 0x0CFF),
    ("Malayalam", 0x0D00, 0x0D7F),
    ("Arabic", 0x0600, 0x06FF),
)

# Direct script-to-language mapping where script is largely unambiguous
UNAMBIGUOUS_SCRIPT_TO_LANG: dict[str, str] = {
    "Bengali": "bn",
    "Gujarati": "gu",
    "Gurmukhi": "pa",
    "Tamil": "ta",
    "Telugu": "te",
    "Kannada": "kn",
    "Malayalam": "ml",
}

# Conservative lexical markers for disambiguating Devanagari (Hindi vs. Marathi)
HINDI_MARKERS = {"है", "हैं", "था", "थी", "थे", "और", "के", "की", "का", "में", "से", "को", "यह", "नहीं"}
MARATHI_MARKERS = {"आहे", "आहेत", "होते", "होती", "आणि", "च्या", "ची", "चा", "मध्ये", "पासून", "येथे", "नाही", "मराठी"}
URDU_SPECIFIC_CHARS = set("ٹڈڑژںھہئے")


def _char_script(ch: str) -> str:
    code = ord(ch)
    for name, start, end in SCRIPT_RANGES:
        if start <= code <= end:
            # Exclude Latin punctuation/symbols inside 0041..024F if non-alpha
            if name == "Latin" and not ch.isalpha():
                return "Other"
            return name
    if ch.isalpha():
        return "Unknown"
    return "Other"


def detect_script(text: str) -> dict[str, Any]:
    """Count script characters and return dominant script and script-mixing status."""
    if not text or not text.strip():
        return {"script": "Unknown", "counts": {}, "total_alpha": 0, "is_mixed": False}

    counts: Counter[str] = Counter()
    for ch in text:
        sc = _char_script(ch)
        if sc != "Other":
            counts[sc] += 1

    total_alpha = sum(counts.values())
    if total_alpha == 0:
        return {"script": "Unknown", "counts": {}, "total_alpha": 0, "is_mixed": False}

    ordered = counts.most_common()
    dominant_script, dominant_count = ordered[0]
    significant_scripts = [
        name for name, cnt in ordered
        if name != "Unknown" and cnt >= 2 and (cnt / total_alpha) >= 0.10
    ]
    is_mixed = len(significant_scripts) > 1
    return {
        "script": dominant_script,
        "counts": dict(counts),
        "total_alpha": total_alpha,
        "dominant_ratio": dominant_count / total_alpha,
        "is_mixed": is_mixed,
    }


def _disambiguate_devanagari(text: str) -> tuple[str, float]:
    words = set(re.findall(r"[\u0900-\u097F]+", text))
    hi_hits = len(words & HINDI_MARKERS)
    mr_hits = len(words & MARATHI_MARKERS)
    # ळ (U+0933) is strongly characteristic of Marathi in standard prose
    if "ळ" in text:
        mr_hits += 1
    if hi_hits > mr_hits:
        return "hi", 0.85
    if mr_hits > hi_hits:
        return "mr", 0.85
    return "unknown", 0.45


def _disambiguate_arabic(text: str) -> tuple[str, float]:
    if any(ch in URDU_SPECIFIC_CHARS for ch in text):
        return "ur", 0.80
    return "unknown", 0.45


def detect_language_and_script(text: str) -> dict[str, Any]:
    """Return deterministic script, language code, mixed-script flag, and heuristic confidence."""
    script_info = detect_script(text)
    script = script_info["script"]
    total_alpha = script_info["total_alpha"]
    is_mixed = script_info["is_mixed"]

    if total_alpha == 0 or script == "Unknown":
        return {
            "language": "unknown",
            "script": "Unknown",
            "is_mixed": False,
            "confidence": 0.0,
        }

    ratio = float(script_info["dominant_ratio"])
    if script == "Latin":
        # Latin script alone does not guarantee English, though public Indian policy docs use English
        language = "en"
        confidence = round(min(0.95, ratio * (0.85 if is_mixed else 0.95)), 4)
    elif script in UNAMBIGUOUS_SCRIPT_TO_LANG:
        language = UNAMBIGUOUS_SCRIPT_TO_LANG[script]
        confidence = round(min(0.95, ratio * (0.85 if is_mixed else 0.95)), 4)
    elif script == "Devanagari":
        language, factor = _disambiguate_devanagari(text)
        confidence = round(ratio * factor * (0.85 if is_mixed else 1.0), 4)
    elif script == "Arabic":
        language, factor = _disambiguate_arabic(text)
        confidence = round(ratio * factor * (0.85 if is_mixed else 1.0), 4)
    else:
        language = "unknown"
        confidence = 0.0

    return {
        "language": language,
        "script": script,
        "is_mixed": is_mixed,
        "confidence": confidence,
    }
