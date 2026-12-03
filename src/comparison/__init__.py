"""Offline evidence-linked document, entity, and relationship comparison."""

from src.comparison.document_comparator import (
    COMPARISON_CATEGORIES,
    compare_documents,
    compare_entities,
    compare_pages,
    compare_relationships,
    generate_comparison_summary,
)

__all__ = [
    "COMPARISON_CATEGORIES",
    "compare_documents",
    "compare_entities",
    "compare_pages",
    "compare_relationships",
    "generate_comparison_summary",
]
