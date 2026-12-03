import json
import tempfile
import unittest
from pathlib import Path

from src.extraction.entities import extract_entities
from src.extraction.relations import extract_relationships
from src.knowledge_graph.graph_builder import (
    add_entities,
    add_relationships,
    create_graph,
    export_graph_json,
    export_graphml,
    get_entity_details,
    get_neighbors,
)


class KnowledgeGraphTests(unittest.TestCase):
    def test_graph_construction_multiple_evidence_and_exports(self):
        s1 = "Defence Acquisition Council approved AoN on 10 May 2025."
        s2 = "Defence Acquisition Council approved AoN for the updated policy."
        e1 = extract_entities(s1, document_id="docA", page_number=1)
        e2 = extract_entities(s2, document_id="docB", page_number=4)
        r1 = extract_relationships(s1, document_id="docA", page_number=1, entities=e1)
        r2 = extract_relationships(s2, document_id="docB", page_number=4, entities=e2)

        graph = create_graph()
        add_entities(graph, e1 + e2)
        add_relationships(graph, r1 + r2)

        dac_id = next(n for n, d in graph.nodes(data=True) if d["text"] == "Defence Acquisition Council")
        aon_id = next(n for n, d in graph.nodes(data=True) if d["text"] == "AoN")

        neighbors = get_neighbors(graph, dac_id)
        approved_edges = [edge for edge in neighbors["outgoing"] if edge["target"] == aon_id and edge["predicate"] == "APPROVED"]
        self.assertEqual(len(approved_edges), 1)
        self.assertEqual(len(approved_edges[0]["evidences"]), 2)

        details = get_entity_details(graph, dac_id)
        self.assertIsNotNone(details)
        self.assertEqual(details["entity_type"], "ORGANIZATION")

        # Unsupported edge with missing node must be ignored
        added_bad = add_relationships(graph, [{
            "subject": dac_id,
            "predicate": "APPROVED",
            "object": "nonexistent_node",
            "document_id": "docA",
            "page_number": 1,
            "evidence_sentence": "Fake sentence.",
        }])
        self.assertEqual(added_bad, 0)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            json_path = root / "graph.json"
            graphml_path = root / "graph.graphml"
            payload = export_graph_json(graph, json_path)
            export_graphml(graph, graphml_path)

            self.assertTrue(json_path.is_file())
            self.assertTrue(graphml_path.is_file())
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["node_count"], payload["node_count"])
            self.assertEqual(loaded["edge_count"], payload["edge_count"])


if __name__ == "__main__":
    unittest.main()
