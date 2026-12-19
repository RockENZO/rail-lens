"""Paired sensor study. Run from the repository root with local Ollama and PostgreSQL."""
import hashlib
import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from backend.workbench.copilot import structured_model
from scripts.evaluate_workbench import compare, ingest, review


class Verdict(BaseModel):
    status: Literal["pass", "fail", "unknown"]


def score(labels, records):
    nodes = {r["id"]: r for r in records if r["kind"] in ("component", "rail")}
    def endpoint(key):
        node = nodes.get(key, {})
        return [node.get("kind"), node.get("label")]
    components = [[n["label"], n["part"]] for n in nodes.values() if n["kind"] == "component"]
    edges = [[*endpoint(e["source"]), *endpoint(e["target"]), e["pin"]]
             for e in records if e["kind"] == "edge"]
    return {"components": compare(labels["components"], components), "edges": compare(labels["edges"], edges),
            "predicted_components": components, "predicted_edges": edges}


def run(client, pdf):
    labels = json.loads(Path("evaluation/sensor-labels.json").read_text())
    annotation = json.loads(Path("evaluation/annotations.json").read_text())["sources"][0]
    raw = pdf.read_bytes()
    if hashlib.sha256(raw).hexdigest() not in (annotation["sha256"], *annotation.get("verified_variants", [])):
        raise ValueError("TMP116 revision changed")
    doc, sheet = ingest(client, "tmp116.pdf", raw, public_url=annotation["url"], focus_page=4)
    review(client, doc, sheet)
    board, xml = ingest(client, "sensor.xml", Path("demo/sensor.xml").read_bytes())
    _, image = ingest(client, "sensor.png", Path("demo/sensor.png").read_bytes(), mode="ollama")
    if not image["candidates"]["records"]:
        raise RuntimeError(image["candidates"]["warnings"])
    review(client, board, xml)
    hits = client.get("/api/search", params={"q":"TMP116 V+ supply voltage", "document_id":doc}
                      ).raise_for_status().json()["hits"]
    if not hits:
        raise RuntimeError("No retrieved evidence")
    model = os.environ["RAIL_LENS_OLLAMA_MODEL"]
    results = {"model":model, "pdf":hashlib.sha256(raw).hexdigest(), "retrieved_ordinals":[h["ordinal"] for h in hits],
               "samples":[]}
    for key, data in (("xml", xml), ("vision", image)):
        results[key] = {"sha256":data["source"]["sha256"], **score(labels, data["candidates"]["records"])}
    for mv, temp, expected in labels["samples"]:
        sample = dict(rail="VDD", voltage=mv, unit="mV", ambient_c=temp, label="Evaluation")
        rag = structured_model(model, Verdict,
            "Check TMP116 V+ recommended supply limits using only retrieved evidence. Bounds are inclusive. "
            "Return unknown for missing measurement or unresolved applicability. Do not call tools.",
            {"evidence":[h["body"] for h in hits], "measurement":sample})
        mid = client.post(f"/api/boards/{board}/measurements", json=sample).raise_for_status().json()["ids"][0]
        rows = client.post("/api/verify", json=dict(board_id=board, rail="VDD", measurement_id=mid,
                           question="Check TMP116 V+")).raise_for_status().json()["results"]
        status = next(r["status"] for r in rows if r["label"] == "U9 · TMP116 · V+")
        results["samples"].append(dict(mV=mv, ambient_c=temp, expected=expected, rag=rag.status, tool=status))
    return results
