import tempfile
import unittest
from pathlib import Path

from src.extraction.entities import extract_entities
from src.retrieval.metadata_store import MetadataStore


class EntityExtractionTests(unittest.TestCase):
    def test_extracts_core_entity_types_with_offsets_and_provenance(self):
        text = (
            "On 15 March 2025, the Defence Acquisition Council in New Delhi approved AoN "
            "for Buy (Indian-IDDM) under DAP 2020 worth Rs. 500 crore."
        )
        entities = extract_entities(text, document_id="syn_doc", page_number=3)
        types = {e["entity_type"] for e in entities}
        self.assertTrue({
            "DATE", "ORGANIZATION", "LOCATION", "ACRONYM",
            "PROCUREMENT_CATEGORY", "POLICY_OR_DOCUMENT", "AMOUNT", "CURRENCY",
        }.issubset(types))

        for ent in entities:
            self.assertEqual(ent["document_id"], "syn_doc")
            self.assertEqual(ent["page_number"], 3)
            self.assertEqual(text[ent["start_char"] : ent["end_char"]], ent["text"])
            self.assertIn(ent["text"], ent["evidence_sentence"])

    def test_unicode_preservation_and_uncertain_entities(self):
        text = "সরকারি নীতি 2026 অনুযায়ী ₹ 250 crore অনুমোদিত এবং XYZQ टोकन।"
        entities, uncertain = extract_entities(
            text, document_id="bn_doc", page_number=1, include_uncertain=True
        )
        texts = {e["text"] for e in entities}
        self.assertIn("2026", texts)
        self.assertIn("₹", texts)
        self.assertTrue(any(u["text"] == "XYZQ" for u in uncertain))
        self.assertTrue(all("সরকারি" in e["evidence_sentence"] for e in entities))

    def test_scope_excluded_sentence_is_skipped(self):
        text = "Defence Acquisition Council approved instructions to construct a weapon worth Rs. 10 crore."
        entities = extract_entities(text, document_id="blocked", page_number=1)
        self.assertEqual(entities, [])

    def test_metadata_persistence_and_governance_restriction(self):
        text = "Defence Acquisition Council approved AoN worth Rs. 100 crore."
        entities = extract_entities(text, document_id="ok_doc", page_number=1)
        with tempfile.TemporaryDirectory() as folder:
            store = MetadataStore(Path(folder) / "meta.sqlite3")
            store.add_document("ok_doc", "Open Source", "Policy", "en", 1, "APPROVED")
            store.add_page("ok_doc", 1, text)
            inserted = store.add_entities(entities)
            self.assertEqual(inserted, len(entities))
            fetched = store.get_entities(document_id="ok_doc", entity_type="ACRONYM")
            self.assertEqual(len(fetched), 1)
            self.assertEqual(fetched[0]["entity_text"], "AoN")

            bad_entities = extract_entities(text, document_id="unapproved_doc", page_number=1)
            with self.assertRaisesRegex(ValueError, "not approved"):
                store.add_entities(bad_entities)


if __name__ == "__main__":
    unittest.main()
