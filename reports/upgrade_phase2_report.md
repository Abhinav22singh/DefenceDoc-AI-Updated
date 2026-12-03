# DefenceDoc-AI-Updated — Phase 2 Report (Environment, Multilingual Foundations & Metadata Search)

**Date:** 2026-12-03  
**Project Path:** `D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated`

---

## 1. Implemented Modules

1. **Dedicated Virtual Environment (`.venv`)**:
   - Created Python 3.14.7 `.venv` inside `DefenceDoc-AI-Updated` and installed `requirements.txt` (`PyMuPDF`, `openpyxl`), `pytest`, and `streamlit` (offline runtime).
2. **Multilingual Foundation (`src/multilingual/`)**:
   - `src/multilingual/__init__.py`
   - `src/multilingual/lang_detect.py`: Deterministic Unicode-range script detection (`Latin`, `Devanagari`, `Bengali`, `Gujarati`, `Gurmukhi`, `Tamil`, `Telugu`, `Kannada`, `Malayalam`, `Arabic`, `Unknown`) and conservative language identification (`en`, `hi`, `bn`, `gu`, `mr`, `pa`, `ta`, `te`, `kn`, `ml`, `ur`, `unknown`), returning `{"language", "script", "is_mixed", "confidence"}`.
   - `src/multilingual/multilingual_text.py`: Lossless NFC normalization (`normalize_unicode_text`), Unicode-aware tokenization (`tokenize_multilingual`), and page metadata enrichment (`prepare_multilingual_page`).
3. **SQLite Metadata & Search Store (`src/retrieval/metadata_store.py`)**:
   - `MetadataStore` using Python `sqlite3` with parameterized SQL queries, foreign-key cascades, and automatic FTS5 detection (`supports_fts5()`) with safe `LIKE` fallback (`use_fts5=False`).
   - Implemented `initialize_database()`, `add_document()`, `add_page()`, `search_pages()`, `filter_by_language()`, `filter_by_document_type()`, `get_document_metadata()`, `delete_document()`, and `index_approved_jsonl()`.
4. **Ingestion Integration**:
   - Updated `src/preprocessing/pdf_extractor.py` (`extract_pdf_pages`) and `src/preprocessing/build_approved_dataset.py` to attach `language`, `script`, and `is_mixed` metadata per page while preserving all existing provenance, citations, scope refusals, and source approval gates.

---

## 2. Database Schema (`src/retrieval/metadata_store.py`)

- `documents(document_id PRIMARY KEY, source_name, document_type, language, page_count, approval_status, created_at)`
- `document_pages(document_id, page_number, original_text, language, script, section_title, PRIMARY KEY(document_id, page_number))`
- `extracted_entities(id PRIMARY KEY, document_id, page_number, entity_text, entity_type, confidence, created_at)` *(initial schema only; entity extraction planned for Phase 3)*
- `document_pages_fts` *(FTS5 virtual table created only when supported by the local SQLite build)*

---

## 3. Multilingual Detection Limitations & Governance Controls

- **Limitations**: Script detection uses deterministic Unicode codepoint ranges. Ambiguous scripts (Devanagari shared by Hindi and Marathi; Arabic script shared by Urdu, Arabic, and Persian) rely on conservative lexical/character markers and return `"unknown"` when markers are absent. Confidence reflects script-character ratio and heuristic ambiguity, not neural model probabilities.
- **Governance Controls**: `MetadataStore.add_document()` and `index_approved_jsonl()` permit **only** `APPROVED` or `SESSION_UPLOAD` statuses. Pending (`PENDING_REVIEW`) or blocked (`BLOCKED_PENDING_PERMISSION`) documents are rejected. `SESSION_UPLOAD` records are never added to `approved_pages.jsonl` or training data.

---

## 4. Installed Dependencies & Verification Results

- **Python**: `3.14.7` (`.venv` in `DefenceDoc-AI-Updated`)
- **Packages**: `PyMuPDF 2.2`, `openpyxl 3.1.5`, `streamlit 1.68.0`, `pytest 9.2.0`
- **SQLite**: `3.50.4` (`FTS5` supported: `True`; `LIKE` fallback also tested)
- **`.\.venv\Scripts\python.exe -m pytest -v`**: **44 / 44 PASSED** (`29` existing + `10` multilingual + `5` metadata store)
- **`.\.venv\Scripts\python.exe -m unittest discover -s tests -v`**: **44 / 44 PASSED** (`0.162s`)

## 5. Verification Commands

```powershell
Set-Location D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
