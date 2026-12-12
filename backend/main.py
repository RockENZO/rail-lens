import hashlib
import os
from dataclasses import dataclass
from threading import Lock
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import HttpUrl
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .adapters import AdapterError, Extractor, OllamaExtractor, TemplateExtractor
from .documents import MAX_FILE, Document, DocumentError, extract_image, extract_pdf, revision_from_headers
from .review import approve
from .schemas import Approved, Extraction, Label, Net, Page, Review, Model, Source

MAX_REQUEST = MAX_FILE + 64 * 1024
MAX_DOCUMENTS = 8


class Intake(Model):
    source: Source
    pages: tuple[Page, ...]
    candidates: Extraction
    extractor: str
    nets: tuple[Net, ...] = ()


def build_intake(
    payload: bytes, filename: str | None, public_url: HttpUrl | None,
    revision: str | None, focus_page: int | None, extractor: Extractor,
    document_id: str | None = None, max_file: int = MAX_FILE,
) -> Intake:
    if not payload:
        raise HTTPException(422, "Choose a non-empty document.")
    if len(payload) > max_file:
        raise HTTPException(413, f"Maximum document size is {max_file // (1024 * 1024)} MiB.")
    if payload.startswith(b"%PDF-"):
        kind: Literal["pdf", "image"] = "pdf"
        loader = extract_pdf
    elif payload.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        kind = "image"
        loader = extract_image
    else:
        raise HTTPException(415, "Upload a PDF, PNG or JPEG.")
    try:
        document = loader(payload)
    except DocumentError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        raise HTTPException(422, "Document is corrupt, encrypted or unsupported.") from error
    if focus_page is not None and focus_page > len(document.pages):
        raise HTTPException(422, "Requested page does not exist.")
    detected = revision_from_headers(document) if kind == "pdf" else None
    if detected and revision and detected != revision:
        raise HTTPException(422, "Supplied revision conflicts with the parsed document revision.")
    source = Source(
        id=document_id or uuid4().hex, filename=(filename or "untitled")[:200].strip() or "untitled",
        format=kind, sha256=hashlib.sha256(payload).hexdigest(),
        revision=revision or detected, public_url=public_url,
    )
    selection = document if focus_page is None else Document(
        (document.pages[focus_page - 1],), document.image_png,
    )
    try:
        candidates = extractor.extract(source, selection)
    except AdapterError as error:
        candidates = Extraction(records=(), warnings=(str(error),))
    allowed_pages = {page.number for page in selection.pages}
    if any(record.evidence.page not in allowed_pages for record in candidates.records):
        raise HTTPException(502, "Extractor cited a nonexistent page.")
    intake = Intake(source=source, pages=document.pages, candidates=candidates,
                    extractor=type(extractor).__name__)
    return intake


@dataclass
class Entry:
    intake: Intake
    approved: Approved | None = None


def create_app(extractor: Extractor | None = None) -> FastAPI:
    model = os.environ.get("RAIL_LENS_OLLAMA_MODEL")
    if extractor is None:
        extractor = OllamaExtractor(model) if model else TemplateExtractor()
    app = FastAPI(title="Rail Lens document intake", version="0.2.0")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    entries: dict[str, Entry] = {}
    lock = Lock()

    @app.middleware("http")
    async def local_request(request: Request, call_next):
        origin = request.headers.get("origin")
        same_origin = f"{request.url.scheme}://{request.url.netloc}"
        if origin is not None and origin != same_origin:
            return JSONResponse({"detail": "Use the local same-origin workbench."}, 403)
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isascii() or not length.isdecimal() or len(length) > 10:
                return JSONResponse({"detail": "A bounded Content-Length is required."}, 411)
            if int(length) > MAX_REQUEST:
                return JSONResponse({"detail": "Request exceeds the upload limit."}, 413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def get_entry(document_id: str) -> Entry:
        if document_id not in entries:
            raise HTTPException(404, "Document not in this session.")
        return entries[document_id]

    @app.post("/documents", status_code=201)
    def ingest(
        file: Annotated[UploadFile, File()],
        public_url: Annotated[HttpUrl | None, Form()] = None,
        revision: Annotated[Label | None, Form()] = None,
        focus_page: Annotated[int | None, Form(ge=1, le=100)] = None,
    ) -> Intake:
        payload = file.file.read(MAX_FILE + 1)
        intake = build_intake(payload, file.filename, public_url, revision, focus_page, extractor)
        with lock:
            if len(entries) >= MAX_DOCUMENTS:
                raise HTTPException(409, "Session is full. Delete a document or restart the workbench.")
            entries[intake.source.id] = Entry(intake)
        return intake

    @app.get("/documents/{document_id}")
    def read_document(document_id: str) -> Intake:
        with lock:
            return get_entry(document_id).intake

    @app.delete("/documents/{document_id}", status_code=204)
    def delete_document(document_id: str) -> None:
        with lock:
            get_entry(document_id)
            del entries[document_id]

    @app.post("/documents/{document_id}/review")
    def review_document(document_id: str, review: Review) -> Approved:
        with lock:
            entry = get_entry(document_id)
            if entry.approved is not None:
                raise HTTPException(409, "This document already has an immutable approval.")
            try:
                entry.approved = approve(entry.intake.source, len(entry.intake.pages), review)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
            return entry.approved

    @app.get("/documents/{document_id}/approved")
    def get_approved(document_id: str) -> Approved:
        with lock:
            entry = get_entry(document_id)
            if entry.approved is None:
                raise HTTPException(409, "Human review is required.")
            return entry.approved

    return app


app = create_app()
