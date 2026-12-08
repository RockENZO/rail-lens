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
- **Controlled model use.** The planner selects at most five allowlisted operations. Scope, identifiers and persisted measurements come from the request and server-side state. Typed explanations choose which verified sections to lead with. The app renders the underlying facts, values and citations directly from tool outputs. Batch analysis documents the newest 12 samples and the number of older samples outside the evaluated scope. Each execution step stores tool name, arguments, output, errors, timing and source references.
- **Frontend.** The built React and TypeScript app is served from the FastAPI process. Upload and polling, evidence navigation, review, graph interaction, measurement import, result display and report download use the same origin. Graph nodes remain keyboard-operable while the canvas shows directional connectivity.

See [learning guide](learning-guide.md) for source-level walkthroughs, complexity, alternatives and coding exercises.
