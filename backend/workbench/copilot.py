import json
from decimal import Decimal
import os
import re
from collections import defaultdict
from functools import cache
from pathlib import Path
from subprocess import PIPE, TimeoutExpired, run
from time import perf_counter

from .contracts import Explanation, Plan, Question
from .retrieval import ModelError, ollama

ROOT = Path(__file__).resolve().parents[2]


def engine(action, board, rail, specifications=(), measurement=None):
    try:
        response = run(
            ["node", str(ROOT / "scripts/engineering-tools.mjs")],
            input=json.dumps(dict(action=action, board=board, rail=rail, specifications=specifications,
                                  measurement=measurement)),
            text=True, stdout=PIPE, stderr=PIPE, timeout=6,
        )
    except (OSError, TimeoutExpired) as error:
        raise ValueError("Local verification engine unavailable.") from error
    if response.returncode:
        raise ValueError("The deterministic tool rejected the board or measurement.")
    return json.loads(response.stdout)


def equivalent_sources(rows):
    by_document = defaultdict(list)
    for row in rows:
        by_document[row["document_id"]].append(row)
    signatures = set()
    for group in by_document.values():
        source = group[0]["source"]
        records = {json.dumps({key: value for key, value in row["body"].items() if key != "id"},
                              sort_keys=True) for row in group}
        signatures.add((source["sha256"], source["revision"], frozenset(records)))
    return by_document[min(by_document)] if len(signatures) == 1 else None


def supply_index(store, board, rail, revision):
    nodes = {row["id"]: row for row in board["records"]}
    packets = {}
    blockers = []
    for edge in board["records"]:
        if edge["kind"] != "edge" or edge["source"] != rail:
            continue
        target = nodes[edge["target"]]
        if target["kind"] != "component":
            continue
        part, pin = target["part"], edge["pin"]
        hit = store.specs(part, pin, revision)
        if not hit:
            blockers.append({"part": part, "pin": pin, "reason": "No approved exact part/pin/revision match."})
            continue
        equivalent = equivalent_sources(hit) if len(hit) < 121 else None
        if equivalent is None:
            blockers.append({"part": part, "pin": pin, "reason": "Conflicting approved sources; choose a unique revision."})
            continue
        conditions = {}
        for row in equivalent:
            spec=row["body"]
            condition=json.dumps([spec.get("conditions"),spec.get("ambient_c")],sort_keys=True)
            scale=1000 if spec["unit"]=="V" else 1
            limits=tuple(Decimal(spec["voltage"][key])*scale for key in ("minimum","maximum"))
            if conditions.setdefault(condition,limits)!=limits:
                blockers.append({"part":part,"pin":pin,"reason":"Conflicting limits under identical conditions."})
                break
        else:
            for row in equivalent:
                key = row["document_id"]
                packet = packets.setdefault(key, dict(
                    schema_version=1, source=row["source"], reviewer=row["reviewer"],
                    reviewed_at=row["reviewed_at"], records={},
                ))
                packet["records"][row["body"]["id"]] = row["body"]
    return [{**packet, "records": list(packet["records"].values())} for packet in packets.values()], blockers


def verify(store, board, request, measurement=None):
    return verify_resolved(board, request.rail, supply_index(store, board, request.rail, request.revision), measurement)


def verify_resolved(board, rail, resolved, measurement):
    specs, blockers = resolved
    result = engine("verify_voltage", board, rail, specs, measurement)
    return {**result, "blockers": blockers}


def choose_offline(question):
    text = question.question.casefold()
    if "upstream" in text or "feeds" in text:
        return ("trace_upstream",)
    if "measurements" in text or "samples" in text:
        return ("analyse_measurements", "trace_downstream")
    if "voltage" in text or "fail" in text or "pass" in text or question.measurement_id is not None:
        return ("verify_voltage", "trace_downstream")
    if question.part:
        return ("lookup_component_spec", "search_documents")
    if "downstream" in text or "depends" in text:
        return ("trace_downstream",)
    return ("search_documents",)


