"""Read-only tools a local model may call. Arguments are untrusted until validated here."""

import json
from collections import defaultdict, deque
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from ...schemas import Identifier, Model


class Statistics(Model):
    tool: Literal["measurement_statistics"]
    seconds: int = Field(ge=1, le=120)


class Windows(Model):
    tool: Literal["compare_windows"]
    seconds: int = Field(ge=1, le=120)


class Specs(Model):
    tool: Literal["component_specs"]
    component: Identifier


class Trace(Model):
    tool: Literal["trace_power"]
    node: Identifier
    direction: Literal["upstream", "downstream"]


class Evidence(Model):
    tool: Literal["datasheet_evidence"]
    component: Identifier
    query: str = Field(min_length=1, max_length=120, pattern=r"\S")


class Timeline(Model):
    tool: Literal["event_timeline"]
    kind: Literal["incident", "review", "control", "gap", "instruction"]


class Sessions(Model):
    tool: Literal["compare_sessions"]


class Finish(Model):
    tool: Literal["finish"]


CALL = TypeAdapter(
    Annotated[
        Statistics | Windows | Specs | Trace | Evidence | Timeline | Sessions | Finish,
        Field(discriminator="tool"),
    ]
)
KINDS = [Statistics, Windows, Specs, Trace, Evidence, Timeline, Sessions, Finish]
GUIDE = {
    "measurement_statistics": "voltage minimum, maximum and failures over the last seconds",
    "compare_windows": "first and second half of the last seconds, and whether temperature rose before the drop",
    "component_specs": "approved voltage limits of one monitored component",
    "trace_power": "reviewed supply paths upstream or downstream of one node",
    "datasheet_evidence": "approved datasheet passages about one monitored component",
    "event_timeline": "recorded incidents, reviews, controls, gaps or instructions",
    "compare_sessions": "previous successful run of the same test",
    "finish": "stop when the results already answer the question",
}


def catalog(results):
    """Function definitions for a provider with native tool calling. A used tool without arguments is spent."""
    spent = {r["tool"] for r in results if not r["error"] and not r["arguments"]}
    found = []
    for kind in KINDS:
        schema = kind.model_json_schema()
        name = schema["properties"].pop("tool")["const"]
        if name not in spent:
            found.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": GUIDE[name],
                        "parameters": {
                            "type": "object",
                            "properties": schema["properties"],
                            "required": [k for k in schema["required"] if k != "tool"],
                        },
                    },
                }
            )
    return found


def scope(s):
    """Names the model may use. Everything else is refused."""
    edges = s.rules["edges"]
    return {
        "components": sorted({c["ref"] for c in s.rules["checks"] if c["part"]}),
        "nodes": sorted({s.config.rail, *(e["source"] for e in edges), *(e["target"] for e in edges)}),
    }


class Refused(ValueError):
    """Fixed text that is safe to record and show the model."""


class Repeated(Refused):
    pass


def validate(raw, names, used):
    """Return a call and its identity, or raise Refused."""
    try:
        call = CALL.validate_json(raw) if isinstance(raw, str | bytes) else CALL.validate_python(raw)
    except ValueError as exc:
        raise Refused("Unknown tool or invalid arguments") from exc
    if getattr(call, "component", None) not in (None, *names["components"]):
        raise Refused("Component is not a monitored load")
    if getattr(call, "node", None) not in (None, *names["nodes"]):
        raise Refused("Node is not in the reviewed topology")
    key = json.dumps(call.model_dump(exclude={"query"}), sort_keys=True)
    if key in used:
        raise Repeated("Already called with these arguments")
    return call, key


def graph(edges, root):
    def walk(reverse):
        adj = defaultdict(list)
        for edge in edges:
            a, b = edge["source"], edge["target"]
            if reverse:
                a, b = b, a
            adj[a].append(b)
        queue = deque([root])
        seen = {root}
        found = []
        while queue:
            for target in adj[queue.popleft()]:
                if target not in seen:
                    queue.append(target)
                    seen.add(target)
                    found.append(target)
        return found

    return {"upstream": walk(True), "downstream": walk(False)}


