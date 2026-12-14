# Workbench architecture

~~~mermaid
flowchart LR
    B["React workbench"] --> F["FastAPI modular monolith"]
    F --> P[("PostgreSQL + pgvector")]
    P --> W["Bounded intake worker"]
    W --> D["PDF / image parser"]
    D --> X["Template or Ollama candidates"]
    X --> P
    B --> H["Human review and source regions"]
    H --> F
    F --> T["Allowlisted engineering tools"]
    T --> G["Existing JavaScript graph and voltage engine"]
    T --> P
    F --> M["Local Ollama planner and explanation composer"]
    T --> R["Grounded report and tool trace"]
    R --> P
    R --> B
~~~

- **Intake and evidence.** Upload bytes are hashed and inserted before asynchronous work starts. The worker reuses the existing parser, records the source revision, and persists the page and normalized source region. PDF page previews are bounded rasterizations. The user can always download the original. An approved packet is inserted atomically with component, pin, rail, edge and specification rows.
- **Storage and jobs.** One worker per local server polls durable queued jobs. A claim uses row locking with skip-locked selection and a lease. The attempt counter fences stale completions. Retries are limited to two attempts. A hard stop can delay reprocessing an in-flight job until its lease expires. Ready records, approved data, measurement files and reports survive restarts independently of the worker.
- **Retrieval.** Original tables and text lines are chunked by document and page. A review indexes its accepted records alongside the raw evidence in the same transaction. Draft candidates remain separate. PostgreSQL full-text search and pgvector cosine ranking operate over approved documents. Reciprocal rank fusion combines ranks, with stable ties by document and chunk. A model tag and vector dimension guard prevent mixing incompatible embeddings. Exact part/pin/revision checks use reviewed specification rows, independent of search scores.
- **Verification.** The reviewed board becomes an adjacency list and a reverse adjacency list. The existing breadth-first traversal returns one shortest dependency path per reachable node. The existing verifier checks the selected rail's direct loads using integer millivolts. Each check retains its exact approval ID, including when separate approvals share a file hash and revision. Equivalent approvals of the same source hash and revision are deduplicated. Conflicting sources yield explicit ambiguity until a unique revision is chosen. Missing design limits or measurements are represented as unknown.
- **Controlled model use.** The planner selects at most five allowlisted operations. Scope, identifiers and persisted measurements come from the request and server-side state. Typed explanations choose which verified sections to lead with. The app renders the underlying facts, values and citations directly from tool outputs. Batch analysis documents the newest 12 samples and the number of older samples outside the evaluated scope. Voltage checks within one report share the resolved specification rows and record the evidence and imported measurement hashes used for the evaluated samples. Each execution step stores tool name, arguments, output, errors, timing and source references.
- **Frontend.** The built React and TypeScript app is served from the FastAPI process. Upload and polling, evidence navigation, review, graph interaction, measurement import, result display and report download use the same origin. Graph nodes remain keyboard-operable while the canvas shows directional connectivity.

See [learning guide](learning-guide.md) for source-level walkthroughs, complexity, alternatives and coding exercises.

## KiCad XML boundary

~~~mermaid
flowchart LR
  XML --> Queue --> Parse
  Parse --> Incidence --> SVG
  Incidence --> Roles --> Candidates --> Review
  Review --> Graph --> Trace
  Review --> Lookup
  Datasheet --> Lookup --> Verifier
  Measurement --> Verifier
~~~

- [api.py](../backend/workbench/api.py) bounds XML uploads. [extraction.py](../backend/workbench/extraction.py) dispatches the existing job to [kicad.py](../backend/workbench/kicad.py) instead of an image model. The parse function rejects DTDs, invalid UTF-8, unresolved references, duplicate names/codes, repeated physical terminals and conflicting sheet revisions. Unknown metadata outside components and nets is ignored. This is a strict subset parser with a bounded in-memory tree.
- [Terminal and Net](../backend/schemas.py) retain physical (ref, number), optional function, role and one-based XML locator in [Intake](../backend/main.py). PostgreSQL stores these in documents.intake alongside the original bytes, SHA-256 and revision. The single virtual page addresses normalized rows, with row i occupying [i/H,(i+1)/H] vertically. These coordinates describe the text projection only. [NetView.tsx](../ui/src/NetView.tsx) shows incidence without arrows and links selections to rows. The diagram uses logical positions.
- build_xml proposes a rail only for exactly one power_out and one or more power_in terminals, one terminal per component on that net, all with unambiguous function tokens on their components. Everything else stays undirected, including passive loads and mixed-role nets. A name like VDD never establishes direction. Value is a proposed part identifier. Reviewers must verify symbol metadata and polarity. A library error can still produce a plausible mapping. No numeric specification originates in XML.
- The review endpoint checks exact record equality before [approve](../backend/review.py). This prevents injecting an unsupported direction or limit. The trade-off is whole-export review and reimport for corrections. [Store.save_review](../backend/workbench/store.py) persists the standard packet and searchable chunks. [supply_index](../backend/workbench/copilot.py) looks up each direct sink by part, literal function and optional revision. [engineering-tools.mjs](../scripts/engineering-tools.mjs) reuses impact and reviewRail in [engine.js](../src/engine.js). Only reviewed edges enter traversal. Component-level reachability cannot prove internal conduction or a downstream fault.
- For B bytes, C components, N nets and P terminals, expected parser and projection time and space are O(B+C+N+P) with hash indices and bounded fields. SVG rendering uses O(C+N+P) time and space. Large nets may overlap visually. Directed reachability visits O(V+E) graph entries, plus time and storage for copied paths, quadratic on a chain. Exact lookup incurs one database call per direct sink.
