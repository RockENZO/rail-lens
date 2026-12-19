# Learn Rail Lens by tracing one reading

Start with [sample B](demo-walkthrough.md). A supply reading of 1800 mV at 85 °C arrives on VDD. Which object should be highlighted? Which pin is measured? What document justifies the answer? Each question requires a different kind of evidence.

## 1. Find a region

A vision encoder turns image patches into feature vectors. A grounding model uses a phrase to select or predict locations. A bounding box is a rectangle. In [normalize](../backend/workbench/grounding.py), a left coordinate of 800 on an image 1100 pixels wide becomes 0.727. Doubling display size preserves the same fraction. [Canvas](../ui/src/Canvas.tsx) places the box on the same scrolling surface as the image.

IoU is intersection area divided by union area. Two equal 100-pixel areas sharing 60 pixels have IoU 60/140, about 0.43. OCR converts visible text to tokens. Reading U9 correctly does not guarantee a box spans the whole sensor. CLIP-style models train separate text and image encoders so related examples land near each other in a shared embedding space. That can suggest similar regions. This release uses textual embeddings and explicit confirmed image associations.

**Try it.** Select U9, zoom and resize the window. Redraw the box and inspect the normalized coordinates in the next report.

## 2. Establish identity and connectivity

A component is a physical part instance. U9 is its reference designator. TMP116 is a part number that several instances could share. A pin is a terminal. A netlist collects terminals joined by a conductor. A power rail distributes a supply. Read [sensor.xml](../demo/sensor.xml) and compare [build_xml](../backend/workbench/kicad.py). Pin 2 is V+. Pin 3 belongs to another net. [resolve](../backend/workbench/entities.py) proposes links. The reviewer makes the final association.

A directed edge represents an approved dependency. Breadth-first search queues immediate neighbors before more distant nodes. A visited set prevents endless loops. Trace U7, VDD and U9 in [impact](../src/engine.js). The output voltage of a regulator cannot be inferred from the input reading alone.

## 3. Retrieve and verify

Hybrid retrieval combines literal words with similarity of vectors. A vector is a list of numbers describing a passage. A semantic model can rank related wording even without an exact match. Offline hashing approximates token overlap only. Reciprocal rank fusion adds 1/(60 + position) across lists. A cross-encoder instead reads a query and passage together and scores the pair at higher cost. Inspect [rrf and rerank](../backend/workbench/retrieval.py).

Deterministic verification applies explicit rules. Trace [supply_index](../backend/workbench/copilot.py) to [reviewRail](../src/engine.js). V+ requires an approved applicable row. 1.9 V equals 1900 mV. The observed 1800 mV falls below the lower bound. Remove the temperature and rerun. UNKNOWN prevents an unsupported decision. Absolute maximum stress ratings cannot justify normal operation.

## 4. Understand a tool trace

A tool call is a named operation with validated arguments. [Session.run](../backend/workbench/visual_tools.py) checks allowed names, budget and cancellation, then records inputs and outputs. MCP is a protocol for exposing tools and resources to compatible clients. [The stdio adapter](../scripts/rail_mcp.py) exposes two read-only operations. Inspect verify_voltage in the browser and match its sample ID to the exported report.

## 5. Read the benchmark

Precision asks how many predictions were correct. Recall asks how many labeled objects were found. F1 is their harmonic mean, 2PR/(P+R). Recall@K counts queries whose correct evidence appeared within K results. Citation accuracy checks the page and region. A missing-target false positive is a prediction when nothing matches. Time the complete operation and separate first-load cost. A perfect four-object score says little about dense schematics. Compare [raw runs](evaluation-v3.md) and explain why accurate boxes coexist with zero exact VLX references.
