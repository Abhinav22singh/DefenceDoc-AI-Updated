import tempfile
import unittest
from pathlib import Path

from src.pipeline.document_pipeline import DocumentIntelligencePipeline


class DocumentAnalyticsTests(unittest.TestCase):
    def test_analytics_reflect_actual_indexed_records_and_comparison(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = DocumentIntelligencePipeline(db_path=Path(folder) / "ana.sqlite3")
            pipeline.process_page(
                "doc_en", 1,
                "Defence Acquisition Council approved AoN worth Rs. 300 crore.",
                document_metadata={"source_name": "Open Policy", "document_type": "Policy"},
                approval_status="APPROVED",
                is_session_upload=False,
            )
            pipeline.process_page(
                "doc_bn", 1,
                "সরকারি ক্রয় নীতিমালা অনুযায়ী অনুমোদন।",
                document_metadata={"source_name": "Session PDF", "document_type": "Circular"},
                approval_status="SESSION_UPLOAD",
                is_session_upload=True,
            )

            comp = pipeline.compare_indexed_documents("doc_en", "doc_bn")
            analytics = pipeline.get_analytics(comparison_result=comp)

            self.assertEqual(analytics["documents"]["total_documents"], 2)
            self.assertEqual(analytics["documents"]["total_pages"], 2)
            self.assertGreater(analytics["documents"]["total_words"], 0)
            self.assertEqual(analytics["languages"]["by_language"], {"en": 1, "bn": 1})
            self.assertGreater(analytics["entities"]["total_entities"], 0)
            self.assertEqual(analytics["relationships"]["by_predicate"].get("APPROVED"), 1)
            self.assertGreater(analytics["comparison"]["sentence_counts"]["REMOVED"], 0)


if __name__ == "__main__":
    unittest.main()
