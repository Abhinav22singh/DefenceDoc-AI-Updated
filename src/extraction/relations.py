"""Evidence-grounded relationship extraction using explicit directional sentence cues."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from src.extraction.entities import extract_entities
from src.scope import scope_exclusion_reason

RELATION_VOCABULARY = (
    "ANNOUNCED",
    "APPROVED",
    "ISSUED",
    "PURCHASED",
    "ALLOCATED",
    "ASSOCIATED_WITH",
    "HAS_DEADLINE",
    "HAS_AMOUNT",
    "PART_OF",
    "REFERENCED_IN",
)

# Each rule: (predicate, compiled_cue_regex, allowed_subject_types, allowed_object_types, confidence)
RELATION_RULES: tuple[tuple[str, re.Pattern[str], set[str], set[str], float], ...] = (
    (
        "APPROVED",
        re.compile(r"\b(?:approved|accorded|granted|cleared|sanctioned)\b", re.IGNORECASE),
        {"ORGANIZATION", "PERSON_OR_ROLE"},
        {"ACRONYM", "POLICY_OR_DOCUMENT", "PROCUREMENT_CATEGORY", "EQUIPMENT_OR_SYSTEM"},
        0.90,
    ),
    (
        "ISSUED",
        re.compile(r"\b(?:issued|released|published|floated)\b", re.IGNORECASE),
        {"ORGANIZATION", "PERSON_OR_ROLE"},
        {"ACRONYM", "POLICY_OR_DOCUMENT", "PROCUREMENT_CATEGORY"},
        0.88,
    ),
    (
        "ANNOUNCED",
        re.compile(r"\b(?:announced|declared|notified)\b", re.IGNORECASE),
        {"ORGANIZATION", "PERSON_OR_ROLE"},
        {"POLICY_OR_DOCUMENT", "PROCUREMENT_CATEGORY", "ACRONYM", "AMOUNT"},
        0.86,
    ),
    (
        "PURCHASED",
        re.compile(r"\b(?:purchased|procured|acquired)\b", re.IGNORECASE),
        {"ORGANIZATION", "PERSON_OR_ROLE"},
        {"EQUIPMENT_OR_SYSTEM", "PROCUREMENT_CATEGORY"},
        0.85,
    ),
    (
        "ALLOCATED",
        re.compile(r"\b(?:allocated|earmarked|sanctioned)\b", re.IGNORECASE),
        {"ORGANIZATION", "PERSON_OR_ROLE", "POLICY_OR_DOCUMENT"},
        {"AMOUNT", "CURRENCY"},
        0.88,
    ),
    (
        "HAS_AMOUNT",
        re.compile(r"\b(?:worth|valued\s+at|amounting\s+to|costing|budget\s+of)\b", re.IGNORECASE),
        {"ACRONYM", "POLICY_OR_DOCUMENT", "PROCUREMENT_CATEGORY", "EQUIPMENT_OR_SYSTEM"},
        {"AMOUNT"},
        0.85,
    ),
    (
        "HAS_DEADLINE",
        re.compile(r"\b(?:deadline\s+(?:of|is)|due\s+by|before|within|until)\b", re.IGNORECASE),
        {"ACRONYM", "POLICY_OR_DOCUMENT", "PROCUREMENT_CATEGORY"},
        {"DATE"},
        0.84,
    ),
    (
        "PART_OF",
        re.compile(r"\b(?:part\s+of|under\s+the|within\s+the)\b", re.IGNORECASE),
        {"ACRONYM", "PROCUREMENT_CATEGORY", "ORGANIZATION"},
        {"POLICY_OR_DOCUMENT", "ORGANIZATION"},
        0.82,
    ),
    (
        "REFERENCED_IN",
        re.compile(r"\b(?:referenced\s+in|defined\s+in|outlined\s+in|specified\s+in)\b", re.IGNORECASE),
        {"ACRONYM", "PROCUREMENT_CATEGORY", "EQUIPMENT_OR_SYSTEM", "AMOUNT"},
        {"POLICY_OR_DOCUMENT"},
        0.86,
    ),
    (
        "ASSOCIATED_WITH",
        re.compile(r"\b(?:associated\s+with|linked\s+to|in\s+coordination\s+with)\b", re.IGNORECASE),
        {"ORGANIZATION", "PERSON_OR_ROLE", "ACRONYM", "PROCUREMENT_CATEGORY"},
        {"ORGANIZATION", "PERSON_OR_ROLE", "ACRONYM", "PROCUREMENT_CATEGORY", "LOCATION"},
        0.78,
    ),
)


def extract_relationships(
    text: str,
    document_id: str,
    page_number: int,
    entities: list[dict[str, Any]] | None = None,
    include_uncertain: bool = False,
) -> list[dict[str, Any]] | tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract directional, sentence-grounded triples without co-occurrence guessing."""
    if not text or not text.strip():
        return ([], []) if include_uncertain else []

    if entities is None:
        entities = extract_entities(text, document_id=document_id, page_number=page_number)

    by_sentence: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ent in entities:
        by_sentence[ent["evidence_sentence"]].append(ent)

    relations: list[dict[str, Any]] = []
    uncertain: list[dict[str, Any]] = []
    seen_triples: set[tuple[str, str, str, str]] = set()

    for sentence, sent_entities in by_sentence.items():
        if scope_exclusion_reason(sentence) or len(sent_entities) < 2:
            continue

        ordered = sorted(sent_entities, key=lambda e: (e["start_char"], e["end_char"]))
        for predicate, cue_re, subj_types, obj_types, confidence in RELATION_RULES:
            for cue_match in cue_re.finditer(sentence):
                cue_text = cue_match.group()
                # Locate the closest preceding subject and closest following object in the same sentence
                subjects = [
                    e for e in ordered
                    if e["entity_type"] in subj_types
                    and sentence.find(e["text"]) != -1
                ]
                objects = [
                    e for e in ordered
                    if e["entity_type"] in obj_types
                    and sentence.find(e["text"]) != -1
                ]
                for subj in subjects:
                    for obj in objects:
                        if subj["entity_id"] == obj["entity_id"]:
                            continue
                        if not (subj["end_char"] <= obj["start_char"]):
                            continue
                        between = text[subj["end_char"] : obj["start_char"]]
                        if cue_text.casefold() not in between.casefold():
                            continue

                        triple_key = (subj["entity_id"], predicate, obj["entity_id"], sentence)
                        if triple_key in seen_triples:
                            continue
                        seen_triples.add(triple_key)

                        record = {
                            "subject": subj["entity_id"],
                            "predicate": predicate,
                            "object": obj["entity_id"],
                            "document_id": str(document_id),
                            "page_number": int(page_number),
                            "evidence_sentence": sentence,
                            "confidence": confidence,
                        }
                        if len(between.split()) <= 18:
                            relations.append(record)
                        else:
                            uncertain.append({
                                **record,
                                "confidence": round(confidence * 0.7, 4),
                                "uncertainty_reason": "Long span between subject and object",
                            })

    if include_uncertain:
        return relations, uncertain
    return relations
