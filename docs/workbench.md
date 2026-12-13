# Local engineering copilot

Open the workbench at [localhost:8765/workbench/](http://127.0.0.1:8765/workbench/) after starting PostgreSQL and FastAPI. The original browser-only example stays available on GitHub Pages. The upload and model APIs run on loopback.

## Prerequisites and run

Use Docker Compose, Python 3.12 or 3.13, uv, and Node.js 24 or newer for the Vite toolchain.

~~~sh
docker compose up -d --wait db
uv sync --locked
npm ci --prefix ui
npm run --prefix ui build
uv run --locked uvicorn backend.workbench.api:app --host 127.0.0.1 --port 8765
~~~

The database uses a local Docker volume. Its default DSN is for development on loopback. Set <code>RAIL_LENS_DATABASE_URL</code> to use a different local database. When changing the Compose host port with <code>RAIL_LENS_DB_PORT</code>, update the DSN as well. Scope the server to public and original documents in a trusted local environment. There is one local operator and no authentication scheme for a shared deployment.

## Walkthrough

1. Download the [public TMP116 datasheet](https://www.ti.com/lit/ds/symlink/tmp116.pdf). In **Sources**, upload the original file with that public URL and focus on page 4. The default offline adapter recognizes this revision. Inspect the highlighted operating-condition rows, confirm the revision, and approve.
2. Upload [the original bench diagram](../demo/board.png), enter a revision such as <code>bench-1</code>, and review the components, rails and arrows. For offline mode, the known diagram fixture is recognized by SHA-256. For any other diagram, annotate the draft from source or select the local vision model.
3. Reopen the app after restarting FastAPI. The approved documents remain in PostgreSQL. In **Board & copilot**, select the board, then choose VDD. Trace upstream to VIN through U0, or downstream to U1.
4. Import [the illustrative measurement CSV](../demo/measurements.csv), or enter an observed voltage with V or mV and optional ambient temperature. Use the selected measurement in the question, “Does the selected voltage pass and what is downstream?”

   CSV imports reject malformed quoting and invalid rows as a batch. The error identifies the CSV line when the parser detects broken quoting. Wrap labels containing commas in double quotes and double any quote inside the label.
5. Compare the TMP116 check for the 2.00 V, 1.80 V and missing-voltage samples. These yield PASS, FAIL and UNKNOWN at the component. The separate illustrative board design window passes 1.80 V. Follow the citation to the original page and region, open **Execution trace**, and download the JSON report.

The downloaded PDF is the only external input needed for the deterministic demonstration. After saving it locally, the workflow uses local services and frozen fixture data.

### Optional local models

Use a local Ollama installation and disable its cloud features for this workflow. Supply an installed vision model, chat model and optional embedding model. The vision and chat models can be the same if that model supports both tasks.

~~~sh
export RAIL_LENS_OLLAMA_MODEL='your-local-vision-model'
export RAIL_LENS_CHAT_MODEL='your-local-chat-model'
export RAIL_LENS_EMBED_MODEL='embeddinggemma'
uv run --locked uvicorn backend.workbench.api:app --host 127.0.0.1 --port 8765
~~~

Select **Local Ollama** before uploading to request model-assisted extraction. The mode at question time controls chat and semantic retrieval. Offline uses a deterministic token-hash vector. When a real embedding model is configured, newly ingested Local Ollama documents receive those vectors. Search only compares compatible vectors. If the model returns values that cannot be stored as a usable pgvector embedding, the workbench warns and uses keyword retrieval for approved material.

Uploads accept PDFs, PNG and JPEG up to 12 MiB, with at most 100 PDF pages. If the model is slow or its response is invalid, the app exposes warnings and the source stays available for manual review when parsing succeeded. Uncertain pin names, unsupported electrical conditions and incomplete nominal or design windows require particular care. A block diagram supplies dependency relationships, and traced downstream nodes represent potential impact. Confirmed faults need measurements or additional evidence.

## Verification

Use [evaluation and reliability](evaluation.md) for measured results, and [learning guide](learning-guide.md) for the architecture and exercises.

## KiCad XML walkthrough

1. Start the persistent workbench above. Complete the TMP116 PDF review in step 1, including its public URL. Use the pinned revision from the [evaluation](evaluation.md). The static example and standalone intake remain unchanged.
2. Upload [sensor.xml](../demo/sensor.xml) in Sources. This original, hand-authored KiCad-style example uses illustrative pin numbers and a fictional regulator. It is a logic fixture only. XML always uses offline processing even with Local Ollama selected.
3. Select U9 with the mouse or keyboard. Check the value TMP116 against the intended part and inspect terminal 2 (V+) on VDD. The separate /ALERT net stays undirected. Compare the numbered XML locators with **Download original**. Confirm the proposed source U7 and sink U9. Leave incorrect mappings pending and import a corrected export. Approval accepts the complete mapping unchanged.
4. Approve revision A. Select sensor.xml in Board & copilot, then VDD. Trace upstream to U7 and downstream to U9. **View XML evidence** returns to the normalized row. Import [measurements.csv](../demo/measurements.csv) and ask the default voltage question for each sample. Expect PASS, FAIL and UNKNOWN at U9 respectively. The board window stays UNKNOWN because XML supplies no design limits.
5. Follow the specification citation to page 4. A missing approved part/pin match also yields UNKNOWN. Connectivity-only uploads stay in Sources even after approval.

Use UTF-8 XML up to 1 MiB, export D or E with named nets, unique component references, component values and numbered nodes. Enter a revision when absent. Limits are 500 connected terminals, 100 distinct functions per component and 120 total candidate records including proposed rails and edges. Only connected pin numbers are available. For hierarchical names like /PWR or names that collide with internal IDs, use the displayed rail ID (e.g. net.1) in CSV. Native schematic and PCB files, physical geometry and routing are outside this importer.
