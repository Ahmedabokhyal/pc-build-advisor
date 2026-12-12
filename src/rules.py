"""Parameterized Cypher inference rules (IR-01 through IR-08) and graph recommenders."""

# IR-01: Check whether the selected CPU and Motherboard share a common Socket node.
IR_01_SOCKET_MATCH = """
MATCH (cpu:Component {category: 'CPU'})
WHERE cpu.id IN $component_ids
MATCH (mb:Component {category: 'Motherboard'})
WHERE mb.id IN $component_ids
  AND NOT EXISTS {
    MATCH (cpu)-[:USES_SOCKET]->(s:Socket)<-[:USES_SOCKET]-(mb)
}
OPTIONAL MATCH (cpu)-[:USES_SOCKET]->(cs:Socket)
OPTIONAL MATCH (mb)-[:USES_SOCKET]->(ms:Socket)
RETURN 'IR-01' AS rule_id,
       'ERROR' AS severity,
       'Socket Mismatch' AS title,
       [cpu.id, mb.id] AS components,
       'Motherboard' AS category_to_fix,
       cpu.name + ' uses socket ' + coalesce(cs.name, '?') +
       ', but ' + mb.name + ' uses socket ' + coalesce(ms.name, '?') + '.' AS reason
"""

# IR-02: 3-way multi-hop check ensuring RAM MemoryType matches BOTH Motherboard and CPU.
IR_02_MEMORY_COMPATIBILITY = """
MATCH (ram:Component {category: 'RAM'})-[:USES_MEMORY]->(rm:MemoryType)
WHERE ram.id IN $component_ids
MATCH (mb:Component {category: 'Motherboard'})-[:USES_MEMORY]->(mm:MemoryType)
WHERE mb.id IN $component_ids
  AND rm <> mm
RETURN 'IR-02' AS rule_id,
       'ERROR' AS severity,
       'Memory Type Mismatch' AS title,
       [ram.id, mb.id] AS components,
       'RAM' AS category_to_fix,
       ram.name + ' is ' + rm.name + ', but ' + mb.name + ' only supports ' + mm.name + '.' AS reason
UNION
MATCH (ram:Component {category: 'RAM'})-[:USES_MEMORY]->(rm:MemoryType)
WHERE ram.id IN $component_ids
MATCH (cpu:Component {category: 'CPU'})
WHERE cpu.id IN $component_ids
  AND NOT EXISTS {
    MATCH (cpu)-[:USES_MEMORY]->(rm)
}
OPTIONAL MATCH (cpu)-[:USES_MEMORY]->(cm:MemoryType)
WITH ram, rm, cpu, collect(DISTINCT cm.name) AS cpu_mems
RETURN 'IR-02' AS rule_id,
       'ERROR' AS severity,
       'CPU Memory Mismatch' AS title,
       [ram.id, cpu.id] AS components,
       'RAM' AS category_to_fix,
       ram.name + ' (' + rm.name + ') is not supported by ' + cpu.name +
       ' (supports: ' + reduce(acc = '', m IN cpu_mems | CASE WHEN acc = '' THEN m ELSE acc + ', ' + m END) + ').' AS reason
"""

# IR-03: Check Cooler socket compatibility (ERROR) and thermal TDP capacity (WARNING).
IR_03_COOLER_COMPATIBILITY = """
MATCH (cooler:Component {category: 'Cooler'})
WHERE cooler.id IN $component_ids
MATCH (cpu:Component {category: 'CPU'})-[:USES_SOCKET]->(cs:Socket)
WHERE cpu.id IN $component_ids
  AND NOT EXISTS {
    MATCH (cooler)-[:USES_SOCKET]->(cs)
}
OPTIONAL MATCH (cooler)-[:USES_SOCKET]->(ks:Socket)
WITH cooler, cpu, cs, collect(DISTINCT ks.name) AS cooler_sockets
RETURN 'IR-03' AS rule_id,
       'ERROR' AS severity,
       'Cooler Socket Mismatch' AS title,
       [cooler.id, cpu.id] AS components,
       'Cooler' AS category_to_fix,
       cooler.name + ' only supports [' +
       reduce(acc = '', s IN cooler_sockets | CASE WHEN acc = '' THEN s ELSE acc + ', ' + s END) +
       '], not CPU socket ' + cs.name + '.' AS reason
UNION
MATCH (cooler:Component {category: 'Cooler'})
WHERE cooler.id IN $component_ids
MATCH (cpu:Component {category: 'CPU'})
WHERE cpu.id IN $component_ids
  AND cooler.max_tdp < cpu.tdp
RETURN 'IR-03' AS rule_id,
       'WARNING' AS severity,
       'Insufficient Cooling Capacity' AS title,
       [cooler.id, cpu.id] AS components,
       'Cooler' AS category_to_fix,
       cooler.name + ' is rated for ' + toString(cooler.max_tdp) + 'W max TDP, which is below ' +
       cpu.name + ' (' + toString(cpu.tdp) + 'W TDP).' AS reason
"""

