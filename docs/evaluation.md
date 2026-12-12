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

## Local model results

The [live result JSON](../evaluation/live-results.json) records a local run with Qwen 3.8 27B MLX for image extraction and structured chat, and EmbeddingGemma for embeddings. Numeric verification used the same approved data and deterministic engine as the offline run.

| Check | Observed result |
| --- | --- |
| Live tool planning and explanation | All three questions used the real model for both steps. All three chose the required operations and returned the expected result and source citation. |
| Live diagram candidates | 2 of 2 labeled components and 3 of 3 labeled pins were found, with 4 component predictions and 5 pin predictions total. All four node regions hit their reference points. |
| Live directed edges | 0 of 3 fully correct before review. The model found the three endpoint pairs, but classified both rails as components and supplied no literal edge pin bindings. Unique aliases can be normalized, while missing pins require a human correction. |
| Live semantic retrieval | EmbeddingGemma returned vectors and the pgvector search found the expected approved diagram page in the document-filtered smoke query. A one-document smoke query does not establish general retrieval quality. |

Earlier exploratory model runs timed out on the same image and produced inconsistent endpoint IDs in a separate run. The final run succeeded at structured extraction, with the topology errors above. The deterministic browser acceptance corrected a candidate before committing it. The live evaluation scored candidate errors before independently reviewed fixture records were used for the retrieval and tool checks. The public PDF numbers came from the document templates, and this milestone has no live-model PDF numeric accuracy benchmark.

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

## Paired sensor study

[Labels](../evaluation/sensor-labels.json) were specified separately from the parser and model output. [Results](../evaluation/sensor-results.json) contain input hashes, retrieved chunk ordinals, predicted tuples and every verdict. The original [image](../demo/sensor.png) and [XML](../demo/sensor.xml) describe the same supply path. Only XML includes an extra signal net. Score the two shared directed edges by both endpoint kinds and labels, direction and function. Score components by reference and value before review.

| Input | Correct components / predicted | Correct typed edges / predicted |
| --- | --- | --- |
| Local qwen3.8:27b-mlx image | 2/3 | 0/2 |
| XML | 2/2 | 2/2 |

Both reference components were found. The model found both arrows and pin tokens but classified VDD as a component, invalidating both typed edges. The XML carries explicit roles. This compares two available representations of one fixture, with no evidence of general accuracy on production exports.

For six separately labeled U9 samples, local retrieval plus model generation matched 3/6 and the verification tool matched 6/6. The model abstained at 1899, 5500 and 5501 mV. Both handled absent temperature and absent voltage. The retrieval arm sends six offline hybrid chunks from the approved TMP116 document, including its reviewed row, to structured_model at temperature zero without tools. The tool arm calls /api/verify on the reviewed XML using exact lookup against the same approved document. This isolates verdicts, excluding planning, prose and citations. Differences include context selection. One run and six illustrative cases cannot establish statistical superiority.

With PostgreSQL, Ollama and the pinned tmp116.pdf from the corpus above, run from the repository root:

~~~sh
RAIL_LENS_OLLAMA_MODEL=qwen3.8:27b-mlx uv run --locked python -m scripts.evaluate_workbench /path/to/public-pdfs --sensor
~~~

[Runner](../scripts/evaluate_sensor.py) uses an isolated database schema, fixture approvals for scoring, and live vision and text calls. Model outputs can vary. Recheck hashes before comparing runs. The local regression run passed 30 Python tests including PostgreSQL, 5 Node tests and one Chromium workflow spanning both boards, with a separate TypeScript production build. [Parser tests](../tests/test_kicad.py), [API tests](../tests/test_workbench.py) and [browser workflow](../ui/e2e/workbench.spec.ts) cover distinct layers.
