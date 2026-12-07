# Milestone 2.1 — Document intake and review

Rail Lens accepts a public datasheet PDF or an original/public block diagram image. The intake API returns normalized evidence and draft records. A local reviewer compares these with the original, confirms the document revision, and submits the corrected records. The existing JavaScript engine consumes the approved artifact.

## Run the milestone

Use Python 3.12 or 3.13, uv, Node.js 22 or newer, curl and jq. Start the local service from the repository root.

~~~sh
uv sync --locked
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8765
~~~

In another terminal, obtain the public TI datasheet. The source URL in the API is citation metadata.

~~~sh
source_url=https://www.ti.com/lit/ds/symlink/tmp117.pdf
curl -fL "$source_url" -o tmp117.pdf
curl -fsS http://127.0.0.1:8765/documents \
  -F 'file=@tmp117.pdf' -F "public_url=$source_url" \
  -F 'focus_page=5' -o intake.json
jq '.source, .candidates' intake.json
~~~

Compare the two candidate rows to §6.3 on page 5, including the different ambient-temperature intervals. Keep the source SHA-256, page, region, and revision with the result. If the manufacturer changes the PDF and the template stops matching, inspect the returned table and text blocks and transcribe new candidates with their own evidence. The default adapter covers this one reviewed layout.

Prepare a review file. Inspect or correct every record, remove unsupported candidates, and submit the reviewed selection.

~~~sh
document_id=$(jq -r '.source.id' intake.json)
jq '{reviewer: "Your name", revision: .source.revision, records: .candidates.records}' \
  intake.json > review.json

# Open review.json and confirm these records against tmp117.pdf before submitting.
curl -fsS "http://127.0.0.1:8765/documents/$document_id/review" \
  -H 'Content-Type: application/json' --data-binary @review.json -o approved.json
node scripts/review-approved.mjs approved.json VDD 1750 mV 25
node scripts/review-approved.mjs approved.json VDD 1750 mV 85
node scripts/review-approved.mjs approved.json VDD 1750 mV unknown
~~~

