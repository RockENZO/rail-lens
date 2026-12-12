# Engineering learning guide

Use one pass/fail/unknown walkthrough as the thread connecting the modules. The [architecture diagram](architecture-workbench.md) shows the data flow and the [evaluation report](evaluation.md) distinguishes the evidence for each claim.

## 1. Document ingestion, extraction and review

~~~mermaid
flowchart LR
  Upload --> Fingerprint --> Pages --> Candidates --> Approval
~~~

[Parser](../backend/documents.py), [source contracts](../backend/schemas.py), [vision adapter](../backend/adapters.py), [template adapters](../backend/workbench/extraction.py), [review](../backend/review.py)

File bytes → fingerprint → page or image geometry → candidates → reviewer approval. Hashing is linear in file size. Template detection is linear in parsed lines after layout analysis. PDF table detection cost depends on graphical density, and model time depends on context and output. Schema checks are separate from factual validation of a source region. PDFium lazily renders selected pages under a pixel ceiling. The trade-off is that scanned documents or unusual page geometries can need manual transcription. Tests include actual public rows, malformed input, graph correction and a schema-valid model response with wrong electrical identifiers.

1. Why preserve file bytes and SHA-256 alongside the derived values?
2. How would you map a normalized crop back to a rotated PDF page?
3. How does the parser distinguish a stress rating from an operating constraint?
4. Which failures belong to the parser, model, or reviewer?
5. How would you add OCR and test reading order without circular evaluation?

**Live coding exercise.** Given two adjacent text boxes and a split row, return the union box and a parsed row only if the units and min/max columns are unambiguous. Test swapped coordinates and a missing column.

## 2. Durable knowledge and hybrid retrieval

~~~mermaid
flowchart LR
  Job --> Chunks --> Lexical
  Chunks --> Embeddings
  Lexical --> RRF
  Embeddings --> RRF
  Review --> ExactLookup
~~~

[Schema](../backend/workbench/schema.sql), [store](../backend/workbench/store.py), [embeddings and RRF](../backend/workbench/retrieval.py)

Original bytes → durable job claim → page chunks → exact relational or hybrid search. A reduction from original layout to chunks can lose context, so retain source boxes and tag model variants. Approximate search is deferred for a small corpus. Exact cosine scanning of N vectors with d dimensions costs O(Nd), plus ranking O(N log k) for a top-k selection with a heap. RRF takes O(L) to accumulate L ranked hits, plus sorting the distinct union. Full-text filters use PostgreSQL indexes and exact lookups use a relational index. Database tests cover restart, incompatible revisions, and hybrid retrieval using distinct evaluation queries.

1. How do a lease and an attempt counter protect job updates?
2. Why fuse ranks instead of adding cosine and full-text scores?
3. When would an HNSW index be worth its memory and recall trade-offs?
4. How would you re-embed a collection during a model migration?
5. How do you prevent a similar part name from affecting verification?

**Live coding exercise.** Implement reciprocal rank fusion with deduplication and a stable tie order, then add a constraint that prevents vectors from different model versions from being compared.

## 3. Power graph and numerical checks

~~~mermaid
flowchart LR
  Board --> Adjacency --> BFS
  Measurement --> Millivolts --> Compare
  ExactSpec --> Compare
~~~

[Graph and verifier](../src/engine.js), [approved specification bridge](../src/reviewed-inputs.js), [workbench tools](../scripts/engineering-tools.mjs)

Approved records → adjacency and reverse adjacency indexes → shortest paths and direct-load checks. BFS is O(V+E) for the reachable graph, with added time and space proportional to the materialized path lengths. Indexed part/pin lookup avoids scanning all reviewed specifications while applicable rows still need local filtering. Exact millivolt conversion avoids a floating-point comparison around voltage boundaries. There is no inference of a downstream voltage across a regulator. Tests exercise cycles, inclusive bounds, missing and conflicting sources, and upstream and downstream direction.

