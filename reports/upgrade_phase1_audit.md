# DefenceDoc-AI-Updated — Phase 1 Project Audit & Upgrade Plan

**Audit Date:** 2026-12-03  
**Project Path:** `D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated`  
**Audit Scope:** Read-only inspection and architectural upgrade planning (no new features implemented yet).

---

## 1. Existing Project Overview

`DefenceDoc-AI-Updated` is an exact working copy of the submitted **DefenceDoc-AI** offline document-assistance baseline (except `.venv/` is not yet created inside `DefenceDoc-AI-Updated`).
- **Verified Baseline State**:
  - **29 / 29** unit tests in `tests/test_assistant_core.py` pass (`0.214s`).
  - **25 / 25** deterministic refusal prompts in `data/test/refusal_prompts.jsonl` pass (`1.0`).
  - `data/source_register.csv` has **0 / 2** approved sources (`DAP 2020` = `BLOCKED_PENDING_PERMISSION`, `MoD Annual Report 2024-25` = `PENDING_REVIEW` and scanned/0 selectable text pages).
  - `data/processed/approved_pages.jsonl`, `acronym_candidates.csv`, `summary_candidates.csv`, `sft_train.jsonl`, `sft_val.jsonl`, and `data/test/test_cases.jsonl` all have **0** corpus-derived records.
  - `evaluation/test_cases_100.jsonl` contains **100** independently authored synthetic evaluation items.
  - `models/` and `notebooks/` are empty (no base model weights or LoRA adapters).

---

## 2. Current Architecture

The current architecture is a **modular, offline Python baseline** with optional SLM scaffolding:
1. **Ingestion & Preprocessing (`src/preprocessing/`)**: `pdf_extractor.py` (PyMuPDF), `clean_text.py`, `import_reviewed_workbook.py`, `apply_scope_rejections.py`, `build_approved_dataset.py`, `build_acronym_dataset.py`, `build_summary_dataset.py`, `check_dataset.py`.
2. **Core & Retrieval (`src/assistant_core.py`, `src/retrieval/`)**: Sentence-level lexical scoring (`0.8 * coverage + 0.2 * specificity`) and `HybridRetriever` (250-word overlapping chunks + TF-IDF scoring + optional local FAISS/SentenceTransformer path).
3. **Acronym Expander (`src/acronym/acronym_expander.py`)**: Reads `APPROVED` CSV rows supplemented by a 12-term `REFERENCE_VERIFIED` procurement glossary with civilian-vs-defence overlap scoring.
4. **Summariser (`src/summarizer/summarizer.py`)**: Document-level (`<= 120` words) and page-wise extractive summarisation + `check_summary_faithfulness()` numeric/date verification.
5. **Safety & Scope (`src/scope.py`)**: Pre-retrieval and post-generation regex filters (`SCOPE_REFUSAL`).
6. **Optional SLM & Training (`src/slm.py`, `src/training/train_lora.py`)**: Offline Transformers/PEFT/4-bit/8-bit loading and LoRA/QLoRA training with provenance and leakage gates (unexecuted; no weights).
7. **Interfaces (`demo/app.py`, `demo/streamlit_app.py`)**: CLI and 4-tab Streamlit UI (Dashboard, Acronym Expander, Document Summariser with in-memory PDF upload, Document Q&A).

---

## 3. Existing Features & Implementation Status

