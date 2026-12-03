"""Deterministic, evidence-linked document, entity, and relationship comparison."""

from __future__ import annotations

import difflib
import re
from collections import Counter
from typing import Any

from src.extraction.entities import _split_sentences_with_offsets, extract_entities
from src.extraction.relations import extract_relationships
from src.retrieval.metadata_store import ALLOWED_APPROVAL_STATUSES, MetadataStore

COMPARISON_CATEGORIES = ("ADDED", "REMOVED", "MODIFIED", "UNCHANGED", "UNCERTAIN")


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _sentence_similarity(a: str, b: str) -> float:
    na = _normalize_text(a).casefold()
    nb = _normalize_text(b).casefold()
    if na == nb:
        return 1.0
    if not na or not nb:
        return 0.0
    seq_ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    ta = set(na.split())
    tb = set(nb.split())
    jaccard = len(ta & tb) / max(1, len(ta | tb))
    return 0.65 * seq_ratio + 0.35 * jaccard


def _extract_page_sentences(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for page in sorted(pages, key=lambda p: int(p["page_number"])):
        p_num = int(page["page_number"])
        text = str(page.get("text") or page.get("original_text") or "")
        for sent, _, _ in _split_sentences_with_offsets(text):
            rows.append({
                "page_number": p_num,
                "text": sent,
                "normalized": _normalize_text(sent).casefold(),
            })
    return rows


def compare_pages(
    pages_a: list[dict[str, Any]],
    pages_b: list[dict[str, Any]],
    doc_a_id: str,
    doc_b_id: str,
) -> list[dict[str, Any]]:
    """Compare sentences across two page lists using deterministic matching."""
    sents_a = _extract_page_sentences(pages_a)
    sents_b = _extract_page_sentences(pages_b)

    matched_b: set[int] = set()
    results: list[dict[str, Any]] = []

    # Pass 1: exact normalized matches (including formatting-only differences)
    unmatched_a_indices: list[int] = []
    for idx_a, sa in enumerate(sents_a):
        found_exact = None
        for idx_b, sb in enumerate(sents_b):
            if idx_b in matched_b:
                continue
            if sa["normalized"] == sb["normalized"]:
                found_exact = idx_b
                break
        if found_exact is not None:
            matched_b.add(found_exact)
            sb = sents_b[found_exact]
            results.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "page_a": sa["page_number"],
                "page_b": sb["page_number"],
                "evidence_a": sa["text"],
                "evidence_b": sb["text"],
                "category": "UNCHANGED",
                "formatting_only_diff": sa["text"] != sb["text"],
                "similarity": 1.0,
                "method": "exact_normalized_sentence",
            })
        else:
            unmatched_a_indices.append(idx_a)

    # Pass 2: best deterministic similarity match for modified vs. uncertain vs. removed
    for idx_a in unmatched_a_indices:
        sa = sents_a[idx_a]
        best_idx = None
        best_sim = 0.0
        for idx_b, sb in enumerate(sents_b):
            if idx_b in matched_b:
                continue
            sim = _sentence_similarity(sa["text"], sb["text"])
            if sim > best_sim:
                best_sim = sim
                best_idx = idx_b

        if best_idx is not None and best_sim >= 0.65:
            matched_b.add(best_idx)
            sb = sents_b[best_idx]
            results.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "page_a": sa["page_number"],
                "page_b": sb["page_number"],
                "evidence_a": sa["text"],
                "evidence_b": sb["text"],
                "category": "MODIFIED",
                "formatting_only_diff": False,
                "similarity": round(best_sim, 4),
                "method": "sequence_and_token_similarity",
            })
        elif best_idx is not None and best_sim >= 0.40:
            matched_b.add(best_idx)
            sb = sents_b[best_idx]
            results.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "page_a": sa["page_number"],
                "page_b": sb["page_number"],
                "evidence_a": sa["text"],
                "evidence_b": sb["text"],
                "category": "UNCERTAIN",
                "formatting_only_diff": False,
                "similarity": round(best_sim, 4),
                "method": "borderline_similarity_review_required",
            })
        else:
            results.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "page_a": sa["page_number"],
                "page_b": "unknown",
                "evidence_a": sa["text"],
                "evidence_b": "",
                "category": "REMOVED",
                "formatting_only_diff": False,
                "similarity": 0.0,
                "method": "exact_and_similarity_no_match",
            })

    # Pass 3: remaining sentences in B are ADDED
    for idx_b, sb in enumerate(sents_b):
        if idx_b not in matched_b:
            results.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "page_a": "unknown",
                "page_b": sb["page_number"],
                "evidence_a": "",
                "evidence_b": sb["text"],
                "category": "ADDED",
                "formatting_only_diff": False,
                "similarity": 0.0,
                "method": "exact_and_similarity_no_match",
            })

    return results


