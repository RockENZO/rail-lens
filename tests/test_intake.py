from io import BytesIO
import json
import subprocess

from fastapi.testclient import TestClient
from PIL import Image

from backend.adapters import OllamaExtractor
from backend.main import create_app

BOX = {"left": 0.1, "top": 0.1, "right": 0.9, "bottom": 0.9}


def sample_pdf():
    """Original PDF with a recommended row, a stress row, and a ruled table."""
    stream = (
        b"BT /F1 12 Tf 25 260 Td (SNOSD82D - REVISED) Tj "
        b"0 -18 Td (6.1 Absolute Maximum Ratings) Tj "
        b"0 -18 Td (V+ Supply voltage, TA = -55 \\260C to 150 \\260C 0 8 V) Tj "
        b"0 -18 Td (6.3 Recommended Operating Conditions) Tj "
        b"0 -18 Td (V+ Supply voltage, TA = -55 \\260C to 70 \\260C 1.7 5.5 V) Tj "
        b"0 -18 Td (V+ Supply voltage, TA = -55 \\260C to 150 \\260C 1.8 3.3 5.5 V) Tj ET "
        b"25 40 160 65 re S 25 72 m 185 72 l S 105 40 m 105 105 l S "
        b"BT /F1 12 Tf 33 85 Td (UNIT) Tj 80 0 Td (VALUE) Tj "
        b"-80 -30 Td (V) Tj 80 0 Td (1.8) Tj ET"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 450 300] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, entry in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(b"%d 0 obj\n" % index + entry + b"\nendobj\n")
    xref = len(data)
    data.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        data.extend(b"%010d 00000 n \n" % offset)
    data.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return data


