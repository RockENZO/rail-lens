# Evaluation record

The [run configuration](../evaluation/v3/config.json) identifies installed models, detector, device and scoring settings. These are local observations on small datasets. They do not estimate field reliability. Earlier [2.5 runs](evaluation.md) remain separate.

## Visual localization

[Twins](../evaluation/v3/twins.png) is a new synthetic diagram with repeated sensor symbols, a junction, small rail label, four components and an absent U99 query. It is separate from the demo. [Truth](../evaluation/v3/truth.json) contains manually specified component bounds and refs. The scorer reads labels only after inference. [Proposals](../evaluation/v3/proposals.json) are hand-authored approximate boxes including distractors. That trial measures selection conditional on proposal coverage. No image or labels were used to train models here.

| Run | Precision / recall / F1 | Matched mean IoU | Correct box + ref | U99 false positives | Positive / negative seconds |
|---|---|---|---|---|---|
| [Ollama vision](../evaluation/v3/ollama.json) | 1 / 1 / 1 | 0.983 | 4/4 | 0/1 | 13.88 / 1.43 |
| [VLX automatic](../evaluation/v3/vlx-auto.json) | 1 / 1 / 1 | 0.964 | 0/4 | 0/1 | 27.09 / 13.62 |
| [VLX supplied](../evaluation/v3/vlx.json) | 1 / 1 / 1 | 0.875 | 0/4 | 0/1 | 29.85 / 21.32 |
| [Tesseract word boxes](../evaluation/v3/ocr.json) | 0 / 0 / 0 | undefined | 0/4 | 0/1 | 0.23 / 0.07 |

[vision.py](../evaluation/v3/vision.py) greedily assigns pairs by descending IoU at ≥0.5 without reuse. Localization ignores class. Joint ref accuracy requires the exact label as well. VLX returned the requested category for each box. Tesseract only returned a rail token, so its word boxes are a poor proxy for component detection. Raw JSON records runtime, queries and SHA-256 digests for image, candidates and labels. Child peak RSS on macOS was 8,204,288,000 bytes for automatic VLX and 7,551,385,600 for supplied proposals. This excludes total GPU allocations. Ollama runs separately so zero child RSS means unavailable.

## Engineering checks

[Public PDF regression](../evaluation/v3/public.json) reuses the reviewed [source annotations](../evaluation/annotations.json). The current TMP116 and TPS7A20 downloads changed hashes. Their cited rows and revisions were rechecked before accepting the additional digests. Four of four numerical rows, page locations and labeled points matched across three PDFs. Recall@6 was 2/2, with ranks 2 and 1. The layouts informed template design and are development regressions.

[Paired live run](../evaluation/v3/paired-live.json) uses identical readings and the same sensor drawing. The multimodal RAG arm sends the original image, measurement and up to three text passages to local Qwen. The graph arm uses component-filtered context, visual links and reviewed edges. Neither arm receives verifier outputs. The deterministic arm runs the actual API with manually labeled fixture regions, reviewed XML and public PDF. Its visual stage must not count as model accuracy.

| Arm | Correct readings | Behavior |
|---|---|---|
| Multimodal RAG | 2/6 | Abstained on all six |
| Graph-assisted multimodal RAG | 2/6 | Abstained on all six |
| Reviewed tools | 6/6 | Correct at 1900, 1899, 5500 and 5501 mV and both missing inputs |

The six readings are development boundary cases from sensor-labels.json. The two model prompts use constrained verdicts and cannot measure explanation quality. Model timings exclude ingestion and the graph arm reuses precomputed context. They are not directly comparable to request latency. The [separate deterministic run](../evaluation/v3/paired.json) measured median API latency of 89 ms after setup. Pin and net incidence matched 3/3 XML tuples, directed edge F1 was 1.0 (2/2), and 3/3 fixture IDs had the expected sole candidate. Selected tool subset, rail/sample arguments, U9 highlight and cited document/page/box each matched 6/6. Unsupported definite verdicts with missing inputs or missing citations were 0/6. This narrow metric does not measure arbitrary unsupported prose. Optical pin accuracy and generalization to dense real PCBs remain unmeasured.

## Reproduce

Start the database and build the UI as in the README. Use an isolated database or the test schema wrappers. The PDF files stay outside Git. The comparison scripts overwrite their corresponding JSON on success.

