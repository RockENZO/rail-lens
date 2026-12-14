import json
import math
from io import BytesIO
import os
from pathlib import Path
from types import SimpleNamespace
from time import monotonic, sleep
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from psycopg import sql
from psycopg.conninfo import make_conninfo

from backend.schemas import Extraction
from backend.workbench.api import create_workbench, parse_measurements
from backend.workbench.copilot import verify
from backend.workbench.extraction import resolve_edge_references
from backend.workbench.retrieval import ModelError, embeddings, hash_vector, rrf
from backend.workbench.store import Store
from test_intake import sample_pdf


def test_csv_validation_and_rank_fusion():
    for value, unit in [("3", "A"), ("1.0001", "V")]:
        with pytest.raises(ValueError):
            parse_measurements(f"rail,voltage,unit,ambient_c,label\nVDD,{value},{unit},20,Invalid\n".encode())
    assert hash_vector("TMP116 V+") == hash_vector("tmp116 v+")
    assert any(hash_vector("!"))
    a, b = [{"document_id": key, "ordinal": 0} for key in ("a", "b")]
    assert rrf([[a, b], [b]], 2)[0]["document_id"] == "b"


def test_measurement_csv_rejects_broken_quoting_and_preserves_valid_labels():
    header = b"rail,voltage,unit,ambient_c,label\r\n"
    valid = b'VDD,1.95,V,25,"bench, ""A"""\r\n'
    assert parse_measurements(header + valid)[0].label == 'bench, "A"'
    for broken in (b'"unterminated', b'"closed"x'):
        with pytest.raises(ValueError, match="Malformed measurement CSV at line 3"):
            parse_measurements(header + valid + b"VDD,2,V,25," + broken)


def test_embedding_validation_matches_pgvector_numeric_contract(monkeypatch):
    def local_response(rows):
        monkeypatch.setattr("backend.workbench.retrieval.ollama", lambda *args, **kwargs: {"embeddings": rows})

    local_response([[3.0, 4.0]])
    assert embeddings(["text"], "local")[0] == pytest.approx([0.6, 0.8])
    local_response([[1e38, 1e-38]])
    assert embeddings(["text"], "local") == [[1.0, 0.0]]
    local_response([[1e38, 1e38], [1e-38, 1e-38]])
    assert [math.hypot(*row) for row in embeddings(["a", "b"], "local")] == pytest.approx([1.0, 1.0])
    for row in ([True, 1.0], [10**400], [1e100, 1.0], [1e-300], [float("nan")], [float("inf")]):
        local_response([row])
        with pytest.raises(ModelError, match="failed validation"):
            embeddings(["text"], "local")


def test_vision_alias_resolution_retains_ambiguity():
    data = json.loads(Path("demo/diagram.json").read_text())["extraction"]["records"]
    rail = next(row for row in data if row["id"] == "VDD")
    rail["id"] = "rail_A"
    extraction = Extraction.model_validate({"records": data})
    resolved = {row.id: row for row in resolve_edge_references(extraction).records}
    assert resolved["E3"].source == "rail_A"
    ambiguous = Extraction.model_validate({"records": [*data, {**rail, "id": "rail_B"}]})
    unresolved = {row.id: row for row in resolve_edge_references(ambiguous).records}
    assert unresolved["E3"].source is None
    assert unresolved["E3"].uncertainties