def compare_entities(
    entities_a: list[dict[str, Any]],
    entities_b: list[dict[str, Any]],
    doc_a_id: str,
    doc_b_id: str,
) -> list[dict[str, Any]]:
    """Compare extracted entities by exact (entity_type, normalized_text) key."""
    def _group(entities: list[dict[str, Any]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for ent in entities:
            key = (
                str(ent["entity_type"]),
                _normalize_text(str(ent.get("normalized_text") or ent["text"])).casefold(),
            )
            grouped.setdefault(key, []).append(ent)
        return grouped

    map_a = _group(entities_a)
    map_b = _group(entities_b)
    all_keys = sorted(set(map_a) | set(map_b))

    diffs: list[dict[str, Any]] = []
    for key in all_keys:
        in_a = map_a.get(key, [])
        in_b = map_b.get(key, [])
        if in_a and in_b:
            ea, eb = in_a[0], in_b[0]
            diffs.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "entity_type": key[0],
                "entity_text": eb["text"],
                "page_a": ea.get("page_number", "unknown"),
                "page_b": eb.get("page_number", "unknown"),
                "evidence_a": ea.get("evidence_sentence", ""),
                "evidence_b": eb.get("evidence_sentence", ""),
                "category": "UNCHANGED",
                "method": "exact_normalized_entity_key",
            })
        elif in_b:
            eb = in_b[0]
            diffs.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "entity_type": key[0],
                "entity_text": eb["text"],
                "page_a": "unknown",
                "page_b": eb.get("page_number", "unknown"),
                "evidence_a": "",
                "evidence_b": eb.get("evidence_sentence", ""),
                "category": "ADDED",
                "method": "exact_normalized_entity_key",
            })
        else:
            ea = in_a[0]
            diffs.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "entity_type": key[0],
                "entity_text": ea["text"],
                "page_a": ea.get("page_number", "unknown"),
                "page_b": "unknown",
                "evidence_a": ea.get("evidence_sentence", ""),
                "evidence_b": "",
                "category": "REMOVED",
                "method": "exact_normalized_entity_key",
            })
    return diffs


def compare_relationships(
    relations_a: list[dict[str, Any]],
    relations_b: list[dict[str, Any]],
    doc_a_id: str,
    doc_b_id: str,
) -> list[dict[str, Any]]:
    """Compare grounded relationships by exact (subject, predicate, object) triple."""
    def _group(rels: list[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
        grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
        for rel in rels:
            key = (str(rel["subject"]), str(rel["predicate"]), str(rel["object"]))
            grouped.setdefault(key, rel)
        return grouped

    map_a = _group(relations_a)
    map_b = _group(relations_b)
    all_keys = sorted(set(map_a) | set(map_b))

    diffs: list[dict[str, Any]] = []
    for key in all_keys:
        ra = map_a.get(key)
        rb = map_b.get(key)
        if ra and rb:
            diffs.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "subject": key[0],
                "predicate": key[1],
                "object": key[2],
                "page_a": ra.get("page_number", "unknown"),
                "page_b": rb.get("page_number", "unknown"),
                "evidence_a": ra.get("evidence_sentence", ""),
                "evidence_b": rb.get("evidence_sentence", ""),
                "category": "UNCHANGED",
                "method": "exact_triple_match",
            })
        elif rb:
            diffs.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "subject": key[0],
                "predicate": key[1],
                "object": key[2],
                "page_a": "unknown",
                "page_b": rb.get("page_number", "unknown"),
                "evidence_a": "",
                "evidence_b": rb.get("evidence_sentence", ""),
                "category": "ADDED",
                "method": "exact_triple_match",
            })
        else:
            diffs.append({
                "doc_a_id": doc_a_id,
                "doc_b_id": doc_b_id,
                "subject": key[0],
                "predicate": key[1],
                "object": key[2],
                "page_a": ra.get("page_number", "unknown"),
                "page_b": "unknown",
                "evidence_a": ra.get("evidence_sentence", ""),
                "evidence_b": "",
                "category": "REMOVED",
                "method": "exact_triple_match",
            })
    return diffs


