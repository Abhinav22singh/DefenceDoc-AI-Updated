"""Modular, testable helpers for the offline DefenceDoc-AI Streamlit dashboard."""

from __future__ import annotations

import csv
import html
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

import networkx as nx
import psutil

from src.assistant_core import (
    APPROVED_PAGES_FILE,
    SCOPE_REFUSAL,
    answer_question,
    load_pages,
)
from src.multilingual.lang_detect import detect_language_and_script
from src.pipeline.document_pipeline import DocumentIntelligencePipeline
from src.preprocessing.check_dataset import validate_all_datasets
from src.retrieval.metadata_store import ALLOWED_APPROVAL_STATUSES, MetadataStore
from src.scope import prompt_refusal_reason

PROJECT_DIR = Path(__file__).resolve().parents[1]

PAGE_NAMES: tuple[str, ...] = (
    "Overview",
    "Document Library",
    "Document Upload",
    "Multilingual Search",
    "Entity Explorer",
    "Knowledge Graph",
    "Document Comparison",
    "Analytics",
    "Governance and Source Status",
    "About / System Information",
)


def create_pipeline_for_session(db_path: Path | str) -> DocumentIntelligencePipeline:
    """Initialize a session-isolated DocumentIntelligencePipeline."""
    return DocumentIntelligencePipeline(db_path=Path(db_path))


def list_eligible_documents(store: MetadataStore) -> list[dict[str, Any]]:
    """Return all APPROVED or SESSION_UPLOAD documents from SQLite."""
    with store._connect() as conn:
        rows = conn.execute(
            "SELECT * FROM documents ORDER BY created_at DESC, document_id"
        ).fetchall()
    return [
        dict(r)
        for r in rows
        if str(r["approval_status"]).strip().upper() in ALLOWED_APPROVAL_STATUSES
    ]


def process_uploaded_pdf_session(
    pipeline: DocumentIntelligencePipeline,
    pdf_bytes: bytes,
    document_id: str,
    source_name: str = "",
    document_type: str = "Session Upload",
) -> dict[str, Any]:
    """Validate and process an uploaded PDF strictly as an isolated SESSION_UPLOAD."""
    clean_id = (document_id or "").strip()
    if not clean_id:
        raise ValueError("Document ID must not be empty.")
    if not pdf_bytes:
        raise ValueError("Uploaded PDF file is empty.")

    meta = {
        "source_name": (source_name or "").strip() or clean_id,
        "document_type": (document_type or "").strip() or "Session Upload",
    }
    return pipeline.process_pdf_bytes(
        pdf_bytes=pdf_bytes,
        document_id=clean_id,
        document_metadata=meta,
        persist=True,
    )


