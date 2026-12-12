# Rail Lens

Rail Lens is a small hardware review workbench. It combines a power dependency graph, referenced datasheet rows, and deterministic measurement checks in one browser demo.

## Run locally

Use Python 3 to serve the static files and open the local URL.

```sh
python3 -m http.server 8000 --bind 127.0.0.1
```

Open [localhost:8000](http://127.0.0.1:8000/).

1. Select **Sensor supply** and choose **Voltage droop · 25 °C**. A reading of 1750 mV falls inside the board window and the applicable sensor supply range.
2. Change the scenario to **Voltage droop · 85 °C**. The same voltage fails the sensor check because the lower-voltage row only applies through 70 °C. The logic buffer still passes its own supply check.
3. Choose **Missing temperature** to see the sensor result become unknown. Select **Input supply** to trace dependents through the regulator. A traced component is potentially affected. Only components directly supplied by the selected rail are voltage-checked.
4. Open an evidence link at the referenced datasheet page, or download the review as JSON.

Run the engine tests with Node.js 22 or newer.

```sh
npm test
```

The board and readings are illustrative. The datasheet ranges are manually transcribed from the manufacturer's public tables, with revision and page citations. No external model, API key or database is required. See [Architecture](ARCHITECTURE.md) for the data flow, trust boundary and design trade-offs.

## Local document intake

Phase 2.1 adds a local FastAPI intake for public PDFs and PNG/JPEG diagrams, a pluggable extraction adapter, and explicit human review before an approved JSON export reaches the verifier. The hosted example board runs in the browser. See the [document intake walkthrough and architecture](docs/document-intake.md) for setup, verification results, and design questions.

## Persistent local engineering workbench

The React workbench integrates document upload and evidence review, PostgreSQL/pgvector, topology, bench measurements, grounded troubleshooting, and report export. It runs locally alongside the original static demo.

[Run the workbench](docs/workbench.md) · [Architecture](docs/architecture-workbench.md) · [Roadmap](docs/roadmap.md) · [Evaluation](docs/evaluation.md) · [Engineering learning guide](docs/learning-guide.md)

### 2.5 · Deterministic hardware intelligence

[Import a KiCad XML netlist](docs/workbench.md#kicad-xml-walkthrough) in the persistent local workbench. Inspect numbered terminals in a selectable SVG, review proposed power paths, and check measurements against approved datasheet limits. The [paired evaluation](docs/evaluation.md#paired-sensor-study) includes real local model outputs and a deterministic baseline.
