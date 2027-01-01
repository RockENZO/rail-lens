"""Fixed-cursor exports. Bound server memory independently of session length."""

import json
from html import escape

from fastapi.responses import StreamingResponse


def timeline(db, sid, end):
    with db.store.connect() as connection, connection.cursor(name="report") as cursor:
        cursor.execute(
            "SELECT body FROM live_events WHERE session_id=%s AND cursor<=%s ORDER BY cursor", (sid, end)
        )
        cursor.itersize = 8
        for row in cursor:
            yield row["body"]


def encoded(snapshot, events):
    yield '{"schema_version":1,"session":' + json.dumps(snapshot) + ',"timeline":['
    for i, event in enumerate(events):
        yield ("," if i else "") + json.dumps(event)
    yield "]}"


def details(item):
    return (
        "<details><summary>Evidence and metadata</summary><pre>"
        + escape(json.dumps(item, indent=2))
        + "</pre></details>"
    )


def waveform(window):
    if not window:
        return ""
    values = [v for _, v in window]
    low, high = min(values), max(values)
    points = " ".join(
        f"{i * 600 / max(1, len(values) - 1):.2f},{90 - (v - low) * 80 / max(1, high - low):.2f}"
        for i, v in enumerate(values)
    )
    return f'''<h2>Last {len(values)} valid readings · {low}–{high} mV</h2>
        <svg viewBox="0 0 600 100" width="100%" role="img" aria-label="Voltage by valid sample index">
        <polyline points="{points}" stroke="#087869" fill="none" stroke-width="2"/></svg>'''


def statements(title, notes):
    if not notes:
        return ""
    items = "".join(f"<li>{escape(n['text'])}</li>" for n in notes)
    return f"<p>{title} · stated by a person, not measured</p><ul>{items}</ul>"


def human(s, events):
    state = s["state"]
    cfg = s["config"]
    yield """<!doctype html><meta charset="utf-8"><title>Rail Lens investigation</title>
    <style>body{max-width:920px;margin:3em auto;font:16px/1.5 system-ui;color:#16273a}
    article{padding:12px 0;border-top:1px solid #abc}pre{white-space:pre-wrap;overflow-wrap:anywhere}
    summary{cursor:pointer;color:#225687}h2{font-size:18px}</style>
    <h1>Rail Lens · Investigation report</h1>"""
    yield f"""<h2>{escape(cfg["source"].upper())} · {escape(cfg["rail"])} · board {escape(s["rules"]["board_revision"])}</h2>
        <p>Session {s["id"]} through event {state["cursor"]}. Missing sequences {state["gaps"]}.
        Duplicate or late sequences {state["duplicates"]}.</p>"""
    yield " · ".join(f"{key} {value}" for key, value in state.get("totals", {}).items())
    yield waveform(state.get("window", []))
    yield statements("Current engineer notes", state.get("notes"))
    yield "<h2>Configuration, approved limits and topology</h2>" + details(s)
    yield "<h2>Timeline in UTC</h2><p>Potential impacts and hypotheses require independent confirmation.</p>"
    for e in events:
        d = e["data"]
        title = (
            d.get("status") or d.get("action") or d.get("reason") or d.get("question") or d.get("tool", "")
        )
        if e["kind"] == "samples":
            rows = d["rows"]
            title = f"#{rows[0]['seq']}–{rows[-1]['seq']} · " + " / ".join(
                f"{status} {sum(p['status'] == status for p in rows)}"
                for status in ("PASS", "FAIL", "UNKNOWN")
            )
        yield f"<article>#{e['cursor']} · {e['received']} · <b>{e['kind']} {escape(title)}</b>"
        for key in [
            "text",
            "component",
            "provider",
            "question",
            "answers",
            "potentially_affected_nodes",
            "hypotheses",
            "missing_information",
            "recommended_checks",
        ]:
            if d.get(key):
                yield f"<p>{key.replace('_', ' ')} · {escape(str(d[key]))}</p>"
        yield statements("Engineer notes supplied to this investigation", d.get("notes"))
        yield details(e) + "</article>"


def export(db, sid, snapshot, fmt):
    stream = human if fmt == "html" else encoded
    events = timeline(db, sid, snapshot["state"]["cursor"])
    return StreamingResponse(
        stream(snapshot, events),
        media_type="text/html" if fmt == "html" else "application/json",
        headers={
            "Content-Disposition": f'attachment; filename="rail-{sid}.{fmt}"',
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        },
    )