| Component | Current Implementation | Status | Recommended Improvement |
|---|---|---|---|
| **Virtual Environment (`.venv`)** | Not present in `DefenceDoc-AI-Updated` | **Missing in Copy** | Create dedicated `.venv` and install `requirements.txt` + `streamlit` + upgrade deps. |
| **PDF Ingestion (`pdf_extractor.py`)** | PyMuPDF page-by-page extraction, empty/scanned detection | **Working** | Add language detection, table/section metadata extraction, and optional offline OCR hook. |
| **Text Cleaning & Governance (`clean_text.py`, `build_approved_dataset.py`, `check_dataset.py`)** | Hyphenation repair, header/footer removal, dual approval gate, leakage checker | **Working** | Add structured metadata extraction (dates, document type, section headers, language tags). |
| **Lexical & Hybrid RAG (`assistant_core.py`, `src/retrieval/`)** | Lexical sentence retrieval + TF-IDF chunker; FAISS code present without local index/weights | **Working (Lexical) / Partial (Dense)** | Add metadata-filtered search (document, page range, entity, language) and persistent JSON/SQLite index. |
| **Contextual Acronym Expander (`acronym_expander.py`)** | 12-term `REFERENCE_VERIFIED` glossary + CSV `APPROVED` gate + overlap scoring | **Working** | Link extracted acronyms to document entities/sections and multilingual glossaries. |
| **Extractive Summariser (`summarizer.py`)** | Document & page-wise extractive summary + numeric faithfulness check | **Working** | Add evidence-linked cross-document comparison summaries. |
| **Safety & Refusal (`scope.py`)** | Regex-based prohibited-scope and prompt-refusal filters (25/25 pass) | **Working** | Extend refusal checks to multilingual queries, entity queries, and graph queries. |
| **Streamlit Dashboard (`demo/streamlit_app.py`)** | 4-tab UI (Dashboard, Acronym Expander, Summariser, Q&A) | **Working** | Upgrade into a multi-page/multi-tab analytics platform (Entities, Knowledge Graph, Comparison, Multilingual). |
| **Local SLM & LoRA (`src/slm.py`, `train_lora.py`)** | Offline Transformers/PEFT/4-bit/8-bit code; no local weights | **Planned / Unrun** | Keep optional; do not block platform upgrades on unavailable weights. |
| **Multilingual Understanding** | None (English-only regex/tokenization) | **Missing / Planned** | Add offline script/language detection and optional lightweight local multilingual embeddings/translation. |
| **NER, Relation Extraction & Knowledge Graph** | None | **Missing / Planned** | Add deterministic + lightweight spaCy/rule-based NER, relation triples, and NetworkX graph. |
| **Metadata Search & Document Comparison** | None (only `document_id` filter) | **Missing / Planned** | Add SQLite/JSON metadata index and side-by-side evidence-linked diff/comparison engine. |

---

## 4. Technical Weaknesses

1. **English-Only Tokenization & Regexes**: `TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+")` drops non-Latin scripts (e.g., Devanagari/Hindi policy text).
2. **Flat Page/Chunk Representation**: No structured extraction of organizations, procurement categories, monetary thresholds, dates, or section hierarchies.
3. **Single-Document / Flat Q&A**: No cross-document comparison (e.g., comparing *DPP 2016* vs. *DAP 2020* or two uploaded policy PDFs with aligned citations).
4. **No Metadata Filtering**: Cannot filter retrieval by date range, entity, document type, language, or procurement stage.
5. **Basic Analytics**: Dashboard only shows aggregate counts rather than entity distributions, acronym frequencies, readability/extraction quality, or graph connectivity.

---

## 5. Evaluation of 7 Upgrade Opportunities (Feasibility on Offline CPU / ~16 GB RAM / ~6 GB GPU)

| Upgrade Capability | Offline Feasibility | Recommended Lightweight Implementation |
|---|---|---|
| **1. Multilingual Document Understanding** | **High** (with caveats) | Use Unicode-aware tokenization (`\w+`), lightweight offline language detection (`langid` or Unicode block heuristics), and optional small multilingual embeddings (e.g., `paraphrase-multilingual-MiniLM-L12-v2`, ~470 MB) if cached locally. |
| **2. Structured Entity Extraction (NER)** | **High** | Hybrid **domain-rule + regex + optional `spaCy` (`en_core_web_sm`)** extractor for Procurement Authorities (`DAC`, `CNC`), Amounts/Currencies (`Rs.`, `crore`), Dates, Standards/Acronyms, and Categories (`Buy (Indian-IDDM)`), preserving exact `[document_id, p. N]` provenance. |
| **3. Relationship Extraction** | **High** | Co-occurrence + syntactic/pattern-based triple extraction (`Subject -> Predicate -> Object`, e.g., `DAC --[accords]--> AoN`, `CNC --[negotiates_with]--> L1`) strictly anchored to source sentences and page citations. |
| **4. Knowledge Graph Generation** | **High** | Build an offline directed property graph using **`networkx`** (pure Python, zero GPU required), exportable to JSON/GraphML and rendered interactively in Streamlit via `matplotlib`/`pyvis`/SVG without external CDNs. |
| **5. Metadata-Based Document Search** | **High** | Use Python's built-in **`sqlite3`** (FTS5 + structured columns: `document_id`, `source_name`, `document_type`, `language`, `page_number`, `entities`, `acronyms`, `dates`) for instant offline filtered search. |
| **6. Evidence-Linked Document Comparison** | **High** | Compare two approved or session-uploaded documents across shared entities, numeric thresholds, acronyms, and aligned chunks (`HybridRetriever` + `difflib`), outputting side-by-side cited claims (`[Doc A, p. X]` vs `[Doc B, p. Y]`). |
| **7. Improved Analytics Dashboard** | **High** | Extend `demo/streamlit_app.py` with corpus/session entity counts, acronym frequency charts, extraction quality metrics (word density, empty-page rate), and interactive Knowledge Graph & Comparison views using `pandas`/`matplotlib`. |