def sample_image():
    buffer = BytesIO()
    Image.new("RGB", (48, 24), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def review_payload(records, revision="A"):
    return {"reviewer": "Reviewer", "revision": revision, "records": records}


def test_pdf_candidates_review_and_js_verifier(tmp_path):
    client = TestClient(create_app(), base_url="http://localhost")
    response = client.post("/documents", files={"file": ("test.pdf", sample_pdf().hex().encode())})
    assert response.status_code == 415

    response = client.post(
        "/documents", files={"file": ("test.pdf", bytes(sample_pdf()))},
        data={"public_url": "https://example.com/public-demo.pdf"},
    )
    assert response.status_code == 201, response.text
    intake = response.json()
    assert intake["source"]["revision"] == "SNOSD82D"
    assert intake["pages"][0]["tables"][0]["rows"] == [["UNIT", "VALUE"], ["V", "1.8"]]
    rows = intake["candidates"]["records"]
    assert [row["voltage"]["minimum"] for row in rows] == ["1.7", "1.8"]
    assert all(row["evidence"]["region"] for row in rows)
    target = "/documents/" + intake["source"]["id"]
    assert client.get(target + "/approved").status_code == 409
    reviewed = review_payload(rows, "SNOSD82D")
    assert client.post(target + "/review", json={**reviewed, "revision": "B"}).status_code == 422
    for invalid in (
        {**rows[0], "rating": "absolute_maximum"},
        {**rows[0], "voltage": {"minimum": "1.7001", "maximum": "5.5"}},
        {**rows[0], "conditions": "unknown"},
    ):
        assert client.post(target + "/review", json={**reviewed, "records": [invalid]}).status_code == 422
    # Reviewer input may use exponents. The unchanged JS engine expects plain decimal text.
    reviewed["records"][0] = {
        **rows[0], "unit": "mV",
        "voltage": {"minimum": "17e2", "maximum": "55e2"},
    }
    reviewed["records"].append({
        **rows[0], "id": "other-pin", "pin": "TEST", "unit": "mV",
        "voltage": {"minimum": "0e-1000", "maximum": "1.000000000000"},
    })
    outcome = client.post(target + "/review", json=reviewed)
    assert outcome.status_code == 200, outcome.text
    assert client.post(target + "/review", json=reviewed).status_code == 409
    approved = client.get(target + "/approved").json()
    assert approved["records"][0]["voltage"] == {"minimum": "1700", "maximum": "5500"}
    assert approved["records"][-1]["voltage"] == {"minimum": "0", "maximum": "1"}
    artifact = tmp_path / "approved.json"
    artifact.write_text(json.dumps(approved))
    for temperature, expected in [("25", "pass"), ("85", "fail"), ("unknown", "unknown")]:
        output = subprocess.check_output(
            ["node", "scripts/review-approved.mjs", str(artifact), "VDD", "1750", "mV", temperature],
            text=True,
        )
        row = next(check for check in json.loads(output)["results"] if "TMP117" in check["label"])
        assert row["status"] == expected
        assert row["evidence"]["url"].endswith("#page=1")


def test_image_human_review_and_existing_graph(tmp_path):
    client = TestClient(create_app(), base_url="http://localhost")
    response = client.post("/documents", files={"file": ("board.png", sample_image())})
    assert response.status_code == 201, response.text
    intake = response.json()
    assert intake["pages"][0]["width"] == 48
    assert intake["candidates"]["records"] == []
    evidence = {"page": 1, "region": BOX}
    records = [
        {"kind": "rail", "id": "VDD", "label": "Rail", "voltage": {"minimum": "171e1", "maximum": "189e1"},
         "nominal": "18e2", "unit": "mV", "evidence": evidence},
        {"kind": "component", "id": "U1", "part": "TMP117", "label": "Sensor", "pins": ["V+"],
         "evidence": evidence},
        {"kind": "edge", "id": "E1", "source": "VDD", "target": "U1", "pin": "V+", "evidence": evidence},
    ]
    target = "/documents/" + intake["source"]["id"]
    for bad_edge in [
        {**records[-1], "target": "U2"},
        {**records[-1], "pin": "VIN"},
        {**records[-1], "evidence": {"page": 2, "region": BOX}},
        {**records[-1], "uncertainties": ["Direction obscured"]},
    ]:
        res = client.post(target + "/review", json=review_payload([*records[:2], bad_edge]))
        assert res.status_code == 422, res.text
    for rail in [
        {**records[0], "nominal": "2000"},
        {**records[0], "nominal": "1.8001", "unit": "V",
         "voltage": {"minimum": "1.71", "maximum": "1.89"}},
        {**records[0], "unit": None},
        {**records[0], "voltage": {"minimum": None, "maximum": "1800"}, "nominal": "2000"},
    ]:
        res = client.post(target + "/review", json=review_payload([rail, *records[1:]]))
        assert res.status_code == 422, res.text
        assert client.get(target + "/approved").status_code == 409
    outcome = client.post(target + "/review", json=review_payload(records))
    assert outcome.status_code == 200, outcome.text
    assert outcome.json()["records"][0]["nominal"] == "1800"
    artifact = tmp_path / "approved.json"
    artifact.write_text(outcome.text)
    output = subprocess.check_output([
        "node", "--input-type=module", "-e",
        "import {readFileSync} from 'node:fs';"
        "import {approvedBoard} from './src/reviewed-inputs.js';"
        "import {impact} from './src/engine.js';"
        "const board = approvedBoard(JSON.parse(readFileSync(process.argv[1])));"
        "console.log(JSON.stringify([...impact(board, 'VDD').values()]));",
        str(artifact),
    ], text=True)
    assert json.loads(output) == [["VDD", "U1"]]
    assert client.delete(target).status_code == 204
    assert client.get(target).status_code == 404


def test_upload_controls():
    client = TestClient(create_app(), base_url="http://localhost")
    assert client.post("/documents", files={"file": ("broken.pdf", b"%PDF-x")}).status_code == 422
    assert client.post("/documents", files={"file": ("x.png", sample_image())},
                       headers={"origin": "https://cross-origin.example"}).status_code == 403
    assert client.post("/documents", files={"file": ("x.png", sample_image())},
                       headers={"content-length": str(10_000_000)}).status_code == 413


def test_ollama_adapter_wire_contract(monkeypatch):
    seen = {}
    evidence = {"page": 1, "region": BOX}
    model_record = {"kind": "edge", "id": "E1", "source": "VIN", "target": None,
                    "pin": None, "evidence": evidence, "uncertainties": ["Unknown endpoint"]}

    class FakeConnection:
        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ("127.0.0.1", 11434, 90)
            self.status = 200

        def request(self, method, path, body, headers):
            seen.update(json.loads(body))
            assert (method, path, headers["Content-Type"]) == ("POST", "/api/chat", "application/json")

        def getresponse(self):
            return self

        def read(self, _limit):
            if seen.get("invalid"):
                return b'{"message":{"content":"invalid JSON"}}'
            return json.dumps({"message": {"content": json.dumps({
                "records": [
                    model_record,
                    {**model_record, "id": "E2", "evidence": {**evidence, "page": 2}},
                    {**model_record, "id": "E3", "evidence": {
                        **evidence, "region": {**BOX, "right": 0.01},
                    }},
                ],
            })}}).encode()

        def close(self):
            pass

    monkeypatch.setattr("backend.adapters.http.client.HTTPConnection", FakeConnection)
    client = TestClient(create_app(OllamaExtractor("local-vision")), base_url="http://localhost")
    response = client.post("/documents", files={"file": ("test.png", sample_image())})
    assert response.status_code == 201, response.text
    assert seen["format"]["type"] == "object"
    assert seen["messages"][1]["images"]
    candidate = response.json()["candidates"]
    assert [row["id"] for row in candidate["records"]] == ["E1"]
    assert candidate["records"][0]["target"] is None
    assert any("outside the model context" in warning for warning in candidate["warnings"])
    assert any("region is invalid" in warning for warning in candidate["warnings"])

    response = client.post("/documents", files={"file": ("test.pdf", bytes(sample_pdf()))},
                           data={"focus_page": "1"})
    assert response.status_code == 201
    pdf_message = seen["messages"][1]
    assert "images" not in pdf_message
    model_pages = json.loads(pdf_message["content"])
    assert model_pages[0]["number"] == 1
    assert len(model_pages[0]["lines"][0][1]) == 4
    assert model_pages[0]["tables"]

    seen["invalid"] = True
    response = client.post("/documents", files={"file": ("test.png", sample_image())})
    assert response.status_code == 201
    assert response.json()["candidates"]["records"] == []
    assert "schema validation" in response.json()["candidates"]["warnings"][0]
