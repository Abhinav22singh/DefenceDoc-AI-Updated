import unittest

from src.extraction.entities import extract_entities
from src.extraction.relations import extract_relationships


class RelationshipExtractionTests(unittest.TestCase):
    def test_extracts_explicit_directional_relationships(self):
        text = (
            "Defence Acquisition Council approved AoN under the DAP 2020. "
            "Ministry of Defence allocated Rs. 500 crore."
        )
        entities = extract_entities(text, document_id="syn_rel", page_number=2)
        relations = extract_relationships(text, document_id="syn_rel", page_number=2, entities=entities)
        predicates = {r["predicate"] for r in relations}
        self.assertIn("APPROVED", predicates)
        self.assertIn("ALLOCATED", predicates)
        for rel in relations:
            self.assertEqual(rel["document_id"], "syn_rel")
            self.assertEqual(rel["page_number"], 2)
            self.assertTrue(rel["evidence_sentence"])

    def test_rejects_mere_cooccurrence_without_relationship_cue(self):
        text = "Defence Acquisition Council, New Delhi, AoN, Rs. 500 crore, 2025."
        entities = extract_entities(text, document_id="cooccur", page_number=1)
        relations = extract_relationships(text, document_id="cooccur", page_number=1, entities=entities)
        self.assertEqual(relations, [])


if __name__ == "__main__":
    unittest.main()
