# DefenceDoc-AI-Updated — Phase 4 Report (Comparison & Analytics)

**Date:** 2026-12-03  
**Project Path:** `D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated`

---

## 1. Architecture & Public APIs

- **Comparison Engine (`src/comparison/document_comparator.py`, `src/comparison/__init__.py`)**:
  - `compare_documents(doc_a_id, doc_b_id, store=None, pages_a=None, pages_b=None, approval_status_a=None, approval_status_b=None)`
  - `compare_pages(pages_a, pages_b, doc_a_id, doc_b_id)`
  - `compare_entities(entities_a, entities_b, doc_a_id, doc_b_id)`
  - `compare_relationships(relations_a, relations_b, doc_a_id, doc_b_id)`
  - `generate_comparison_summary(comparison_result)`
- **Analytics Engine (`src/analytics/document_analytics.py`, `src/analytics/__init__.py`)**:
  - `get_document_statistics(store)`
  - `get_entity_statistics(store, document_id=None)`
  - `get_relationship_statistics(relations=None, graph=None)`
  - `get_language_distribution(store)`
  - `get_comparison_statistics(comparison_result)`
- **Pipeline Integration (`src/pipeline/document_pipeline.py`)**:
  - Added `DocumentIntelligencePipeline.compare_indexed_documents(doc_a_id, doc_b_id)` and `DocumentIntelligencePipeline.get_analytics(comparison_result=None)`.

---

## 2. Deterministic Comparison Algorithms & Evidence Schema

- **Categories**: `ADDED`, `REMOVED`, `MODIFIED`, `UNCHANGED`, `UNCERTAIN`.
- **Sentences**: Exact normalized whitespace match → `UNCHANGED` (preserving `formatting_only_diff` boolean); combined `difflib.SequenceMatcher` + token Jaccard similarity `>= 0.65` → `MODIFIED`; `0.40 <= sim < 0.65` → `UNCERTAIN`; unmatched → `REMOVED` / `ADDED`.
- **Entities & Relationships**: Matched strictly by `(entity_type, normalized_text.casefold())` and `(subject, predicate, object)` — never equating entities merely because names look similar.
- **Evidence Schema**: Every diff item preserves `doc_a_id`, `doc_b_id`, `page_a` (or `"unknown"`), `page_b` (or `"unknown"`), `evidence_a`, `evidence_b`, `category`, and `method`.

---

## 3. Governance & Limitations

- **Governance**: `compare_documents()` rejects `PENDING_REVIEW`, `BLOCKED_PENDING_PERMISSION`, `REJECTED`, or unregistered documents. `source_register.csv` and `review_candidates.csv` are never modified or read as approved data.
- **Limitations**: Similarity thresholds (`0.65` / `0.40`) are deterministic heuristics, not semantic paraphrase models; synthetic tests verify logic and governance, not real-world policy accuracy; Streamlit dashboard UI integration is deferred to Phase 5.

---

## 4. Regression Test Results

- `.\.venv\Scripts\python.exe -m pytest -v`: **61 / 61 PASSED** (`56` prior + `4` comparison + `1` analytics)
- `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`: **61 / 61 PASSED**
