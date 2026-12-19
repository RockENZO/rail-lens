# Visual workbench architecture

~~~mermaid
flowchart LR
  S[Sources] --> D[documents and queued extraction]
  D --> R[reviewed packets]
  D --> V[image proposals]
  R --> G[KiCad incidence and directed graph]
  V --> L[visual_links]
  G --> L
  R --> I[chunks and specifications]
  U[Studio] --> A[visual_tools.workflow]
  L --> A
  I --> A
  G --> A
  A --> N[Node verifier]
  N --> P[reports]
  P --> U
~~~

## Follow a request

1. [main.tsx](../ui/src/main.tsx) selects the tab. [visual.ts](../ui/src/visual.ts) uploads bytes and polls the same document endpoints used by Sources. FastAPI [create_workbench](../backend/workbench/api.py) validates length, origin and type, then queues a job. Use multipart field `reuse=true` to reuse a matching nonfailed SHA-256, URL, supplied revision, focus page and processing mode. A transaction advisory lock serializes matching submissions. Omit it for independent reviews.
2. [process_job](../backend/workbench/extraction.py) dispatches to build_xml or build_intake. The worker uses a lease and attempt fence. [Store.save_review](../backend/workbench/store.py) writes an immutable approval, exact records, pins and searchable negative-ordinal chunks in one transaction. Raw chunks use nonnegative ordinals. Source bytes remain available even for failed intake.
3. [visual_api.register](../backend/workbench/visual_api.py) adds scoped routes before static mounting. [project](../backend/workbench/entities.py) assembles a view of the selected image, approved board, BOM, terminal incidence, link state and recent measurements. The browser passes identifiers to the server. Verification reloads authoritative records for every request.
4. [workflow](../backend/workbench/visual_tools.py) produces answer fragments, source coordinates, tool trace and a stored report. [Studio](../ui/src/Studio.tsx) renders selected results. [Canvas](../ui/src/Canvas.tsx) uses the same image element for the original and rasterized PDF pages.

## Persistence and upgrades

[SQL](../backend/workbench/schema.sql) runs under an advisory lock in Store.init. A document has zero or one review and many chunks. A review owns engineering records keyed by document and record ID, measurement files, samples and reports. The two additional tables use foreign keys. board_bom maps a board and ref to a verified identity plus a user-supplied role. visual_links maps a board, image and region digest to an optional record. Proposal and correction details live in JSONB. Existing rows require no conversion. Stopping the server leaves the volume intact. Older clients ignore these tables.

## API example

Inspect the live schema at [/docs](http://127.0.0.1:8000/docs). Substitute identifiers from GET /api/documents and GET /api/boards/{id}/measurements. POST /api/visual/ask accepts

~~~json
{"board_id":"BOARD","image_id":"DRAWING","rail":"VDD","measurement_id":2,"revision":"SBOS740A","execution":"cb3c312b-609e-4169-84c2-64e80507ea1a","question":"Check TMP116 supply voltage"}
~~~

For a reviewed 1800 mV sample the relevant response fields include

~~~json
{"task":"verify","refs":["U9"],"answer":"U9 · TMP116 · V+ · FAIL. 1800 mV vs 1900–5500 mV."}
~~~

The full body includes the rail's separate result, paths, highlights, source rows, context hits, next steps, trace and report ID. GET /api/reports/{id} downloads it. Treat exports as sensitive project data. A 409 on pairing indicates an unavailable intake or mismatched revision. A 422 usually indicates a bad rail, sample or structured field. Database outages can prevent report persistence.
