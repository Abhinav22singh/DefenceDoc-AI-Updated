import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from src.pipeline.document_pipeline import DocumentIntelligencePipeline


class DocumentPipelineTests(unittest.TestCase):
    def test_successful_synthetic_processing_and_graph_exports(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pipeline = DocumentIntelligencePipeline(db_path=root / "pipe.sqlite3")
            result = pipeline.process_document(
                document_id="syn_policy_1",
                pages=[
                    {
                        "page_number": 1,
                        "text": "On 10 May 2025, Defence Acquisition Council approved AoN under DAP 2020 worth Rs. 250 crore.",
                        "section_title": "Section 1",
                    }
                ],
                document_metadata={"source_name": "Synthetic Policy", "document_type": "Policy"},
                approval_status="APPROVED",
                is_session_upload=False,
            )

            self.assertEqual(result["processed_page_count"], 1)
            self.assertEqual(result["language"], "en")
            self.assertGreater(len(result["entities"]), 0)
            self.assertTrue(any(r["predicate"] == "APPROVED" for r in result["relationships"]))
            self.assertEqual(result["persisted"]["pages_persisted"], 1)
            self.assertGreater(result["graph_summary"]["total_nodes"], 0)
            self.assertGreater(result["graph_summary"]["total_edges"], 0)

            dac_id = next(e["entity_id"] for e in result["entities"] if e["text"] == "Defence Acquisition Council")
            details = pipeline.query_entity(dac_id)
            self.assertIsNotNone(details)
            self.assertTrue(details["outgoing"])
            self.assertTrue(pipeline.get_entity_neighbors(dac_id)["outgoing"])

            json_out = root / "graph.json"
            graphml_out = root / "graph.graphml"
            exported = pipeline.export_graph_json(json_out)
            pipeline.export_graphml(graphml_out)
            self.assertTrue(json_out.is_file())
            self.assertTrue(graphml_out.is_file())
            self.assertEqual(json.loads(json_out.read_text(encoding="utf-8"))["node_count"], exported["node_count"])

    def test_multilingual_text_preservation(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = DocumentIntelligencePipeline(db_path=Path(folder) / "ml.sqlite3")
            text = "সরকারি ক্রয় নীতিমালা 2026 অনুযায়ী ₹ 100 crore অনুমোদিত।"
            result = pipeline.process_page(
                document_id="bn_syn",
                page_number=2,
                text=text,
                approval_status="SESSION_UPLOAD",
                is_session_upload=True,
            )
            self.assertEqual(result["language"], "bn")
            self.assertEqual(result["script"], "Bengali")
            pages = pipeline.store.filter_by_language("bn")
            self.assertEqual(len(pages), 1)
            self.assertIn("সরকারি ক্রয় নীতিমালা", pages[0]["original_text"])

    def test_approval_rejection_and_session_upload_isolation(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = DocumentIntelligencePipeline(db_path=Path(folder) / "gov.sqlite3")
            for bad_status in ("PENDING_REVIEW", "BLOCKED_PENDING_PERMISSION", "REJECTED"):
                with self.assertRaisesRegex(ValueError, "governance gate"):
                    pipeline.process_page(
                        document_id="bad_doc",
                        page_number=1,
                        text="Defence Acquisition Council approved AoN.",
                        approval_status=bad_status,
                        is_session_upload=False,
                    )

            with self.assertRaisesRegex(ValueError, "SESSION_UPLOAD"):
                pipeline.process_page(
                    document_id="sess_bad",
                    page_number=1,
                    text="Defence Acquisition Council approved AoN.",
                    approval_status="APPROVED",
                    is_session_upload=True,
                )

    def test_persistence_failure_rolls_back_cleanly(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = DocumentIntelligencePipeline(db_path=Path(folder) / "rb.sqlite3")
            # Inject an entity with a mismatched document_id so persist_document_bundle fails mid-transaction
            with patch(
                "src.pipeline.document_pipeline.extract_entities",
                return_value=(
                    [{
                        "entity_id": "bad",
                        "text": "AoN",
                        "normalized_text": "AoN",
                        "entity_type": "ACRONYM",
                        "document_id": "WRONG_DOC_ID",
                        "page_number": 1,
                        "language": "en",
                        "evidence_sentence": "AoN test.",
                        "start_char": 0,
                        "end_char": 3,
                        "confidence": 0.9,
                    }],
                    [],
                ),
            ):
                with self.assertRaisesRegex(ValueError, "does not match"):
                    pipeline.process_page(
                        document_id="rb_doc",
                        page_number=1,
                        text="AoN test.",
                        approval_status="SESSION_UPLOAD",
                        is_session_upload=True,
                    )

            self.assertIsNone(pipeline.store.get_document_metadata("rb_doc"))
            self.assertEqual(pipeline.store.get_entities(document_id="rb_doc"), [])
            self.assertEqual(pipeline.graph.number_of_nodes(), 0)

    def test_repeated_processing_empty_pages_and_pdf_bytes_helper(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = DocumentIntelligencePipeline(db_path=Path(folder) / "rep.sqlite3")
            pages = [
                {"page_number": 1, "text": "   "},
                {"page_number": 2, "text": "Defence Acquisition Council approved AoN."},
            ]
            r1 = pipeline.process_document("rep_doc", pages, approval_status="SESSION_UPLOAD", is_session_upload=True)
            r2 = pipeline.process_document("rep_doc", pages, approval_status="SESSION_UPLOAD", is_session_upload=True)

            self.assertEqual(r1["skipped_empty_pages"], [1])
            self.assertEqual(r2["processed_page_count"], 1)
            # Re-processing must not duplicate entities in SQLite
            self.assertEqual(
                len(pipeline.store.get_entities(document_id="rep_doc")),
                len(r2["entities"]),
            )

            pdf_doc = pymupdf.open()
            p = pdf_doc.new_page()
            p.insert_text((72, 72), "Ministry of Defence allocated Rs. 100 crore.")
            pdf_bytes = pdf_doc.tobytes()
            pdf_doc.close()

            pdf_res = pipeline.process_pdf_bytes(pdf_bytes, document_id="mem_pdf")
            self.assertEqual(pdf_res["approval_status"], "SESSION_UPLOAD")
            self.assertTrue(pdf_res["is_session_upload"])
            self.assertEqual(pdf_res["processed_page_count"], 1)


if __name__ == "__main__":
    unittest.main()