# IR-04: Check physical fit: Case supports Motherboard FormFactor AND GPU length fits Case max_gpu_mm.
IR_04_PHYSICAL_FIT = """
MATCH (mb:Component {category: 'Motherboard'})-[:HAS_FORM_FACTOR]->(ff:FormFactor)
WHERE mb.id IN $component_ids
MATCH (cs:Component {category: 'Case'})
WHERE cs.id IN $component_ids
  AND NOT EXISTS {
    MATCH (cs)-[:SUPPORTS_FORM_FACTOR]->(ff)
}
OPTIONAL MATCH (cs)-[:SUPPORTS_FORM_FACTOR]->(sff:FormFactor)
WITH mb, ff, cs, collect(DISTINCT sff.name) AS supported_ff
RETURN 'IR-04' AS rule_id,
       'ERROR' AS severity,
       'Motherboard Form Factor Too Large' AS title,
       [mb.id, cs.id] AS components,
       'Case' AS category_to_fix,
       mb.name + ' (' + ff.name + ') does not fit in ' + cs.name + ' (supports: ' +
       reduce(acc = '', f IN supported_ff | CASE WHEN acc = '' THEN f ELSE acc + ', ' + f END) + ').' AS reason
UNION
MATCH (gpu:Component {category: 'GPU'})
WHERE gpu.id IN $component_ids
MATCH (cs:Component {category: 'Case'})
WHERE cs.id IN $component_ids
  AND gpu.length_mm > cs.max_gpu_mm
RETURN 'IR-04' AS rule_id,
       'ERROR' AS severity,
       'GPU Exceeds Case Clearance' AS title,
       [gpu.id, cs.id] AS components,
       'Case' AS category_to_fix,
       gpu.name + ' is ' + toString(gpu.length_mm) + 'mm long, exceeding ' +
       cs.name + ' max GPU clearance of ' + toString(cs.max_gpu_mm) + 'mm.' AS reason
"""

# IR-05: Check PSU wattage against total TDP + overhead * safety margin, and native GPU power connectors.
IR_05_POWER_SUPPLY = """
MATCH (c:Component)
WHERE c.id IN $component_ids
WITH sum(c.tdp) + $base_overhead_w AS peak_w
MATCH (psu:Component {category: 'PSU'})
WHERE psu.id IN $component_ids
WITH psu, peak_w, toInteger(ceil(peak_w * $safety_margin)) AS recommended_w
WHERE psu.wattage < recommended_w
RETURN 'IR-05' AS rule_id,
       CASE WHEN psu.wattage < peak_w THEN 'ERROR' ELSE 'WARNING' END AS severity,
       CASE WHEN psu.wattage < peak_w THEN 'PSU Severely Underpowered' ELSE 'Low PSU Headroom' END AS title,
       [psu.id] AS components,
       'PSU' AS category_to_fix,
       psu.name + ' (' + toString(psu.wattage) + 'W) is below ' +
       CASE
           WHEN psu.wattage < peak_w THEN 'estimated peak draw of ' + toString(peak_w) + 'W (recommended >= ' + toString(recommended_w) + 'W).'
           ELSE 'recommended safe wattage of ' + toString(recommended_w) + 'W (peak draw: ' + toString(peak_w) + 'W + 25% margin).'
       END AS reason
UNION
MATCH (gpu:Component {category: 'GPU'})-[:REQUIRES_CONNECTOR]->(conn:PowerConnector)
WHERE gpu.id IN $component_ids
MATCH (psu:Component {category: 'PSU'})
WHERE psu.id IN $component_ids
  AND NOT EXISTS {
    MATCH (psu)-[:PROVIDES_CONNECTOR]->(conn)
}
RETURN 'IR-05' AS rule_id,
       'WARNING' AS severity,
       'Missing Native GPU Power Connector' AS title,
       [gpu.id, psu.id] AS components,
       'PSU' AS category_to_fix,
       gpu.name + ' requires a native ' + conn.name + ' connector, which ' +
       psu.name + ' does not provide (adapter required or upgrade to an ATX 3.0 PSU).' AS reason
"""

