"""Offline document, entity, relationship, language, and comparison analytics."""

from src.analytics.document_analytics import (
    get_comparison_statistics,
    get_document_statistics,
    get_entity_statistics,
    get_language_distribution,
    get_relationship_statistics,
)

__all__ = [
    "get_comparison_statistics",
    "get_document_statistics",
    "get_entity_statistics",
    "get_language_distribution",
    "get_relationship_statistics",
]