def test_verification_cites_the_approval_for_each_pin():
    records = json.loads(Path("demo/diagram.json").read_text())["extraction"]["records"]
    sensor = next(record for record in records if record["id"] == "U1")
    edge = next(record for record in records if record.get("target") == "U1")
    sensor["pins"].append("VIO")
    records.append({**edge, "id": "E4", "pin": "VIO"})

    def specs(part, pin, revision):
        approvals = {"V+": ("first-approval", 2), "VIO": ("second-approval", 3)}
        document_id, page = approvals[pin]
        return [{
            "document_id": document_id, "reviewer": "Reviewer", "reviewed_at": "2026-12-08T08:00:00Z",
            "source": {"id": document_id, "sha256": "a" * 64, "revision": revision,
                       "public_url": "https://example.org/spec.pdf"},
            "body": {"id": pin, "kind": "spec", "part": part, "pin": pin, "rating": "recommended",
                     "voltage": {"minimum": "1.9", "maximum": "5.5"}, "unit": "V",
                     "conditions": "unconditional", "evidence": {**edge["evidence"], "page": page}},
        }]

    result = verify(SimpleNamespace(specs=specs), {"records": records},
                    SimpleNamespace(rail="VDD", revision="A"), {"voltage": "2", "unit": "V"})
    assert [(row["status"], row["evidence"]["documentId"], row["evidence"]["locator"])
            for row in result["results"][1:]] == [
        ("pass", "first-approval", "Page 2"),
        ("pass", "second-approval", "Page 3"),
    ]


@pytest.fixture
def dsn():
    base = os.getenv("RAIL_LENS_TEST_DATABASE_URL")
    if not base:
        pytest.skip("Set RAIL_LENS_TEST_DATABASE_URL to run the PostgreSQL workflow")
    namespace = "test_" + uuid4().hex
    with psycopg.connect(base, autocommit=True) as db:
        db.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(namespace)))
        try:
            yield make_conninfo(base, options=f"-csearch_path={namespace},public")
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(namespace)))


def wait_document(client, id):
    deadline = monotonic() + 12
    while monotonic() < deadline:
        current = client.get("/api/documents/" + id).json()
        if current["status"] in {"ready", "failed"}:
            return current
        sleep(.1)
    pytest.fail("Intake did not finish")


def intake(client, filename, payload, params):
    response = client.post("/api/documents", files={"file": (filename, payload)}, data=params)
    assert response.status_code == 202, response.text
    id = response.json()["id"]
    row = wait_document(client, id)
    assert row["status"] == "ready", row["error"]
    assert client.get(f"/api/documents/{id}/source").content == payload
    return id, row["intake"]


def review(client, id, revision, records):
    return client.post(f"/api/documents/{id}/review", json={
        "reviewer": "QA", "revision": revision, "records": records,
    })


