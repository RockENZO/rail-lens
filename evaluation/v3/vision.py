"""Run inference first. Read annotations only at scoring time."""

import hashlib
import json
from pathlib import Path
import resource
import sys
import time

from backend.workbench.grounding import PROVIDERS, iou, normalize, Vision

root = Path(__file__).parent
image = (root / "twins.png").read_bytes()
proposals = (root / "proposals.json").read_bytes()
name = sys.argv[1]
provider = PROVIDERS["vlx" if name == "vlx-auto" else name]()
boxes = [normalize(b, 960, 480) for b in json.loads(proposals)] if name == "vlx" else []
runs = []
for query in ["all", "U99"] if name == "ocr" else ["all electronic components", "U99"]:
    start = time.monotonic()
    predictions = provider.ground(image, query, boxes)
    runs.append(
        dict(
            query=query, seconds=time.monotonic() - start, predictions=[p.model_dump() for p in predictions]
        )
    )
    print(runs[-1], flush=True)
labels = (root / "truth.json").read_bytes()
truth = {k: normalize(b, 960, 480) for k, b in json.loads(labels).items()}
pairs = sorted(
    [
        (iou(normalize([p["region"][k] for k in ("left", "top", "right", "bottom")], 1, 1), box), i, key)
        for i, p in enumerate(runs[0]["predictions"])
        for key, box in truth.items()
    ],
    reverse=True,
)
used, matched, scores = set(), set(), []
correct = 0
for score, i, key in pairs:
    if score >= 0.5 and key not in matched and i not in used:
        scores.append(score)
        used.add(i)
        matched.add(key)
        correct += runs[0]["predictions"][i]["label"] == key
tp, n, m = len(used), len(runs[0]["predictions"]), len(truth)
result = dict(
    model=provider.model,
    prompt=Vision.prompt if name == "ollama" else None,
    supplied_proposals=bool(boxes),
    sha256=[hashlib.sha256(b).hexdigest() for b in (image, proposals, labels)],
    runs=runs,
    precision=tp / max(1, n),
    recall=tp / m,
    f1=2 * tp / (n + m),
    matched_iou=sum(scores) / tp if tp else None,
    exact_ref_with_box=correct / m,
    missing_false_positive=int(bool(runs[1]["predictions"])),
    child_peak_rss=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
)
(root / (name + ".json")).write_text(json.dumps(result, indent=2) + "\n")