---

## 6. Proposed Upgraded Architecture & Recommended New Modules

```text
src/
├── ingestion/ / preprocessing/     # Existing + language detection & metadata extractor
├── extraction/                     # NEW: entities.py (NER), relations.py (triples)
├── knowledge_graph/                # NEW: graph_builder.py (NetworkX + cited provenance)
├── multilingual/                   # NEW: lang_detect.py, multilingual_text.py
├── retrieval/                      # Existing + NEW: metadata_store.py (SQLite FTS5)
├── comparison/                     # NEW: doc_comparator.py (evidence-linked diff)
├── analytics/                      # NEW: metrics.py (corpus/session analytics)
├── acronym/                        # Existing (preserved)
├── summarizer/                     # Existing (preserved)
├── scope.py                        # Existing (extended for multilingual/graph safety)
└── slm.py                          # Existing (optional)
```

---

## 7. Dependency Requirements

- **Zero-Weight / Pure-Python + Built-ins (Immediate, Offline-Safe)**:
  - `sqlite3` (Python stdlib — metadata & FTS5 search)
  - `networkx` (already installed in `.venv` via PyMuPDF — knowledge graph)
  - `pandas`, `matplotlib`, `streamlit`, `PyMuPDF`, `openpyxl`, `psutil` (standard baseline)
- **Optional Lightweight NLP (CPU-friendly, offline once installed)**:
  - `spacy` + `en_core_web_sm` (~12 MB) for general NER complementing domain regexes.
  - `langdetect` or Unicode-range script detector (zero-dependency heuristic preferred for deterministic offline behavior).
- **Optional Dense Multilingual RAG (if local weights cached)**:
  - `sentence-transformers` + `faiss-cpu` with a cached `<= 500 MB` model.

---

## 8. Hardware Feasibility Assessment

- **Assumed Host**: Windows 11, ~16 GB RAM, NVIDIA GPU (~RTX 3050 6 GB VRAM class, unconfirmed in this copy).
- **Assessment**:
  - **NER, Relation Extraction, Knowledge Graph (`networkx`), Metadata Search (`sqlite3`), Document Comparison, and Analytics** run **100% on CPU** using `< 500 MB` RAM and `< 1s` latency per document.
  - No GPU or large model downloads are required for Phases 2–5 of the platform upgrade.
  - Any future SLM/embedding integration must respect the `6 GB VRAM` ceiling (4-bit quantization for `<= 3B` models; CPU fallback always preserved).

---

## 9. Risks & Data Governance Considerations

1. **Governance Preservation**: All new modules (NER, KG, Metadata Search, Comparison) must read **only** `approved_pages.jsonl` or explicitly flagged **in-memory session PDFs** — never `review_candidates.csv` or unapproved sources.
2. **Hallucination via Graph Inference**: Knowledge graph edges must store exact `document_id`, `page_number`, and `evidence_sentence`; never infer unstated relationships.
3. **Original Project Protection**: All work occurs strictly inside `D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated`; `D:\study\DefenceDoc-AI\DefenceDoc-AI` remains untouched.

---

## 10. Phase-by-Phase Implementation Roadmap

| Phase | Scope | Key Deliverables |
|---|---|---|
| **Phase 1 *(Current)*** | Audit & Upgrade Planning | `reports/upgrade_phase1_audit.md` |
| **Phase 2** | Environment Setup & Metadata + Multilingual Foundations | `.venv` setup in `DefenceDoc-AI-Updated`, `src/multilingual/`, `src/retrieval/metadata_store.py` (SQLite FTS5), unit tests |
| **Phase 3** | Structured Entity & Relationship Extraction + Knowledge Graph | `src/extraction/entities.py`, `src/extraction/relations.py`, `src/knowledge_graph/graph_builder.py`, unit tests |
| **Phase 4** | Evidence-Linked Document Comparison & Analytics | `src/comparison/doc_comparator.py`, `src/analytics/metrics.py`, unit tests |
| **Phase 5** | Upgraded Streamlit Platform & End-to-End Verification | Upgraded `demo/streamlit_app.py` (Metadata Search, Entities/KG, Comparison, Analytics tabs), full regression + new tests, updated docs |