def test_persistent_workflow_and_conflicts(dsn, monkeypatch):
    pdf = bytes(sample_pdf())
    with TestClient(create_workbench(dsn), base_url="http://localhost") as client:
        assert client.get("/api/health").json()["vector"]
        assert client.post("/api/documents", files={"file": ("bad.pdf", b"none")}).status_code == 415
        corrupt = client.post("/api/documents", files={"file": ("bad.pdf", b"%PDF-invalid")}).json()["id"]
        assert wait_document(client, corrupt)["status"] == "failed"
        assert client.post("/api/documents", files={"file": ("bad.png", b"x")},
                           headers={"Origin": "https://elsewhere.example"}).status_code == 403
        buffer = BytesIO()
        image = Image.new("RGB", (48, 24), "white")
        exif = image.getexif()
        exif[274] = 6
        image.save(buffer, format="JPEG", exif=exif)
        photo, _ = intake(client, "rotated.jpg", buffer.getvalue(), {})
        with Image.open(BytesIO(client.get(f"/api/documents/{photo}/pages/1").content)) as preview:
            assert preview.size == (48, 24)
            assert preview.format == "PNG"
            assert preview.getexif().get(274) is None
        diagram = Path("demo/board.png").read_bytes()
        board, diagram_intake = intake(client, "board.png", diagram, {"revision": "test-board"})
        records = diagram_intake["candidates"]["records"]
        bad = [*records[:-1], {**records[-1], "target": "unreviewed"}]
        assert review(client, board, "test-board", bad).status_code == 422
        # This test only uses graph shape and intentionally leaves the actual TMP116 specification missing.
        assert review(client, board, "test-board", records).status_code == 200

        source_url = {"public_url": "https://example.org/fixture.pdf"}
        spec_id, source = intake(client, "tmp117.pdf", pdf, source_url)
        assert client.get(f"/api/documents/{spec_id}/pages/1").content.startswith(b"\x89PNG")
        assert review(client, spec_id, "bad-version", source["candidates"]["records"]).status_code == 422
        assert review(client, spec_id, "SNOSD82D", source["candidates"]["records"]).status_code == 200

        malformed = client.post(f"/api/boards/{board}/measurements/import", files={"file": (
            "broken.csv", b'rail,voltage,unit,ambient_c,label\nVDD,1.95,V,25,valid\nVDD,2,V,25,"unfinished',
        )})
        assert malformed.status_code == 422
        assert "Malformed measurement CSV" in malformed.json()["detail"]
        assert client.get(f"/api/boards/{board}/measurements").json() == []

        submitted = client.post(f"/api/boards/{board}/measurements/import", files={"file": (
            "sample.csv", b"rail,voltage,unit,ambient_c,label\nVDD,1.95,V,25,nominal\nVDD,,,25,missing\n",
        )})
        assert submitted.status_code == 200, submitted.text
        sample = submitted.json()["ids"][0]
        assert client.post(f"/api/boards/{board}/measurements", json={
            "rail": "VDD", "voltage": "1.9", "unit": "A", "ambient_c": 25, "label": "bad",
        }).status_code == 422

    with TestClient(create_workbench(dsn), base_url="http://localhost") as client:
        assert client.get(f"/api/documents/{board}").json()["packet"]
        assert client.get(f"/api/boards/{board}/measurements").json()[0]["source_sha256"]
        hit = client.get("/api/search", params={"q": "TMP117", "revision": "SNOSD82D"}).json()["hits"][0]
        assert hit["document_id"] == spec_id

        with monkeypatch.context() as models:
            models.setenv("RAIL_LENS_EMBED_MODEL", "invalid-embedding-model")
            models.setattr("backend.workbench.retrieval.ollama",
                           lambda *args, **kwargs: {"embeddings": [[True, 1.0]]})
            search = client.get("/api/search", params={"q": "TMP117", "mode": "ollama"})
            assert search.status_code == 200
            assert search.json()["hits"][0]["document_id"] == spec_id
            assert search.json()["warning"] == "Semantic search unavailable. Returning keyword matches."
        assert client.get("/api/specifications", params={"part": "TMP117", "pin": "V+", "revision": "no-version"}).json() == []
        assert client.get(f"/api/boards/{board}/trace/VDD", params={"direction": "upstream"}).json()["paths"][-1] == [
            "VDD", "U0", "VIN"
        ]
        request = {"board_id": board, "rail": "VDD", "measurement_id": sample,
                   "question": "Does the voltage pass, and what is downstream?"}
        result = client.post("/api/ask", json=request)
        assert result.status_code == 200, result.text
        report = result.json()
        assert any("TMP116 · V+: UNKNOWN" in item["text"] for item in report["answer"])
        assert client.get(f"/api/reports/{report['id']}").json()["trace"]

        # Two different source revisions are explicitly selected, never silently merged.
        first, second = [
            intake(client, f"board-spec-{revision}.png", diagram,
                   {"revision": revision, "public_url": "https://example.org/original-fixture.png"})[0]
            for revision in ("fixture-A", "fixture-B")
        ]
        fixture_spec = {**source["candidates"]["records"][0], "part": "TMP116"}
        duplicate, _ = intake(client, "duplicate.png", diagram,
                              {"revision": "fixture-A", "public_url": "https://example.org/original-fixture.png"})
        assert review(client, first, "fixture-A", [fixture_spec]).status_code == 200
        assert review(client, duplicate, "fixture-A", [fixture_spec]).status_code == 200
        assert client.post("/api/verify", json=request).json()["results"][1]["status"] == "pass"
        assert review(client, second, "fixture-B", [fixture_spec]).status_code == 200
        assert client.post("/api/verify", json=request).json()["blockers"][0]["reason"].startswith("Conflicting")
        assert client.post("/api/verify", json={**request, "revision": "fixture-A"}).json()["results"][1]["status"] == "pass"

        logs = ("rail,voltage,unit,ambient_c,label\n" +
                "".join(f"VDD,1.95,V,25,new {i}\n" for i in range(12))).encode()
        assert client.post(f"/api/boards/{board}/measurements/import",
                           files={"file": ("new.csv", logs)}).status_code == 200
        calls = []
        original_specs = Store.specs

        def counted_specs(store, part, pin, revision):
            calls.append((part, pin, revision))
            return original_specs(store, part, pin, revision)

        with monkeypatch.context() as lookup:
            lookup.setattr(Store, "specs", counted_specs)
            batch = client.post("/api/ask", json={
                **request, "question": "Analyse measurements", "revision": "fixture-A",
            }).raise_for_status().json()
        step = next(item for item in batch["trace"] if item["tool"] == "analyse_measurements")
        assert calls == [("TMP116", "V+", "fixture-A")]
        assert all(row["analysis"]["results"][1]["status"] == "pass" for row in step["output"]["samples"])
        refs = step["sources"]
        approved = [row for row in refs if row.get("documentId")]
        assert len(approved) == 1 and approved[0]["documentId"] in {first, duplicate}
        measurement_refs = [row for row in refs if row.get("type") == "measurement_log"]
        assert {row["sample_id"] for row in measurement_refs} == set(step["arguments"]["measurement_ids"])
        assert len({row["sha256"] for row in measurement_refs}) == 1
        assert step["output"]["total"] == 14
        assert step["output"]["omitted"] == 2
        assert any("2 older samples" in row["text"] for row in batch["answer"])

        newer = ("rail,voltage,unit,ambient_c,label\n" +
                 "".join(f"VDD,1.95,V,25,more {i}\n" for i in range(100))).encode()
        assert client.post(f"/api/boards/{board}/measurements/import",
                           files={"file": ("older-window.csv", newer)}).status_code == 200
        assert all(row["id"] != sample for row in client.get(f"/api/boards/{board}/measurements").json())
        historical_request = {**request, "revision": "fixture-A"}
        assert client.post("/api/verify", json=historical_request).json()["results"][1]["status"] == "pass"
        historical_report = client.post("/api/ask", json=historical_request).json()
        assert any("TMP116 · V+: PASS" in item["text"] for item in historical_report["answer"])
        assert client.post("/api/verify", json={**historical_request, "rail": "VIN"}).status_code == 422

        monkeypatch.setenv("RAIL_LENS_CHAT_MODEL", "fixture-unavailable")
        def timeout(*_args, **_kwargs):
            raise ModelError("Model timed out")
        monkeypatch.setattr("backend.workbench.copilot.ollama", timeout)
        fallback = client.post("/api/ask", json={**request, "mode": "ollama"}).json()
        assert fallback["mode"] == {"planning": "offline", "explanation": "offline"}
        assert "timed out" in fallback["warnings"][0]


