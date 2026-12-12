"""Streamlit UI for the Neo4j PC Build Compatibility & Bottleneck Advisor."""

from __future__ import annotations

import streamlit as st

from src.db import DatabaseConnectionError, get_database_name, get_driver
from src.engine import (
    BuildNotFoundError,
    InvalidInputError,
    check_build,
    evaluate_components,
    get_build_knowledge_subgraph,
    list_components_by_category,
    list_preset_builds,
)

PRESET_LABELS = {
    "Select a preset build...": "",
    "B001 — Balanced 1440p Gaming (All Compatible)": "B001",
    "B002 — Socket, DDR & Cooler Mismatch (IR-01/02/03)": "B002",
    "B003 — Underpowered PSU, 12VHPWR & Case Fit (IR-04/05)": "B003",
    "B004 — Severe CPU Bottleneck & Over Budget (IR-06/08)": "B004",
    "B005 — Thermal Limit & B550 BIOS Update (IR-03/07)": "B005",
    "B006 — Budget Esports AM4 Rig (All Compatible)": "B006",
    "B007 — Flagship 4K Creator Workstation (All Compatible)": "B007",
    "B008 — Ryzen 9000 BIOS & GPU Bottleneck (IR-06/07)": "B008",
}

CATEGORY_ORDER = ["CPU", "Motherboard", "RAM", "GPU", "PSU", "Case", "Cooler"]


@st.cache_resource
def get_app_driver():
    """Cache a single verified Neo4j driver across Streamlit reruns."""
    return get_driver()


