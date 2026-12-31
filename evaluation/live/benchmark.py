"""Versioned synthetic truth, measured through shared ASGI app and a fresh PostgreSQL schema."""

import argparse
import json
import platform
import resource
from datetime import timedelta
from hashlib import sha256
from math import ceil
from pathlib import Path
from time import perf_counter, sleep

from backend.workbench.live.contracts import Config, now
from backend.workbench.live.rules import Processor
from evaluation.live.soak import board
from evaluation.v3.paired import database


def quantiles(xs):
    vals = sorted(xs)
    return {f"p{k}": round(vals[ceil(len(vals) * k / 100) - 1], 4) for k in (50, 95, 99)}


def session(c, b, rate=20, mode="offline"):
    cfg = {
        "board_id": b,
        "rail": "VDD",
        "revision": "DEMO-A",
        "source": "manual",
        "source_id": "synthetic-benchmark",
        "rate": rate,
        "mode": mode,
    }
    s = c.post("/api/sessions", json=cfg).raise_for_status().json()
    path = "/api/sessions/" + s["id"]
    c.post(path + "/start").raise_for_status()
    return path, s


def throughput(c, b, rate, seconds):
    path, s = session(c, b, rate)
    c.post(path + "/decision", json={"action": "auto_off"}).raise_for_status()
    batch = rate // 10
    received = 0
    delays = []
    with c.websocket_connect("ws://localhost/ws/sessions/" + s["id"]) as ws:
        start = perf_counter()
        for step in range(seconds * 10):
            sleep(max(0, start + step / 10 - perf_counter()))
            t = perf_counter()
            stamp = now().isoformat()
            frames = [
                {"seq": i + 1, "timestamp": stamp, "voltage": 2, "current": 0.1, "temperature": 25}
                for i in range(step * batch, (step + 1) * batch)
            ]
            result = c.post(path + "/measurements", json=frames).raise_for_status().json()
            assert result["accepted"] == batch
            while True:
                event = ws.receive_json()
                if event.get("kind") == "samples":
                    break
            delays.append((perf_counter() - t) * 1000)
            for row in event["data"]["rows"]:
                received += 1
                assert row["seq"] == received and row["status"] == "PASS"
        sleep(max(0, start + seconds - perf_counter()))
        elapsed = perf_counter() - start
    state = c.post(path + "/stop").raise_for_status().json()["state"]
    assert state["count"] == received
    return {
        "target_fps": rate,
        "batch": batch,
        "batches": len(delays),
        "received": received,
        "seconds": round(elapsed, 4),
        "frames_per_second": round(received / elapsed, 2),
        "gaps": state["gaps"],
        "duplicates": state["duplicates"],
        "post_to_ws_ms": quantiles(delays),
    }


def truth(c, b, mode):
    path, s = session(c, b, mode=mode)
    proc = Processor(Config(**s["config"]), s["rules"], {})
    # Independent labels for the DEMO-A TMP116 transcription.
    cases = [
        (2000, 25, "PASS"),
        (1900, 25, "PASS"),
        (5500, 25, "PASS"),
        (5501, 25, "FAIL"),
        (2000, None, "UNKNOWN"),
        (None, 25, "UNKNOWN"),
        (2000, 25, "PASS"),
        (2000, 25, "PASS"),
        (1899, 25, "FAIL"),
        (1800, 25, "FAIL"),
        (1800, 25, "FAIL"),
        (2000, 25, "PASS"),
        (2000, 25, "PASS"),
    ]
    tp = fp = tn = fn = correct = 0
    times = []
    events = []
    origin = now()
    for i, (mv, temp, label) in enumerate(cases * 1000, 1):
        row = {
            "seq": i,
            "time": (origin + timedelta(seconds=i / 20)).isoformat(),
            "mv": mv,
            "c": temp,
            "quality": "valid" if mv else "missing",
        }
        start = perf_counter()
        events += proc.process(row, i)
        times.append(1000 * (perf_counter() - start))
        pos = row["status"] == "FAIL"
        bad = label == "FAIL"
        tp += pos and bad
        fp += pos and not bad
        tn += not pos and not bad
        fn += not pos and bad
        correct += label == row["status"]
    frames = [{"seq": i, "timestamp": now().isoformat(), "voltage": 1.8, "temperature": 25} for i in (1, 2)]
    c.post(path + "/measurements", json=frames).raise_for_status()
    deadline = perf_counter() + 65
    while True:
        results = c.get(path + "/measurements?only=investigation").json()
        if results and results[-1]["data"]["status"] == "completed":
            break
        if perf_counter() > deadline:
            raise TimeoutError("Investigation failed")
        sleep(0.1)
    answer = results[-1]["data"]
    calls = answer["trace"]
    return {
        "rule_ms": quantiles(times),
        "samples": len(times),
        "accuracy": correct / len(times),
        "precision": tp / (tp + fp),
        "recall": tp / (tp + fn),
        "f1": 2 * tp / (2 * tp + fp + fn),
        "fpr": fp / (tn + fp),
        "fnr": fn / (tp + fn),
        "first_cycle_transitions": [
            [e["status"], e.get("recovery_seq", e["last"])] for _, e in events if e["last"] <= 13
        ],
        "tools": [x["tool"] for x in calls],
        "provider": answer["provider"],
        "guidance": calls[-1] if mode == "ollama" else None,
        "u9": answer["potentially_affected_nodes"] == ["U9"],
        "citation": any(
            r["revision"] == "DEMO-A" and r.get("page") == 1 for r in answer["supporting_evidence"]
        ),
        "hits": len(next(x["output"] for x in calls if x["tool"] == "retrieve_datasheet")),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="store_true")
    args = parser.parse_args()
    with database() as client:
        bid = board(client)
        result = {
            "version": 1,
            "system": platform.platform(),
            "python": platform.python_version(),
            "hashes": {
                p: sha256(Path(p).read_bytes()).hexdigest()
                for p in ["demo/sensor.xml", "demo/reference.png"]
            },
            "loads": []
            if args.model
            else [throughput(client, bid, r, d) for r, d in [(1000, 20), (10000, 5)]],
            "checks": truth(client, bid, "ollama" if args.model else "offline"),
            "maxrss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        }
        print(json.dumps(result, indent=2))
