"""Compile approved records once. All sample work is independent of model and Node availability."""

from collections import deque
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from ..copilot import supply_index


def bounds(record):
    return [
        int(Decimal(record["voltage"][k]) * (1000 if record["unit"] == "V" else 1))
        for k in ("minimum", "maximum")
    ]


def compile_rules(store, board, cfg):
    packets, blockers = supply_index(store, board, cfg.rail, cfg.revision)
    index = {r["id"]: r for r in board["records"]}
    edges = [r for r in board["records"] if r["kind"] == "edge"]
    checks = []
    rail = index[cfg.rail]
    if rail.get("nominal") is not None and rail.get("voltage") and None not in rail["voltage"].values():
        checks.append(
            {
                "ref": cfg.rail,
                "pin": "design",
                "part": None,
                "rows": [
                    {
                        "limits": bounds(rail),
                        "ambient": None,
                        "source": board["source"],
                        "evidence": rail["evidence"],
                        "reviewer": board["reviewer"],
                    }
                ],
            }
        )
    for e in edges:
        if e["source"] != cfg.rail or (cfg.component and cfg.component != e["target"]):
            continue
        part = index[e["target"]]["part"]
        rows = []
        for packet in packets:
            for spec in packet["records"]:
                if (spec["part"], spec["pin"], spec["rating"]) != (part, e["pin"], "recommended"):
                    continue
                if spec["conditions"] not in ("ambient_temperature", "unconditional"):
                    continue
                ambient = spec.get("ambient_c")
                if spec["conditions"] == "ambient_temperature" and not ambient:
                    continue
                rows.append(
                    {
                        "limits": bounds(spec),
                        "ambient": [float(ambient[k]) for k in ("minimum", "maximum")] if ambient else None,
                        "source": packet["source"],
                        "evidence": spec["evidence"],
                        "reviewer": packet["reviewer"],
                        "record_id": spec["id"],
                    }
                )
        checks.append({"ref": e["target"], "pin": e["pin"], "part": part, "rows": rows})
    doc = store.document(cfg.board_id)
    terminals = {
        (t["ref"], t["function"]): t["number"]
        for net in doc["intake"].get("nets", [])
        if net["rail_id"] == cfg.rail
        for t in net["terminals"]
    }
    for check in checks:
        check["number"] = terminals.get((check["ref"], check["pin"]))
    with store.connect() as db:
        links = [
            r["body"]
            for r in db.execute(
                """SELECT body FROM visual_links
          WHERE board_id=%s AND target IS NOT NULL AND body->>'status'='confirmed'
          AND body->>'revision'=%s ORDER BY updated_at DESC LIMIT 24""",
                (cfg.board_id, board["source"]["revision"]),
            )
        ]
    return {
        "links": links,
        "board_revision": board["source"]["revision"],
        "edges": edges,
        "checks": checks,
        "blockers": blockers,
        "version": 1,
        "design_window": any(c["pin"] == "design" for c in checks),
    }


def verify(check, p):
    if p["quality"] != "valid" or p["mv"] is None:
        return "UNKNOWN", None, "missing or unreliable voltage"
    applicable = [
        i
        for i, r in enumerate(check["rows"])
        if r["ambient"] is None or (p["c"] is not None and r["ambient"][0] <= p["c"] <= r["ambient"][1])
    ]
    if not applicable:
        return (
            "UNKNOWN",
            None,
            ("temperature missing or outside conditions" if check["rows"] else "no approved limits"),
        )
    for i in applicable:
        low, high = check["rows"][i]["limits"]
        if low <= p["mv"] <= high:
            return "PASS", i, "within range"
    return "FAIL", applicable[0], "outside recommended window"


