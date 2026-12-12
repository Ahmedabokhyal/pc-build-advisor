// Phase 1: Load PC Build Knowledge Graph from CSV files
// Copy all 5 CSV files from data/ into Neo4j's import/ folder, then run schema.cypher first.

// 1. Load Component nodes (41 hardware parts across 7 categories)
LOAD CSV WITH HEADERS FROM 'file:///components.csv' AS row
MERGE (c:Component {id: trim(row.id)})
SET c.name       = trim(row.name),
    c.category   = trim(row.category),
    c.brand      = trim(row.brand),
    c.price      = toInteger(row.price),
    c.tdp        = toInteger(row.tdp),
    c.tier       = toInteger(row.tier),
    c.length_mm  = toInteger(row.length_mm),
    c.max_gpu_mm = toInteger(row.max_gpu_mm),
    c.wattage    = toInteger(row.wattage),
    c.max_tdp    = toInteger(row.max_tdp);

// 2. Load Ontology Nodes & Relationships (Socket, MemoryType, FormFactor, Chipset, PowerConnector)
LOAD CSV WITH HEADERS FROM 'file:///ontology_links.csv' AS row
MATCH (c:Component {id: trim(row.component_id)})
WITH c, trim(row.rel_type) AS rel, trim(row.target_label) AS lbl, trim(row.target_name) AS name
CALL (c, rel, lbl, name) {
    WITH c, rel, lbl, name
    WHERE lbl = 'Socket' AND rel = 'USES_SOCKET'
    MERGE (t:Socket {name: name})
    MERGE (c)-[:USES_SOCKET]->(t)
}
CALL (c, rel, lbl, name) {
    WITH c, rel, lbl, name
    WHERE lbl = 'MemoryType' AND rel = 'USES_MEMORY'
    MERGE (t:MemoryType {name: name})
    MERGE (c)-[:USES_MEMORY]->(t)
}
CALL (c, rel, lbl, name) {
    WITH c, rel, lbl, name
    WHERE lbl = 'FormFactor' AND rel = 'HAS_FORM_FACTOR'
    MERGE (t:FormFactor {name: name})
    MERGE (c)-[:HAS_FORM_FACTOR]->(t)
}
CALL (c, rel, lbl, name) {
    WITH c, rel, lbl, name
    WHERE lbl = 'FormFactor' AND rel = 'SUPPORTS_FORM_FACTOR'
    MERGE (t:FormFactor {name: name})
    MERGE (c)-[:SUPPORTS_FORM_FACTOR]->(t)
}
CALL (c, rel, lbl, name) {
    WITH c, rel, lbl, name
    WHERE lbl = 'Chipset' AND rel = 'USES_CHIPSET'
    MERGE (t:Chipset {name: name})
    MERGE (c)-[:USES_CHIPSET]->(t)
}
CALL (c, rel, lbl, name) {
    WITH c, rel, lbl, name
    WHERE lbl = 'PowerConnector' AND rel = 'REQUIRES_CONNECTOR'
    MERGE (t:PowerConnector {name: name})
    MERGE (c)-[:REQUIRES_CONNECTOR]->(t)
}
CALL (c, rel, lbl, name) {
    WITH c, rel, lbl, name
    WHERE lbl = 'PowerConnector' AND rel = 'PROVIDES_CONNECTOR'
    MERGE (t:PowerConnector {name: name})
    MERGE (c)-[:PROVIDES_CONNECTOR]->(t)
};

// 3. Load Chipset -> CPU BIOS update dependencies
LOAD CSV WITH HEADERS FROM 'file:///bios_dependencies.csv' AS row
MATCH (ch:Chipset {name: trim(row.chipset_name)})
MATCH (cpu:Component {id: trim(row.cpu_id)})
MERGE (ch)-[r:NEEDS_BIOS_UPDATE_FOR]->(cpu)
SET r.note = trim(row.note);

// 4. Load Preset Builds (8 builds covering all edge cases)
LOAD CSV WITH HEADERS FROM 'file:///builds.csv' AS row
MERGE (b:Build {id: trim(row.id)})
SET b.name        = trim(row.name),
    b.budget      = toInteger(row.budget),
    b.purpose     = trim(row.purpose),
    b.description = trim(row.description);

// 5. Link Builds to their Components
LOAD CSV WITH HEADERS FROM 'file:///build_components.csv' AS row
MATCH (b:Build {id: trim(row.build_id)})
MATCH (c:Component {id: trim(row.component_id)})
MERGE (b)-[:INCLUDES]->(c);
