"""Compute real, chart-ready analytics from indexed SQLite records and comparison results."""

from __future__ import annotations

from collections import Counter
from typing import Any

import networkx as nx

from src.comparison.document_comparator import COMPARISON_CATEGORIES
from src.retrieval.metadata_store import ALLOWED_APPROVAL_STATUSES, MetadataStore


def get_document_statistics(store: MetadataStore) -> dict[str, Any]:
    """Return document and page counts from eligible records in MetadataStore."""
    with store._connect() as conn:
        docs = [dict(r) for r in conn.execute("SELECT * FROM documents").fetchall()]
        eligible_docs = [
            d for d in docs
            if str(d.get("approval_status", "")).upper() in ALLOWED_APPROVAL_STATUSES
        ]
        page_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.document_id, p.page_number, p.original_text
                FROM document_pages p
                JOIN documents d ON p.document_id = d.document_id
                WHERE d.approval_status IN ('APPROVED', 'SESSION_UPLOAD')
                """
            ).fetchall()
        ]
    total_words = sum(len(str(p.get("original_text", "")).split()) for p in page_rows)
    by_status = Counter(str(d.get("approval_status", "UNKNOWN")) for d in eligible_docs)
    by_type = Counter(str(d.get("document_type", "Unknown")) for d in eligible_docs)
    return {
        "total_documents": len(eligible_docs),
        "total_pages": len(page_rows),
        "total_words": total_words,
        "avg_words_per_page": round(total_words / len(page_rows), 2) if page_rows else 0.0,
        "by_approval_status": dict(by_status),
        "by_document_type": dict(by_type),
    }


def get_entity_statistics(store: MetadataStore, document_id: str | None = None) -> dict[str, Any]:
    """Return entity type and top-entity frequency statistics from MetadataStore."""
    entities = store.get_entities(document_id=document_id)
    by_type = Counter(str(e.get("entity_type", "UNKNOWN")) for e in entities)
    top_entities = Counter(str(e.get("normalized_text") or e.get("entity_text", "")) for e in entities).most_common(10)
    return {
        "total_entities": len(entities),
        "unique_entities": len({(e.get("entity_type"), e.get("normalized_text")) for e in entities}),
        "by_entity_type": dict(by_type),
        "top_entities": [{"text": k, "count": v} for k, v in top_entities],
    }


def get_relationship_statistics(
    relations: list[dict[str, Any]] | None = None,
    graph: nx.MultiDiGraph | None = None,
) -> dict[str, Any]:
    """Return predicate distribution from extracted relationships or a NetworkX graph."""
    by_predicate: Counter[str] = Counter()
    total = 0
    if graph is not None:
        for _, _, key, data in graph.edges(keys=True, data=True):
            ev_count = len(data.get("evidences", [])) or 1
            by_predicate[str(key)] += ev_count
            total += ev_count
    elif relations is not None:
        for rel in relations:
            by_predicate[str(rel.get("predicate", "UNKNOWN"))] += 1
            total += 1
    return {
        "total_relationships": total,
        "by_predicate": dict(by_predicate),
    }


def get_language_distribution(store: MetadataStore) -> dict[str, Any]:
    """Return page language and script counts across eligible indexed pages."""
    with store._connect() as conn:
        rows = conn.execute(
            """
            SELECT p.language, p.script
            FROM document_pages p
            JOIN documents d ON p.document_id = d.document_id
            WHERE d.approval_status IN ('APPROVED', 'SESSION_UPLOAD')
            """
        ).fetchall()
    by_lang = Counter(str(r["language"]) for r in rows)
    by_script = Counter(str(r["script"]) for r in rows)
    return {
        "total_pages": len(rows),
        "by_language": dict(by_lang),
        "by_script": dict(by_script),
    }


def get_comparison_statistics(comparison_result: dict[str, Any] | None) -> dict[str, Any]:
    """Return chart-ready comparison counts from a compare_documents() output."""
    if not comparison_result:
        empty = {cat: 0 for cat in COMPARISON_CATEGORIES}
        return {
            "sentence_counts": dict(empty),
            "entity_counts": dict(empty),
            "relationship_counts": dict(empty),
            "formatting_only_changes": 0,
        }
    summary = comparison_result.get("summary", {})
    fmt_only = sum(
        1 for item in comparison_result.get("sentence_diffs", [])
        if item.get("formatting_only_diff")
    )
    return {
        "sentence_counts": dict(summary.get("sentence_counts", {})),
        "entity_counts": dict(summary.get("entity_counts", {})),
        "relationship_counts": dict(summary.get("relationship_counts", {})),
        "formatting_only_changes": fmt_only,
    }
