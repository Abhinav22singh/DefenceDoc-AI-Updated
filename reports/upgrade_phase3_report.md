# DefenceDoc-AI-Updated — Phase 3 Report (NER, Relationship Extraction & Knowledge Graph)

**Date:** 2026-12-03  
**Project Path:** `D:\study\DefenceDoc-AI\DefenceDoc-AI-Updated`

---

## 1. New Modules Implemented

1. **Structured Entity Extraction (`src/extraction/entities.py`, `src/extraction/__init__.py`)**:
   - Deterministic rule- and regex-based extractor for 10 entity categories: `ORGANIZATION`, `PERSON_OR_ROLE`, `DATE`, `AMOUNT`, `CURRENCY`, `ACRONYM`, `PROCUREMENT_CATEGORY`, `EQUIPMENT_OR_SYSTEM`, `POLICY_OR_DOCUMENT`, `LOCATION`.
   - Preserves exact source text, `start_char`, `end_char`, `document_id`, `page_number`, `language`, and `evidence_sentence`; skips scope-excluded sentences (`src/scope.py`) and flags unverified uppercase tokens separately (`include_uncertain=True`).
2. **Evidence-Grounded Relationship Extraction (`src/extraction/relations.py`)**:
   - Extracts directional triples across a 10-predicate controlled vocabulary (`ANNOUNCED`, `APPROVED`, `ISSUED`, `PURCHASED`, `ALLOCATED`, `ASSOCIATED_WITH`, `HAS_DEADLINE`, `HAS_AMOUNT`, `PART_OF`, `REFERENCED_IN`) using explicit in-sentence cues only (no co-occurrence guessing).
3. **NetworkX Knowledge Graph (`src/knowledge_graph/graph_builder.py`, `src/knowledge_graph/__init__.py`)**:
   - `create_graph()`, `add_entities()`, `add_relationships()`, `get_neighbors()`, `get_entity_details()`, `export_graph_json()`, `export_graphml()`.
   - Uses `networkx.MultiDiGraph` keyed by `(subject, object, predicate)` with an `evidences` list so multiple document/page citations never overwrite each other.
4. **Metadata Store Migration (`src/retrieval/metadata_store.py`)**:
   - Safely migrates `extracted_entities` (`PRAGMA table_info` + `ALTER TABLE ADD COLUMN`) to persist `entity_id`, `normalized_text`, `language`, `evidence_sentence`, `start_char`, `end_char` while enforcing `APPROVED` / `SESSION_UPLOAD` governance gates.

---

## 2. Schemas & Example Output

- **Entity Schema**: `{entity_id, text, normalized_text, entity_type, document_id, page_number, language, evidence_sentence, start_char, end_char, confidence}`
- **Relationship Schema**: `{subject, predicate, object, document_id, page_number, evidence_sentence, confidence}`
- **Example JSON Graph Edge**:
  ```json
  {
    "subject": "organization__defence_acquisition_council__...",
    "predicate": "APPROVED",
    "object": "acronym__aon__...",
    "document_id": "docA",
    "page_number": 1,
    "evidence_sentence": "Defence Acquisition Council approved AoN on 10 May 2025.",
    "evidences": [{"document_id": "docA", "page_number": 1, "evidence_sentence": "...", "confidence": 0.9}]
  }
  ```

---

## 3. Multilingual Limitations & Governance Controls

- **Multilingual Limitations**: Rule patterns primarily target English procurement phrases, universal numeric amounts/dates/currencies (`₹`, `2026`), and Unicode sentence boundaries (`।`). Native-script Indic organization/policy-name NER requires language-specific lexicons or evaluated models and is not claimed as complete without separate evaluation.
- **Governance Controls**: `MetadataStore.add_entities()` rejects any document not marked `APPROVED` or `SESSION_UPLOAD`; `review_candidates.csv` is never read as an approved corpus.

---

## 4. Regression Test Results

- `.\.venv\Scripts\python.exe -m pytest -v`: **51 / 51 PASSED** (`29` baseline + `10` multilingual + `5` metadata store + `7` Phase 3 NER/relations/KG tests)
- `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`: **51 / 51 PASSED** (`0.184s`)
