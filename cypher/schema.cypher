// Phase 1: Knowledge Graph Schema Constraints
// Run this first in Neo4j Browser (database: pcbuilder).

CREATE CONSTRAINT component_id_unique IF NOT EXISTS
FOR (c:Component) REQUIRE c.id IS UNIQUE;

CREATE CONSTRAINT build_id_unique IF NOT EXISTS
FOR (b:Build) REQUIRE b.id IS UNIQUE;

CREATE CONSTRAINT socket_name_unique IF NOT EXISTS
FOR (s:Socket) REQUIRE s.name IS UNIQUE;

CREATE CONSTRAINT memory_type_name_unique IF NOT EXISTS
FOR (m:MemoryType) REQUIRE m.name IS UNIQUE;

CREATE CONSTRAINT form_factor_name_unique IF NOT EXISTS
FOR (f:FormFactor) REQUIRE f.name IS UNIQUE;

CREATE CONSTRAINT chipset_name_unique IF NOT EXISTS
FOR (ch:Chipset) REQUIRE ch.name IS UNIQUE;

CREATE CONSTRAINT power_connector_name_unique IF NOT EXISTS
FOR (p:PowerConnector) REQUIRE p.name IS UNIQUE;