# IR-06: Detect CPU/GPU performance tier imbalance (bottleneck warning).
IR_06_BOTTLENECK = """
MATCH (cpu:Component {category: 'CPU'})
WHERE cpu.id IN $component_ids
MATCH (gpu:Component {category: 'GPU'})
WHERE gpu.id IN $component_ids
  AND (
      (gpu.tier - cpu.tier >= $tier_gap)
      OR (cpu.tier - gpu.tier >= $tier_gap AND $purpose = 'gaming')
  )
RETURN 'IR-06' AS rule_id,
       'WARNING' AS severity,
       CASE WHEN gpu.tier > cpu.tier THEN 'CPU Bottleneck Detected' ELSE 'GPU Bottleneck for Gaming' END AS title,
       [cpu.id, gpu.id] AS components,
       CASE WHEN gpu.tier > cpu.tier THEN 'CPU' ELSE 'GPU' END AS category_to_fix,
       CASE
           WHEN gpu.tier > cpu.tier THEN
               cpu.name + ' (Tier ' + toString(cpu.tier) + ') will bottleneck ' +
               gpu.name + ' (Tier ' + toString(gpu.tier) + '). Consider upgrading the CPU.'
           ELSE
               gpu.name + ' (Tier ' + toString(gpu.tier) + ') will hold back ' +
               cpu.name + ' (Tier ' + toString(cpu.tier) + ') in gaming workloads.'
       END AS reason
"""

# IR-07: Multi-hop Chipset -> BIOS update dependency for newer CPU generations.
IR_07_BIOS_UPDATE = """
MATCH (mb:Component {category: 'Motherboard'})-[:USES_CHIPSET]->(ch:Chipset)-[dep:NEEDS_BIOS_UPDATE_FOR]->(cpu:Component {category: 'CPU'})
WHERE mb.id IN $component_ids AND cpu.id IN $component_ids
RETURN 'IR-07' AS rule_id,
       'WARNING' AS severity,
       'BIOS Update May Be Required' AS title,
       [mb.id, cpu.id] AS components,
       'Motherboard' AS category_to_fix,
       mb.name + ' (' + ch.name + ' chipset): ' + dep.note + '.' AS reason
"""

# IR-08: Compare total component price against target budget (when budget > 0).
IR_08_BUDGET_CHECK = """
MATCH (c:Component)
WHERE c.id IN $component_ids
WITH sum(c.price) AS total_price
WHERE $budget > 0 AND total_price > $budget
RETURN 'IR-08' AS rule_id,
       'WARNING' AS severity,
       'Build Exceeds Budget' AS title,
       [] AS components,
       'Budget' AS category_to_fix,
       'Total cost ($' + toString(total_price) + ') exceeds target budget ($' +
       toString($budget) + ') by $' + toString(total_price - $budget) + '.' AS reason
"""

