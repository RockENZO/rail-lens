"""Score a small labeled corpus on real PostgreSQL. Requires the original PDF files."""

import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from backend.workbench.api import DEFAULT_DSN, create_workbench

ROOT = Path(__file__).resolve().parents[1]


def compare(expected, predicted):
    expected, predicted = Counter(map(tuple, expected)), Counter(map(tuple, predicted))
    return {"matched": sum((expected & predicted).values()), "expected": sum(expected.values()),
            "predicted": sum(predicted.values())}


def spec_key(row):
    scale = 1000 if row["unit"] == "V" else 1
    voltage = row["voltage"]
    range_mv = [Decimal(voltage[key]) * scale if voltage[key] is not None else None
                for key in ("minimum", "maximum")]
    ambient = row["ambient_c"] or {}
    return [row["part"], row["pin"], *range_mv,
            *(Decimal(ambient[key]) if ambient.get(key) is not None else None
              for key in ("minimum", "maximum")), row["conditions"]]


def wait(client, id):
    deadline = monotonic() + 240
    while monotonic() < deadline:
        data = client.get("/api/documents/" + id).raise_for_status().json()
        if data["status"] == "ready":
            return data["intake"]
        if data["status"] == "failed":
            raise RuntimeError(data["error"])
        sleep(.4)
    raise TimeoutError("Intake did not finish within four minutes.")


def ingest(client, filename, raw, **params):
    id = client.post("/api/documents", files={"file": (filename, raw)}, data=params).raise_for_status().json()["id"]
    return id, wait(client, id)


def review(client, id, intake):
    response = client.post(f"/api/documents/{id}/review", json={
        "reviewer": "Evaluation fixture", "revision": intake["source"]["revision"],
        "records": intake["candidates"]["records"],
    })
    response.raise_for_status()


def score_diagram(expected, records):
    nodes = {row["id"]: row for row in records if row["kind"] in ("rail", "component")}
    components = [row for row in nodes.values() if row["kind"] == "component"]
    edges = [row for row in records if row["kind"] == "edge"]
    def evidenced(row):
        if not row or row["label"] not in expected["centres"] or row["evidence"]["page"] != 1:
            return False
        box = row["evidence"]["region"]
        x, y = expected["centres"][row["label"]]
        return bool(box and box["left"] <= x <= box["right"] and box["top"] <= y <= box["bottom"])
    return {
        "components": compare(expected["components"], [(row["label"], row["part"]) for row in components]),
        "pins": compare(expected["pins"], [(row["label"], pin) for row in components for pin in row["pins"]]),
        "edges": compare(expected["edges"], [
            (nodes.get(row["source"], {}).get("label"), nodes.get(row["target"], {}).get("label"), row["pin"])
            for row in edges
        ]),
        "node_evidence": {"matched": sum(evidenced(row) for row in nodes.values()), "expected": 4,
                          "predicted": len(nodes)},
    }


