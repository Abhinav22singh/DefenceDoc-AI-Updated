# DefenceDoc-AI-Updated — Phase 3 Integration Audit (Read-Only)

**Audit Date:** 2026-12-03  
**Project Path:** `D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated`  
**Audit Mode:** Read-only inspection (no source files or governance data modified).

---

## Summary Scorecard

| Area | Check | Status | Exact Reference |
|---|---|---|---|
| **A. Entity Extraction** | Public API, schema, offsets, provenance, Unicode | **PASS** | `src/extraction/entities.py` (`extract_entities`, `ENTITY_TYPES`) |
| **B. Relationship Extraction** | Explicit sentence cues, no co-occurrence edges, provenance | **PASS** | `src/extraction/relations.py` (`extract_relationships`, `RELATION_VOCABULARY`, `RELATION_RULES`) |
| **C. Knowledge Graph** | Graph CRUD, multi-evidence preservation, JSON/GraphML export | **PASS** | `src/knowledge_graph/graph_builder.py` (`create_graph`, `add_entities`, `add_relationships`, `export_graph_json`, `export_graphml`) |
| **C. Graph Export Trigger** | Automatic vs. explicit export | **EXPLICIT ONLY** | `export_graph_json()` / `export_graphml()` must be called explicitly |
| **D. Metadata & Governance** | Unapproved block + session upload isolation | **PASS** | `src/retrieval/metadata_store.py` (`MetadataStore.add_document`, `add_entities`, `index_approved_jsonl`, `ALLOWED_APPROVAL_STATUSES`) |
| **E. Workflow Integration** | Wired into `pdf_extractor.py`, `build_approved_dataset.py`, `demo/streamlit_app.py` | **NOT IMPLEMENTED (Standalone Modules)** | No call sites found in `src/preprocessing/` or `demo/` |

---

## Detailed Findings

### A. Entity Extraction (`src/extraction/entities.py`) — **PASS**
- **Public API**: `extract_entities(text, document_id, page_number, language=None, include_uncertain=False)` and `ENTITY_TYPES` (10 categories).
- **Schema**: Each entity dictionary contains `entity_id`, `text`, `normalized_text`, `entity_type`, `document_id`, `page_number`, `language`, `evidence_sentence`, `start_char`, `end_char`, and `confidence`.
- **Offsets & Provenance**: `_split_sentences_with_offsets()` computes exact character offsets (`text[start_char:end_char] == text`) and preserves the exact `evidence_sentence`. `scope_exclusion_reason()` skips prohibited sentences.
- **Unicode Preservation**: Preserves Indic/Unicode characters (`detect_language_and_script`, `।` sentence boundary, `₹` currency, Unicode `evidence_sentence`) without altering source text.

### B. Relationship Extraction (`src/extraction/relations.py`) — **PASS**
- **Explicit Textual Evidence**: `extract_relationships()` requires an explicit directional cue from `RELATION_RULES` between `subj["end_char"] <= obj["start_char"]` inside the same sentence, with `cue_text` present in `text[subj["end_char"]:obj["start_char"]]`.
- **Co-occurrence Rejection**: Mere co-occurrence without a matching predicate cue produces `0` relationships (verified in `tests/test_relations.py`).
- **Provenance**: Every relationship includes `subject`, `predicate`, `object`, `document_id`, `page_number`, `evidence_sentence`, and `confidence`. Long spans (`> 18` words) are routed to `uncertain` when `include_uncertain=True`.

### C. Knowledge Graph (`src/knowledge_graph/graph_builder.py`) — **PASS**
- **CRUD & Neighbors**: `create_graph()` returns `nx.MultiDiGraph()`; `add_entities()` merges node mentions into `mentions: list[dict]`; `add_relationships()` requires both `subject` and `object` nodes to exist (`subj != obj`) and non-empty `evidence_sentence`. `get_neighbors()` and `get_entity_details()` return full incoming/outgoing edges.
- **Multi-Evidence Preservation**: Edges are keyed by `(subject, object, predicate)` and append each unique `{document_id, page_number, evidence_sentence, confidence}` to `evidences: list[dict]` without overwriting prior evidence.
- **Exports**: `export_graph_json()` and `export_graphml()` (which serializes `mentions` and `evidences` to scalar JSON strings for GraphML compatibility) work deterministically. Exports are **not** triggered automatically; they run **only on explicit function calls**.

### D. Metadata & Governance (`src/retrieval/metadata_store.py`) — **PASS**
- **Approval Gate**: `ALLOWED_APPROVAL_STATUSES = {"APPROVED", "SESSION_UPLOAD"}`. `add_document()`, `add_page()`, `add_entities()`, and `index_approved_jsonl()` reject `PENDING_REVIEW`, `BLOCKED_PENDING_PERMISSION`, or unregistered documents.
- **Session Isolation**: Session uploads use `approval_status="SESSION_UPLOAD"` in SQLite only and are never written to `data/processed/approved_pages.jsonl`, `data/training/`, or `data/source_register.csv`.

### E. End-to-End Workflow Integration — **NOT IMPLEMENTED (Standalone Modules)**
- **Observed Call Sites**: A search across `src/` and `demo/` confirms that `extract_entities`, `extract_relationships`, `create_graph`, `export_graph_json`, `export_graphml`, and `MetadataStore.add_entities` are **only** called inside `src/extraction/relations.py` (`extract_entities`) and the `tests/` suite.
- **Gap**: `src/preprocessing/pdf_extractor.py`, `src/preprocessing/build_approved_dataset.py`, `demo/app.py`, and `demo/streamlit_app.py` do **not** yet invoke entity extraction, relationship extraction, or knowledge graph construction. Wiring them into a unified pipeline/UI belongs to Phase 4/5.

---

## Minimal Synthetic End-to-End Smoke Test (PowerShell)

Run this read-only in-memory/temp-directory smoke test without modifying project files:

```powershell
Set-Location D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated
.\.venv\Scripts\python.exe -c "import tempfile; from pathlib import Path; from src.extraction.entities import extract_entities; from src.extraction.relations import extract_relationships; from src.knowledge_graph.graph_builder import create_graph, add_entities, add_relationships, export_graph_json, export_graphml; from src.retrieval.metadata_store import MetadataStore; text = 'On 10 May 2025, Defence Acquisition Council approved AoN under DAP 2020 worth Rs. 250 crore.'; ents = extract_entities(text, 'syn_smoke', 1); rels = extract_relationships(text, 'syn_smoke', 1, entities=ents); g = create_graph(); add_entities(g, ents); add_relationships(g, rels); payload = export_graph_json(g); print('Entities:', len(ents), 'Relations:', len(rels), 'Graph nodes/edges:', payload['node_count'], payload['edge_count']); d = tempfile.TemporaryDirectory(); s = MetadataStore(Path(d.name) / 'smoke.sqlite3'); s.add_document('syn_smoke', 'Synthetic', 'Policy', 'en', 1, 'SESSION_UPLOAD'); s.add_page('syn_smoke', 1, text); print('Persisted entities:', s.add_entities(ents)); export_graphml(g, Path(d.name) / 'smoke.graphml'); print('GraphML exists:', (Path(d.name) / 'smoke.graphml').is_file()); d.cleanup()"
```
