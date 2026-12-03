"""Deterministic rule- and regex-based structured entity extraction with provenance."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from src.multilingual.lang_detect import detect_language_and_script
from src.preprocessing.build_acronym_dataset import IGNORE_WORDS, TARGET_PROCUREMENT_ACRONYMS
from src.scope import scope_exclusion_reason

ENTITY_TYPES = (
    "ORGANIZATION",
    "PERSON_OR_ROLE",
    "DATE",
    "AMOUNT",
    "CURRENCY",
    "ACRONYM",
    "PROCUREMENT_CATEGORY",
    "EQUIPMENT_OR_SYSTEM",
    "POLICY_OR_DOCUMENT",
    "LOCATION",
)

SENTENCE_SPLIT_RE = re.compile(
    r".+?(?:(?<!\bRs)(?<!\bNo)(?<!\bDr)(?<!\bMr)[.!?।](?=\s|$)|$)",
    re.DOTALL,
)

# Ordered extraction patterns: (entity_type, compiled_regex, confidence)
ENTITY_PATTERNS: tuple[tuple[str, re.Pattern[str], float], ...] = (
    ("POLICY_OR_DOCUMENT", re.compile(
        r"\b(?:Defence Acquisition Procedure(?:\s+\d{4})?|DAP\s+\d{4}|DPP\s+\d{4}|"
        r"MoD Annual Report\s+\d{4}(?:[-–]\d{2,4})?|Request for Proposal|"
        r"General Staff Qualitative Requirements|Acceptance of Necessity)\b",
        re.IGNORECASE,
    ), 0.90),
    ("PROCUREMENT_CATEGORY", re.compile(
        r"\b(?:Buy\s*\(Indian-IDDM\)|Buy\s*\(Indian\)|Buy\s*(?:&|and)\s*Make\s*\(Indian\)|"
        r"Buy\s*\(Global\))|\b(?:Buy\s*(?:&|and)\s*Make|Make-I|Make-II|Strategic Partnership)\b",
        re.IGNORECASE,
    ), 0.90),
    ("ORGANIZATION", re.compile(
        r"\b(?:Defence Acquisition Council|Contract Negotiation Committee|Acquisition Wing|"
        r"Ministry of Defence|Department of Defence Production|DRDO|Indian Army|Indian Navy|"
        r"Indian Air Force|Armed Forces|Services Headquarters)\b"
        r"|\b(?:[A-Z][A-Za-z&.-]+\s+){1,4}(?:Ministry|Council|Committee|Wing|Department|Authority|Board|Agency)\b",
    ), 0.85),
    ("PERSON_OR_ROLE", re.compile(
        r"\b(?:Raksha Mantri|Defence Secretary|Chief of Defence Staff|Director General|"
        r"L1\s+(?:Vendor|Bidder)|Lowest Responsive Bidder|Chairperson|Competent Financial Authority)\b",
        re.IGNORECASE,
    ), 0.85),
    ("AMOUNT", re.compile(
        r"(?:(?:Rs\.?|INR|USD|EUR|GBP|\$|₹|€|£)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:crore|lakh|million|billion))?)"
        r"|(?:\b\d[\d,]*(?:\.\d+)?\s*(?:crore|lakh|million|billion|%)\b)",
        re.IGNORECASE,
    ), 0.90),
    ("CURRENCY", re.compile(
        r"(?:\b(?:Rs\.?|INR|USD|EUR|GBP)\b|[₹$€£])",
    ), 0.90),
    ("DATE", re.compile(
        r"\b(?:\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}"
        r"|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}"
        r"|\d{4}[-–]\d{2,4}|\d{1,2}/\d{1,2}/\d{2,4}|(?:19|20)\d{2})\b",
        re.IGNORECASE,
    ), 0.88),
    ("LOCATION", re.compile(
        r"\b(?:New Delhi|India|Bengaluru|Hyderabad|Mumbai|Chennai|Pune|Kolkata)\b",
    ), 0.85),
    ("EQUIPMENT_OR_SYSTEM", re.compile(
        r"\b(?:radar\s+system|communication\s+system|unmanned\s+aerial\s+vehicle|"
        r"armoured\s+vehicle|patrol\s+vessel|transport\s+aircraft|sonar\s+system)\b",
        re.IGNORECASE,
    ), 0.80),
)

ACRONYM_RE = re.compile(r"\b(?:[A-Z]{2,10}|[A-Z][a-z][A-Z]{1,8}|[A-Z]\d{1,2})\b")


def _split_sentences_with_offsets(text: str) -> list[tuple[str, int, int]]:
    results: list[tuple[str, int, int]] = []
    for match in SENTENCE_SPLIT_RE.finditer(text):
        raw = match.group()
        stripped = raw.strip()
        if not stripped:
            continue
        lead_ws = len(raw) - len(raw.lstrip())
        start = match.start() + lead_ws
        end = start + len(stripped)
        results.append((stripped, start, end))
    return results


def _make_entity_id(entity_type: str, normalized_text: str) -> str:
    digest = hashlib.sha1(f"{entity_type}:{normalized_text}".encode("utf-8")).hexdigest()[:10]
    slug = re.sub(r"[^a-z0-9]+", "_", normalized_text.casefold()).strip("_")[:24] or "unicode"
    return f"{entity_type.lower()}__{slug}__{digest}"


def _normalize_entity(text: str, entity_type: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if entity_type == "ACRONYM":
        return cleaned.upper() if cleaned.isupper() else cleaned
    return cleaned


def extract_entities(
    text: str,
    document_id: str,
    page_number: int,
    language: str | None = None,
    include_uncertain: bool = False,
) -> list[dict[str, Any]] | tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract structured entities with exact character offsets and sentence provenance."""
    if not text or not text.strip():
        return ([], []) if include_uncertain else []

    detected_lang = language or detect_language_and_script(text)["language"]
    entities: list[dict[str, Any]] = []
    uncertain: list[dict[str, Any]] = []
    seen_spans: set[tuple[int, int, str]] = set()

    for sentence, sent_start, _ in _split_sentences_with_offsets(text):
        if scope_exclusion_reason(sentence):
            continue

        for entity_type, pattern, confidence in ENTITY_PATTERNS:
            for match in pattern.finditer(sentence):
                extracted = match.group().strip()
                if not extracted:
                    continue
                abs_start = sent_start + match.start()
                abs_end = sent_start + match.end()
                span_key = (abs_start, abs_end, entity_type)
                if span_key in seen_spans:
                    continue
                seen_spans.add(span_key)
                norm = _normalize_entity(extracted, entity_type)
                entities.append({
                    "entity_id": _make_entity_id(entity_type, norm),
                    "text": extracted,
                    "normalized_text": norm,
                    "entity_type": entity_type,
                    "document_id": str(document_id),
                    "page_number": int(page_number),
                    "language": detected_lang,
                    "evidence_sentence": sentence,
                    "start_char": abs_start,
                    "end_char": abs_end,
                    "confidence": confidence,
                })

        for match in ACRONYM_RE.finditer(sentence):
            term = match.group().strip()
            if term.upper() in IGNORE_WORDS:
                continue
            abs_start = sent_start + match.start()
            abs_end = sent_start + match.end()
            span_key = (abs_start, abs_end, "ACRONYM")
            if span_key in seen_spans:
                continue
            seen_spans.add(span_key)
            is_known = term in TARGET_PROCUREMENT_ACRONYMS
            record = {
                "entity_id": _make_entity_id("ACRONYM", term),
                "text": term,
                "normalized_text": term,
                "entity_type": "ACRONYM",
                "document_id": str(document_id),
                "page_number": int(page_number),
                "language": detected_lang,
                "evidence_sentence": sentence,
                "start_char": abs_start,
                "end_char": abs_end,
                "confidence": 0.92 if is_known else 0.45,
            }
            if is_known:
                entities.append(record)
            else:
                uncertain.append({**record, "uncertainty_reason": "Unverified uppercase token"})

    entities.sort(key=lambda e: (e["start_char"], e["end_char"], e["entity_type"]))
    if include_uncertain:
        return entities, uncertain
    return entities