~~~sh
npm test
export RAIL_LENS_TEST_DATABASE_URL=postgresql://rail:rail-local@127.0.0.1:55432/rail
export RAIL_LENS_DATABASE_URL="$RAIL_LENS_TEST_DATABASE_URL"
uv run --locked python -m pytest -q
pdfdir="$(mktemp -d)"
for part in tmp116 tmp117 tps7a20; do
  curl -fsSL "https://www.ti.com/lit/ds/symlink/$part.pdf" -o "$pdfdir/$part.pdf"
done
npm exec --prefix ui -- playwright install chromium
uv run --locked python scripts/test-workbench-browser.py "$pdfdir/tmp116.pdf"
uv run --locked python -m scripts.evaluate_workbench "$pdfdir"
uv run --locked python -m evaluation.v3.paired "$pdfdir/tmp116.pdf"
# With local models configured
uv run --locked python -m evaluation.v3.paired "$pdfdir/tmp116.pdf" --live
for provider in ocr ollama vlx vlx-auto; do
  uv run --locked python -m evaluation.v3.vision "$provider"
done
~~~

Set RAIL_SCREENSHOTS=1 for browser captures. PLAYWRIGHT_CHROMIUM_EXECUTABLE can select an installed Chrome. CI checks the TMP116 hash before testing. A different digest requires a fresh evidence review. [test_visual.py](../tests/test_visual.py) exercises ambiguity, missing targets, unreadable fixture bytes, invalid bindings, conflicts, revisions, cycles, budget and retry behavior. Automated coverage does not establish the accuracy of a new document template.

## Mac acceptance record

On the Apple M4 Pro, 43 Python tests including PostgreSQL integration, five Node tests and two Chromium workflows passed locally. The original flow exercised restart and XML review. The visual flow exercised all three sample outcomes, the export, evidence navigation, zoom and mobile alignment, manual box editing and downstream highlighting. In a separate live browser check, a VLX query for “voltage regulator” on sensor.png selected one of three fixture proposals. The spatial resolver offered U7 for review. This was a proposal-assisted smoke test. It is excluded from the independent detection score.

## Live sessions

See [protocol](benchmark-methodology.md) and [performance](performance-v3.md). The 13 synthetic cases repeated 1,000 times scored accuracy and FAIL precision, recall and F1 of 1.0, with zero observed false positives or false negatives. The first fault opened on frame 4 and recovered on 8. The next opened on 9 and recovered on 13. This is a development regression. The automatic investigation returned U9, the expected DEMO-A page 1 reference and one retrieval hit. Generation quality and unsupported free-form claim rate are unmeasured. Deterministic fallback and real model results are stored separately.

The current TPS7A20 PDF digest beginning d742b23b was explicitly checked against SBVS338H section 5.3 on page 5, including the labeled VIN row at normalized y 0.541. Only the additional digest was added. Existing truth labels and source hashes remain intact.

## Tool choice by a local model

[selection.py](../evaluation/live/selection.py) asks questions through the live API with a real Ollama model and compares the first tool it calls with [labels](../evaluation/live/selection-labels.json) written before the runs. Six development questions guided the prompt and the switch to native tool calling. Twelve held-out questions were not used for changes.

| Split | First call expected | Any call expected | Calls | Refused |
|---|---:|---:|---:|---:|
| [Held out](../evaluation/live/selection-heldout.json) | 10/12 | 11/12 | 26 | 10 |
| [Development](../evaluation/live/selection-development.json) | 6/6 | 6/6 | 14 | 5 |

The model was Qwen2.5-3B-Instruct, Q4_K_M GGUF, on four CPU cores without a GPU. A 1,000 frame/s soak shared the machine, so the recorded call times are not a latency benchmark. Every refusal was handled without affecting the numeric verdict. Most were repeated calls. The held-out misses were "List the earlier incidents in this session", which reached the right tool on the second call, and "Were any samples lost or duplicated?", which never did. One board, one fault and short English questions limit what these numbers show. They do not measure diagnosis quality.

Reproduce with an Ollama model installed.

~~~sh
RAIL_LENS_CHAT_MODEL=your-model uv run --locked python -m evaluation.live.selection heldout
~~~
