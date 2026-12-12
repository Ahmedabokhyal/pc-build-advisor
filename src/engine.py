"""PC Build Compatibility & Bottleneck Inference Engine."""

from __future__ import annotations

import math

from neo4j.exceptions import Neo4jError, ServiceUnavailable

from src.config import (
    BASE_SYSTEM_OVERHEAD_W,
    BOTTLENECK_TIER_GAP,
    PSU_SAFETY_MARGIN,
    REQUIRED_CATEGORIES,
)
from src.db import DatabaseConnectionError, get_cached_driver, get_database_name
from src.rules import (
    IR_01_SOCKET_MATCH,
    IR_02_MEMORY_COMPATIBILITY,
    IR_03_COOLER_COMPATIBILITY,
    IR_04_PHYSICAL_FIT,
    IR_05_POWER_SUPPLY,
    IR_06_BOTTLENECK,
    IR_07_BIOS_UPDATE,
    IR_08_BUDGET_CHECK,
    RECOMMEND_CASES,
    RECOMMEND_COOLERS,
    RECOMMEND_MOTHERBOARDS,
    RECOMMEND_PSUS,
    RECOMMEND_RAM,
)

STATUS_PRIORITY = {
    "INCOMPATIBLE": 3,
    "COMPATIBLE_WITH_WARNINGS": 2,
    "COMPATIBLE": 1,
}


class BuildNotFoundError(LookupError):
    """Raised when a requested preset build ID does not exist in the graph."""


class InvalidInputError(ValueError):
    """Raised when user-supplied input (build ID or component list) is invalid."""


def normalize_build_id(build_id: str) -> str:
    """Strip whitespace and uppercase a build ID, raising InvalidInputError if empty."""
    if not isinstance(build_id, str) or not build_id.strip():
        raise InvalidInputError("Please enter a valid Build ID (for example, B001).")
    return build_id.strip().upper()


def decide_build_status(findings: list[dict]) -> str:
    """Choose overall build verdict from rule findings by severity priority.

    Priority: INCOMPATIBLE (any ERROR) > COMPATIBLE_WITH_WARNINGS (any WARNING) > COMPATIBLE.
    """
    has_error = any(f.get("severity") == "ERROR" for f in findings)
    if has_error:
        return "INCOMPATIBLE"
    has_warning = any(f.get("severity") == "WARNING" for f in findings)
    if has_warning:
        return "COMPATIBLE_WITH_WARNINGS"
    return "COMPATIBLE"


def list_preset_builds(driver=None) -> list[dict]:
    """Return all preset builds stored in Neo4j ordered by ID."""
    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()
    try:
        with active_driver.session(database=db_name) as session:
            return session.run(
                "MATCH (b:Build) "
                "RETURN b.id AS id, b.name AS name, b.budget AS budget, "
                "       b.purpose AS purpose, b.description AS description "
                "ORDER BY b.id"
            ).data()
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(f"Failed to list preset builds: {exc}") from exc


def list_components_by_category(driver=None) -> dict[str, list[dict]]:
    """Return all hardware components grouped by category."""
    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()
    try:
        with active_driver.session(database=db_name) as session:
            rows = session.run(
                "MATCH (c:Component) "
                "RETURN c.id AS id, c.name AS name, c.category AS category, "
                "       c.brand AS brand, c.price AS price, c.tdp AS tdp, "
                "       c.tier AS tier, c.length_mm AS length_mm, "
                "       c.max_gpu_mm AS max_gpu_mm, c.wattage AS wattage, "
                "       c.max_tdp AS max_tdp "
                "ORDER BY c.category, c.price, c.id"
            ).data()
            grouped: dict[str, list[dict]] = {cat: [] for cat in REQUIRED_CATEGORIES}
            for row in rows:
                grouped.setdefault(row["category"], []).append(row)
            return grouped
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(f"Failed to list components: {exc}") from exc