1. Why does upstream traversal need a reverse adjacency list?
2. Why can a board design window pass while the component check fails?
3. How do you represent unknown independently of fail?
4. Why do you use part, pin and revision rather than just part?
5. How would you support measurement uncertainty and interval propagation?

**Live coding exercise.** Add a cycle-safe upstream path query. Given a voltage and two valid temperature windows, classify the reading against the applicable rows and report unknown when temperature is missing.

## 4. Controlled copilot and browser experience

~~~mermaid
flowchart LR
  Browser --> Question
  Question --> ToolPlan --> Tools
  Tools --> Evidence --> Report
  Report --> Browser
~~~

[Copilot orchestration](../backend/workbench/copilot.py), [tool contracts](../backend/workbench/contracts.py), [review UI](../ui/src/Documents.tsx), [board UI](../ui/src/Copilot.tsx)

Question and selected context → structured tool plan → deterministic tools → typed explanation → cited answer and export. Plan size and measurement batch size are bounded. User-entered and stored identifiers scope operations. The model cannot supply new measurements. Typed explanation deliberately limits free-form prose in exchange for grounded claims. Slow model calls and subprocess starts dominate the small local service. Browser coverage includes invalid edge correction, focusable topology, a server restart, three verification outcomes and a citation that returns to the evidence page.

1. Which tool arguments can safely come from a model?
2. How do you stop instructions embedded in a datasheet from crossing the tool boundary?
3. When would you expose a multi-step planner instead of the bounded plan here?
4. How do you design a report that is reproducible without replaying the model?
5. How would you replace the local process boundary if verification throughput grows?

**Live coding exercise.** Given a typed plan with three known tools and one invalid tool, validate the plan, execute accepted requests only against an approved board, and render a structured error for the invalid item.

## 5. Evaluation and reliability

~~~mermaid
flowchart LR
  PublicSources --> Run
  GoldLabels --> Scorer
  Run --> Scorer --> StageMetrics
~~~

[Gold annotations](../evaluation/annotations.json), [evaluation runner](../scripts/evaluate_workbench.py), [API regressions](../tests/test_workbench.py), [browser acceptance](../ui/e2e/workbench.spec.ts)

Sources and independent labels → isolated namespace → real API or browser execution → per-stage scores. Compare normalized tuples with multiplicity to avoid giving duplicate predictions extra credit. Rank retrieval by the first relevant passage. The small corpus measures reproducibility and concrete failure modes; it provides limited evidence about generalization to new manufacturers or layouts. Mocked timeouts test graceful recovery and are not counted as model runs.

1. What is the difference between answer correctness and tool selection correctness?
2. How do you tell a retrieval miss from an extraction miss?
3. Why should cached diagram fixtures be excluded from vision accuracy?
4. What can you reproduce from the source hash, revision, and trace?
5. How would you stratify a held-out hardware document benchmark?

**Live coding exercise.** Score a labeled set of directed edges with duplicated and reversed predictions. Report precision, recall and a failure attribution table for missing references and wrong pin labels.

## 2.5 · From incidence to verification

Follow the [architecture and complexity walkthrough](architecture-workbench.md#kicad-xml-boundary) and [paired study](evaluation.md#paired-sensor-study). Start at parse and build_xml in [kicad.py](../backend/workbench/kicad.py). Trace the V+ terminal into [NetView](../ui/src/NetView.tsx), [review](../backend/workbench/api.py) and [supply_index](../backend/workbench/copilot.py). Compare score in [evaluate_sensor.py](../scripts/evaluate_sensor.py) with [the labeled samples](../evaluation/sensor-labels.json).

1. Why use a net with k terminals instead of k(k−1)/2 pairwise links?
2. Which identity survives two pins having the same function?
3. Why can an accurate arrow still fail the typed-edge metric?
4. Why can a component pass when the board window is unknown?
5. Which failure modes would a second independently sourced board reveal?

Exercises: implement a read-only index from terminal to net and test duplicates across nets. Then compute edge precision with and without endpoint kinds from the saved predictions. Explain which metric catches misclassified rails. Finally add a mixed passive load in a test and confirm no power edge reaches the verifier.
