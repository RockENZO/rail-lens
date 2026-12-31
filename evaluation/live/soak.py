"""Wall-clock acquisition soak with a real PostgreSQL journal and WebSocket consumer."""

import json
import platform
import resource
import sys
import time
from pathlib import Path

from evaluation.v3.paired import database
from scripts.evaluate_workbench import ingest, review


def board(c):
    bid, xml = ingest(c, "sensor.xml", Path("demo/sensor.xml").read_bytes())
    review(c, bid, xml)
    sid, sheet = ingest(
        c,
        "reference.png",
        Path("demo/reference.png").read_bytes(),
        revision="DEMO-A",
        public_url="https://www.ti.com/lit/ds/symlink/tmp116.pdf",
    )
    review(c, sid, sheet)
    return bid


def run(c, seconds, rate):
    session = (
        c.post(
            "/api/sessions", json={"board_id": board(c), "rail": "VDD", "revision": "DEMO-A", "rate": rate}
        )
        .raise_for_status()
        .json()
    )
    path = "/api/sessions/" + session["id"]
    expected = 1
    checkpoints = []
    with c.websocket_connect("ws://localhost/ws/sessions/" + session["id"]) as ws:
        start = time.monotonic()
        c.post(path + "/start").raise_for_status()
        while time.monotonic() - start < seconds:
            e = ws.receive_json()
            if e.get("kind") != "samples":
                continue
            for p in e["data"]["rows"]:
                assert p["seq"] == expected and p["status"] == "PASS"
                expected += 1
            elapsed = time.monotonic() - start
            if elapsed >= 60 * len(checkpoints):
                checkpoints.append([round(elapsed, 2), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss])
                print(checkpoints[-1], flush=True)
        c.post(path + "/stop").raise_for_status()
        return {
            "seconds": elapsed,
            "rate": rate,
            "frames_received": expected - 1,
            "platform": platform.platform(),
            "peak_rss_by_minute": checkpoints,
            "server": c.get(path).json()["state"]["count"],
        }


if __name__ == "__main__":
    with database() as client:
        result = run(client, int(sys.argv[1]), int(sys.argv[2]))
        print(json.dumps(result), flush=True)
        if result["seconds"] >= 1800:
            Path("evaluation/live/soak.json").write_text(json.dumps(result, indent=2) + "\n")