def evaluate_components(
    component_ids: list[str],
    budget: int = 0,
    purpose: str = "gaming",
    driver=None,
) -> dict:
    """Run inference rules IR-01..IR-08 against a list of component IDs."""
    cleaned_ids = sorted({c.strip().upper() for c in (component_ids or []) if isinstance(c, str) and c.strip()})
    if not cleaned_ids:
        raise InvalidInputError("Select at least one component to evaluate.")

    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()

    try:
        with active_driver.session(database=db_name) as session:
            components = session.run(
                "MATCH (c:Component) WHERE c.id IN $component_ids "
                "RETURN c.id AS id, c.name AS name, c.category AS category, "
                "       c.brand AS brand, c.price AS price, c.tdp AS tdp, "
                "       c.tier AS tier, c.length_mm AS length_mm, "
                "       c.max_gpu_mm AS max_gpu_mm, c.wattage AS wattage, "
                "       c.max_tdp AS max_tdp "
                "ORDER BY c.category, c.id",
                component_ids=cleaned_ids,
            ).data()

            found_ids = {c["id"] for c in components}
            missing_ids = [cid for cid in cleaned_ids if cid not in found_ids]
            if missing_ids:
                raise InvalidInputError(f"Unknown component ID(s): {', '.join(missing_ids)}.")

            findings: list[dict] = []
            rule_specs = [
                (IR_01_SOCKET_MATCH, {"component_ids": cleaned_ids}),
                (IR_02_MEMORY_COMPATIBILITY, {"component_ids": cleaned_ids}),
                (IR_03_COOLER_COMPATIBILITY, {"component_ids": cleaned_ids}),
                (IR_04_PHYSICAL_FIT, {"component_ids": cleaned_ids}),
                (
                    IR_05_POWER_SUPPLY,
                    {
                        "component_ids": cleaned_ids,
                        "base_overhead_w": BASE_SYSTEM_OVERHEAD_W,
                        "safety_margin": PSU_SAFETY_MARGIN,
                    },
                ),
                (
                    IR_06_BOTTLENECK,
                    {
                        "component_ids": cleaned_ids,
                        "tier_gap": BOTTLENECK_TIER_GAP,
                        "purpose": purpose.strip().lower() if purpose else "gaming",
                    },
                ),
                (IR_07_BIOS_UPDATE, {"component_ids": cleaned_ids}),
                (
                    IR_08_BUDGET_CHECK,
                    {"component_ids": cleaned_ids, "budget": int(budget or 0)},
                ),
            ]
            for query, params in rule_specs:
                for row in session.run(query, **params).data():
                    findings.append(row)

            # Collect graph-inferred compatible replacements for flagged categories
            categories_to_fix = {
                f["category_to_fix"]
                for f in findings
                if f.get("category_to_fix") in {"Motherboard", "RAM", "Cooler", "Case", "PSU"}
            }
            recommender_map = {
                "Motherboard": (RECOMMEND_MOTHERBOARDS, {"component_ids": cleaned_ids}),
                "RAM": (RECOMMEND_RAM, {"component_ids": cleaned_ids}),
                "Cooler": (RECOMMEND_COOLERS, {"component_ids": cleaned_ids}),
                "Case": (RECOMMEND_CASES, {"component_ids": cleaned_ids}),
                "PSU": (
                    RECOMMEND_PSUS,
                    {
                        "component_ids": cleaned_ids,
                        "base_overhead_w": BASE_SYSTEM_OVERHEAD_W,
                        "safety_margin": PSU_SAFETY_MARGIN,
                    },
                ),
            }
            recommendations: dict[str, list[dict]] = {}
            for cat in sorted(categories_to_fix):
                q, params = recommender_map[cat]
                recs = session.run(q, **params).data()
                if recs:
                    recommendations[cat] = recs

            total_price = sum(c["price"] for c in components)
            peak_tdp = sum(c["tdp"] for c in components) + BASE_SYSTEM_OVERHEAD_W
            recommended_psu_w = int(math.ceil(peak_tdp * PSU_SAFETY_MARGIN))
            psu = next((c for c in components if c["category"] == "PSU"), None)
            psu_wattage = psu["wattage"] if psu else 0

            errors = [f for f in findings if f["severity"] == "ERROR"]
            warnings = [f for f in findings if f["severity"] == "WARNING"]

            return {
                "status": decide_build_status(findings),
                "components": components,
                "total_price": total_price,
                "budget": int(budget or 0),
                "purpose": purpose,
                "peak_tdp": peak_tdp,
                "recommended_psu_w": recommended_psu_w,
                "psu_wattage": psu_wattage,
                "errors": errors,
                "warnings": warnings,
                "findings": findings,
                "recommendations": recommendations,
            }
    except InvalidInputError:
        raise
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(f"Neo4j query failed while evaluating build: {exc}") from exc


