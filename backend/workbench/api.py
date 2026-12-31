import csv
import hashlib
import io
import os
from math import sqrt
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import HttpUrl, ValidationError
import pypdfium2 as pdfium
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request

from ..documents import extract_image
from ..main import Intake
from ..review import approve
from ..schemas import Label, Review
from .contracts import Measurement, Mode, Question
from .copilot import answer, engine, verify
from .extraction import MAX_WORKBENCH_FILE, worker
from .store import Store
from .kicad import MAX_XML

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DSN = "postgresql://rail:rail-local@127.0.0.1:55432/rail"
CSV_HEADERS = ["rail", "voltage", "unit", "ambient_c", "label"]
PREVIEW_LOCK = Lock()


def upload_kind(payload):
    if payload.startswith(b"%PDF-"):
        return "application/pdf"
    if payload.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if payload.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if payload.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
        return "application/xml"
    raise HTTPException(415, "Upload a PDF, PNG, JPEG or KiCad XML.")


def parse_measurements(payload):
    try:
        reader = csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != CSV_HEADERS:
            raise ValueError("CSV headers must be rail,voltage,unit,ambient_c,label.")
        rows = []
        for fields in reader:
            if not fields:
                continue
            if len(rows) >= 100 or len(fields) != len(CSV_HEADERS):
                raise ValueError("Use at most 100 rows with exactly five CSV fields.")
            rows.append(Measurement.model_validate({
                key: value or None for key, value in zip(CSV_HEADERS, fields, strict=True)
            }))
        if not rows:
            raise ValueError("Provide at least one measurement.")
        return rows
    except csv.Error as error:
        raise ValueError(f"Malformed measurement CSV at line {reader.line_num}: {error}.") from error
    except (UnicodeDecodeError, ValidationError) as error:
        raise ValueError("Measurement CSV contains invalid UTF-8, a row shape, a unit or a value.") from error


