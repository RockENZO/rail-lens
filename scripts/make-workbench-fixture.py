"""Generate the original offline demonstration diagram and its reviewed-by-eye candidates."""

from hashlib import sha256
from pathlib import Path
import json

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1] / "demo"
WIDTH, HEIGHT = 1000, 340
NODES = {
    "VIN": ((30, 105, 222, 212), ("VIN", "5.0 V nominal", "4.75–5.25 V")),
    "U0": ((264, 105, 468, 212), ("U0 · TPS7A20", "VIN → VOUT", "Regulator")),
    "VDD": ((512, 105, 709, 212), ("VDD", "1.95 V nominal", "1.70–2.10 V")),
    "U1": ((753, 105, 970, 212), ("U1 · TMP116", "V+ supply pin", "Temperature sensor")),
}


def evidence(box):
    x, y, xx, yy = box
    return {"page": 1, "region": {"left": x / WIDTH, "top": y / HEIGHT, "right": xx / WIDTH, "bottom": yy / HEIGHT}}


image = Image.new("RGB", (WIDTH, HEIGHT), "#f4f6f8")
draw = ImageDraw.Draw(image)
title = ImageFont.load_default(size=26)
label = ImageFont.load_default(size=19)
draw.text((30, 28), "Bench sensor assembly | original power-only block diagram", fill="#12263e", font=title)
for name, (box, lines) in NODES.items():
    x, y, *_ = box
    draw.rounded_rectangle(box, radius=10, fill="white", outline="#214861", width=3)
    for i, line in enumerate(lines):
        draw.text((x + 14, y + 10 + 29 * i), line, fill="#12263e", font=label)
links = [("VIN", "U0", "VIN"), ("U0", "VDD", "VOUT"), ("VDD", "U1", "V+")]
records = []
for id, minimum, maximum, nominal in [("VIN", "4.75", "5.25", "5"), ("VDD", "1.70", "2.10", "1.95")]:
    records.append({"kind": "rail", "id": id, "label": id, "voltage": {"minimum": minimum, "maximum": maximum},
                    "nominal": nominal, "unit": "V", "evidence": evidence(NODES[id][0])})
for id, part, pins in [("U0", "TPS7A20", ["VIN", "VOUT"]), ("U1", "TMP116", ["V+"])]:
    records.append({"kind": "component", "id": id, "label": id, "part": part, "pins": pins,
                    "evidence": evidence(NODES[id][0])})
for index, (source, target, pin) in enumerate(links, 1):
    x, xx = NODES[source][0][2], NODES[target][0][0]
    draw.line((x, 158, xx, 158), fill="#157a76", width=4)
    draw.polygon(((xx, 158), (xx - 12, 150), (xx - 12, 166)), fill="#157a76")
    records.append({"kind": "edge", "id": f"E{index}", "source": source, "target": target, "pin": pin,
                    "evidence": evidence((x - 2, 148, xx + 2, 168))})
draw.text((30, 263), "Design windows are illustrative bench targets. Datasheet limits require a separate source.",
          fill="#39516b", font=label)
destination = ROOT / "board.png"
image.save(destination)
metadata = {"sha256": sha256(destination.read_bytes()).hexdigest(), "extraction": {
    "records": records, "warnings": ["Original diagram fixture matched by SHA-256. These are supplied candidates."]}}
(ROOT / "diagram.json").write_text(json.dumps(metadata, indent=2) + "\n")