class Processor:
    def __init__(self, config, rules, state):
        self.cfg = config
        self.rules = rules
        self.channels = deepcopy(state.get("channels", {}))
        self.window = deque(state.get("window", []), maxlen=64)
        self.total = sum(v for _, v in self.window)
        # The journal stores the source time of the newest valid frame, which is also window[-1].
        self.sampled = datetime.fromisoformat(state["latest_time"]) if state.get("latest_time") else None
        self.minimum = deque()
        self.maximum = deque()
        for seq, v in self.window:
            self.push(seq, v)

    def push(self, seq, v):
        for q, sign in ((self.minimum, 1), (self.maximum, -1)):
            while q and sign * q[-1][1] >= sign * v:
                q.pop()
            q.append((seq, v))

    def process(self, p, cursor):
        flags = p["flags"] = []
        v = p["mv"]
        if p["quality"] == "valid" and v is not None:
            sampled = datetime.fromisoformat(p["time"])
            if self.window:
                # Sequence numbers count frames. Only source timestamps measure elapsed time.
                elapsed = (sampled - self.sampled).total_seconds() if self.sampled else 0
                if elapsed > 0:
                    p["slope_mv_s"] = round((v - self.window[-1][1]) / elapsed, 3)
                    if abs(p["slope_mv_s"]) > 500:
                        flags.append("fast change")
                if abs(v - self.total / len(self.window)) >= 500:
                    flags.append("spike")
            if len(self.window) == self.window.maxlen:
                seq, old = self.window.popleft()
                self.total -= old
                for q in (self.minimum, self.maximum):
                    if q[0][0] == seq:
                        q.popleft()
            self.window.append((p["seq"], v))
            self.sampled = sampled
            self.total += v
            self.push(p["seq"], v)
        decisions = []
        events = []
        for k, check in enumerate(self.rules["checks"]):
            status, i, reason = verify(check, p)
            decisions.append([status, i])
            limits = check["rows"][i]["limits"] if i is not None else None
            if limits and ("limits" not in p or status == "FAIL"):
                p["limits"] = limits
            channel = self.channels.setdefault(str(k), {"bad": 0, "good": 0})
            active = channel.get("active")
            if status == "FAIL":
                if not channel["bad"]:
                    flags.append("crossing")
                    channel.update(first=p["seq"], start=p["time"], cursor=cursor, low=v, high=v)
                channel.update(
                    good=0, bad=channel["bad"] + 1, low=min(channel["low"], v), high=max(channel["high"], v)
                )
                if channel["bad"] == self.cfg.debounce:
                    flags.append("sustained")
                if not active and (channel["bad"] >= self.cfg.debounce or "spike" in flags):
                    active = channel["active"] = {
                        "id": str(uuid4()),
                        "status": "OPEN",
                        "rail": self.cfg.rail,
                        "component": check["ref"],
                        "pin": check["pin"],
                        "rule": k,
                        "row": i,
                        "rule_version": 1,
                        "start": channel["start"],
                        "first": channel["first"],
                        "cursor": channel["cursor"],
                        "severity": "critical" if "spike" in flags else "warning",
                        "min_mv": channel["low"],
                        "max_mv": channel["high"],
                        "verification": status,
                        "quality": p["quality"],
                        "spec": check["rows"][i],
                    }
                    active.update(last=p["seq"], last_time=p["time"])
                    events.append(("incident", active.copy()))
                elif active:
                    escalate = active["severity"] != "critical" and "spike" in flags
                    active.update(
                        last=p["seq"],
                        last_time=p["time"],
                        min_mv=min(active["min_mv"], v),
                        max_mv=max(active["max_mv"], v),
                    )
                    if escalate:
                        active["severity"] = "critical"
                        events.append(("incident", active.copy()))
            else:
                channel["bad"] = 0
                safe = (
                    limits and limits[0] + self.cfg.hysteresis_mv <= v <= limits[1] - self.cfg.hysteresis_mv
                )
                channel["good"] = channel["good"] + 1 if safe else 0
                if active and channel["good"] >= self.cfg.debounce:
                    events.append(
                        (
                            "incident",
                            dict(active, status="RECOVERED", recovered=p["time"], recovery_seq=p["seq"]),
                        )
                    )
                    channel.pop("active")
                    flags.append("recovered")
            if status == "UNKNOWN" and reason not in flags:
                flags.append(reason)
        p["checks"] = decisions
        states = {d[0] for d in decisions}
        p["status"] = "FAIL" if "FAIL" in states else "PASS" if states == {"PASS"} else "UNKNOWN"
        return events

    def snapshot(self):
        stats = {}
        if self.window:
            stats = {
                "min_mv": self.minimum[0][1],
                "max_mv": self.maximum[0][1],
                "mean_mv": self.total / len(self.window),
            }
        return {"channels": self.channels, "window": list(self.window), "statistics": stats}
