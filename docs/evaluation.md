# Evaluation and engineering reliability

## Corpus and scoring

The labeled corpus contains the original bench diagram, original illustrative measurements, and three public Texas Instruments documents. The [source annotations](../evaluation/annotations.json) bind the evaluation to exact PDF hashes, revisions, physical pages, row values, conditions and page coordinates.

- [TMP116, SBOS740A, page 4](https://www.ti.com/lit/ds/symlink/tmp116.pdf#page=4)
- [TMP117, SNOSD82D, page 5](https://www.ti.com/lit/ds/symlink/tmp117.pdf#page=5)
- [TPS7A20, SBVS338H, page 5](https://www.ti.com/lit/ds/symlink/tps7a20.pdf#page=5)

The voltage labels use recommended operating conditions. TPS7A20 has a junction-temperature constraint. The current engine takes ambient temperature, so the TPS7A20 row is scored as an extracted candidate and stays outside the approved verification corpus.

- Component score uses reference designator and manufacturer part number. Pin score uses the component and literal pin name. Edge score resolves endpoint identities and compares direction and pin.
- Numeric scoring requires matching part, pin, both bounds after exact millivolt conversion, condition category and applicable temperature bounds.
- Citation scoring checks the independently located point on the expected PDF page against the reported box, and checks the file hash and revision. Diagram node evidence uses a point in the labeled node. A point hit does not certify that the whole box is tight or each edge region is correct.
- Retrieval scoring looks for the expected document and page among six results. Tool scoring checks operation selection and user-selected arguments. Answer scoring checks the three expected statuses and source citations independently of the numerical result.

The offline diagram fixture starts with labeled candidates and exercises plumbing and review. It is excluded from vision accuracy. The datasheet templates were developed against these public layouts, so their scores are regression scores. The corpus is too small and too narrow for out-of-sample or platform-wide accuracy conclusions.

## Offline results

| Check | Observed result |
| --- | --- |
| Numeric rows and conditions | 4 of 4 matched across three PDF revisions |
| Page and evidence | All four points landed within the emitted page regions |
| Hybrid retrieval | 2 of 2 queries returned a relevant page at rank 1 |
| Grounded questions | 3 of 3 expected statuses, source citations, required tools, and scoped verification arguments |
| Browser acceptance | Original PDF and diagram upload, invalid edge correction, review, FastAPI restart, measurement CSV, PASS/FAIL/UNKNOWN, citation overlay and report export |

The first retrieval run returned one relevant page in two queries, at rank 3, and missed the other at six results. Indexing reviewer-approved records alongside original page text fixed both observed cases. These same two cases were used during the fix. The repository records the final [offline result JSON](../evaluation/offline-results.json).

## Reproduce

Start the test database and build the workbench. Fetch the three original PDFs into one local directory.

~~~sh
docker compose up -d --wait db
uv sync --locked
npm ci --prefix ui
npm run --prefix ui build
npm test
RAIL_LENS_TEST_DATABASE_URL=postgresql://rail:rail-local@127.0.0.1:55432/rail uv run --locked python -m pytest -q
npm exec --prefix ui -- playwright install chromium
uv run --locked python scripts/test-workbench-browser.py /path/to/tmp116.pdf
uv run --locked python -m scripts.evaluate_workbench /path/to/public-pdfs
uv run --locked python -m scripts.evaluate_workbench /path/to/public-pdfs --mode ollama
~~~

The browser and evaluation runners use separate temporary PostgreSQL schemas. The API regression also tests invalid uploads, ambiguous references, missing specifications, conflicting approvals, invalid units, a simulated model timeout and persisted measurements. The Ollama evaluation uses real providers when configured. It does not substitute mocked successes for the live score. See [workbench setup](workbench.md) for model configuration.
