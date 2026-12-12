"""Tests for the Neo4j PC Build Compatibility & Bottleneck Inference Engine."""

import pytest

from src.db import DatabaseConnectionError, get_driver
from src.engine import (
    BuildNotFoundError,
    InvalidInputError,
    check_build,
    decide_build_status,
    evaluate_components,
    get_build_knowledge_subgraph,
    list_components_by_category,
    list_preset_builds,
)


@pytest.fixture(scope="module")
def driver():
    drv = get_driver()
    yield drv
    drv.close()


def _rule_ids(findings: list[dict]) -> set[str]:
    return {f["rule_id"] for f in findings}


def test_decide_build_status_priority():
    assert decide_build_status([]) == "COMPATIBLE"
    assert decide_build_status([{"severity": "WARNING"}]) == "COMPATIBLE_WITH_WARNINGS"
    assert (
        decide_build_status([{"severity": "WARNING"}, {"severity": "ERROR"}])
        == "INCOMPATIBLE"
    )


def test_balanced_build_b001_fully_compatible(driver):
    report = check_build("B001", driver=driver)
    assert report["status"] == "COMPATIBLE"
    assert report["errors"] == []
    assert report["warnings"] == []
    assert report["total_price"] <= report["budget"]


def test_socket_ddr_and_cooler_mismatch_b002(driver):
    # B002: Intel LGA1700 CPU + AM5 DDR5 Motherboard + DDR4 RAM + AM4-only cooler
    report = check_build("B002", driver=driver)
    assert report["status"] == "INCOMPATIBLE"

    error_rules = _rule_ids(report["errors"])
    assert "IR-01" in error_rules
    assert "IR-02" in error_rules
    assert "IR-03" in error_rules

    # Graph recommender should propose compatible LGA1700 motherboards, DDR5 RAM, and LGA1700 coolers
    assert "Motherboard" in report["recommendations"]
    assert "RAM" in report["recommendations"]
    assert "Cooler" in report["recommendations"]


def test_psu_underpowered_connector_and_physical_fit_b003(driver):
    # B003: RTX 4090 (358mm, 450W, 12VHPWR) + ATX MB + Mini-ITX Case (310mm) + 550W PSU
    report = check_build("B003", driver=driver)
    assert report["status"] == "INCOMPATIBLE"

    error_rules = _rule_ids(report["errors"])
    warning_rules = _rule_ids(report["warnings"])
    assert "IR-04" in error_rules
    assert "IR-05" in error_rules
    assert "IR-05" in warning_rules  # missing native 12VHPWR connector
    assert "Case" in report["recommendations"]
    assert "PSU" in report["recommendations"]


def test_cpu_bottleneck_and_budget_b004(driver):
    # B004: Core i3-12100F (Tier 1) + RTX 4080 Super (Tier 5), budget $1300
    report = check_build("B004", driver=driver)
    assert report["status"] == "COMPATIBLE_WITH_WARNINGS"

    warning_rules = _rule_ids(report["warnings"])
    assert "IR-06" in warning_rules
    assert "IR-08" in warning_rules


def test_thermal_and_bios_update_b005(driver):
    # B005: Ryzen 7 5700X3D (105W) on B550 with 65W stock cooler
    report = check_build("B005", driver=driver)
    assert report["status"] == "COMPATIBLE_WITH_WARNINGS"

    warning_rules = _rule_ids(report["warnings"])
    assert "IR-03" in warning_rules  # 65W cooler < 105W CPU TDP
    assert "IR-07" in warning_rules  # B550 BIOS update for 5700X3D


def test_ryzen_9000_bios_and_gpu_bottleneck_b008(driver):
    report = check_build("B008", driver=driver)
    assert report["status"] == "COMPATIBLE_WITH_WARNINGS"

    warning_rules = _rule_ids(report["warnings"])
    assert "IR-06" in warning_rules  # GPU bottleneck for gaming
    assert "IR-07" in warning_rules  # B650 BIOS update for Ryzen 7 9700X


def test_build_id_normalization(driver):
    report = check_build(" b001 ", driver=driver)
    assert report["build_id"] == "B001"
    assert report["status"] == "COMPATIBLE"


def test_custom_component_evaluation_and_subgraph(driver):
    report = evaluate_components(
        ["CPU01", "MB01", "RAM01", "GPU02", "PSU02", "CASE02", "COOL02"],
        budget=800,
        purpose="gaming",
        driver=driver,
    )
    assert report["status"] == "COMPATIBLE"

    subgraph = get_build_knowledge_subgraph(["CPU02", "MB01", "RAM02"], driver=driver)
    assert len(subgraph["components"]) == 3
    assert any(e["target_name"] == "AM4" for e in subgraph["ontology_edges"])
    assert any(b["chipset"] == "B550" and b["cpu_id"] == "CPU02" for b in subgraph["bios_edges"])


def test_catalog_helpers(driver):
    builds = list_preset_builds(driver=driver)
    assert len(builds) == 8
    catalog = list_components_by_category(driver=driver)
    assert len(catalog["CPU"]) == 8
    assert len(catalog["Motherboard"]) == 8


def test_error_handling_unknown_and_empty(driver):
    with pytest.raises(InvalidInputError):
        check_build("   ", driver=driver)
    with pytest.raises(BuildNotFoundError):
        check_build("B999", driver=driver)
    with pytest.raises(InvalidInputError):
        evaluate_components([], driver=driver)
    with pytest.raises(InvalidInputError):
        evaluate_components(["NO_SUCH_PART"], driver=driver)


def test_connection_failure_raises_clear_error(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "neo4j://127.0.0.1:7999")
    with pytest.raises(DatabaseConnectionError, match="Could not connect to Neo4j"):
        get_driver()
