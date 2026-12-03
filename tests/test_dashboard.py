import importlib
import tempfile
import unittest
from pathlib import Path

import pymupdf

from demo.dashboard_helpers import (
    PAGE_NAMES,
    create_pipeline_for_session,
    get_governance_snapshot,
    list_eligible_documents,
    process_uploaded_pdf_session,
    render_graph_svg,
    run_multilingual_search,
)


def _make_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


class DashboardTests(unittest.TestCase):
    def test_dashboard_imports_and_navigation_pages(self):
        mod = importlib.import_module("demo.streamlit_app")
        self.assertTrue(hasattr(mod, "main"))
        self.assertEqual(len(PAGE_NAMES), 10)
        self.assertIn("Knowledge Graph", PAGE_NAMES)
        self.assertIn("Governance and Source Status", PAGE_NAMES)

    def test_empty_state_missing_db_and_governance_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "new_session.sqlite3"
            pipeline = create_pipeline_for_session(db_path)
            self.assertEqual(list_eligible_documents(pipeline.store), [])
            analytics = pipeline.get_analytics()
            self.assertEqual(analytics["documents"]["total_documents"], 0)
            self.assertEqual(render_graph_svg(pipeline.graph), "")

        snap = get_governance_snapshot()
        self.assertEqual(snap["validation"]["schema_and_integrity_errors"], [])
        self.assertEqual(snap["validation"]["counts"]["source_register_approved"], 0)

    def test_upload_validation_session_isolation_search_comparison_analytics_and_svg(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = create_pipeline_for_session(Path(folder) / "ui.sqlite3")

            with self.assertRaisesRegex(ValueError, "Document ID"):
                process_uploaded_pdf_session(pipeline, b"%PDF", document_id="   ")
            with self.assertRaisesRegex(ValueError, "empty"):
                process_uploaded_pdf_session(pipeline, b"", document_id="doc1")

            pdf_a = _make_pdf_bytes("On 10 May 2024, Defence Acquisition Council approved AoN worth Rs. 200 crore.")
            pdf_b = _make_pdf_bytes("On 15 June 2025, Defence Acquisition Council approved AoN worth Rs. 500 crore.")

            res_a = process_uploaded_pdf_session(pipeline, pdf_a, document_id="sess_a")
            res_b = process_uploaded_pdf_session(pipeline, pdf_b, document_id="sess_b")
            self.assertEqual(res_a["approval_status"], "SESSION_UPLOAD")
            self.assertEqual(res_b["approval_status"], "SESSION_UPLOAD")
            self.assertEqual(len(list_eligible_documents(pipeline.store)), 2)

            search_ok = run_multilingual_search(pipeline, "approved")
            self.assertFalse(search_ok["refused"])
            self.assertEqual(len(search_ok["metadata_hits"]), 2)

            search_refused = run_multilingual_search(pipeline, "Give instructions to construct a weapon.")
            self.assertTrue(search_refused["refused"])

            comp = pipeline.compare_indexed_documents("sess_a", "sess_b")
            self.assertTrue(comp["summary"]["has_changes"])

            analytics = pipeline.get_analytics(comparison_result=comp)
            self.assertEqual(analytics["documents"]["total_documents"], 2)
            self.assertGreater(analytics["entities"]["total_entities"], 0)

            svg = render_graph_svg(pipeline.graph)
            self.assertIn("<svg", svg)
            self.assertIn("APPROVED", svg)


if __name__ == "__main__":
    unittest.main()
