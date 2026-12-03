from contextlib import closing
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.retrieval.metadata_store import MetadataStore


class MetadataStoreTests(unittest.TestCase):
    def test_sqlite_initialization_creates_expected_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "meta.sqlite3"
            store = MetadataStore(db_path)
            with closing(sqlite3.connect(db_path)) as conn:
                tables = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
            self.assertTrue({"documents", "document_pages", "extracted_entities"}.issubset(tables))

    def test_document_page_crud_search_and_filters(self):
        with tempfile.TemporaryDirectory() as folder:
            store = MetadataStore(Path(folder) / "meta.sqlite3")
            store.add_document(
                document_id="policy_en",
                source_name="Public Policy Portal",
                document_type="Procurement Manual",
                language="en",
                page_count=1,
                approval_status="APPROVED",
            )
            store.add_document(
                document_id="policy_bn",
                source_name="Public Policy Portal",
                document_type="Circular",
                language="bn",
                page_count=1,
                approval_status="SESSION_UPLOAD",
            )
            store.add_page(
                document_id="policy_en",
                page_number=1,
                original_text="Acceptance of Necessity (AoN) is required before RFP.",
                section_title="Chapter 1",
            )
            store.add_page(
                document_id="policy_bn",
                page_number=1,
                original_text="সরকারি ক্রয় নীতিমালা অনুযায়ী অনুমোদন।",
                section_title="ধারা ১",
            )

            meta = store.get_document_metadata("policy_en")
            self.assertIsNotNone(meta)
            self.assertEqual(meta["document_type"], "Procurement Manual")

            hits = store.search_pages("Acceptance")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["document_id"], "policy_en")

            bn_pages = store.filter_by_language("bn")
            self.assertEqual(len(bn_pages), 1)
            self.assertEqual(bn_pages[0]["document_id"], "policy_bn")

            manuals = store.filter_by_document_type("Procurement Manual")
            self.assertEqual([m["document_id"] for m in manuals], ["policy_en"])

            self.assertTrue(store.delete_document("policy_en"))
            self.assertIsNone(store.get_document_metadata("policy_en"))
            self.assertEqual(store.search_pages("Acceptance"), [])

    def test_fts5_fallback_like_search_works(self):
        with tempfile.TemporaryDirectory() as folder:
            store = MetadataStore(Path(folder) / "fallback.sqlite3", use_fts5=False)
            self.assertFalse(store.fts5_enabled)
            store.add_document("doc1", "Src", "Policy", "en", 1, "APPROVED")
            store.add_page("doc1", 1, "Transfer of Technology clause in section 4.", "Section 4")

            hits = store.search_pages("Technology")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["page_number"], 1)

    def test_sql_injection_resistance_and_governance_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            store = MetadataStore(Path(folder) / "sec.sqlite3")
            with self.assertRaisesRegex(ValueError, "unapproved status"):
                store.add_document("blocked_doc", "Src", "Policy", "en", 1, "BLOCKED_PENDING_PERMISSION")

            store.add_document("safe_doc", "Src", "Policy", "en", 1, "APPROVED")
            store.add_page("safe_doc", 1, "Standard procurement clause.")

            malicious = "clause'; DROP TABLE documents; --"
            self.assertEqual(store.search_pages(malicious), [])
            self.assertIsNotNone(store.get_document_metadata("safe_doc"))

    def test_index_approved_jsonl_skips_unapproved_records(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            jsonl = root / "pages.jsonl"
            jsonl.write_text(
                json.dumps({
                    "document_id": "ok_doc", "source_name": "Open Gov", "page_number": 1,
                    "text": "Approved procurement text.", "approval_status": "APPROVED",
                }) + "\n" +
                json.dumps({
                    "document_id": "bad_doc", "source_name": "Pending", "page_number": 1,
                    "text": "Unapproved text.", "approval_status": "PENDING_REVIEW",
                }) + "\n",
                encoding="utf-8",
            )
            store = MetadataStore(root / "idx.sqlite3")
            count = store.index_approved_jsonl(jsonl)
            self.assertEqual(count, 1)
            self.assertIsNotNone(store.get_document_metadata("ok_doc"))
            self.assertIsNone(store.get_document_metadata("bad_doc"))


if __name__ == "__main__":
    unittest.main()