# Graph-based Smart Replacement Recommenders
RECOMMEND_MOTHERBOARDS = """
MATCH (cpu:Component {category: 'CPU'})-[:USES_SOCKET]->(s:Socket)
WHERE cpu.id IN $component_ids
OPTIONAL MATCH (ram:Component {category: 'RAM'})-[:USES_MEMORY]->(rm:MemoryType)
WHERE ram.id IN $component_ids
OPTIONAL MATCH (cs:Component {category: 'Case'})
WHERE cs.id IN $component_ids
MATCH (alt:Component {category: 'Motherboard'})-[:USES_SOCKET]->(s)
WHERE NOT alt.id IN $component_ids
  AND (rm IS NULL OR EXISTS { MATCH (alt)-[:USES_MEMORY]->(rm) })
  AND (cs IS NULL OR EXISTS { MATCH (alt)-[:HAS_FORM_FACTOR]->(ff:FormFactor)<-[:SUPPORTS_FORM_FACTOR]-(cs) })
RETURN DISTINCT alt.id AS id, alt.name AS name, alt.brand AS brand, alt.price AS price,
       'Matches CPU socket ' + s.name +
       CASE WHEN rm IS NOT NULL THEN ' and ' + rm.name ELSE '' END AS why
ORDER BY alt.price
LIMIT 3
"""

RECOMMEND_RAM = """
MATCH (mb:Component {category: 'Motherboard'})-[:USES_MEMORY]->(m:MemoryType)
WHERE mb.id IN $component_ids
MATCH (alt:Component {category: 'RAM'})-[:USES_MEMORY]->(m)
WHERE NOT alt.id IN $component_ids
RETURN DISTINCT alt.id AS id, alt.name AS name, alt.brand AS brand, alt.price AS price,
       'Matches motherboard memory type (' + m.name + ')' AS why
ORDER BY alt.price
LIMIT 3
"""

RECOMMEND_COOLERS = """
MATCH (cpu:Component {category: 'CPU'})-[:USES_SOCKET]->(s:Socket)
WHERE cpu.id IN $component_ids
MATCH (alt:Component {category: 'Cooler'})-[:USES_SOCKET]->(s)
WHERE NOT alt.id IN $component_ids
  AND alt.max_tdp >= cpu.tdp
RETURN DISTINCT alt.id AS id, alt.name AS name, alt.brand AS brand, alt.price AS price,
       'Supports ' + s.name + ' and rated up to ' + toString(alt.max_tdp) + 'W TDP (CPU: ' + toString(cpu.tdp) + 'W)' AS why
ORDER BY alt.price
LIMIT 3
"""

RECOMMEND_CASES = """
OPTIONAL MATCH (mb:Component {category: 'Motherboard'})-[:HAS_FORM_FACTOR]->(ff:FormFactor)
WHERE mb.id IN $component_ids
OPTIONAL MATCH (gpu:Component {category: 'GPU'})
WHERE gpu.id IN $component_ids
MATCH (alt:Component {category: 'Case'})
WHERE NOT alt.id IN $component_ids
  AND (ff IS NULL OR EXISTS { MATCH (alt)-[:SUPPORTS_FORM_FACTOR]->(ff) })
  AND (gpu IS NULL OR alt.max_gpu_mm >= gpu.length_mm)
RETURN DISTINCT alt.id AS id, alt.name AS name, alt.brand AS brand, alt.price AS price,
       'Fits ' + coalesce(ff.name, 'motherboard') + ' and GPUs up to ' + toString(alt.max_gpu_mm) + 'mm' AS why
ORDER BY alt.price
LIMIT 3
"""

RECOMMEND_PSUS = """
MATCH (c:Component)
WHERE c.id IN $component_ids
WITH toInteger(ceil((sum(c.tdp) + $base_overhead_w) * $safety_margin)) AS req_w
OPTIONAL MATCH (gpu:Component {category: 'GPU'})-[:REQUIRES_CONNECTOR]->(conn:PowerConnector)
WHERE gpu.id IN $component_ids
MATCH (alt:Component {category: 'PSU'})
WHERE NOT alt.id IN $component_ids
  AND alt.wattage >= req_w
  AND (conn IS NULL OR EXISTS { MATCH (alt)-[:PROVIDES_CONNECTOR]->(conn) })
RETURN DISTINCT alt.id AS id, alt.name AS name, alt.brand AS brand, alt.price AS price,
       toString(alt.wattage) + 'W (>= ' + toString(req_w) + 'W required)' +
       CASE WHEN conn IS NOT NULL THEN ' with native ' + conn.name ELSE '' END AS why
ORDER BY alt.price
LIMIT 3
"""
