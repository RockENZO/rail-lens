# Grounding objects on a drawing

A detection is an observation of pixels. It can be text, a component outline or an entire ambiguous assembly. [GroundingProvider](../backend/workbench/grounding.py) takes image bytes, a query and optional normalized candidates. Its outputs are typed Detection instances. [persist](../backend/workbench/entities.py) adds the image ID, board revision, page, original dimensions, model, review state and stable ID. An absent object can yield an empty list. The response count describes this run, while regions includes previous observations.

~~~json
{"board_id":"BOARD","image_id":"IMAGE","provider":"vlx","query":"sensor","candidate_boxes":[{"left":0.71,"top":0.2,"right":0.99,"bottom":0.8}]}
~~~

Send this to POST /api/visual/ground. The viewer uses top-left origin in the stored preview orientation. Multiply horizontal fractions by original width and vertical fractions by height to obtain pixels. For a crop, add its origin before dividing by the full dimensions. CSS percentages on a shared positioned parent preserve alignment through zoom and scroll. Drawing uses getBoundingClientRect on that parent. EXIF rotation is intentionally ignored throughout.

## Providers and evidence

- Fixture checks the byte digest of demo/sensor.png and returns authored boxes. It can match aliases such as regulator. It measures integration only.
- OCR runs Tesseract sparse text recognition on 2048 px tiles with a 1856 px stride or up to 24 explicitly selected crops. Equal tokens with IoU above 0.5 are deduplicated. The score is Tesseract word confidence divided by 100. It says nothing about the circuit.
- Vision asks Ollama for schema-constrained normalized boxes and literal visible references. The model can misread small labels and hallucinate absent parts. Generated confidence is discarded.
- VLX uses [the official worker](https://github.com/om-ai-lab/VLX-Seek/blob/af68165b1d5226bb3091698b923d82f49abfec3b/vlx_seek_worker.py) in an isolated interpreter. [vlx-proposals.py](../scripts/vlx-proposals.py) calls detect once with at most 100 pixel boxes or the upstream WeDetect proposal function. Upstream also offers single referring expressions, region OCR, counting and VQA. This adapter uses detection for plural targets. It does not turn a category into an inferred ref. See [official inference documentation](https://github.com/om-ai-lab/VLX-Seek/blob/main/docs/inference.md).

Use a precise target phrase. The UI sends a drawn candidate first, otherwise current nonrejected boxes for VLX. Start with an empty drawing for automatic proposals. A missed proposal limits recall. A thin pin label can have excellent OCR and poor whole-component overlap. On dense diagrams inspect crops, repeated symbols, arrowheads, crossing wires and polarity manually. No provider here establishes junctions, arrow direction, electrical pin roles or measured voltage. See [measured results](evaluation-v3.md).
