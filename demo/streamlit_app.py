"""Offline DefenceDoc-AI Document Intelligence Platform (Streamlit UI)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from demo.dashboard_helpers import (
    PAGE_NAMES,
    create_pipeline_for_session,
    get_governance_snapshot,
    get_system_info,
    list_eligible_documents,
    load_approved_corpus_safe,
    process_uploaded_pdf_session,
    render_graph_svg,
    run_multilingual_search,
)
from src.acronym.acronym_expander import disambiguate_acronyms
from src.summarizer.summarizer import summarize_by_page, summarize_document


st.set_page_config(
    page_title="DefenceDoc-AI | Offline Document Intelligence Platform",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp { background-color: #F8FAFC; color: #1E293B; }
    section[data-testid="stSidebar"] { background-color: #FFFFFF; border-right: 1px solid #E2E8F0; }
    h1, h2, h3 { color: #1B365D; }
    .gov-banner {
        background-color: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-left: 6px solid #0D9488;
        padding: 0.9rem 1.2rem;
        border-radius: 6px;
        margin-bottom: 1rem;
    }
    .gov-banner h1 { margin: 0; font-size: 1.55rem; color: #1B365D; }
    .gov-banner p { margin: 0.2rem 0 0 0; font-size: 0.92rem; color: #475569; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _get_session_pipeline():
    if "session_db_path" not in st.session_state:
        tmp_dir = Path(tempfile.mkdtemp(prefix="defencedoc_ui_"))
        st.session_state["session_db_path"] = str(tmp_dir / "session_metadata.sqlite3")
    if "pipeline" not in st.session_state:
        st.session_state["pipeline"] = create_pipeline_for_session(st.session_state["session_db_path"])
    return st.session_state["pipeline"]


def _render_header() -> None:
    st.markdown(
        """
        <div class="gov-banner">
            <h1>DefenceDoc-AI — Offline Document Intelligence Platform</h1>
            <p>Deterministic Offline Retrieval, Multilingual Indexing, NER, Knowledge Graph &amp; Evidence-Linked Comparison</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    _render_header()
    pipeline = _get_session_pipeline()
    gov = get_governance_snapshot(PROJECT_DIR)
    val = gov["validation"]
    counts = val["counts"]
    approved_pages = load_approved_corpus_safe(PROJECT_DIR)
    eligible_docs = list_eligible_documents(pipeline.store)

    if "last_comparison" not in st.session_state:
        st.session_state["last_comparison"] = None

    with st.sidebar:
        st.header("Navigation")
        selected_page = st.radio("Select Section", list(PAGE_NAMES), label_visibility="collapsed")
        st.divider()
        st.success("Offline Mode: Active")
        st.caption(f"Approved Sources: {counts['source_register_approved']} / {counts['source_register_total']}")
        st.caption(f"Approved Corpus Pages: {counts['approved_pages']}")
        st.caption(f"Session Indexed Docs: {len(eligible_docs)}")
        st.caption(f"Graph Nodes / Edges: {pipeline.graph.number_of_nodes()} / {pipeline.graph.number_of_edges()}")

    # 1. Overview
    if selected_page == "Overview":
        st.subheader("Platform Overview")
        st.write(
            "DefenceDoc-AI operates 100% offline. Approved corpus documents are governed by "
            "`data/source_register.csv`, while user-uploaded public PDFs are processed in an "
            "isolated per-session SQLite store (`SESSION_UPLOAD`) and never promoted to training data."
        )
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Approved Sources", f"{counts['source_register_approved']} / {counts['source_register_total']}")
        c2.metric("Approved Corpus Pages", counts["approved_pages"])
        c3.metric("Session Indexed Docs", len(eligible_docs))
        c4.metric("Knowledge Graph Nodes", pipeline.graph.number_of_nodes())

        if val["governance_blockers"]:
            st.warning("Active Corpus Governance Blockers:")
            for b in val["governance_blockers"]:
                st.write(f"- {b}")

        st.subheader("Quick Acronym Lookup & Disambiguation")
        acr_query = st.text_input("Enter procurement acronym or sentence:", placeholder="e.g., DAC accorded AoN prior to L1")
        if st.button("Expand Acronym", key="ov_acr") and acr_query.strip():
            hits = disambiguate_acronyms(acr_query, include_reference=True)
            if not hits:
                st.info("No verified procurement acronym found. Unknown expansions are not invented.")
            else:
                for item in hits:
                    st.markdown(
                        f"**{item['acronym']}** — {item['full_form']} (`{item['verification_status']}`)  \n"
                        f"*Procurement:* {item['contextual_meaning']} | *Civilian:* {item['civilian_meaning'] or 'None'}"
                    )

    # 2. Document Library
    elif selected_page == "Document Library":
        st.subheader("Document Library (Eligible Indexed Records)")
        if not eligible_docs:
            st.info("No documents indexed in this session yet. Upload a public PDF in 'Document Upload' to begin.")
        else:
            lang_opts = ["All"] + sorted({d["language"] for d in eligible_docs})
            type_opts = ["All"] + sorted({d["document_type"] for d in eligible_docs})
            f1, f2 = st.columns(2)
            sel_lang = f1.selectbox("Filter by Language", lang_opts)
            sel_type = f2.selectbox("Filter by Document Type", type_opts)

            filtered = [
                d for d in eligible_docs
                if (sel_lang == "All" or d["language"] == sel_lang)
                and (sel_type == "All" or d["document_type"] == sel_type)
            ]
            st.dataframe(pd.DataFrame(filtered), use_container_width=True, hide_index=True)

            doc_ids = [d["document_id"] for d in filtered]
            if doc_ids:
                chosen = st.selectbox("Summarize Indexed Document", doc_ids)
                if st.button("Generate Extractive Summary", key="lib_sum"):
                    with pipeline.store._connect() as conn:
                        rows = [
                            {"document_id": r["document_id"], "page_number": r["page_number"], "text": r["original_text"]}
                            for r in conn.execute(
                                "SELECT document_id, page_number, original_text FROM document_pages WHERE document_id = ? ORDER BY page_number",
                                (chosen,),
                            ).fetchall()
                        ]
                    resp = summarize_document(rows, max_sentences=5, max_words=120)
                    st.write(resp.answer)
                    with st.expander("Page-Wise Summary"):
                        for ps in summarize_by_page(rows, max_sentences_per_page=2, max_words_per_page=80):
                            st.markdown(f"**Page {ps['page_number']}:** {ps['summary']}")

    # 3. Document Upload
    elif selected_page == "Document Upload":
        st.subheader("Session Document Upload (Public, Non-Classified PDFs Only)")
        st.info(
            "Uploaded PDFs are processed as isolated `SESSION_UPLOAD` records in your temporary "
            "session database. They are never written to `approved_pages.jsonl` or `source_register.csv`."
        )
        uploaded = st.file_uploader("Choose a public PDF file", type=["pdf"])
        col_u1, col_u2, col_u3 = st.columns(3)
        default_id = Path(uploaded.name).stem if uploaded is not None else ""
        doc_id_in = col_u1.text_input("Document ID", value=default_id)
        src_name_in = col_u2.text_input("Source Name", value=default_id)
        doc_type_in = col_u3.text_input("Document Type", value="Session Upload")

        if st.button("Process & Index PDF", key="upload_btn"):
            if uploaded is None:
                st.warning("Please select a PDF file first.")
            else:
                try:
                    with st.spinner("Extracting text, detecting language, extracting entities & relations..."):
                        res = process_uploaded_pdf_session(
                            pipeline,
                            uploaded.getvalue(),
                            document_id=doc_id_in,
                            source_name=src_name_in,
                            document_type=doc_type_in,
                        )
                    if res.get("extraction_errors"):
                        for err in res["extraction_errors"]:
                            st.error(err)
                    st.success(
                        f"Processed `{res['document_id']}` ({res['language']} / {res['script']}): "
                        f"{res['processed_page_count']} pages, {len(res['entities'])} entities, "
                        f"{len(res['relationships'])} relationships."
                    )
                    if res["scope_blocked_pages"]:
                        st.warning(f"Scope-blocked pages skipped: {res['scope_blocked_pages']}")
                except Exception as exc:
                    st.error(f"Processing failed safely (no partial records persisted): {exc}")

    # 4. Multilingual Search
    elif selected_page == "Multilingual Search":
        st.subheader("Multilingual Metadata & Evidence Search")
        q_col1, q_col2, q_col3 = st.columns([2, 1, 1])
        query = q_col1.text_input("Search query (English or supported Indian scripts):", placeholder="e.g., AoN or সরকারি নীতি")
        lang_filter = q_col2.selectbox("Language Filter", ["All", "en", "hi", "bn", "gu", "mr", "pa", "ta", "te", "kn", "ml", "ur"])
        type_filter = q_col3.selectbox("Document Type", ["All"] + sorted({d["document_type"] for d in eligible_docs}))

        if st.button("Search", key="search_btn") and query.strip():
            res = run_multilingual_search(
                pipeline,
                query,
                approved_pages=approved_pages,
                language=lang_filter,
                document_type=type_filter,
            )
            ql = res["query_language"]
            st.caption(f"Detected Query Language: `{ql['language']}` | Script: `{ql['script']}` | Mixed: `{ql['is_mixed']}`")
            if res["refused"]:
                st.error(res["refusal_message"])
            else:
                hits = res["metadata_hits"]
                if not hits:
                    st.info("No matching indexed pages found.")
                else:
                    for h in hits:
                        with st.container(border=True):
                            st.markdown(f"**[{h['document_id']}, p. {h['page_number']}]** (`{h['language']}` / `{h['script']}`)")
                            st.write(h["original_text"][:1000])
                if res["qa_response"] and res["qa_response"].supported:
                    st.markdown("#### Grounded Corpus Answer")
                    st.write(res["qa_response"].answer)

    # 5. Entity Explorer
    elif selected_page == "Entity Explorer":
        st.subheader("Structured Entity Explorer")
        all_ents = pipeline.store.get_entities()
        if not all_ents:
            st.info("No entities extracted yet. Process a document in 'Document Upload' first.")
        else:
            e1, e2, e3 = st.columns(3)
            ent_types = ["All"] + sorted({e["entity_type"] for e in all_ents})
            ent_langs = ["All"] + sorted({e["language"] for e in all_ents})
            ent_docs = ["All"] + sorted({e["document_id"] for e in all_ents})
            f_type = e1.selectbox("Entity Type", ent_types)
            f_lang = e2.selectbox("Language", ent_langs)
            f_doc = e3.selectbox("Document ID", ent_docs)

            shown = [
                e for e in all_ents
                if (f_type == "All" or e["entity_type"] == f_type)
                and (f_lang == "All" or e["language"] == f_lang)
                and (f_doc == "All" or e["document_id"] == f_doc)
            ]
            st.dataframe(
                pd.DataFrame([
                    {
                        "Entity": e["entity_text"],
                        "Type": e["entity_type"],
                        "Document": e["document_id"],
                        "Page": e["page_number"],
                        "Language": e["language"],
                        "Evidence Sentence": e["evidence_sentence"],
                    }
                    for e in shown
                ]),
                use_container_width=True,
                hide_index=True,
            )

    # 6. Knowledge Graph
    elif selected_page == "Knowledge Graph":
        st.subheader("Offline Knowledge Graph (NetworkX)")
        if pipeline.graph.number_of_nodes() == 0:
            st.info("Knowledge graph is empty. Process at least one document in 'Document Upload'.")
        else:
            svg = render_graph_svg(pipeline.graph)
            components.html(svg, height=440, scrolling=True)

            node_map = {
                f"{d.get('text', nid)} ({d.get('entity_type', '')})": nid
                for nid, d in sorted(pipeline.graph.nodes(data=True), key=lambda x: str(x[1].get("text", x[0])))
            }
            selected_label = st.selectbox("Inspect Entity & Neighbors", list(node_map.keys()))
            details = pipeline.query_entity(node_map[selected_label])
            if details:
                c_out, c_in = st.columns(2)
                with c_out:
                    st.markdown("**Outgoing Relationships**")
                    if not details["outgoing"]:
                        st.write("None")
                    for edge in details["outgoing"]:
                        st.write(f"- `{edge['predicate']}` → **{edge['target_text']}** ({len(edge['evidences'])} evidence item(s))")
                with c_in:
                    st.markdown("**Incoming Relationships**")
                    if not details["incoming"]:
                        st.write("None")
                    for edge in details["incoming"]:
                        st.write(f"- **{edge['source_text']}** `{edge['predicate']}` → ({len(edge['evidences'])} evidence item(s))")

    # 7. Document Comparison
    elif selected_page == "Document Comparison":
        st.subheader("Evidence-Linked Document Comparison")
        if len(eligible_docs) < 2:
            st.info("Index at least 2 documents in 'Document Upload' to compare them side-by-side.")
        else:
            doc_ids = [d["document_id"] for d in eligible_docs]
            c1, c2 = st.columns(2)
            doc_a = c1.selectbox("Document A", doc_ids, index=0)
            doc_b = c2.selectbox("Document B", doc_ids, index=min(1, len(doc_ids) - 1))

            if st.button("Compare Documents", key="cmp_btn"):
                if doc_a == doc_b:
                    st.warning("Select two different documents for comparison.")
                else:
                    try:
                        st.session_state["last_comparison"] = pipeline.compare_indexed_documents(doc_a, doc_b)
                    except Exception as exc:
                        st.error(f"Comparison blocked: {exc}")

            comp = st.session_state.get("last_comparison")
            if comp:
                summary = comp["summary"]
                st.markdown("#### Comparison Summary")
                m1, m2, m3 = st.columns(3)
                m1.write({"Sentences": summary["sentence_counts"]})
                m2.write({"Entities": summary["entity_counts"]})
                m3.write({"Relationships": summary["relationship_counts"]})

                cat_filter = st.multiselect(
                    "Filter Categories",
                    ["ADDED", "REMOVED", "MODIFIED", "UNCHANGED", "UNCERTAIN"],
                    default=["ADDED", "REMOVED", "MODIFIED", "UNCERTAIN"],
                )
                filtered_sents = [d for d in comp["sentence_diffs"] if d["category"] in set(cat_filter)]
                st.dataframe(pd.DataFrame(filtered_sents), use_container_width=True, hide_index=True)

    # 8. Analytics
    elif selected_page == "Analytics":
        st.subheader("Indexed Document & Extraction Analytics")
        analytics = pipeline.get_analytics(comparison_result=st.session_state.get("last_comparison"))
        docs_stats = analytics["documents"]
        if docs_stats["total_documents"] == 0:
            st.info("No indexed records yet. Metrics and charts will appear after processing a document.")
        else:
            a1, a2, a3, a4 = st.columns(4)
            a1.metric("Eligible Documents", docs_stats["total_documents"])
            a2.metric("Pages Indexed", docs_stats["total_pages"])
            a3.metric("Extracted Entities", analytics["entities"]["total_entities"])
            a4.metric("Grounded Relationships", analytics["relationships"]["total_relationships"])

            ch1, ch2 = st.columns(2)
            with ch1:
                st.markdown("**Entities by Type**")
                if analytics["entities"]["by_entity_type"]:
                    st.bar_chart(pd.Series(analytics["entities"]["by_entity_type"]))
                else:
                    st.write("No entities extracted.")
            with ch2:
                st.markdown("**Language Distribution**")
                if analytics["languages"]["by_language"]:
                    st.bar_chart(pd.Series(analytics["languages"]["by_language"]))
                else:
                    st.write("No language data.")

            if analytics["relationships"]["by_predicate"]:
                st.markdown("**Relationships by Predicate**")
                st.bar_chart(pd.Series(analytics["relationships"]["by_predicate"]))

    # 9. Governance and Source Status
    elif selected_page == "Governance and Source Status":
        st.subheader("Governance & Source Register Status (Read-Only)")
        st.info(
            "Source approval statuses in `data/source_register.csv` are strictly read-only in the dashboard. "
            "Session uploads (`SESSION_UPLOAD`) remain isolated and are never added to `approved_pages.jsonl`."
        )
        g1, g2, g3 = st.columns(3)
        g1.metric("Approved Sources", counts["source_register_approved"])
        g2.metric("Pending Review Sources", counts["source_register_pending"])
        g3.metric("Blocked Pending Permission", counts["source_register_blocked"])

        if gov["source_register"]:
            st.dataframe(pd.DataFrame(gov["source_register"]), use_container_width=True, hide_index=True)

        st.markdown("#### Scope & Refusal Controls")
        st.write(
            f"- Deterministic refusal suite (`data/test/refusal_prompts.jsonl`): **{counts['refusal_prompts']}** prompts.\n"
            "- Pre-retrieval and post-generation filters block weapon construction, munitions, CBRN, targeting, offensive cyber, and restricted/classified queries."
        )

    # 10. About / System Information
    elif selected_page == "About / System Information":
        st.subheader("About & System Information")
        info = get_system_info(PROJECT_DIR)
        st.write(f"- **OS:** {info['os']}")
        st.write(f"- **Python:** {info['python']}")
        st.write(f"- **CPU Cores:** {info['cpu_physical']} physical / {info['cpu_logical']} logical")
        st.write(f"- **System RAM:** {info['ram_total_gb']} GB total ({info['ram_available_gb']} GB available)")
        st.write(f"- **GPU:** {info['gpu']}")
        st.write(f"- **Disk Free:** {info['disk_free_gb']} GB")
        st.write(f"- **Local SLM Weights (`models/`):** {', '.join(info['local_models']) if info['local_models'] else 'None cached (deterministic offline baseline active)'}")


if __name__ == "__main__":
    main()