The example board supplies U2 and U3 on VDD. The uploaded specification is for U2. U3 is explicitly unknown in this run. The API also provides interactive request forms in the [local API docs](http://127.0.0.1:8765/docs). The curl workflow works independently of the documentation UI's external assets.

### Diagram and optional vision adapter

Generate the original demo diagram.

~~~sh
uv run --locked python scripts/make-demo-diagram.py board-demo.png
~~~

Run Ollama with a locally available vision model and cloud features disabled. Restart the intake server with the exact model name shown by the local model inventory.

~~~sh
export RAIL_LENS_OLLAMA_MODEL='your-local-vision-model'
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8765
~~~

Upload with <code>-F 'file=@board-demo.png' -F 'revision=demo-1'</code>. For PDF model extraction, choose the relevant source page with <code>focus_page</code>. The model uses the original page number and the intake response retains the parsed pages. For a diagram, inspect component IDs, pins, directed edges, and their boxes. Correct inconsistent node references in the review JSON. The example PNG omits a rail design window. Obtain the design limits from a reviewed source before using an approved diagram as the optional board argument to the verifier.

## Architecture and data flow

~~~mermaid
flowchart LR
  F["Uploaded PDF or original image"] --> P["Byte checks, fingerprint, page extraction"]
  P --> A["Template or local model adapter"]
  A --> C["Pydantic candidates with source regions"]
  C --> H["Reviewer checks the original and submits corrections"]
  H --> R["Approved export"]
  R --> B["Part/pin index and board adapter"]
  B --> V["Existing deterministic verifier and graph traversal"]
~~~

- [Document parser](../backend/documents.py) uses PDF glyph positions and ruled table detection. Images are decoded as still PNG/JPEG and normalized for the model. Evidence regions use left, top, right, bottom on a top-left-origin unit square relative to the PDF page crop or original image coordinates. PDF tables keep their grid cells and a table-level box. The TMP117 template cites the narrower line box.
- [Extraction adapters](../backend/adapters.py) implement a shared protocol. The offline template recognizes the SNOSD82D operating-conditions layout and reads bounds and ambient intervals from the matched lines. The local model receives page text and tables or image bytes, plus a JSON schema. Candidate values may be null.
- [Human review](../backend/review.py) checks the document revision, page bounds, region shape, node and pin references, and suitability of a voltage specification. Unresolved uncertainty, stress ratings, and unsupported conditions block approval. A reviewer may submit corrected values or omit unsupported records. An accepted artifact is immutable for that intake.
- [Verifier bridge](../src/reviewed-inputs.js) adapts approved artifacts to the existing engine. It partitions recommended specifications by exact part and pin, preserving source revision, hash, page and region on the rule. It rejects mixing different source files for the same key. Diagram-based checks require reviewed nominal, minimum and maximum rail values. The existing browser demo uses its original board and data.

## Algorithms, complexity, and trade-offs

The upload fingerprint is linear in file bytes. PDF extraction visits each page. Glyph extraction and ruled-table detection cost depend on pdfplumber's layout algorithms and the density of page edges. Once text is extracted, the offline template scans the lines once. Model work depends on the chosen model and input size. PDF material sent to the model is bounded to 30,000 serialized characters of page data. Page selection prioritizes an important table.

Review builds a node index in linear time and checks each edge against its component's pin list. There are at most 120 records and 100 pins per component. Specification indexing is linear in exported rows, with expected constant-time lookup by part and pin before scanning applicable rows. The existing BFS visits each reachable node and edge once. Materializing every path adds time and space proportional to the total path lengths.

The server holds up to eight intakes in memory and discards them on restart. User-supplied reviewer names are attestations in a single-user workflow. The import guard checks the artifact shape, and the workbench relies on locally trusted exports. Persistent identity, concurrent review, revision history and search have separate storage requirements.

## Failure modes and evidence

- Uploads are limited to 8 MiB and PDFs to 100 pages. Scanned PDFs can have an empty text layer. Complex pages emit warnings when text or ruled-table detection is skipped. Documents with irregular tables may require manual review or a layout-specific adapter. The parser is intended for local public samples.
- Model availability, output schema drift, weak evidence boxes, inconsistent node IDs and ambiguous arrows are surfaced at intake or review. Schema validity alone cannot verify factual content in a region. The reviewer checks against the original. Source URL reachability and revision-to-URL binding are outside the local attestation.
- Missing limits, unavailable temperature, and unsupported conditions remain explicit. A voltage observed upstream does not establish voltage at loads across a regulator.
- The public Pages demo is static. The intake API runs locally. Keep the service bound to loopback and use public or original inputs.

Verification on Python 3.12 and Node 26 included four integration/regression tests for PDF extraction, review gating, graph import, upload limits and the model response contract, plus the five original engine tests.

The full public TMP117 PDF contained 50 pages. Its SNOSD82D sample with SHA-256 <code>78212e91e478035a91165397a8de8a90bfc776759dc445243c033537f0c4b789</code> produced two page-5 operating-condition rows, which produced pass, fail, and unknown for 1750 mV at 25 °C, 85 °C, and missing ambient temperature. One local <code>qwen3.8:27b-mlx</code> smoke run on the original diagram returned the rail, TMP117 component, V+ pin and edge candidate. It left the rail voltage null and emitted edge endpoint names that did not match its node IDs. The review rejects such references. The same optional model timed out on the published specification page during the smoke test. The offline template and manual review remained usable. These observations cover specific inputs. Extraction accuracy and retrieval evaluation have a later milestone.

~~~sh
uv run --locked python -m pytest -q
npm test
~~~

## Five technical interview questions

1. Where do you draw the trust boundary between model output and an electrical check? Explain what the schema validates and what a human can validate from the source.
2. How do you preserve exact source identity and cite a row across document revisions? Walk through the file hash, revision, page number and normalized coordinates.
3. How did you model incomplete values and conditional limits? Use the 25 °C, 85 °C and missing-temperature example.
4. Why can graph traversal show a downstream device while the numerical verifier skips its voltage check? Describe how edge direction and regulator boundaries affect the result.
5. How would you test and scale extraction across document families? Separate candidate precision and recall, numeric accuracy, evidence accuracy, and deterministic regression. Explain when a persistent store earns its operational cost.