def summarize(rows):
    good = [p for p in rows if p["quality"] == "valid" and p["mv"] is not None]
    return {
        "count": len(rows),
        "valid": len(good),
        "min_mv": min((p["mv"] for p in good), default=None),
        "max_mv": max((p["mv"] for p in good), default=None),
        "fail": sum(p["status"] == "FAIL" for p in rows),
        "unknown": sum(p["status"] == "UNKNOWN" for p in rows),
        "latest": rows[-1] if rows else None,
    }


def compare(rows):
    good = [p for p in rows if p["quality"] == "valid"]
    first = next((p for p in good if p["c"] is not None), None)
    rise = (
        next((p for p in good if p["c"] is not None and p["c"] >= first["c"] + 1), None) if first else None
    )
    drop = next(
        (p for p in good if p["status"] == "FAIL" and p.get("limits") and p["mv"] < p["limits"][0]), None
    )
    return {
        "first_half": summarize(rows[: len(rows) // 2]),
        "second_half": summarize(rows[len(rows) // 2 :]),
        "rise_at": rise and rise["time"],
        "drop_at": drop and drop["time"],
        "rise_before_drop": rise["seq"] < drop["seq"] if rise and drop else None,
    }


def history(s, through, seconds, halt):
    """Page backwards from a committed cursor, bounding both time and resident measurements.

    Live windows follow receipt time because a faulty source clock must not move the window. Valid
    timestamps are checked on arrival and never go backwards, so they also bound rows within a batch
    and are the only clock for recorded CSV. Other timestamps never select or exclude evidence.
    """
    rows = []
    newest = first = last = None
    pointer = through
    while pointer:
        halt()
        page = s.hub.db.events(s.id, 0, 20, True, ["samples"], pointer)
        if not page:
            break
        for e in page:
            pointer = e["cursor"] - 1
            received = datetime.fromisoformat(e["received"])
            last = last or received
            if s.config.source != "csv" and (last - received).total_seconds() > seconds:
                return rows[::-1], (first, last), False
            for p in reversed(e["data"]["rows"]):
                if p["quality"] == "valid":
                    stamp = datetime.fromisoformat(p["time"])
                    newest = newest or stamp
                    if (newest - stamp).total_seconds() > seconds:
                        return rows[::-1], (first, last), False
                if len(rows) >= 20000:
                    return rows[::-1], (first, last), True
                rows.append(p)
                first = received
    return rows[::-1], (first, last), False


def interval(rows, receipt):
    """Prefer trusted source times. Fall back to receipt time when no frame in the window has one."""
    good = [p["time"] for p in rows if p["quality"] == "valid"]
    if good:
        return {"start": good[0], "end": good[-1], "clock": "source"}
    if rows:
        return {"start": receipt[0].isoformat(), "end": receipt[1].isoformat(), "clock": "receipt"}
    return {"start": None, "end": None, "clock": None}


def previous_run(s):
    cfg = s.config
    with s.hub.store.connect() as conn:
        return conn.execute(
            """SELECT id::text,state->'totals' AS totals FROM live_sessions
            WHERE board_id=%s AND config->>'rail'=%s AND rules=%s
            AND config->>'source'= %s AND (state->>'gaps')::bigint=0
            AND created<(SELECT created FROM live_sessions WHERE id=%s)
            AND state->>'status'='stopped' AND (state->'totals'->>'PASS')::bigint>0
            AND (state->'totals'->>'FAIL')::bigint=0 AND (state->'totals'->>'UNKNOWN')::bigint=0
            ORDER BY created DESC LIMIT 1""",
            (cfg.board_id, cfg.rail, json.dumps(s.rules), cfg.source, s.id),
        ).fetchone()


def execute(s, call, through, halt):
    """Run one validated call at a fixed committed cursor."""
    if isinstance(call, Statistics | Windows):
        rows, receipt, truncated = history(s, through, call.seconds, halt)
        body = summarize(rows) if isinstance(call, Statistics) else compare(rows)
        return {**body, "window": interval(rows, receipt), "truncated": truncated}
    if isinstance(call, Specs):
        return [
            {
                "pin": check["pin"],
                "limits": row["limits"],
                "ambient": row["ambient"],
                "document_id": row["source"]["id"],
                "revision": row["source"]["revision"],
                "page": row["evidence"]["page"],
            }
            for check in s.rules["checks"]
            if check["ref"] == call.component
            for row in check["rows"]
        ]
    if isinstance(call, Trace):
        return graph(s.rules["edges"], call.node)[call.direction]
    if isinstance(call, Evidence):
        found = []
        for source in {
            (row["source"]["id"], row["source"]["revision"])
            for check in s.rules["checks"]
            if check["ref"] == call.component
            for row in check["rows"]
        }:
            halt()
            hits = s.hub.store.search(call.query, s.config.mode, source[1], source[0], size=2, timeout=2)
            found.extend(hits["hits"])
        return found
    if isinstance(call, Timeline):
        return [
            {
                "cursor": e["cursor"],
                "time": e["received"],
                "summary": next(
                    (
                        str(e["data"][k])
                        for k in ("status", "action", "reason", "question")
                        if e["data"].get(k)
                    ),
                    f"{e['data'].get('missing', 0)} missing, {e['data'].get('duplicates', 0)} duplicate",
                ),
            }
            for e in s.hub.db.events(s.id, 0, 20, True, [call.kind], through)
        ]
    return previous_run(s)


def order_text(comparison):
    order = comparison["rise_before_drop"]
    if order is None:
        text = "The window lacks a paired 1 °C rise and undervoltage."
    elif order:
        text = "A 1 °C rise preceded undervoltage."
    else:
        text = "A 1 °C rise did not precede undervoltage."
    return text + " Timing alone cannot establish causation."


def halves_text(comparison):
    a, b = comparison["first_half"], comparison["second_half"]
    return (
        f"Failed frames in the two halves of the sample window were {a['fail']} of {a['count']} "
        f"and {b['fail']} of {b['count']}."
    )


def previous_text(prior):
    return (
        f"Previous successful run {prior['id']} had {prior['totals']['PASS']} passing frames."
        if prior
        else "No earlier successful run with matching board, source and rules was found."
    )


def paths_text(side, nodes, root=None):
    origin = f" from {root}" if root else ""
    return f"Reviewed {side} paths{origin} reach {', '.join(nodes) or 'no recorded nodes'}."


def render(call, output, rail):
    """Fixed sentences over tool output. The model never writes a measurement or a citation."""
    if isinstance(call, Statistics):
        if not output["valid"]:
            return f"No valid {rail} readings in the last {call.seconds} s."
        return (
            f"In the last {call.seconds} s {rail} read {output['min_mv']}–{output['max_mv']} mV, "
            f"with {output['fail']} failed and {output['unknown']} unknown of {output['count']} frames."
        )
    if isinstance(call, Windows):
        return f"Last {call.seconds} s. {halves_text(output)} {order_text(output)}"
    if isinstance(call, Specs):
        if not output:
            return f"No approved limits are recorded for {call.component}."
        return " ".join(
            f"{call.component} {r['pin']} is approved for {r['limits'][0]}–{r['limits'][1]} mV "
            f"({r['revision']} p.{r['page']})."
            for r in output
        )
    if isinstance(call, Trace):
        return (
            paths_text(call.direction, output, call.node)
            + " Dependency alone does not establish a failure."
        )
    if isinstance(call, Evidence):
        pages = sorted({(hit["revision"], hit["page"]) for hit in output})
        where = ", ".join(f"{revision} p.{page}" for revision, page in pages) or "no approved source"
        return f"Retrieved {len(output)} passages for {call.component} from {where}."
    if isinstance(call, Timeline):
        if not output:
            return f"No {call.kind} events were recorded up to this point."
        return f"Latest {call.kind} event is #{output[0]['cursor']}, {output[0]['summary']}."
    return previous_text(output)


def digest(output):
    """What the model sees of a result. Document text is withheld because it is untrusted."""
    if isinstance(output, list):
        return [
            {
                k: v
                for k, v in item.items()
                if k in ("pin", "limits", "revision", "page", "cursor", "summary")
            }
            if isinstance(item, dict)
            else item
            for item in output[:6]
        ]
    if isinstance(output, dict):
        return {k: digest(v) for k, v in output.items() if k not in ("latest", "window")}
    return output
