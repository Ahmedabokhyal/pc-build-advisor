# PC Build Compatibility & Bottleneck Inference System

A Neo4j Knowledge Graph–backed hardware compatibility and bottleneck reasoning system with an interactive Streamlit web interface. Given a preset build ID (`B001`–`B008`) or a live custom component selection, the system runs 8 parameterized Cypher inference rules (`IR-01` through `IR-08`) across hardware ontology nodes (`Socket`, `MemoryType`, `FormFactor`, `Chipset`, `PowerConnector`) to detect incompatibilities, explain every conflict, recommend compatible replacements, and render a live color-coded Knowledge Graph.

## Project Structure

```text
pc-build-advisor/
├── app.py                        # Streamlit UI (Preset Inspector + Custom PC Builder + Live Graph)
├── data/
│   ├── components.csv            # 41 real-world PC components across 7 categories
│   ├── ontology_links.csv        # Socket, MemoryType, FormFactor, Chipset, PowerConnector links
│   ├── bios_dependencies.csv     # Multi-hop Chipset -> CPU BIOS update dependencies
│   ├── builds.csv                # 8 preset builds covering every edge case
│   └── build_components.csv      # Build -> INCLUDES -> Component mappings
├── cypher/
│   ├── schema.cypher             # Uniqueness constraints for all node labels
│   ├── load.cypher               # Phase 1 LOAD CSV script for Neo4j Browser
│   └── demo_queries.cypher       # Verification & live defense demo Cypher queries
├── scripts/
│   └── load_graph.py             # One-command Python loader (creates `pcbuilder` DB & loads CSVs)
├── src/
│   ├── config.py                 # Power overhead, PSU safety margin & bottleneck tier constants
│   ├── db.py                     # Cached Neo4j driver helper & error handling
│   ├── rules.py                  # Parameterized Cypher rules (IR-01..IR-08) + graph recommenders
│   └── engine.py                 # Compatibility engine, recommendations & subgraph fetcher
├── tests/
│   └── test_engine.py            # Pytest suite (12 unit & live Neo4j integration tests)
├── docs/
│   └── defense_guide.md          # Complete defense & Q&A presentation guide (Arabic)
├── .env.example                  # Neo4j connection template
└── requirements.txt              # Python dependencies
```

## Knowledge Graph Model

- **Core Nodes:** `(:Build {id, name, budget, purpose})`, `(:Component {id, name, category, brand, price, tdp, tier, length_mm, max_gpu_mm, wattage, max_tdp})`
- **Ontology Nodes:** `(:Socket)`, `(:MemoryType)`, `(:FormFactor)`, `(:Chipset)`, `(:PowerConnector)`
- **Relationships:**
  - `(:Build)-[:INCLUDES]->(:Component)`
  - `(:Component)-[:USES_SOCKET]->(:Socket)` (CPU, Motherboard, Cooler)
  - `(:Component)-[:USES_MEMORY]->(:MemoryType)` (CPU, Motherboard, RAM)
  - `(:Component)-[:HAS_FORM_FACTOR]->(:FormFactor)` (Motherboard)
  - `(:Component)-[:SUPPORTS_FORM_FACTOR]->(:FormFactor)` (Case)
  - `(:Component)-[:USES_CHIPSET]->(:Chipset)` (Motherboard)
  - `(:Chipset)-[:NEEDS_BIOS_UPDATE_FOR {note}]->(:Component)` (Chipset -> CPU)
  - `(:Component)-[:REQUIRES_CONNECTOR]->(:PowerConnector)` (GPU)
  - `(:Component)-[:PROVIDES_CONNECTOR]->(:PowerConnector)` (PSU)

## Inference Rules

| ID | Rule | Severity | Description |
| --- | --- | --- | --- |
| **IR-01** | Socket Match | `ERROR` | CPU and Motherboard must share a `(:Socket)` via `USES_SOCKET` |
| **IR-02** | 3-Way Memory Match | `ERROR` | RAM `(:MemoryType)` must match both Motherboard and CPU |
| **IR-03** | Cooler Compatibility | `ERROR` / `WARNING` | Cooler must support CPU socket (`ERROR`) and `max_tdp >= cpu.tdp` (`WARNING`) |
| **IR-04** | Physical Clearance | `ERROR` | Case must support Motherboard `(:FormFactor)` and `gpu.length_mm <= case.max_gpu_mm` |
| **IR-05** | Power & Connectors | `ERROR` / `WARNING` | PSU wattage vs peak TDP + 25% margin; native `12VHPWR` connector check |
| **IR-06** | Bottleneck Detection | `WARNING` | Flags CPU or GPU tier imbalance (`gap >= 2` on a 1–5 scale) |
| **IR-07** | BIOS Dependency | `WARNING` | Multi-hop `Motherboard -> Chipset -> NEEDS_BIOS_UPDATE_FOR -> CPU` |
| **IR-08** | Budget Check | `WARNING` | Total component price exceeds target build budget |

Overall build verdict priority: `INCOMPATIBLE > COMPATIBLE_WITH_WARNINGS > COMPATIBLE`.

## Setup & Run

1. **Start Neo4j** (Neo4j Desktop 2 `test` instance on `neo4j://127.0.0.1:7687`).
2. **Create `.env`** from `.env.example`:
   ```powershell
   Copy-Item .env.example .env
   ```
3. **Create `.venv` and install dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. **Load the Knowledge Graph into the `pcbuilder` database:**
   ```powershell
   python scripts/load_graph.py
   ```
   *(Or copy `data/*.csv` to Neo4j's `import/` folder and run `cypher/schema.cypher` then `cypher/load.cypher` in Neo4j Browser.)*
5. **Run tests:**
   ```powershell
   python -m pytest -v
   ```
6. **Launch the Streamlit app:**
   ```powershell
   streamlit run app.py
   ```

## Known Limits

- **Cooler height / radiator fit:** Checks cooler socket and TDP capacity, but not 360mm AIO radiator clearance inside Mini-ITX cases.
- **Storage & PCIe lane sharing:** M.2 slot count and PCIe lane bifurcation are not modeled yet.
- **Tier-based bottleneck estimate:** Uses a 1–5 hardware performance tier heuristic rather than game-specific resolution benchmarks (1080p vs 4K).