def _init_session_state() -> None:
    defaults = {
        "build_id_input": "B001",
        "preset_report": None,
        "preset_error": None,
        "custom_report": None,
        "custom_error": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _on_preset_pick() -> None:
    choice = st.session_state.get("sidebar_preset_choice", "Select a preset build...")
    picked_id = PRESET_LABELS.get(choice, "")
    if picked_id:
        st.session_state["build_id_input"] = picked_id


def _escape_dot(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _build_knowledge_dot(subgraph: dict, report: dict) -> str:
    """Build a color-coded Graphviz DOT diagram showing components and ontology nodes."""
    error_comp_ids = {cid for f in report["errors"] for cid in f.get("components", [])}
    warn_comp_ids = {cid for f in report["warnings"] for cid in f.get("components", [])}

    ontology_colors = {
        "Socket": ("#4C1D95", "#C4B5FD"),
        "MemoryType": ("#0F766E", "#5EEAD4"),
        "FormFactor": ("#334155", "#CBD5E1"),
        "Chipset": ("#6D28D9", "#DDD6FE"),
        "PowerConnector": ("#9A3412", "#FDBA74"),
    }

    lines = [
        "digraph PCBuildKnowledgeGraph {",
        "  rankdir=LR;",
        '  bgcolor="transparent";',
        '  graph [pad="0.2", nodesep="0.35", ranksep="0.7"];',
        '  node [fontname="Helvetica", fontsize=10, fontcolor="#FFFFFF", penwidth=2];',
        '  edge [fontname="Helvetica", fontsize=8, color="#94A3B8", fontcolor="#CBD5E1", arrowsize=0.75];',
    ]

    # Component nodes
    for comp in subgraph["components"]:
        cid = comp["id"]
        if cid in error_comp_ids:
            fill, border, tag = "#B91C1C", "#FCA5A5", "ERROR"
        elif cid in warn_comp_ids:
            fill, border, tag = "#B45309", "#FCD34D", "WARNING"
        else:
            fill, border, tag = "#15803D", "#86EFAC", "OK"

        label = f"{_escape_dot(comp['category'])}: {_escape_dot(comp['id'])}\\n{_escape_dot(comp['name'])}\\n[${comp['price']} | {tag}]"
        lines.append(
            f'  "{_escape_dot(cid)}" [shape=box, style="rounded,filled", fillcolor="{fill}", color="{border}", label="{label}"];'
        )

    # Ontology nodes
    seen_ont: set[str] = set()
    for edge in subgraph["ontology_edges"]:
        ont_id = f"{edge['target_label']}::{edge['target_name']}"
        if ont_id not in seen_ont:
            seen_ont.add(ont_id)
            fill, border = ontology_colors.get(edge["target_label"], ("#334155", "#94A3B8"))
            label = f"{_escape_dot(edge['target_label'])}\\n{_escape_dot(edge['target_name'])}"
            lines.append(
                f'  "{_escape_dot(ont_id)}" [shape=ellipse, style="filled", fillcolor="{fill}", color="{border}", label="{label}"];'
            )

        edge_color = "#EF4444" if edge["source_id"] in error_comp_ids else "#64748B"
        lines.append(
            f'  "{_escape_dot(edge["source_id"])}" -> "{_escape_dot(ont_id)}" [label="{_escape_dot(edge["rel_type"])}", color="{edge_color}"];'
        )

    # Multi-hop BIOS update warning edges (Chipset -> CPU)
    for bios in subgraph["bios_edges"]:
        ont_id = f"Chipset::{bios['chipset']}"
        lines.append(
            f'  "{_escape_dot(ont_id)}" -> "{_escape_dot(bios["cpu_id"])}" '
            f'[label="NEEDS_BIOS_UPDATE", color="#F59E0B", fontcolor="#FCD34D", style="dashed", penwidth=2];'
        )

    lines.append("}")
    return "\n".join(lines)


def _render_sidebar(db_name: str, db_error: str | None) -> None:
    with st.sidebar:
        st.header("Connection Status")
        if db_error:
            st.error(f"Disconnected: {db_error}")
        else:
            st.success(f"Connected to Neo4j (`{db_name}`)")

        st.header("Demo Edge Cases")
        st.selectbox(
            "Quick-fill a preset build ID:",
            options=list(PRESET_LABELS.keys()),
            key="sidebar_preset_choice",
            on_change=_on_preset_pick,
        )

        st.header("Inference Rules")
        st.markdown(
            """
            - **IR-01 Socket Match:** CPU & Motherboard share a `(:Socket)`.
            - **IR-02 Memory Match:** 3-way RAM ↔ Motherboard ↔ CPU `(:MemoryType)`.
            - **IR-03 Cooler Check:** Socket support (`ERROR`) & `max_tdp >= cpu.tdp` (`WARNING`).
            - **IR-04 Physical Fit:** Case `(:FormFactor)` & `gpu.length_mm <= max_gpu_mm`.
            - **IR-05 Power Supply:** Peak TDP + 25% margin & native `12VHPWR` connector.
            - **IR-06 Bottleneck:** CPU vs GPU performance tier gap >= 2.
            - **IR-07 BIOS Update:** Multi-hop `Motherboard -> Chipset -> CPU` check.
            - **IR-08 Budget:** Total component cost vs target budget.
            """
        )


def _render_report(report: dict, driver, title_prefix: str = "") -> None:
    status = report["status"]
    header_title = report.get("build_name") or title_prefix or "Custom PC Build"
    build_id = report.get("build_id")
    if build_id:
        st.subheader(f"{build_id} — {header_title}")
        if report.get("description"):
            st.caption(report["description"])
    else:
        st.subheader(header_title)

    # Overall verdict banner
    if status == "COMPATIBLE":
        st.success("**VERDICT: COMPATIBLE** — All 8 Knowledge Graph inference rules passed with zero conflicts or warnings.")
    elif status == "COMPATIBLE_WITH_WARNINGS":
        st.warning(
            f"**VERDICT: COMPATIBLE WITH WARNINGS** — Build can assemble, but {len(report['warnings'])} advisory warning(s) were inferred."
        )
    else:
        st.error(
            f"**VERDICT: INCOMPATIBLE** — Found {len(report['errors'])} blocking compatibility error(s) and {len(report['warnings'])} warning(s)."
        )

    # Metrics row
    m1, m2, m3, m4, m5 = st.columns(5)
    budget_delta = f"Budget: ${report['budget']}" if report["budget"] > 0 else None
    m1.metric("Total Price", f"${report['total_price']}", delta=budget_delta, delta_color="off")
    m2.metric("Est. Peak Load", f"{report['peak_tdp']}W")
    m3.metric(
        "Selected PSU",
        f"{report['psu_wattage']}W",
        delta=f"Rec: {report['recommended_psu_w']}W",
        delta_color="off",
    )
    m4.metric("Errors", len(report["errors"]))
    m5.metric("Warnings", len(report["warnings"]))

    # Blocking Errors
    if report["errors"]:
        st.subheader(f":red[Blocking Compatibility Errors ({len(report['errors'])})]")
        for err in report["errors"]:
            st.error(f"**[{err['rule_id']}] {err['title']}:** {err['reason']}")

    # Advisory Warnings
    if report["warnings"]:
        st.subheader(f":orange[Advisory Warnings ({len(report['warnings'])})]")
        for warn in report["warnings"]:
            st.warning(f"**[{warn['rule_id']}] {warn['title']}:** {warn['reason']}")

    # Graph-Inferred Compatible Replacement Recommendations
    if report["recommendations"]:
        st.subheader("Smart Compatible Replacement Recommendations (Graph-Inferred)")
        for category, recs in report["recommendations"].items():
            st.markdown(f"**Suggested `{category}` replacements:**")
            rec_rows = [
                {
                    "ID": r["id"],
                    "Component": r["name"],
                    "Brand": r["brand"],
                    "Price": f"${r['price']}",
                    "Why It Fits": r["why"],
                }
                for r in recs
            ]
            st.dataframe(rec_rows, use_container_width=True, hide_index=True)

    # Live Knowledge Graph Visualization
    st.subheader("Live Knowledge Graph View")
    st.caption(
        "Boxes = Selected Hardware (Green = OK, Orange = Warning, Red = Error) | "
        "Ellipses = Ontology Nodes (Socket, MemoryType, FormFactor, Chipset, PowerConnector)"
    )
    if driver is not None:
        try:
            comp_ids = [c["id"] for c in report["components"]]
            subgraph = get_build_knowledge_subgraph(comp_ids, driver=driver)
            with st.container(border=True):
                st.graphviz_chart(_build_knowledge_dot(subgraph, report), use_container_width=True)
        except (InvalidInputError, DatabaseConnectionError) as exc:
            st.error(str(exc))

    # Components table
    with st.expander(f"Selected Components ({len(report['components'])})", expanded=True):
        rows = [
            {
                "Category": c["category"],
                "ID": c["id"],
                "Name": c["name"],
                "Brand": c["brand"],
                "Price": f"${c['price']}",
                "TDP (W)": c["tdp"] if c["tdp"] else "-",
                "Tier": c["tier"],
            }
            for c in report["components"]
        ]
        st.dataframe(rows, use_container_width=True, hide_index=True)


def main() -> None:
    st.set_page_config(page_title="PC Build Compatibility Advisor", layout="wide")
    _init_session_state()

    st.title("PC Build Compatibility & Bottleneck Inference System")
    st.write(
        "A Neo4j Knowledge Graph reasoning engine that validates hardware compatibility "
        "(sockets, 3-way RAM support, cooling TDP, case & GPU clearance, PSU headroom & 12VHPWR, "
        "chipset BIOS dependencies, bottlenecks, and budget) and infers compatible replacements."
    )

    db_name = get_database_name()
    driver = None
    db_error = None
    try:
        driver = get_app_driver()
    except DatabaseConnectionError as exc:
        db_error = str(exc)

    _render_sidebar(db_name, db_error)

    tab_preset, tab_custom = st.tabs(["Preset Build Inspector", "Interactive Custom PC Builder"])

    # --- TAB 1: Preset Build Inspector ---
    with tab_preset:
        col_in, col_btn = st.columns([3, 1], vertical_alignment="bottom")
        with col_in:
            st.text_input(
                "Preset Build ID (B001 – B008)",
                key="build_id_input",
                placeholder="Enter Build ID (e.g., B001, B002, B003)",
            )
        with col_btn:
            check_clicked = st.button("Check Compatibility", type="primary", use_container_width=True)

        if check_clicked:
            st.session_state["preset_error"] = None
            if driver is None:
                st.session_state["preset_error"] = db_error or "Neo4j database is not reachable."
                st.session_state["preset_report"] = None
            else:
                try:
                    report = check_build(st.session_state["build_id_input"], driver=driver)
                    st.session_state["preset_report"] = report
                except (InvalidInputError, BuildNotFoundError, DatabaseConnectionError) as exc:
                    st.session_state["preset_error"] = str(exc)
                    st.session_state["preset_report"] = None

        if st.session_state["preset_error"]:
            st.error(st.session_state["preset_error"])
        elif st.session_state["preset_report"]:
            _render_report(st.session_state["preset_report"], driver=driver)
        else:
            if driver is not None:
                try:
                    presets = list_preset_builds(driver=driver)
                    st.info("Enter a Build ID above (or pick one from the sidebar) and click **Check Compatibility**.")
                    st.dataframe(
                        [
                            {
                                "ID": b["id"],
                                "Build Name": b["name"],
                                "Purpose": b["purpose"],
                                "Budget": f"${b['budget']}",
                                "Scenario": b["description"],
                            }
                            for b in presets
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )
                except DatabaseConnectionError as exc:
                    st.error(str(exc))

    # --- TAB 2: Interactive Custom PC Builder ---
    with tab_custom:
        if driver is None:
            st.error(db_error or "Neo4j database is not reachable.")
        else:
            try:
                catalog = list_components_by_category(driver=driver)
            except DatabaseConnectionError as exc:
                st.error(str(exc))
                catalog = None

            if catalog:
                st.write("Mix and match any hardware components below to run live Neo4j compatibility inference:")
                selected_ids: list[str] = []
                col_left, col_right = st.columns(2)
                for idx, cat in enumerate(CATEGORY_ORDER):
                    items = catalog.get(cat, [])
                    options = {c["id"]: f"{c['name']} (${c['price']})" for c in items}
                    target_col = col_left if idx % 2 == 0 else col_right
                    with target_col:
                        chosen = st.selectbox(
                            cat,
                            options=list(options.keys()),
                            format_func=lambda cid, opt=options: opt[cid],
                            key=f"custom_{cat}",
                        )
                        if chosen:
                            selected_ids.append(chosen)

                c_budget, c_purpose = st.columns(2)
                with c_budget:
                    custom_budget = st.number_input("Target Budget ($)", min_value=0, max_value=10000, value=1500, step=50)
                with c_purpose:
                    custom_purpose = st.selectbox("Workload Purpose", options=["gaming", "workstation"])

                if st.button("Analyze Custom Build", type="primary"):
                    st.session_state["custom_error"] = None
                    try:
                        st.session_state["custom_report"] = evaluate_components(
                            selected_ids,
                            budget=int(custom_budget),
                            purpose=custom_purpose,
                            driver=driver,
                        )
                    except (InvalidInputError, DatabaseConnectionError) as exc:
                        st.session_state["custom_error"] = str(exc)
                        st.session_state["custom_report"] = None

                if st.session_state["custom_error"]:
                    st.error(st.session_state["custom_error"])
                elif st.session_state["custom_report"]:
                    _render_report(
                        st.session_state["custom_report"],
                        driver=driver,
                        title_prefix="Custom PC Build Analysis",
                    )


if __name__ == "__main__":
    main()