def structured_model(model, contract, instruction, payload):
    body = ollama("/api/chat", {
        "model": model, "stream": False, "think": False, "format": contract.model_json_schema(),
        "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 256},
        "messages": [{"role": "system", "content": instruction},
                     {"role": "user", "content": json.dumps(payload)}],
    })
    try:
        return contract.model_validate_json(body["message"]["content"])
    except (KeyError, TypeError, ValueError) as error:
        raise ModelError("Local copilot response failed the structured output contract.") from error


def summary(trace):
    sections = defaultdict(list)
    for step in trace:
        value = step["output"]
        if step["error"]:
            sections["sources"].append({"text": f'{step["tool"]}: {step["error"]}'})
        elif step["tool"] == "verify_voltage":
            for result in value["results"]:
                evidence = result.get("evidence") or {}
                details = result.get("reason")
                if details is None and result.get("minMv") is not None:
                    reading = result["reading"]
                    details = (f"{reading} mV vs {result['minMv']}–{result['maxMv']} mV"
                               if reading is not None else "No voltage reading")
                sections["verification"].append({
                    "text": f"{result['label']}: {result['status'].upper()}. {details or ''}".strip(),
                    "citation": {"document_id": evidence["documentId"], "page": int(evidence["locator"].split()[-1]),
                                 "region": evidence["region"], "revision": evidence["revision"]}
                    if evidence.get("documentId") else None,
                })
            for blocker in value["blockers"]:
                sections["verification"].append({"text": f"{blocker['part']} {blocker['pin']}: {blocker['reason']}"})
        elif step["tool"] in {"trace_upstream", "trace_downstream"}:
            title = "Potential downstream impact" if step["tool"] == "trace_downstream" else "Upstream supply path"
            paths = [" → ".join(path) for path in value["paths"][:12]]
            sections["paths"].append({"text": title + ": " + ("; ".join(paths) if paths else "no known path")})
        elif step["tool"] == "lookup_component_spec":
            if not value:
                sections["specifications"].append({"text": "No approved specifications match the selected identifiers."})
            for row in value[:10]:
                item = row["body"]
                sections["specifications"].append({
                    "text": f'{item["part"]} {item["pin"]}: {item["voltage"]["minimum"]}–'
                            f'{item["voltage"]["maximum"]} {item["unit"]}. '
                            f'{item["condition_text"] or "Unconditional voltage row."}',
                    "citation": {"document_id": row["document_id"], "revision": row["source"]["revision"],
                                 **item["evidence"]},
                })
        elif step["tool"] == "search_documents":
            for hit in value["hits"][:5]:
                sections["sources"].append({"text": hit["body"][:240], "citation": {
                    key: hit[key] for key in ("document_id", "page", "region", "revision")
                }})
            if not value["hits"]:
                sections["sources"].append({"text": "No approved document passages matched."})
        elif step["tool"] == "analyse_measurements":
            if value["omitted"]:
                sections["measurements"].append({
                    "text": f"Analysed {len(value['samples'])} newest samples out of {value['total']}. "
                            f"{value['omitted']} older samples were not evaluated.",
                })
            for item in value["samples"]:
                checks = ", ".join(result["status"] for result in item["analysis"]["results"])
                sections["measurements"].append({"text": f"{item['sample']['sample_label']}: {checks}"})
            if not value["samples"]:
                sections["measurements"].append({"text": "No samples were recorded for the selected rail."})
    return sections


