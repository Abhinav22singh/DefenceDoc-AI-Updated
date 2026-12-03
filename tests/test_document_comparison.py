import tempfile
import unittest
from pathlib import Path

from src.comparison.document_comparator import compare_documents, compare_pages
from src.pipeline.document_pipeline import DocumentIntelligencePipeline


class DocumentComparisonTests(unittest.TestCase):
    def test_identical_and_formatting_only_changes_are_unchanged(self):
        pages_a = [{"page_number": 1, "text": "Defence Acquisition Council approved AoN."}]
        pages_b = [{"page_number": 1, "text": "Defence   Acquisition\nCouncil   approved   AoN."}]
        res = compare_documents(
            "docA", "docB",
            pages_a=pages_a, pages_b=pages_b,
            approval_status_a="APPROVED", approval_status_b="APPROVED",
        )
        self.assertFalse(res["summary"]["has_changes"])
        self.assertEqual(res["summary"]["sentence_counts"]["UNCHANGED"], 1)
        self.assertTrue(res["sentence_diffs"][0]["formatting_only_diff"])

    def test_added_removed_modified_amounts_dates_entities_and_relations(self):
        pages_a = [
            {"page_number": 1, "text": "On 10 May 2024, Defence Acquisition Council approved AoN worth Rs. 200 crore."},
            {"page_number": 2, "text": "Legacy clause removed in revision."},
        ]
        pages_b = [
            {"page_number": 1, "text": "On 15 June 2025, Defence Acquisition Council approved AoN worth Rs. 500 crore."},
            {"page_number": 3, "text": "Ministry of Defence issued RFP in New Delhi."},
        ]
        res = compare_documents(
            "rev1", "rev2",
            pages_a=pages_a, pages_b=pages_b,
            approval_status_a="APPROVED", approval_status_b="SESSION_UPLOAD",
        )
        cats = {d["category"] for d in res["sentence_diffs"]}
        self.assertTrue({"MODIFIED", "REMOVED", "ADDED"}.issubset(cats))

        ent_diffs = {(d["entity_type"], d["entity_text"]): d for d in res["entity_diffs"]}
        self.assertEqual(ent_diffs[("AMOUNT", "Rs. 200 crore")]["category"], "REMOVED")
        self.assertEqual(ent_diffs[("AMOUNT", "Rs. 500 crore")]["category"], "ADDED")
        self.assertEqual(ent_diffs[("DATE", "10 May 2024")]["category"], "REMOVED")
        self.assertEqual(ent_diffs[("DATE", "15 June 2025")]["category"], "ADDED")
        self.assertEqual(ent_diffs[("ORGANIZATION", "Ministry of Defence")]["category"], "ADDED")
        self.assertEqual(ent_diffs[("ORGANIZATION", "Ministry of Defence")]["page_b"], 3)
        self.assertEqual(ent_diffs[("ORGANIZATION", "Ministry of Defence")]["page_a"], "unknown")

        rel_cats = {d["predicate"]: d["category"] for d in res["relationship_diffs"]}
        self.assertEqual(rel_cats["APPROVED"], "UNCHANGED")
        self.assertEqual(rel_cats["ISSUED"], "ADDED")

    def test_uncertain_match_and_unicode_and_empty_documents(self):
        pages_a = [{"page_number": 1, "text": "Procurement committee reviews technical bids annually."}]
        pages_b = [{"page_number": 1, "text": "Procurement committee evaluates commercial bids quarterly with vendors."}]
        diffs = compare_pages(pages_a, pages_b, "u1", "u2")
        self.assertTrue(any(d["category"] == "UNCERTAIN" for d in diffs))

        bn_res = compare_documents(
            "bn1", "bn2",
            pages_a=[{"page_number": 1, "text": "সরকারি ক্রয় নীতিমালা।"}],
            pages_b=[{"page_number": 1, "text": "সরকারি ক্রয় নীতিমালা। নতুন ধারা যুক্ত।"}],
            approval_status_a="SESSION_UPLOAD", approval_status_b="SESSION_UPLOAD",
        )
        self.assertEqual(bn_res["summary"]["sentence_counts"]["UNCHANGED"], 1)
        self.assertEqual(bn_res["summary"]["sentence_counts"]["ADDED"], 1)

        empty_res = compare_documents(
            "e1", "e2", pages_a=[], pages_b=[],
            approval_status_a="APPROVED", approval_status_b="APPROVED",
        )
        self.assertFalse(empty_res["summary"]["has_changes"])

    def test_governance_rejection_and_pipeline_integration(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = DocumentIntelligencePipeline(db_path=Path(folder) / "cmp.sqlite3")
            pipeline.process_page("doc_ok", 1, "Defence Acquisition Council approved AoN.", approval_status="APPROVED", is_session_upload=False)
            pipeline.process_page("doc_sess", 1, "Defence Acquisition Council approved AoN. Ministry of Defence issued RFP.", approval_status="SESSION_UPLOAD", is_session_upload=True)

            comp = pipeline.compare_indexed_documents("doc_ok", "doc_sess")
            self.assertTrue(comp["summary"]["has_changes"])

            with self.assertRaisesRegex(ValueError, "unknown or unregistered"):
                pipeline.compare_indexed_documents("doc_ok", "missing_doc")

            with self.assertRaisesRegex(ValueError, "governance gate"):
                compare_documents(
                    "doc_ok", "blocked",
                    pages_a=[], pages_b=[],
                    approval_status_a="APPROVED", approval_status_b="BLOCKED_PENDING_PERMISSION",
                )


if __name__ == "__main__":
    unittest.main()