@pytest.mark.parametrize(("net_name", "rail_id"), [("VDD", "VDD"), ("link.1.1", "net.1")])
def test_kicad_review_and_restart(dsn, net_name, rail_id):
    raw = Path("demo/sensor.xml").read_bytes().replace(b'name="VDD"', f'name="{net_name}"'.encode())
    with TestClient(create_workbench(dsn), base_url="http://localhost") as client:
        broken = client.post("/api/documents", files={"file": ("bad.xml", b"<export>")}).json()["id"]
        assert wait_document(client, broken)["status"] == "failed"
        board, data = intake(client, "sensor.xml", raw, {"mode": "ollama"})
        records = data["candidates"]["records"]
        assert client.get(f"/api/boards/{board}/trace/{rail_id}").status_code == 409
        assert review(client, board, "A", records[:-1]).status_code == 422
        assert review(client, board, "A", records).status_code == 200
    with TestClient(create_workbench(dsn), base_url="http://localhost") as client:
        assert "U9.2" in client.get(f"/api/documents/{board}/pages/1").text
        assert client.get(f"/api/boards/{board}/trace/{rail_id}").json()["paths"] == [[rail_id, "U9"]]
        result = client.post("/api/verify", json=dict(board_id=board, rail=rail_id, question="Voltage?")).json()
        assert result["blockers"][0]["pin"] == "V+"
        assert all(r["status"] == "unknown" for r in result["results"])