def generate_comparison_summary(comparison_result: dict[str, Any]) -> dict[str, Any]:
    """Summarize deterministic sentence, entity, and relationship comparison counts."""
    sent_counts = Counter(item["category"] for item in comparison_result.get("sentence_diffs", []))
    ent_counts = Counter(item["category"] for item in comparison_result.get("entity_diffs", []))
    rel_counts = Counter(item["category"] for item in comparison_result.get("relationship_diffs", []))

    return {
        "doc_a_id": comparison_result.get("doc_a_id"),
        "doc_b_id": comparison_result.get("doc_b_id"),
        "sentence_counts": {cat: sent_counts.get(cat, 0) for cat in COMPARISON_CATEGORIES},
        "entity_counts": {cat: ent_counts.get(cat, 0) for cat in COMPARISON_CATEGORIES},
        "relationship_counts": {cat: rel_counts.get(cat, 0) for cat in COMPARISON_CATEGORIES},
        "has_changes": any(
            sent_counts.get(c, 0) > 0 or ent_counts.get(c, 0) > 0 or rel_counts.get(c, 0) > 0
            for c in ("ADDED", "REMOVED", "MODIFIED", "UNCERTAIN")
        ),
    }


def _load_eligible_pages_from_store(store: MetadataStore, doc_id: str) -> list[dict[str, Any]]:
    meta = store.get_document_metadata(doc_id)
    if meta is None:
        raise ValueError(f"Document {doc_id!r} is unknown or unregistered in metadata store.")
    status = str(meta.get("approval_status", "")).strip().upper()
    if status not in ALLOWED_APPROVAL_STATUSES:
        raise ValueError(f"Document {doc_id!r} rejected by governance gate: status={status!r}")
    with store._connect() as conn:
        rows = conn.execute(
            """
            SELECT document_id, page_number, original_text AS text, language, script, section_title
            FROM document_pages
            WHERE document_id = ?
            ORDER BY page_number
            """,
            (doc_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def compare_documents(
    doc_a_id: str,
    doc_b_id: str,
    store: MetadataStore | None = None,
    pages_a: list[dict[str, Any]] | None = None,
    pages_b: list[dict[str, Any]] | None = None,
    approval_status_a: str | None = None,
    approval_status_b: str | None = None,
) -> dict[str, Any]:
    """Compare two governance-eligible documents across sentences, entities, and relationships."""
    if store is not None and pages_a is None and pages_b is None:
        pages_a = _load_eligible_pages_from_store(store, doc_a_id)
        pages_b = _load_eligible_pages_from_store(store, doc_b_id)
    else:
        for did, st in ((doc_a_id, approval_status_a), (doc_b_id, approval_status_b)):
            norm_st = (st or "").strip().upper()
            if norm_st not in ALLOWED_APPROVAL_STATUSES:
                raise ValueError(f"Document {did!r} rejected by governance gate: status={norm_st!r}")
        pages_a = pages_a or []
        pages_b = pages_b or []

    sentence_diffs = compare_pages(pages_a, pages_b, doc_a_id, doc_b_id)

    entities_a: list[dict[str, Any]] = []
    relations_a: list[dict[str, Any]] = []
    for page in pages_a:
        p_num = int(page["page_number"])
        text = str(page.get("text") or page.get("original_text") or "")
        ents = extract_entities(text, document_id=doc_a_id, page_number=p_num)
        entities_a.extend(ents)
        relations_a.extend(extract_relationships(text, document_id=doc_a_id, page_number=p_num, entities=ents))

    entities_b: list[dict[str, Any]] = []
    relations_b: list[dict[str, Any]] = []
    for page in pages_b:
        p_num = int(page["page_number"])
        text = str(page.get("text") or page.get("original_text") or "")
        ents = extract_entities(text, document_id=doc_b_id, page_number=p_num)
        entities_b.extend(ents)
        relations_b.extend(extract_relationships(text, document_id=doc_b_id, page_number=p_num, entities=ents))

    entity_diffs = compare_entities(entities_a, entities_b, doc_a_id, doc_b_id)
    relationship_diffs = compare_relationships(relations_a, relations_b, doc_a_id, doc_b_id)

    result = {
        "doc_a_id": doc_a_id,
        "doc_b_id": doc_b_id,
        "sentence_diffs": sentence_diffs,
        "entity_diffs": entity_diffs,
        "relationship_diffs": relationship_diffs,
    }
    result["summary"] = generate_comparison_summary(result)
    return result