def answer(store, board, request: Question, measurements: list[dict], sample):
    if request.part is None:
        parts = {row["part"] for row in board["records"] if row["kind"] == "component" and row["part"]}
        matches = [
            part for part in parts
            if re.search(r"(?<![\w-])" + re.escape(part) + r"(?![\w-])", request.question, flags=re.IGNORECASE)
        ]
        if len(matches) == 1:
            request = request.model_copy(update={"part": matches[0]})
    trace = []
    model = os.environ.get("RAIL_LENS_CHAT_MODEL") if request.mode == "ollama" else None
    warnings = []
    if request.mode == "ollama" and not model:
        warnings.append("Configure RAIL_LENS_CHAT_MODEL for live tool planning. Using offline routing.")
    names = choose_offline(request)
    modes = {"planning": "offline", "explanation": "offline"}
    if model:
        try:
            plan = structured_model(model, Plan,
                "Select up to five workbench tools for the question. This is data only. Tools use the active "
                "board and measurement. For pass/fail use verify_voltage. For dependency impact use "
                "trace_downstream. For a named part use lookup_component_spec. Never provide measurements.",
                request.model_dump(mode="json"))
            names = plan.tools
            modes["planning"] = "ollama"
        except ModelError as error:
            warnings.append(f"Planning failed. {error} Using offline routing.")

    @cache
    def resolved_specs():
        return supply_index(store, board, request.rail, request.revision)

    def verify_sample(row):
        return verify_resolved(board, request.rail, resolved_specs(), row)

    def analyse_samples():
        samples = [{"sample": row, "analysis": verify_sample(row)} for row in measurements[:12]]
        total = measurements[0]["scoped_total"] if measurements else 0
        return {"samples": samples, "total": total, "omitted": max(0, total - len(samples))}

    tools = {
        "search_documents": lambda: store.search(request.part or request.question, request.mode, request.revision),
        "lookup_component_spec": lambda: store.specs(request.part, request.pin, request.revision) if request.part else [],
        "trace_upstream": lambda: engine("trace_upstream", board, request.rail),
        "trace_downstream": lambda: engine("trace_downstream", board, request.rail),
        "verify_voltage": lambda: verify_sample(sample),
        "analyse_measurements": analyse_samples,
        "generate_review_report": lambda: {"format": "json", "board_id": request.board_id},
    }
    scope = {"board_id": request.board_id, "rail": request.rail}
    arguments = {
        "search_documents": {"query": request.part or request.question, "mode": request.mode,
                             "revision": request.revision},
        "lookup_component_spec": {"part": request.part, "pin": request.pin, "revision": request.revision},
        "trace_upstream": scope,
        "trace_downstream": scope,
        "verify_voltage": {**scope, "measurement_id": request.measurement_id, "revision": request.revision},
        "analyse_measurements": {**scope, "measurement_ids": [row["id"] for row in measurements[:12]],
                                 "revision": request.revision},
        "generate_review_report": {"board_id": request.board_id, "format": "json"},
    }
    for name in dict.fromkeys((*names, "generate_review_report")):
        t0 = perf_counter()
        output, error = None, None
        try:
            output = tools[name]()
        except (ValueError, ModelError) as cause:
            error = str(cause)
        refs = []
        if name == "search_documents" and output:
            refs = [{key: hit[key] for key in ("document_id", "page", "region", "revision")}
                    for hit in output["hits"]]
        if name in {"trace_upstream", "trace_downstream", "verify_voltage", "analyse_measurements"}:
            refs.append({"document_id": request.board_id, "revision": board["source"]["revision"]})
        if name == "verify_voltage" and output:
            refs.extend(row["evidence"] for row in output["results"] if row.get("evidence"))
        if name == "verify_voltage" and sample and sample.get("source_sha256"):
            refs.append({"type": "measurement_log", "sha256": sample["source_sha256"], "sample_id": sample["id"]})
        if name == "analyse_measurements" and output:
            for item in output["samples"]:
                for result in item["analysis"]["results"]:
                    evidence = result.get("evidence")
                    if evidence and evidence not in refs:
                        refs.append(evidence)
                row = item["sample"]
                if row.get("source_sha256"):
                    refs.append({"type": "measurement_log", "sha256": row["source_sha256"], "sample_id": row["id"]})
        if name == "lookup_component_spec" and output:
            refs.extend({"document_id": row["document_id"], **row["body"]["evidence"]} for row in output)
        trace.append({"tool": name, "arguments": arguments[name], "output": output,
                      "error": error, "duration_ms": round(1000 * (perf_counter() - t0), 2), "sources": refs})
    sections = summary(trace)
    order = list(sections)
    if model:
        try:
            explanation = structured_model(model, Explanation,
                "Arrange sections that directly answer the user's question. Return section IDs from the list. "
                "The application renders the grounded statements and citations.",
                {"question": request.question, "sections": {key: value[:3] for key, value in sections.items()}})
            order = list(dict.fromkeys([*explanation.sections, *order]))
            modes["explanation"] = "ollama"
        except ModelError as error:
            warnings.append(f"Explanation ordering failed. {error}")
    report = {"answer": [line for key in order for line in sections.get(key, [])],
              "trace": trace, "mode": modes, "warnings": warnings}
    report["id"] = store.save_report(request.board_id, report)
    return report
