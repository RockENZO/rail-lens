import csv
import hashlib
import logging
import subprocess
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse

from .entities import Scope, Locate, Correction, context, persist, project, parse_bom
from .grounding import PROVIDERS, Detection, SLOTS
from .retrieval import ModelError

DEMO = Path(__file__).resolve().parents[2] / "demo"


def register(app, store, get_board, validate_request):
    @app.get("/api/visual/demo/{name}")
    def example(name: str):
        if name not in ("sensor.png", "sensor.xml", "reference.png", "samples.csv", "sensor-bom.csv"):
            raise HTTPException(404)
        return FileResponse(DEMO / name)

    @app.post("/api/visual/project")
    def load(scope: Scope):
        return project(store, scope)

    @app.post("/api/visual/ground")
    def ground(request: Locate):
        board, image = context(store, request)
        provider = PROVIDERS[request.provider]()
        if not SLOTS.acquire(blocking=False):
            raise HTTPException(429, "Grounding in progress. Retry shortly.")
        try:
            detections = provider.ground(
                store.source(request.image_id)["content"], request.query, request.candidate_boxes
            )
        except (ValueError, OSError, ModelError, subprocess.SubprocessError, KeyError) as error:
            logging.getLogger(__name__).warning("Grounding failed: %s", type(error).__name__)
            raise HTTPException(
                422, "Check provider installation, model, candidate boxes and image."
            ) from error
        finally:
            SLOTS.release()
        return {
            "count": len(detections),
            "model": provider.model,
            "regions": persist(store, request, board["packet"], image, detections, provider.model),
        }

    @app.post("/api/visual/review")
    def review(request: Correction):
        board, image = context(store, request)
        return persist(
            store,
            request,
            board["packet"],
            image,
            [Detection(label=request.target or "rejected", region=request.region)],
            "manual",
            request,
        )

    @app.post("/api/boards/{id}/bom")
    def bom(id: str, file: UploadFile):
        board = get_board(id)
        data = file.file.read(65537)
        if len(data) > 65536:
            raise HTTPException(413, "Maximum BOM size is 64 KiB.")
        try:
            rows = parse_bom(board, data)
        except (ValueError, csv.Error) as error:
            raise HTTPException(
                422, "Check BOM header, revision, unique refs, exact parts and roles."
            ) from error
        digest = hashlib.sha256(data).hexdigest()
        with store.connect() as db:
            db.execute("SELECT id FROM documents WHERE id=%s FOR UPDATE", (id,))
            for row in rows.values():
                if not db.execute(
                    """INSERT INTO board_bom VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT(board_id,ref) DO NOTHING""",
                    (id, row.ref, row.part, row.role, digest),
                ).rowcount:
                    prior = db.execute(
                        "SELECT role FROM board_bom WHERE board_id=%s AND ref=%s", (id, row.ref)
                    ).fetchone()
                    if prior["role"] != row.role:
                        raise HTTPException(409, "Conflicting BOM role. Review this board revision.")
        return {"sha256": digest, "count": len(rows)}

    from threading import Event, Lock
    from uuid import UUID
    from .visual_tools import VisualQuestion, workflow

    active = {}
    lock = Lock()

    @app.post("/api/visual/ask")
    def ask(request: VisualQuestion):
        board, sample = validate_request(request)
        with lock:
            if len(active) >= 3 or request.execution in active:
                raise HTTPException(429, "Busy or duplicate request.")
            active[request.execution] = cancel = Event()
        try:
            return workflow(store, board, request, sample, cancel)
        finally:
            with lock:
                active.pop(request.execution, None)

    @app.post("/api/visual/cancel/{execution}")
    def cancel(execution: UUID):
        with lock:
            event = active.get(execution)
            if event:
                event.set()
            return {"cancelled": bool(event)}