def run_multilingual_search(
    pipeline: DocumentIntelligencePipeline,
    query: str,
    approved_pages: list[dict[str, Any]] | None = None,
    language: str | None = None,
    document_type: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Run scope-checked multilingual metadata search plus lexical Q&A fallback."""
    clean_query = (query or "").strip()
    if not clean_query:
        return {
            "refused": False,
            "refusal_message": "",
            "query_language": {"language": "unknown", "script": "Unknown", "is_mixed": False, "confidence": 0.0},
            "metadata_hits": [],
            "qa_response": None,
        }

    if prompt_refusal_reason(clean_query):
        return {
            "refused": True,
            "refusal_message": SCOPE_REFUSAL,
            "query_language": detect_language_and_script(clean_query),
            "metadata_hits": [],
            "qa_response": None,
        }

    lang_meta = detect_language_and_script(clean_query)
    lang_filter = None if not language or language == "All" else language
    type_filter = None if not document_type or document_type == "All" else document_type

    hits = pipeline.store.search_pages(
        clean_query,
        language=lang_filter,
        document_type=type_filter,
        limit=limit,
    )
    qa_resp = answer_question(clean_query, approved_pages) if approved_pages else None
    return {
        "refused": False,
        "refusal_message": "",
        "query_language": lang_meta,
        "metadata_hits": hits,
        "qa_response": qa_resp,
    }


def get_governance_snapshot(project_dir: Path = PROJECT_DIR) -> dict[str, Any]:
    """Read-only governance status from source_register.csv and validate_all_datasets()."""
    validation = validate_all_datasets(project_dir)
    source_rows: list[dict[str, str]] = []
    reg_path = project_dir / "data" / "source_register.csv"
    if reg_path.is_file():
        with reg_path.open("r", encoding="utf-8-sig", newline="") as fh:
            source_rows = list(csv.DictReader(fh))
    return {
        "validation": validation,
        "source_register": source_rows,
    }


def load_approved_corpus_safe(project_dir: Path = PROJECT_DIR) -> list[dict[str, Any]]:
    """Safely load approved_pages.jsonl if present, returning [] when empty or missing."""
    path = project_dir / "data" / "processed" / "approved_pages.jsonl"
    if not path.is_file():
        return []
    return load_pages(path)


def render_graph_svg(graph: nx.MultiDiGraph, width: int = 760, height: int = 420) -> str:
    """Render an offline, zero-dependency SVG visualization of the NetworkX graph."""
    if graph.number_of_nodes() == 0:
        return ""

    pos = nx.spring_layout(graph, seed=42) if graph.number_of_nodes() > 1 else {
        next(iter(graph.nodes)): (0.0, 0.0)
    }
    xs = [float(p[0]) for p in pos.values()]
    ys = [float(p[1]) for p in pos.values()]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    pad = 70

    def _scale(x: float, y: float) -> tuple[float, float]:
        sx = width / 2 if max_x == min_x else pad + (x - min_x) / (max_x - min_x) * (width - 2 * pad)
        sy = height / 2 if max_y == min_y else pad + (y - min_y) / (max_y - min_y) * (height - 2 * pad)
        return sx, sy

    type_colors = {
        "ORGANIZATION": "#1B365D",
        "ACRONYM": "#0D9488",
        "POLICY_OR_DOCUMENT": "#0B5ED7",
        "AMOUNT": "#D97706",
        "DATE": "#475569",
    }

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'style="background:#FFFFFF;border:1px solid #CBD5E1;border-radius:6px;">',
        '<defs><marker id="arrow" markerWidth="8" markerHeight="6" refX="16" refY="3" orient="auto">'
        '<polygon points="0 0, 8 3, 0 6" fill="#64748B"/></marker></defs>',
    ]

    for u, v, key, _ in graph.edges(keys=True, data=True):
        x1, y1 = _scale(*pos[u])
        x2, y2 = _scale(*pos[v])
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="#94A3B8" stroke-width="1.5" marker-end="url(#arrow)" />'
        )
        parts.append(
            f'<text x="{mx:.1f}" y="{my - 4:.1f}" font-size="10" fill="#334155" '
            f'font-family="sans-serif" text-anchor="middle">{html.escape(str(key))}</text>'
        )

    for nid, data in graph.nodes(data=True):
        cx, cy = _scale(*pos[nid])
        color = type_colors.get(str(data.get("entity_type", "")), "#0B5ED7")
        label = str(data.get("text", nid))[:24]
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="14" fill="{color}" stroke="#FFFFFF" stroke-width="2" />')
        parts.append(
            f'<text x="{cx:.1f}" y="{cy + 26:.1f}" font-size="10.5" font-weight="bold" '
            f'fill="#1E293B" font-family="sans-serif" text-anchor="middle">{html.escape(label)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def get_system_info(project_dir: Path = PROJECT_DIR) -> dict[str, Any]:
    """Collect host hardware and local model availability offline."""
    vm = psutil.virtual_memory()
    disk = shutil.disk_usage(project_dir)
    models_dir = project_dir / "models"
    local_models = sorted(p.name for p in models_dir.iterdir() if p.is_dir()) if models_dir.is_dir() else []
    gpu_info = "Not detected (CPU fallback active)"
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            gpu_info = proc.stdout.strip()
    except Exception:
        pass
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_physical": psutil.cpu_count(logical=False),
        "cpu_logical": os.cpu_count(),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "gpu": gpu_info,
        "local_models": local_models,
    }
