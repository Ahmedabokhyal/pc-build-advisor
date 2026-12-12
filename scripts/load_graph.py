"""Load the PC Build Compatibility Knowledge Graph into Neo4j from data/*.csv.

Creates the target database (default: pcbuilder) on Neo4j Enterprise if needed,
applies uniqueness constraints, clears old nodes in that database, and loads
all components, ontology nodes/links, BIOS dependencies, and preset builds.
"""

from __future__ import annotations

import csv
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


def _read_csv(filename: str) -> list[dict[str, str]]:
    with open(DATA_DIR / filename, mode="r", encoding="utf-8", newline="") as f:
        return [
            {k: v.strip() for k, v in row.items()}
            for row in csv.DictReader(f)
        ]


def load_graph() -> None:
    load_dotenv(ROOT_DIR / ".env")
    uri = os.getenv("NEO4J_URI", "neo4j://127.0.0.1:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "123456789")
    db_name = os.getenv("NEO4J_DATABASE", "pcbuilder").strip() or "pcbuilder"

    driver = GraphDatabase.driver(uri, auth=(user, password))
    driver.verify_connectivity()

    # 1. Ensure dedicated database exists (Neo4j Enterprise)
    if db_name != "neo4j":
        with driver.session(database="system") as sys_session:
            sys_session.run(f"CREATE DATABASE `{db_name}` IF NOT EXISTS WAIT")
            print(f"Ensured database '{db_name}' is online.")

    with driver.session(database=db_name) as session:
        # 2. Clean existing data in pcbuilder so reloads are idempotent
        session.run("MATCH (n) DETACH DELETE n")

        # 3. Apply uniqueness constraints
        constraints = [
            "CREATE CONSTRAINT component_id_unique IF NOT EXISTS FOR (c:Component) REQUIRE c.id IS UNIQUE",
            "CREATE CONSTRAINT build_id_unique IF NOT EXISTS FOR (b:Build) REQUIRE b.id IS UNIQUE",
            "CREATE CONSTRAINT socket_name_unique IF NOT EXISTS FOR (s:Socket) REQUIRE s.name IS UNIQUE",
            "CREATE CONSTRAINT memory_type_name_unique IF NOT EXISTS FOR (m:MemoryType) REQUIRE m.name IS UNIQUE",
            "CREATE CONSTRAINT form_factor_name_unique IF NOT EXISTS FOR (f:FormFactor) REQUIRE f.name IS UNIQUE",
            "CREATE CONSTRAINT chipset_name_unique IF NOT EXISTS FOR (ch:Chipset) REQUIRE ch.name IS UNIQUE",
            "CREATE CONSTRAINT power_connector_name_unique IF NOT EXISTS FOR (p:PowerConnector) REQUIRE p.name IS UNIQUE",
        ]
        for stmt in constraints:
            session.run(stmt)

        # 4. Load components
        components = _read_csv("components.csv")
        session.run(
            """
            UNWIND $rows AS row
            MERGE (c:Component {id: row.id})
            SET c.name       = row.name,
                c.category   = row.category,
                c.brand      = row.brand,
                c.price      = toInteger(row.price),
                c.tdp        = toInteger(row.tdp),
                c.tier       = toInteger(row.tier),
                c.length_mm  = toInteger(row.length_mm),
                c.max_gpu_mm = toInteger(row.max_gpu_mm),
                c.wattage    = toInteger(row.wattage),
                c.max_tdp    = toInteger(row.max_tdp)
            """,
            rows=components,
        )

        # 5. Load ontology links
        link_queries = {
            ("Socket", "USES_SOCKET"): """
                UNWIND $rows AS row
                MATCH (c:Component {id: row.component_id})
                MERGE (t:Socket {name: row.target_name})
                MERGE (c)-[:USES_SOCKET]->(t)
            """,
            ("MemoryType", "USES_MEMORY"): """
                UNWIND $rows AS row
                MATCH (c:Component {id: row.component_id})
                MERGE (t:MemoryType {name: row.target_name})
                MERGE (c)-[:USES_MEMORY]->(t)
            """,
            ("FormFactor", "HAS_FORM_FACTOR"): """
                UNWIND $rows AS row
                MATCH (c:Component {id: row.component_id})
                MERGE (t:FormFactor {name: row.target_name})
                MERGE (c)-[:HAS_FORM_FACTOR]->(t)
            """,
            ("FormFactor", "SUPPORTS_FORM_FACTOR"): """
                UNWIND $rows AS row
                MATCH (c:Component {id: row.component_id})
                MERGE (t:FormFactor {name: row.target_name})
                MERGE (c)-[:SUPPORTS_FORM_FACTOR]->(t)
            """,
            ("Chipset", "USES_CHIPSET"): """
                UNWIND $rows AS row
                MATCH (c:Component {id: row.component_id})
                MERGE (t:Chipset {name: row.target_name})
                MERGE (c)-[:USES_CHIPSET]->(t)
            """,
            ("PowerConnector", "REQUIRES_CONNECTOR"): """
                UNWIND $rows AS row
                MATCH (c:Component {id: row.component_id})
                MERGE (t:PowerConnector {name: row.target_name})
                MERGE (c)-[:REQUIRES_CONNECTOR]->(t)
            """,
            ("PowerConnector", "PROVIDES_CONNECTOR"): """
                UNWIND $rows AS row
                MATCH (c:Component {id: row.component_id})
                MERGE (t:PowerConnector {name: row.target_name})
                MERGE (c)-[:PROVIDES_CONNECTOR]->(t)
            """,
        }
        links = _read_csv("ontology_links.csv")
        grouped: dict[tuple[str, str], list[dict[str, str]]] = {}
        for row in links:
            key = (row["target_label"], row["rel_type"])
            grouped.setdefault(key, []).append(row)
        for key, rows in grouped.items():
            session.run(link_queries[key], rows=rows)

        # 6. Load BIOS update dependencies
        bios_rows = _read_csv("bios_dependencies.csv")
        session.run(
            """
            UNWIND $rows AS row
            MATCH (ch:Chipset {name: row.chipset_name})
            MATCH (cpu:Component {id: row.cpu_id})
            MERGE (ch)-[r:NEEDS_BIOS_UPDATE_FOR]->(cpu)
            SET r.note = row.note
            """,
            rows=bios_rows,
        )

        # 7. Load preset builds & component links
        builds = _read_csv("builds.csv")
        session.run(
            """
            UNWIND $rows AS row
            MERGE (b:Build {id: row.id})
            SET b.name        = row.name,
                b.budget      = toInteger(row.budget),
                b.purpose     = row.purpose,
                b.description = row.description
            """,
            rows=builds,
        )

        build_parts = _read_csv("build_components.csv")
        session.run(
            """
            UNWIND $rows AS row
            MATCH (b:Build {id: row.build_id})
            MATCH (c:Component {id: row.component_id})
            MERGE (b)-[:INCLUDES]->(c)
            """,
            rows=build_parts,
        )

        # 8. Verify counts
        node_counts = session.run(
            "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS total ORDER BY label"
        ).data()
        rel_counts = session.run(
            "MATCH ()-[r]->() RETURN type(r) AS rel, count(*) AS total ORDER BY rel"
        ).data()
        print("Node counts:", node_counts)
        print("Relationship counts:", rel_counts)

    driver.close()


if __name__ == "__main__":
    load_graph()
