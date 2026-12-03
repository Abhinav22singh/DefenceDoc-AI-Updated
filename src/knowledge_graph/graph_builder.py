"""Deterministic NetworkX knowledge graph builder with multi-evidence edge preservation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import networkx as nx


def create_graph() -> nx.MultiDiGraph:
    """Create an empty directed multigraph for evidence-grounded defence entities."""
    return nx.MultiDiGraph()


def add_entities(graph: nx.MultiDiGraph, entities: list[dict[str, Any]]) -> int:
    """Add or merge entity nodes deterministically, preserving all document/page mentions."""
    added = 0
    for ent in sorted(entities, key=lambda e: (str(e["entity_id"]), str(e["document_id"]), int(e["page_number"]))):
        eid = str(ent["entity_id"])
        mention = {
            "document_id": str(ent["document_id"]),
            "page_number": int(ent["page_number"]),
            "evidence_sentence": str(ent.get("evidence_sentence", "")),
            "confidence": float(ent.get("confidence", 0.0)),
        }
        if eid not in graph:
            graph.add_node(
                eid,
                entity_id=eid,
                entity_type=str(ent["entity_type"]),
                text=str(ent["text"]),
                normalized_text=str(ent.get("normalized_text", ent["text"])),
                language=str(ent.get("language", "unknown")),
                mentions=[mention],
            )
            added += 1
        else:
            existing_mentions = graph.nodes[eid].setdefault("mentions", [])
            if mention not in existing_mentions:
                existing_mentions.append(mention)
    return added


def add_relationships(graph: nx.MultiDiGraph, relationships: list[dict[str, Any]]) -> int:
    """Add verified relationship edges only between existing nodes, preserving all evidence."""
    added_evidences = 0
    ordered = sorted(
        relationships,
        key=lambda r: (
            str(r["subject"]),
            str(r["predicate"]),
            str(r["object"]),
            str(r["document_id"]),
            int(r["page_number"]),
        ),
    )
    for rel in ordered:
        subj = str(rel.get("subject", ""))
        obj = str(rel.get("object", ""))
        pred = str(rel.get("predicate", ""))
        if not subj or not obj or not pred:
            continue
        if subj not in graph or obj not in graph or subj == obj:
            continue
        evidence = {
            "document_id": str(rel["document_id"]),
            "page_number": int(rel["page_number"]),
            "evidence_sentence": str(rel["evidence_sentence"]),
            "confidence": float(rel.get("confidence", 0.0)),
        }
        if not evidence["evidence_sentence"].strip():
            continue

        if graph.has_edge(subj, obj, key=pred):
            edge_data = graph[subj][obj][pred]
            evidences = edge_data.setdefault("evidences", [])
            if evidence not in evidences:
                evidences.append(evidence)
                added_evidences += 1
        else:
            graph.add_edge(
                subj,
                obj,
                key=pred,
                predicate=pred,
                document_id=evidence["document_id"],
                page_number=evidence["page_number"],
                evidence_sentence=evidence["evidence_sentence"],
                evidences=[evidence],
            )
            added_evidences += 1
    return added_evidences


def get_neighbors(graph: nx.MultiDiGraph, entity_id: str) -> dict[str, list[dict[str, Any]]]:
    """Return outgoing and incoming edges with full evidence lists for an entity."""
    if entity_id not in graph:
        return {"outgoing": [], "incoming": []}

    outgoing = []
    for _, target, key, data in sorted(graph.out_edges(entity_id, keys=True, data=True)):
        outgoing.append({
            "target": target,
            "target_text": graph.nodes[target].get("text", target),
            "target_type": graph.nodes[target].get("entity_type", ""),
            "predicate": key,
            "evidences": list(data.get("evidences", [])),
        })

    incoming = []
    for source, _, key, data in sorted(graph.in_edges(entity_id, keys=True, data=True)):
        incoming.append({
            "source": source,
            "source_text": graph.nodes[source].get("text", source),
            "source_type": graph.nodes[source].get("entity_type", ""),
            "predicate": key,
            "evidences": list(data.get("evidences", [])),
        })

    return {"outgoing": outgoing, "incoming": incoming}


def get_entity_details(graph: nx.MultiDiGraph, entity_id: str) -> dict[str, Any] | None:
    """Return node attributes and connected relationships, or None if absent."""
    if entity_id not in graph:
        return None
    node = dict(graph.nodes[entity_id])
    neighbors = get_neighbors(graph, entity_id)
    return {**node, **neighbors}


def export_graph_json(graph: nx.MultiDiGraph, output_path: Path | str | None = None) -> dict[str, Any]:
    """Export deterministic JSON representation of all nodes and multi-evidence edges."""
    nodes = [
        dict(graph.nodes[nid])
        for nid in sorted(graph.nodes)
    ]
    edges = [
        {
            "subject": u,
            "predicate": key,
            "object": v,
            "document_id": data.get("document_id", ""),
            "page_number": data.get("page_number", 0),
            "evidence_sentence": data.get("evidence_sentence", ""),
            "evidences": list(data.get("evidences", [])),
        }
        for u, v, key, data in sorted(
            graph.edges(keys=True, data=True),
            key=lambda item: (str(item[0]), str(item[2]), str(item[1])),
        )
    ]
    payload = {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
    }
    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def export_graphml(graph: nx.MultiDiGraph, output_path: Path | str) -> Path:
    """Export GraphML with scalar-serialized mention/evidence attributes."""
    scalar_graph = nx.MultiDiGraph()
    for nid in sorted(graph.nodes):
        attrs = graph.nodes[nid]
        scalar_graph.add_node(
            nid,
            entity_id=str(attrs.get("entity_id", nid)),
            entity_type=str(attrs.get("entity_type", "")),
            text=str(attrs.get("text", "")),
            normalized_text=str(attrs.get("normalized_text", "")),
            language=str(attrs.get("language", "")),
            mentions_json=json.dumps(attrs.get("mentions", []), ensure_ascii=False),
        )
    for u, v, key, data in sorted(
        graph.edges(keys=True, data=True),
        key=lambda item: (str(item[0]), str(item[2]), str(item[1])),
    ):
        scalar_graph.add_edge(
            u,
            v,
            key=str(key),
            predicate=str(data.get("predicate", key)),
            document_id=str(data.get("document_id", "")),
            page_number=int(data.get("page_number", 0)),
            evidence_sentence=str(data.get("evidence_sentence", "")),
            evidences_json=json.dumps(data.get("evidences", []), ensure_ascii=False),
        )
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    nx.write_graphml(scalar_graph, str(out))
    return out