def run_corpus(client, directory, mode):
    annotation = json.loads((ROOT / "evaluation/annotations.json").read_text())
    result = {"mode": mode, "specifications": {}}
    source_ids = {}
    for source in annotation["sources"]:
        raw = (directory / source["name"]).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest not in (source["sha256"], *source.get("verified_variants", [])):
            raise ValueError(f'{source["name"]} changed. Re-annotate the new source before scoring.')
        id, intake = ingest(client, source["name"], raw, public_url=source["url"], focus_page=source["page"])
        records = [row for row in intake["candidates"]["records"] if row["kind"] == "spec"]
        expected_regions = {tuple(row): point for row, point in zip(source["specs"], source["points"], strict=True)}
        region_hits = 0
        for row in records:
            point = expected_regions.get(tuple(spec_key(row)))
            box = row["evidence"]["region"]
            if point and box and row["evidence"]["page"] == source["page"]:
                x, y = point
                region_hits += box["left"] <= x <= box["right"] and box["top"] <= y <= box["bottom"]
        result["specifications"][source["name"]] = {
            **compare(source["specs"], [spec_key(row) for row in records]),
            "sha256": digest, "region_hits": region_hits,
            "page_cited": sum(row["evidence"]["page"] == source["page"] and row["evidence"]["region"] is not None
                              for row in records),
            "revision_matches": intake["source"]["revision"] == source["revision"],
        }
        if source["name"] != "tps7a20.pdf":
            review(client, id, intake)
            source_ids[source["name"]] = id
    result["retrieval"] = []
    id, intake = ingest(client, "board.png", (ROOT / "demo/board.png").read_bytes(), revision="evaluation-1")
    result["diagram_fixture"] = score_diagram(annotation["diagram"], intake["candidates"]["records"])
    # The offline candidates are frozen labels for this original image; scores here test plumbing.
    review(client, id, intake)
    for sample in annotation["queries"]:
        response = client.get("/api/search", params={"q": sample["text"]}).raise_for_status().json()
        hits = response["hits"]
        rank = next((i for i, row in enumerate(hits, 1)
                     if row["document_id"] == source_ids[sample["source"]] and row["page"] == sample["page"]), None)
        result["retrieval"].append({"query": sample["text"], "first_relevant_rank": rank, "k": len(hits)})
    csv = ROOT / "demo/measurements.csv"
    client.post(f"/api/boards/{id}/measurements/import",
                files={"file": (csv.name, csv.read_bytes())}).raise_for_status()
    measures = {row["sample_label"]: row["id"]
                for row in client.get(f"/api/boards/{id}/measurements").raise_for_status().json()}
    if mode == "ollama":
        live_id, live = ingest(client, "board.png", (ROOT / "demo/board.png").read_bytes(),
                               revision="live-diagram-1", mode="ollama")
        result["diagram_live"] = score_diagram(annotation["diagram"], live["candidates"]["records"])
        result["diagram_live"]["warnings"] = live["candidates"]["warnings"]
        result["diagram_live"]["topology_fields"] = [
            {key: value for key, value in item.items()
             if key in {"id", "kind", "label", "part", "pins", "source", "target", "pin", "uncertainties"}}
            for item in live["candidates"]["records"]
        ]
        # Evaluate retrieval after correction against the original labels. Score extraction before correction.
        review(client, live_id, {**live, "candidates": intake["candidates"]})
        search = client.get("/api/search", params={"q": "TMP116 sensor", "mode": "ollama",
                                                    "document_id": live_id}).raise_for_status().json()
        result["live_embedding_search"] = {
            "provider": search["embedding"], "warning": search["warning"],
            "hits": len(search["hits"]), "relevant_page": any(hit["page"] == 1 for hit in search["hits"]),
        }
    result["questions"] = []
    for sample in annotation["questions"]:
        request = {"board_id": id, "rail": "VDD", "measurement_id": measures[sample["sample"]], "mode": mode,
                   "question": sample["question"]}
        report = client.post("/api/ask", json=request).raise_for_status().json()
        verify = next((step for step in report["trace"] if step["tool"] == "verify_voltage"), None)
        verification_output = (verify or {}).get("output") or {}
        observed = next((finding["status"] for finding in verification_output.get("results", [])
                         if "TMP116 · V+" in finding["label"]), None)
        cited = any((line.get("citation") or {}).get("page") == 4 and
                    (line.get("citation") or {}).get("document_id") == source_ids["tmp116.pdf"] for line in report["answer"])
        result["questions"].append({
            "sample": sample["sample"], "expected": sample["expected"], "observed": observed,
            "tool_names": [step["tool"] for step in report["trace"]],
            "tool_selection_matches": {"verify_voltage", "trace_downstream", "generate_review_report"}.issubset(
                {step["tool"] for step in report["trace"]}
            ),
            "tool_arguments_match": bool(verify and all(verify["arguments"][key] == request[key]
                                                       for key in ("board_id", "rail", "measurement_id"))),
            "grounded_answer_matches": any(f'TMP116 · V+: {sample["expected"].upper()}' in line["text"]
                                           for line in report["answer"]),
            "cites_expected_source": cited, "model_path": report["mode"], "warnings": report["warnings"],
        })
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("documents", type=Path)
    cli.add_argument("--mode", choices=["offline", "ollama"], default="offline")
    cli.add_argument("--sensor", action="store_true", help="Run paired live sensor comparison")
    args = cli.parse_args()
    dsn = os.environ.get("RAIL_LENS_DATABASE_URL", DEFAULT_DSN)
    schema = "rail_eval_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            with TestClient(create_workbench(make_conninfo(dsn, options=f"-csearch_path={schema},public")),
                            base_url="http://localhost") as client:
                if args.sensor:
                    from scripts.evaluate_sensor import run
                    result = run(client, args.documents / "tmp116.pdf")
                else:
                    result = run_corpus(client, args.documents, args.mode)
            print(json.dumps(result, indent=2))
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


if __name__ == "__main__":
    main()