def check_build(build_id: str, driver=None) -> dict:
    """Evaluate a preset Build node by ID and return full report + metadata."""
    normalized_id = normalize_build_id(build_id)
    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()

    try:
        with active_driver.session(database=db_name) as session:
            build = session.run(
                "MATCH (b:Build {id: $build_id}) "
                "OPTIONAL MATCH (b)-[:INCLUDES]->(c:Component) "
                "RETURN b.id AS id, b.name AS name, b.budget AS budget, "
                "       b.purpose AS purpose, b.description AS description, "
                "       collect(c.id) AS component_ids",
                build_id=normalized_id,
            ).single()

            if build is None:
                raise BuildNotFoundError(f"Build '{normalized_id}' was not found.")

            report = evaluate_components(
                build["component_ids"],
                budget=build["budget"],
                purpose=build["purpose"],
                driver=active_driver,
            )
            report["build_id"] = build["id"]
            report["build_name"] = build["name"]
            report["description"] = build["description"]
            return report
    except (BuildNotFoundError, InvalidInputError):
        raise
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(f"Neo4j query failed for build '{normalized_id}': {exc}") from exc


def get_build_knowledge_subgraph(component_ids: list[str], driver=None) -> dict:
    """Return all selected components, their connected ontology nodes, and relationships for graph plotting."""
    cleaned_ids = sorted({c.strip().upper() for c in (component_ids or []) if isinstance(c, str) and c.strip()})
    if not cleaned_ids:
        raise InvalidInputError("Select at least one component to build the graph.")

    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()

    try:
        with active_driver.session(database=db_name) as session:
            comp_rows = session.run(
                "MATCH (c:Component) WHERE c.id IN $component_ids "
                "RETURN c.id AS id, c.name AS name, c.category AS category, c.price AS price "
                "ORDER BY c.category, c.id",
                component_ids=cleaned_ids,
            ).data()

            edge_rows = session.run(
                "MATCH (c:Component)-[r]->(o) "
                "WHERE c.id IN $component_ids "
                "  AND any(lbl IN labels(o) WHERE lbl IN ['Socket', 'MemoryType', 'FormFactor', 'Chipset', 'PowerConnector']) "
                "RETURN c.id AS source_id, type(r) AS rel_type, "
                "       labels(o)[0] AS target_label, o.name AS target_name "
                "ORDER BY source_id, rel_type, target_name",
                component_ids=cleaned_ids,
            ).data()

            bios_rows = session.run(
                "MATCH (mb:Component {category: 'Motherboard'})-[:USES_CHIPSET]->(ch:Chipset)-[r:NEEDS_BIOS_UPDATE_FOR]->(cpu:Component {category: 'CPU'}) "
                "WHERE mb.id IN $component_ids AND cpu.id IN $component_ids "
                "RETURN ch.name AS chipset, cpu.id AS cpu_id, r.note AS note",
                component_ids=cleaned_ids,
            ).data()

            return {
                "components": comp_rows,
                "ontology_edges": edge_rows,
                "bios_edges": bios_rows,
            }
    except InvalidInputError:
        raise
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(f"Failed to fetch build knowledge subgraph: {exc}") from exc
