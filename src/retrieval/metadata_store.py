"""Offline SQLite metadata storage and FTS5/fallback search for approved & session documents."""

from __future__ import annotations

from contextlib import contextmanager
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from src.multilingual.lang_detect import detect_language_and_script

PROJECT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_DIR / "data" / "processed" / "metadata_store.sqlite3"
ALLOWED_APPROVAL_STATUSES = {"APPROVED", "SESSION_UPLOAD"}


def supports_fts5() -> bool:
    """Check whether the local SQLite build supports FTS5."""
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(content)")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        conn.close()


class MetadataStore:
    """Persistent offline SQLite metadata and page search store with governance gates."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH, use_fts5: bool | None = None):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.fts5_enabled = supports_fts5() if use_fts5 is None else (use_fts5 and supports_fts5())
        self.initialize_database()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize_database(self) -> None:
        """Create documents, document_pages, extracted_entities, and optional FTS5 tables."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    source_name TEXT NOT NULL,
                    document_type TEXT NOT NULL,
                    language TEXT NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    approval_status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS document_pages (
                    document_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    original_text TEXT NOT NULL,
                    language TEXT NOT NULL,
                    script TEXT NOT NULL,
                    section_title TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (document_id, page_number),
                    FOREIGN KEY (document_id) REFERENCES documents(document_id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS extracted_entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    entity_id TEXT NOT NULL DEFAULT '',
                    document_id TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    entity_text TEXT NOT NULL,
                    normalized_text TEXT NOT NULL DEFAULT '',
                    entity_type TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT 'unknown',
                    evidence_sentence TEXT NOT NULL DEFAULT '',
                    start_char INTEGER NOT NULL DEFAULT 0,
                    end_char INTEGER NOT NULL DEFAULT 0,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (document_id, page_number)
                        REFERENCES document_pages(document_id, page_number) ON DELETE CASCADE
                )
                """
            )
            existing_cols = {
                row[1]
                for row in conn.execute("PRAGMA table_info(extracted_entities)").fetchall()
            }
            migrations = (
                ("entity_id", "TEXT NOT NULL DEFAULT ''"),
                ("normalized_text", "TEXT NOT NULL DEFAULT ''"),
                ("language", "TEXT NOT NULL DEFAULT 'unknown'"),
                ("evidence_sentence", "TEXT NOT NULL DEFAULT ''"),
                ("start_char", "INTEGER NOT NULL DEFAULT 0"),
                ("end_char", "INTEGER NOT NULL DEFAULT 0"),
            )
            for col_name, col_def in migrations:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE extracted_entities ADD COLUMN {col_name} {col_def}")
            if self.fts5_enabled:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS document_pages_fts USING fts5(
                        document_id UNINDEXED,
                        page_number UNINDEXED,
                        original_text,
                        section_title
                    )
                    """
                )

    def add_document(
        self,
        document_id: str,
        source_name: str,
        document_type: str,
        language: str,
        page_count: int = 0,
        approval_status: str = "APPROVED",
        created_at: str | None = None,
    ) -> None:
        """Insert or update a document only when its approval status is permitted."""
        status = approval_status.strip().upper()
        if status not in ALLOWED_APPROVAL_STATUSES:
            raise ValueError(
                f"Refusing to index document {document_id!r} with unapproved status {status!r}. "
                f"Allowed: {sorted(ALLOWED_APPROVAL_STATUSES)}"
            )
        timestamp = created_at or datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    document_id, source_name, document_type, language, page_count, approval_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    source_name = excluded.source_name,
                    document_type = excluded.document_type,
                    language = excluded.language,
                    page_count = excluded.page_count,
                    approval_status = excluded.approval_status
                """,
                (document_id, source_name, document_type, language, int(page_count), status, timestamp),
            )

    def add_page(
        self,
        document_id: str,
        page_number: int,
        original_text: str,
        language: str | None = None,
        script: str | None = None,
        section_title: str = "",
    ) -> None:
        """Insert or update a page for an already-approved or session-uploaded document."""
        if not original_text or not original_text.strip():
            raise ValueError(f"Refusing to index empty page text for {document_id} p. {page_number}")

        if not language or not script:
            detected = detect_language_and_script(original_text)
            language = language or detected["language"]
            script = script or detected["script"]

        with self._connect() as conn:
            row = conn.execute(
                "SELECT approval_status FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Document {document_id!r} must be registered before adding pages")
            if row["approval_status"] not in ALLOWED_APPROVAL_STATUSES:
                raise ValueError(f"Document {document_id!r} is not approved for indexing")

            conn.execute(
                """
                INSERT INTO document_pages (
                    document_id, page_number, original_text, language, script, section_title
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id, page_number) DO UPDATE SET
                    original_text = excluded.original_text,
                    language = excluded.language,
                    script = excluded.script,
                    section_title = excluded.section_title
                """,
                (document_id, int(page_number), original_text, language, script, section_title),
            )
            if self.fts5_enabled:
                conn.execute(
                    "DELETE FROM document_pages_fts WHERE document_id = ? AND page_number = ?",
                    (document_id, int(page_number)),
                )
                conn.execute(
                    """
                    INSERT INTO document_pages_fts (document_id, page_number, original_text, section_title)
                    VALUES (?, ?, ?, ?)
                    """,
                    (document_id, int(page_number), original_text, section_title),
                )

    def search_pages(
        self,
        query: str,
        language: str | None = None,
        document_type: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Search indexed pages using FTS5 (with safe parameterized LIKE fallback)."""
        if not query or not query.strip():
            return []

        with self._connect() as conn:
            if self.fts5_enabled:
                # Quote tokens safely for FTS5 MATCH to prevent FTS syntax injection
                safe_terms = [
                    '"' + term.replace('"', '""') + '"'
                    for term in query.strip().split()
                    if term.strip()
                ]
                if not safe_terms:
                    return []
                fts_query = " AND ".join(safe_terms)
                sql = """
                    SELECT p.document_id, p.page_number, p.original_text, p.language, p.script,
                           p.section_title, d.source_name, d.document_type, d.approval_status
                    FROM document_pages_fts f
                    JOIN document_pages p
                      ON f.document_id = p.document_id AND CAST(f.page_number AS INTEGER) = p.page_number
                    JOIN documents d ON p.document_id = d.document_id
                    WHERE document_pages_fts MATCH ?
                """
                params: list[Any] = [fts_query]
            else:
                sql = """
                    SELECT p.document_id, p.page_number, p.original_text, p.language, p.script,
                           p.section_title, d.source_name, d.document_type, d.approval_status
                    FROM document_pages p
                    JOIN documents d ON p.document_id = d.document_id
                    WHERE (p.original_text LIKE ? OR p.section_title LIKE ?)
                """
                like_term = f"%{query.strip()}%"
                params = [like_term, like_term]

            if language:
                sql += " AND p.language = ?"
                params.append(language)
            if document_type:
                sql += " AND d.document_type = ?"
                params.append(document_type)
            sql += " ORDER BY p.document_id, p.page_number LIMIT ?"
            params.append(max(1, int(limit)))

            rows = conn.execute(sql, params).fetchall()
            return [dict(row) for row in rows]

    def filter_by_language(self, language: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.document_id, p.page_number, p.original_text, p.language, p.script,
                       p.section_title, d.source_name, d.document_type, d.approval_status
                FROM document_pages p
                JOIN documents d ON p.document_id = d.document_id
                WHERE p.language = ?
                ORDER BY p.document_id, p.page_number
                """,
                (language,),
            ).fetchall()
            return [dict(row) for row in rows]

    def filter_by_document_type(self, document_type: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM documents
                WHERE document_type = ?
                ORDER BY document_id
                """,
                (document_type,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_document_metadata(self, document_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
            return dict(row) if row is not None else None

    def delete_document(self, document_id: str) -> bool:
        with self._connect() as conn:
            if self.fts5_enabled:
                conn.execute("DELETE FROM document_pages_fts WHERE document_id = ?", (document_id,))
            cur = conn.execute("DELETE FROM documents WHERE document_id = ?", (document_id,))
            return cur.rowcount > 0

    def add_entities(self, entities: list[dict[str, Any]]) -> int:
        """Persist extracted entities for approved or session-uploaded pages only."""
        if not entities:
            return 0
        timestamp = datetime.now(timezone.utc).isoformat()
        inserted = 0
        with self._connect() as conn:
            for ent in entities:
                doc_id = str(ent["document_id"])
                page_num = int(ent["page_number"])
                row = conn.execute(
                    "SELECT approval_status FROM documents WHERE document_id = ?",
                    (doc_id,),
                ).fetchone()
                if row is None or row["approval_status"] not in ALLOWED_APPROVAL_STATUSES:
                    raise ValueError(f"Document {doc_id!r} is not approved for entity persistence")
                page_row = conn.execute(
                    "SELECT 1 FROM document_pages WHERE document_id = ? AND page_number = ?",
                    (doc_id, page_num),
                ).fetchone()
                if page_row is None:
                    raise ValueError(f"Page {doc_id} p. {page_num} must be indexed before adding entities")
                conn.execute(
                    """
                    INSERT INTO extracted_entities (
                        entity_id, document_id, page_number, entity_text, normalized_text,
                        entity_type, language, evidence_sentence, start_char, end_char,
                        confidence, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(ent.get("entity_id", "")),
                        doc_id,
                        page_num,
                        str(ent["text"]),
                        str(ent.get("normalized_text", ent["text"])),
                        str(ent["entity_type"]),
                        str(ent.get("language", "unknown")),
                        str(ent.get("evidence_sentence", "")),
                        int(ent.get("start_char", 0)),
                        int(ent.get("end_char", 0)),
                        float(ent.get("confidence", 0.0)),
                        timestamp,
                    ),
                )
                inserted += 1
        return inserted

    def get_entities(
        self,
        document_id: str | None = None,
        entity_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query persisted entities with optional document_id and entity_type filters."""
        sql = "SELECT * FROM extracted_entities WHERE 1=1"
        params: list[Any] = []
        if document_id:
            sql += " AND document_id = ?"
            params.append(document_id)
        if entity_type:
            sql += " AND entity_type = ?"
            params.append(entity_type)
        sql += " ORDER BY document_id, page_number, start_char, id"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(row) for row in rows]

    def persist_document_bundle(
        self,
        document_id: str,
        source_name: str,
        document_type: str,
        language: str,
        approval_status: str,
        pages: list[dict[str, Any]],
        entities: list[dict[str, Any]],
    ) -> dict[str, int]:
        """Atomically persist document, pages, and entities in one SQLite transaction."""
        status = approval_status.strip().upper()
        if status not in ALLOWED_APPROVAL_STATUSES:
            raise ValueError(
                f"Refusing to persist document {document_id!r} with unapproved status {status!r}."
            )
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    document_id, source_name, document_type, language, page_count, approval_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    source_name = excluded.source_name,
                    document_type = excluded.document_type,
                    language = excluded.language,
                    page_count = excluded.page_count,
                    approval_status = excluded.approval_status
                """,
                (document_id, source_name, document_type, language, len(pages), status, timestamp),
            )
            # Clear prior pages/entities/FTS rows for idempotent re-processing
            conn.execute("DELETE FROM extracted_entities WHERE document_id = ?", (document_id,))
            conn.execute("DELETE FROM document_pages WHERE document_id = ?", (document_id,))
            if self.fts5_enabled:
                conn.execute("DELETE FROM document_pages_fts WHERE document_id = ?", (document_id,))

            for page in pages:
                p_num = int(page["page_number"])
                p_text = str(page["text"])
                if not p_text.strip():
                    raise ValueError(f"Empty page text in bundle for {document_id} p. {p_num}")
                p_lang = str(page.get("language") or language)
                p_script = str(page.get("script") or "Unknown")
                p_section = str(page.get("section_title", ""))
                conn.execute(
                    """
                    INSERT INTO document_pages (
                        document_id, page_number, original_text, language, script, section_title
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (document_id, p_num, p_text, p_lang, p_script, p_section),
                )
                if self.fts5_enabled:
                    conn.execute(
                        """
                        INSERT INTO document_pages_fts (document_id, page_number, original_text, section_title)
                        VALUES (?, ?, ?, ?)
                        """,
                        (document_id, p_num, p_text, p_section),
                    )

            for ent in entities:
                if str(ent["document_id"]) != document_id:
                    raise ValueError(
                        f"Entity document_id {ent['document_id']!r} does not match {document_id!r}"
                    )
                conn.execute(
                    """
                    INSERT INTO extracted_entities (
                        entity_id, document_id, page_number, entity_text, normalized_text,
                        entity_type, language, evidence_sentence, start_char, end_char,
                        confidence, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(ent.get("entity_id", "")),
                        document_id,
                        int(ent["page_number"]),
                        str(ent["text"]),
                        str(ent.get("normalized_text", ent["text"])),
                        str(ent["entity_type"]),
                        str(ent.get("language", language)),
                        str(ent.get("evidence_sentence", "")),
                        int(ent.get("start_char", 0)),
                        int(ent.get("end_char", 0)),
                        float(ent.get("confidence", 0.0)),
                        timestamp,
                    ),
                )
        return {"pages_persisted": len(pages), "entities_persisted": len(entities)}

    def index_approved_jsonl(self, jsonl_path: Path, document_type: str = "Approved Corpus") -> int:
        """Index only verified APPROVED pages from approved_pages.jsonl."""
        jsonl_path = Path(jsonl_path)
        if not jsonl_path.exists():
            return 0
        pages_by_doc: dict[str, list[dict[str, Any]]] = {}
        with jsonl_path.open("r", encoding="utf-8") as source:
            for line in source:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if str(rec.get("approval_status", "")).strip().upper() != "APPROVED":
                    continue
                pages_by_doc.setdefault(str(rec["document_id"]), []).append(rec)

        indexed = 0
        for doc_id, pages in pages_by_doc.items():
            first = pages[0]
            lang = first.get("language") or detect_language_and_script(first["text"])["language"]
            self.add_document(
                document_id=doc_id,
                source_name=str(first.get("source_name", doc_id)),
                document_type=document_type,
                language=str(lang),
                page_count=len(pages),
                approval_status="APPROVED",
            )
            for p in pages:
                self.add_page(
                    document_id=doc_id,
                    page_number=int(p["page_number"]),
                    original_text=str(p["text"]),
                    language=p.get("language"),
                    script=p.get("script"),
                )
                indexed += 1
        return indexed