def create_workbench(dsn: str | None = None):
    store = Store(dsn or os.getenv("RAIL_LENS_DATABASE_URL", DEFAULT_DSN))

    @asynccontextmanager
    async def lifespan(_app):
        store.init()
        stop = Event()
        thread = Thread(target=worker, args=(store, stop), daemon=True)
        thread.start()
        try:
            yield
        finally:
            await live.close()
            stop.set()
            thread.join(timeout=1)

    app = FastAPI(title="Rail Lens engineering workbench", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def local_request(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
            return JSONResponse({"detail": "Use the local same-origin workbench."}, 403)
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isascii() or not length.isdecimal() or len(length) > 10:
                return JSONResponse({"detail": "A bounded Content-Length is required."}, 411)
            if int(length) > MAX_WORKBENCH_FILE + 64 * 1024:
                return JSONResponse({"detail": "Request exceeds the upload limit."}, 413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def get_doc(id):
        if not (row := store.document(id)):
            raise HTTPException(404, "Document not found.")
        return row

    def get_board(id):
        row = get_doc(id)
        packet = row["packet"]
        if not packet or not any(record["kind"] == "rail" for record in packet["records"]):
            raise HTTPException(409, "Approve a diagram with at least one power rail.")
        return packet

    @app.get("/api/health")
    def health():
        with store.connect() as db:
            version = db.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
        return {"service": "workbench", "vector": version["extversion"]}

    @app.get("/api/documents")
    def documents():
        return store.list()

    @app.post("/api/documents", status_code=202)
    def upload(
        file: Annotated[UploadFile, File()],
        public_url: Annotated[HttpUrl | None, Form()] = None,
        revision: Annotated[Label | None, Form()] = None,
        focus_page: Annotated[int | None, Form(ge=1, le=100)] = None,
        mode: Annotated[Mode, Form()] = "offline",
        reuse: Annotated[bool, Form()] = False,
    ):
        data = file.file.read(MAX_WORKBENCH_FILE + 1)
        if len(data) > MAX_WORKBENCH_FILE:
            raise HTTPException(413, "Maximum document size is 12 MiB.")
        if upload_kind(data) == "application/xml":
            if len(data) > MAX_XML:
                raise HTTPException(413, "Maximum XML size is 1 MiB.")
            if focus_page not in (None, 1):
                raise HTTPException(422, "XML uses one virtual page.")
            mode = "offline"
        if public_url and (public_url.username or public_url.password):
            raise HTTPException(422, "Remove credentials from the source URL.")
        id = uuid4().hex
        name = Path(file.filename or "document").name.strip()[:200] or "document"
        return store.enqueue((id, name, data, hashlib.sha256(data).hexdigest(),
                       str(public_url) if public_url else None, revision, focus_page, mode), reuse=reuse)

    @app.get("/api/documents/{id}")
    def document(id: str):
        return get_doc(id)

    @app.get("/api/documents/{id}/source")
    def source(id: str):
        get_doc(id)
        row = store.source(id)
        return Response(row["content"], media_type=upload_kind(row["content"]), headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["filename"], safe=""),
            "Content-Security-Policy": "sandbox",
            "X-Source-SHA256": row["sha256"],
        })

    @app.get("/api/documents/{id}/pages/{page}")
    def preview(id: str, page: int):
        document = get_doc(id)
        if document["status"] != "ready":
            raise HTTPException(409, "Preview is available after intake completes.")
        if not 1 <= page <= len(document["intake"]["pages"]):
            raise HTTPException(404, "Source page not found.")
        content = store.source(id)["content"]
        mime = upload_kind(content)
        if mime == "application/xml":
            return Response(document["intake"]["pages"][0]["text"], media_type="text/plain")
        if mime != "application/pdf":
            return Response(extract_image(content).image_png, media_type="image/png")
        try:
            with PREVIEW_LOCK, pdfium.PdfDocument(content) as pdf:
                sheet = pdf[page - 1]
                try:
                    width, height = sheet.get_size()
                    bitmap = sheet.render(scale=min(1.5, sqrt(3_000_000 / (width * height))))
                    try:
                        output = io.BytesIO()
                        bitmap.to_pil().save(output, format="PNG")
                        return Response(output.getvalue(), media_type="image/png")
                    finally:
                        bitmap.close()
                finally:
                    sheet.close()
        except (ValueError, pdfium.PdfiumError) as error:
            raise HTTPException(422, "This page cannot be rasterized. Download the original source.") from error

    @app.post("/api/documents/{id}/review")
    def review(id: str, request: Review):
        row = get_doc(id)
        if row["status"] != "ready" or row["packet"]:
            raise HTTPException(409, "Only an unreviewed completed intake can be approved.")
        intake = Intake.model_validate(row["intake"])
        try:
            if intake.source.format == "kicad" and request.records != intake.candidates.records:
                raise ValueError("XML records must match the export. Correct the source and reimport.")
            approval = approve(intake.source, len(intake.pages), request)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if not store.save_review(id, approval, row['mode']):
            raise HTTPException(409, "Document was already approved.")
        return approval

    @app.get("/api/specifications")
    def specifications(part: Label, pin: Label | None = None, revision: Label | None = None):
        return store.specs(part, pin, revision)

    @app.get("/api/search")
    def search(q: Label, mode: Mode = "offline", revision: Label | None = None, document_id: str | None = None):
        return store.search(q, mode, revision, document_id)

    def insert_measurements(id, rows, original=None):
        board = get_board(id)
        rails = {record["id"] for record in board["records"] if record["kind"] == "rail"}
        if any(row.rail not in rails for row in rows):
            raise HTTPException(422, "Every sample must name a reviewed rail on this board.")
        return {"ids": store.add_measurements(id, rows, original)}

    @app.post("/api/boards/{id}/measurements")
    def add_measurement(id: str, measurement: Measurement):
        return insert_measurements(id, [measurement])

    @app.post("/api/boards/{id}/measurements/import")
    def import_measurements(id: str, file: Annotated[UploadFile, File()]):
        data = file.file.read(65_537)
        if len(data) > 65_536:
            raise HTTPException(413, "Measurement CSV size must be at most 64 KiB.")
        try:
            rows = parse_measurements(data)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return insert_measurements(id, rows, (Path(file.filename or "measurements.csv").name[:200],
                                               data, hashlib.sha256(data).hexdigest()))

    @app.get("/api/boards/{id}/measurements")
    def measurements(id: str):
        get_board(id)
        return store.measurements(id)

    @app.get("/api/boards/{id}/trace/{node}")
    def trace(id: str, node: str, direction: str = "downstream"):
        board = get_board(id)
        if direction not in {"upstream", "downstream"} or not any(
            record["id"] == node and record["kind"] in {"rail", "component"} for record in board["records"]
        ):
            raise HTTPException(422, "Use a reviewed node and upstream or downstream direction.")
        return engine(f"trace_{direction}", board, node)

    def validate_request(request):
        board = get_board(request.board_id)
        if not any(record["id"] == request.rail and record["kind"] == "rail" for record in board["records"]):
            raise HTTPException(422, "Choose a reviewed rail.")
        sample = None
        if request.measurement_id is not None:
            sample = store.measurement(request.board_id, request.rail, request.measurement_id)
            if sample is None:
                raise HTTPException(422, "Choose a measurement from this rail.")
        return board, sample

    @app.post("/api/verify")
    def verify_measurement(request: Question):
        board, sample = validate_request(request)
        return verify(store, board, request, sample)

    @app.post("/api/ask")
    def ask(request: Question):
        board, sample = validate_request(request)
        rows = store.measurements(request.board_id, request.rail)
        return answer(store, board, request, rows, sample)

    @app.get("/api/reports/{id}")
    def report(id: int):
        if not (row := store.report(id)):
            raise HTTPException(404, "Review report not found.")
        return JSONResponse({"id": id, **row["body"]}, headers={
            "Content-Disposition": f'attachment; filename="rail-lens-review-{id}.json"',
        })

    @app.get("/api/demo/diagram")
    def diagram():
        return FileResponse(ROOT / "demo/board.png")

    @app.get("/api/demo/measurements")
    def demo_measures():
        return FileResponse(ROOT / "demo/measurements.csv")

    from .visual_api import register
    register(app, store, get_board, validate_request)
    from .live.service import mount
    live = mount(app, store, get_board)
    assets = ROOT / "ui/dist"
    if assets.is_dir():
        app.mount("/workbench", StaticFiles(directory=assets, html=True), name="workbench")
    return app


app = create_workbench()
