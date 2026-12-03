"""Unified offline document-processing pipeline with strict governance and atomic persistence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import networkx as nx

from src.analytics.document_analytics import (
    get_comparison_statistics,
    get_document_statistics,
    get_entity_statistics,
    get_language_distribution,
    get_relationship_statistics,
)
from src.comparison.document_comparator import compare_documents
from src.extraction.entities import extract_entities
from src.extraction.relations import extract_relationships
from src.knowledge_graph.graph_builder import (
    add_entities,
    add_relationships,
    create_graph,
    export_graph_json,
    export_graphml,
    get_entity_details,
    get_neighbors,
)
from src.multilingual.lang_detect import detect_language_and_script
from src.multilingual.multilingual_text import normalize_unicode_text
from src.preprocessing.pdf_extractor import extract_pdf_pages
from src.retrieval.metadata_store import ALLOWED_APPROVAL_STATUSES, DEFAULT_DB_PATH, MetadataStore
from src.scope import scope_exclusion_reason


class DocumentIntelligencePipeline:
    """Connects governance, multilingual detection, NER, relations, KG, and SQLite persistence."""

    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        graph: nx.MultiDiGraph | None = None,
        use_fts5: bool | None = None,
    ):
        self.store = MetadataStore(db_path=db_path, use_fts5=use_fts5)
        self.graph: nx.MultiDiGraph = graph if graph is not None else create_graph()

    @staticmethod
    def _validate_governance(approval_status: str, is_session_upload: bool) -> str:
        status = (approval_status or "").strip().upper()
        if status not in ALLOWED_APPROVAL_STATUSES:
            raise ValueError(
                f"Document rejected by governance gate: approval_status={status!r}. "
                f"Only {sorted(ALLOWED_APPROVAL_STATUSES)} are permitted."
            )
        if is_session_upload and status != "SESSION_UPLOAD":
            raise ValueError(
                "Session uploads cannot be assigned APPROVED corpus status; use SESSION_UPLOAD."
            )
        return status

    def process_document(
        self,
        document_id: str,
        pages: list[dict[str, Any]],
        document_metadata: dict[str, Any] | None = None,
        language: str | None = None,
        approval_status: str = "SESSION_UPLOAD",
        is_session_upload: bool = True,
        persist: bool = True,
    ) -> dict[str, Any]:
        """Run the full Phase 1-3 pipeline on a document's pages with atomic persistence."""
        status = self._validate_governance(approval_status, is_session_upload)
        meta = document_metadata or {}
        source_name = str(meta.get("source_name") or document_id)
        document_type = str(meta.get("document_type") or ("Session Upload" if is_session_upload else "Policy Document"))

        processed_pages: list[dict[str, Any]] = []
        skipped_empty_pages: list[int] = []
        scope_blocked_pages: list[dict[str, Any]] = []
        all_entities: list[dict[str, Any]] = []
        all_uncertain_entities: list[dict[str, Any]] = []
        all_relations: list[dict[str, Any]] = []
        all_uncertain_relations: list[dict[str, Any]] = []

        for page in pages:
            page_num = int(page["page_number"])
            raw_text = str(page.get("text", ""))
            cleaned = normalize_unicode_text(raw_text)
            if not cleaned:
                skipped_empty_pages.append(page_num)
                continue

            scope_flag = scope_exclusion_reason(cleaned)
            if scope_flag:
                scope_blocked_pages.append({"page_number": page_num, "reason": scope_flag})
                continue

            lang_info = detect_language_and_script(cleaned)
            page_lang = language or lang_info["language"]
            page_script = lang_info["script"]

            ents, unc_ents = extract_entities(
                cleaned,
                document_id=document_id,
                page_number=page_num,
                language=page_lang,
                include_uncertain=True,
            )
            rels, unc_rels = extract_relationships(
                cleaned,
                document_id=document_id,
                page_number=page_num,
                entities=ents,
                include_uncertain=True,
            )

            processed_pages.append({
                "document_id": document_id,
                "page_number": page_num,
                "text": cleaned,
                "language": page_lang,
                "script": page_script,
                "is_mixed": lang_info["is_mixed"],
                "section_title": str(page.get("section_title", "")),
            })
            all_entities.extend(ents)
            all_uncertain_entities.extend(unc_ents)
            all_relations.extend(rels)
            all_uncertain_relations.extend(unc_rels)

        doc_language = language or (
            processed_pages[0]["language"] if processed_pages else "unknown"
        )
        doc_script = processed_pages[0]["script"] if processed_pages else "Unknown"

        persisted_counts = {"pages_persisted": 0, "entities_persisted": 0}
        if persist and processed_pages:
            persisted_counts = self.store.persist_document_bundle(
                document_id=document_id,
                source_name=source_name,
                document_type=document_type,
                language=doc_language,
                approval_status=status,
                pages=processed_pages,
                entities=all_entities,
            )

        # Update knowledge graph only after persistence succeeds
        nodes_added = add_entities(self.graph, all_entities)
        edges_added = add_relationships(self.graph, all_relations)

        return {
            "document_id": document_id,
            "source_name": source_name,
            "document_type": document_type,
            "approval_status": status,
            "is_session_upload": is_session_upload,
            "language": doc_language,
            "script": doc_script,
            "processed_page_count": len(processed_pages),
            "skipped_empty_pages": skipped_empty_pages,
            "scope_blocked_pages": scope_blocked_pages,
            "entities": all_entities,
            "uncertain_entities": all_uncertain_entities,
            "relationships": all_relations,
            "uncertain_relationships": all_uncertain_relations,
            "persisted": persisted_counts,
            "graph_summary": {
                "nodes_added": nodes_added,
                "edges_added": edges_added,
                "total_nodes": self.graph.number_of_nodes(),
                "total_edges": self.graph.number_of_edges(),
            },
        }

    def process_page(
        self,
        document_id: str,
        page_number: int,
        text: str,
        document_metadata: dict[str, Any] | None = None,
        language: str | None = None,
        approval_status: str = "SESSION_UPLOAD",
        is_session_upload: bool = True,
        persist: bool = True,
    ) -> dict[str, Any]:
        """Convenience wrapper for processing a single page."""
        return self.process_document(
            document_id=document_id,
            pages=[{"page_number": page_number, "text": text}],
            document_metadata=document_metadata,
            language=language,
            approval_status=approval_status,
            is_session_upload=is_session_upload,
            persist=persist,
        )

    def process_pdf_bytes(
        self,
        pdf_bytes: bytes,
        document_id: str,
        document_metadata: dict[str, Any] | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        """Safe UI integration helper for in-memory session PDF uploads (never promoted to APPROVED)."""
        extracted = extract_pdf_pages(pdf_bytes, document_id=document_id)
        result = self.process_document(
            document_id=extracted["document_id"],
            pages=extracted["pages"],
            document_metadata=document_metadata,
            approval_status="SESSION_UPLOAD",
            is_session_upload=True,
            persist=persist,
        )
        result["extraction_errors"] = extracted["errors"]
        result["extraction_empty_pages"] = extracted["empty_pages"]
        result["likely_scanned"] = extracted["likely_scanned"]
        return result

    def query_entity(self, entity_id: str) -> dict[str, Any] | None:
        return get_entity_details(self.graph, entity_id)

    def get_entity_neighbors(self, entity_id: str) -> dict[str, list[dict[str, Any]]]:
        return get_neighbors(self.graph, entity_id)

    def export_graph_json(self, output_path: Path | str | None = None) -> dict[str, Any]:
        return export_graph_json(self.graph, output_path=output_path)

    def export_graphml(self, output_path: Path | str) -> Path:
        return export_graphml(self.graph, output_path)

    def compare_indexed_documents(self, doc_a_id: str, doc_b_id: str) -> dict[str, Any]:
        """Compare two governance-eligible documents already indexed in MetadataStore."""
        return compare_documents(doc_a_id=doc_a_id, doc_b_id=doc_b_id, store=self.store)

    def get_analytics(self, comparison_result: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return live document, entity, relationship, language, and comparison analytics."""
        return {
            "documents": get_document_statistics(self.store),
            "entities": get_entity_statistics(self.store),
            "relationships": get_relationship_statistics(graph=self.graph),
            "languages": get_language_distribution(self.store),
            "comparison": get_comparison_statistics(comparison_result),
        }
