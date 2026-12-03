# DefenceDoc-AI-Updated — Phase 3.5 Report (Unified Document Intelligence Pipeline)

**Date:** 2026-12-03  
**Project Path:** `D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated`

---

## 1. Architecture & Processing Sequence

Implemented `src/pipeline/document_pipeline.py` (`DocumentIntelligencePipeline`) and `src/pipeline/__init__.py`, connecting Phases 1, 2, and 3 in a single deterministic sequence:

`Document/page input` → `Approval & scope validation` → `Unicode normalization & multilingual detection` → `Entity extraction` → `Evidence-grounded relationship extraction` → `Atomic SQLite metadata persistence` → `Knowledge graph construction` → `Structured result`

---

## 2. Public API (`DocumentIntelligencePipeline`)

- `process_document(document_id, pages, document_metadata=None, language=None, approval_status="SESSION_UPLOAD", is_session_upload=True, persist=True)`
- `process_page(document_id, page_number, text, ...)`
- `process_pdf_bytes(pdf_bytes, document_id, document_metadata=None, persist=True)` *(safe UI integration helper; always enforces `SESSION_UPLOAD`)*
- `query_entity(entity_id)` and `get_entity_neighbors(entity_id)`
- `export_graph_json(output_path=None)` and `export_graphml(output_path)` *(explicit calls only; never auto-writes to approved data directories)*

---

## 3. Governance, Error Handling & Limitations

- **Governance**: Rejects `PENDING_REVIEW`, `BLOCKED_PENDING_PERMISSION`, `REJECTED`, or any attempt to pass `is_session_upload=True` with `approval_status="APPROVED"`. Never modifies `data/source_register.csv` or reads `review_candidates.csv`.
- **Atomic Persistence & Rollback**: `MetadataStore.persist_document_bundle()` persists document, pages, FTS5 rows, and extracted entities in one SQLite transaction. Any error rolls back the entire transaction and skips graph mutation so no partial state remains. Re-processing the same `document_id` replaces prior pages/entities cleanly.
- **Limitations**: Synthetic tests validate pipeline wiring, governance, and rollback only; they do not represent real-world extraction accuracy or trained SLM performance.

---

## 4. Regression Test Results

- `.\.venv\Scripts\python.exe -m pytest -v`: **56 / 56 PASSED** (`29` baseline + `10` Phase 2 multilingual + `5` Phase 2 metadata + `7` Phase 3 NER/relations/KG + `5` Phase 3.5 pipeline tests)
- `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`: **56 / 56 PASSED**
