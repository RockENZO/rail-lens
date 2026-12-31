# Rail Lens 3.0 — Real-time hardware testing and visual investigation

Run a synthetic test, inspect voltage, current and ambient temperature together, then trace a supply fault to a reviewed pin and the supporting datasheet. Rail Lens is an independent open-source engineering project. A model is optional. Numerical decisions always come from approved records and deterministic code.

![A simulated voltage droop at U9 in Live Testing](docs/screens/live.png)

## Start a local test

Install Docker Compose, uv, Python 3.12 or 3.13, Node 24 and npm. Start Docker, then run from the repository root

```sh
make demo
```

Open [Live Testing](http://127.0.0.1:8000/workbench/#live). Choose **Load live demo → Start → Trigger droop**. Inspect the U9 incident, open **Evidence**, return to Live Testing and ask which components could be affected. **Recover**, resolve the incident and stop. Replay or export the session. All demo data is synthetic. [Full walkthrough](docs/demo-walkthrough.md#investigating-an-intermittent-power-rail-failure).

After setup use `make dev`. Ctrl-C stops the service and the database if the command started it. The existing project volume stays intact. Use one process on loopback. No authentication is provided. First installation requires network access for packages and Docker images. Offline mode needs no network after installation.

| Command | Scope |
|---|---|
| `make setup` | Install locked Python and frontend dependencies |
| `make test` | Live Python lint, frontend type check and build, Node and Python suites with PostgreSQL |
| `make benchmark` | Deterministic timing and evidence run in a temporary schema |
| `TMP116_PDF=/path/to/tmp116.pdf make browser` | Playwright workflows with the [public datasheet](https://www.ti.com/lit/ds/symlink/tmp116.pdf) and installed Chromium |

Install Chromium once with `npm exec --prefix ui -- playwright install chromium` or set PLAYWRIGHT_CHROMIUM_EXECUTABLE. The test wrapper uses its own project on port 55433 unless RAIL_LENS_TEST_DATABASE_URL is set. PostgreSQL data grows with recorded sessions. Stop acquisition when finished, even if the browser closes.

[Live architecture and API](docs/rail-lens-v3-architecture.md) · [Engineering guide](docs/engineering-guide-v3.md) · [Read-only instruments](docs/hardware-adapters.md) · [Benchmarks](docs/performance-v3.md) · [Development record](docs/rail-lens-v3-progress.md)

## Visual grounding and multimodal hardware copilot

Review a diagram against a KiCad export, link visible references to components and check a selected bench sample against approved supply limits. The local FastAPI service serves the React application and stores source bytes, reviews and reports in PostgreSQL. The offline workflow needs no model or API key.

![Visual studio showing the out-of-range U9 sample](docs/screens/FAIL.png)

## Run Visual studio

From the repository root, with Docker Compose, Node 22.12+ or 24, npm, uv and Python 3.12 or 3.13 available, run

~~~sh
docker compose up -d --wait db
uv sync --locked
npm ci --prefix ui
npm run --prefix ui build
uv run --locked uvicorn backend.workbench.api:app --host 127.0.0.1 --port 8000
~~~

Open [Visual studio](http://127.0.0.1:8000/workbench/#visual). Choose **Load sensor demo**, inspect the three proposals and click **Confirm link** for each correct match. Run analysis for each bench sample. The U9 check changes from PASS to FAIL to UNKNOWN. The board design window stays unknown because the netlist supplies no design limits. Click the evidence row or **Export JSON**. [Full walkthrough](docs/demo-walkthrough.md) · [Optional local models](docs/local-inference.md).

Use one server process bound to loopback. This is a local review tool with no authentication. Use a separate database for each trust boundary. Keep the existing Compose project and volume when upgrading. Startup applies additive SQL. Back up valuable databases first. Stop with Ctrl-C and `docker compose stop db`.

## Engineering reference

- [Architecture and API](docs/architecture-v3.md) · [Design trade-offs](docs/engineering-decisions.md) · [Progress](PROGRESS.md)
- [Visual grounding](docs/visual-grounding.md) · [Entity resolution](docs/entity-linking.md) · [Multimodal retrieval](docs/multimodal-rag.md)
- [Hardware graph](docs/hardware-graph.md) · [Voltage verification](docs/verification-engine.md) · [Agent tools](docs/agent-tools.md)
- [Benchmarks and tests](docs/evaluation-v3.md) · [Learn in English](docs/learning-guide-v3.md) · [中文学习指南](docs/learning-guide-v3.zh-CN.md)

## Original browser-only sample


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
