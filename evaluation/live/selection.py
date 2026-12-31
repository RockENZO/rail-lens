"""Tool choice of a real local model through the full investigation path. Not a unit test."""

import argparse
import json
import os
import platform
from pathlib import Path
from time import monotonic, sleep

from backend.workbench.live.contracts import now
from evaluation.live.soak import board
from evaluation.v3.paired import database

LABELS = Path(__file__).with_name("selection-labels.json")


def ask(c, path, question):
    version = c.post(path + "/ask", json={"question": question}).raise_for_status().json()["version"]
    end = monotonic() + 240
    while monotonic() < end:
        job = c.get(path + "/measurements?only=investigation&latest=true").json()[-1]["data"]
        if job["version"] == version and job["status"] != "running":
            return job
        sleep(0.1)
    raise TimeoutError(question)


def run(c, split):
    cfg = {"board_id": board(c), "rail": "VDD", "revision": "DEMO-A", "source": "manual", "mode": "ollama"}
    path = "/api/sessions/" + c.post("/api/sessions", json=cfg).raise_for_status().json()["id"]
    c.post(path + "/start").raise_for_status()
    c.post(path + "/decision", json={"action": "auto_off"}).raise_for_status()
    frames = [
        {
            "seq": i,
            "timestamp": now().isoformat(),
            "voltage": 2 if i < 5 else 1.8,
            "temperature": 25,
        }
        for i in range(1, 9)
    ]
    c.post(path + "/measurements", json=frames).raise_for_status()
    rows = []
    for item in json.loads(LABELS.read_text())[split]:
        job = ask(c, path, item["question"])
        assert job["status"] == "completed" and job["provider"].startswith("local model"), job
        chosen = [t for t in job["trace"] if t.get("selected_by")]
        used = [t["tool"] for t in chosen if not t["error"] and t["tool"] != "finish"]
        rows.append(
            {
                **item,
                "calls": [[t["tool"], t["arguments"], t["error"], t["duration_ms"]] for t in chosen],
                "first_correct": bool(used) and used[0] in item["expected"],
                "any_correct": any(t in item["expected"] for t in used),
            }
        )
        print(rows[-1]["first_correct"], item["question"], used, flush=True)
    calls = [call for row in rows for call in row["calls"]]
    return {
        "split": split,
        "questions": len(rows),
        "first_correct": sum(r["first_correct"] for r in rows),
        "any_correct": sum(r["any_correct"] for r in rows),
        "calls": len(calls),
        "refused": sum(bool(call[2]) for call in calls),
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["development", "heldout"])
    args = parser.parse_args()
    with database() as client:
        result = {
            "version": 1,
            "model": os.environ["RAIL_LENS_CHAT_MODEL"],
            "system": platform.platform(),
            "cpus": os.cpu_count(),
            **run(client, args.split),
        }
    Path(__file__).with_name(f"selection-{args.split}.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}))
