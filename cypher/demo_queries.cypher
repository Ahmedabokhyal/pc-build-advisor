// Phase 1 & Defense Demo Queries (Database: pcbuilder)

// 1. Verify Node counts by label
MATCH (n)
RETURN labels(n) AS label, count(*) AS total
ORDER BY label;

// 2. Verify Relationship counts by type
MATCH ()-[r]->()
RETURN type(r) AS relationship_type, count(*) AS total
ORDER BY relationship_type;

// 3. Visualize Build B001 (Balanced & Compatible) with all ontology connections
MATCH path = (b:Build {id: 'B001'})-[:INCLUDES]->(c:Component)-[r]->(o)
RETURN path;

// 4. Visualize Build B002 (Socket & DDR Mismatch) — see LGA1700 vs AM5 & DDR4 vs DDR5 visually!
MATCH path = (b:Build {id: 'B002'})-[:INCLUDES]->(c:Component)-[r:USES_SOCKET|USES_MEMORY]->(o)
RETURN path;

// 5. Multi-hop BIOS update dependency check on Build B005
MATCH path = (b:Build {id: 'B005'})-[:INCLUDES]->(mb:Component {category: 'Motherboard'})
             -[:USES_CHIPSET]->(ch:Chipset)-[u:NEEDS_BIOS_UPDATE_FOR]->(cpu:Component {category: 'CPU'})
WHERE (b)-[:INCLUDES]->(cpu)
RETURN path;

// 6. Find compatible Motherboard replacements for B002's Intel LGA1700 CPU & DDR4 RAM
MATCH (b:Build {id: 'B002'})-[:INCLUDES]->(cpu:Component {category: 'CPU'})-[:USES_SOCKET]->(s:Socket)
MATCH (b)-[:INCLUDES]->(ram:Component {category: 'RAM'})-[:USES_MEMORY]->(m:MemoryType)
MATCH (alt:Component {category: 'Motherboard'})-[:USES_SOCKET]->(s)
MATCH (alt)-[:USES_MEMORY]->(m)
RETURN alt.id, alt.name, alt.price, s.name AS socket, m.name AS memory_type
ORDER BY alt.price;

// 7. Check Power Connector compatibility (12VHPWR) across all builds
MATCH (b:Build)-[:INCLUDES]->(gpu:Component {category: 'GPU'})-[:REQUIRES_CONNECTOR]->(conn:PowerConnector)
MATCH (b)-[:INCLUDES]->(psu:Component {category: 'PSU'})
WHERE NOT (psu)-[:PROVIDES_CONNECTOR]->(conn)
RETURN b.id AS build_id, b.name AS build_name, gpu.name AS gpu, conn.name AS missing_connector, psu.name AS psu;

// 8. Check GPU length vs Case clearance across all builds
MATCH (b:Build)-[:INCLUDES]->(gpu:Component {category: 'GPU'})
MATCH (b)-[:INCLUDES]->(cs:Component {category: 'Case'})
WHERE gpu.length_mm > cs.max_gpu_mm
RETURN b.id AS build_id, gpu.name AS gpu, gpu.length_mm, cs.name AS case_name, cs.max_gpu_mm;
