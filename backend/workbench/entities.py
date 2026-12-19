"""Join approved board identities with proposed visual observations."""

import csv
from collections import Counter
import hashlib
import io
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import Field

from ..schemas import Identifier, Label, Model, Region
from .grounding import Detection, iou


class Scope(Model):
    board_id: Identifier
    image_id: Identifier


class Locate(Scope):
    provider: Literal["fixture", "ocr", "ollama", "vlx"]
    query: Label = "all"
    candidate_boxes: list[Region] = Field(default_factory=list, max_length=100)


class Correction(Scope):
    region_id: Identifier | None = None
    target: Identifier | None
    region: Region
    reviewer: Label
    version: int = Field(default=0, ge=0)


class BomRow(Model):
    revision: Label
    ref: Identifier
    part: Label
    role: Literal["regulator", "converter", "load", "other"]


def nodes(board):
    return {r["id"]: r for r in board["records"] if r["kind"] in ("component", "rail")}


def parse_bom(board, data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames != ["revision", "ref", "part", "role"]:
        raise ValueError("Expected revision,ref,part,role.")
    seen = {}
    index = nodes(board)
    for fields in reader:
        row = BomRow.model_validate(fields)
        node = index.get(row.ref)
        if (
            row.ref in seen
            or not node
            or row.revision != board["source"]["revision"]
            or node.get("part") != row.part
        ):
            raise ValueError("Duplicate, unknown or conflicting BOM ref, part or revision.")
        seen[row.ref] = row
    if not seen:
        raise ValueError("Empty BOM.")
    return seen


def context(store, scope):
    board = store.document(scope.board_id)
    image = store.document(scope.image_id)
    if not board or not board["packet"] or not image or image["status"] != "ready":
        raise HTTPException(409, "Select a reviewed board and a ready image.")
    source = image["intake"]["source"]
    revision = (image["packet"] or image["intake"])["source"]["revision"]
    if source["format"] != "image" or revision != board["packet"]["source"]["revision"]:
        raise HTTPException(409, "Image must have the same revision as the reviewed board.")
    return board, image


def resolve(index, detections):
    counts = Counter(d.label.casefold() for d in detections)
    for d in detections:
        key = d.label.casefold()
        exact = [i for i in index if i.casefold() == key]
        candidates = exact or [
            i
            for i, r in index.items()
            if key in ((r.get("part") or "").casefold(), (r.get("label") or "").casefold())
        ]
        reason = (
            "duplicate"
            if counts[key] > 1
            else "ambiguous"
            if len(candidates) > 1
            else "reference"
            if exact
            else "part or label"
            if candidates
            else "unresolved"
        )
        yield d, candidates, reason


def links(db, scope):
    return [
        r["body"]
        for r in db.execute(
            "SELECT body FROM visual_links WHERE board_id=%s AND image_id=%s ORDER BY region_id",
            (scope.board_id, scope.image_id),
        )
    ]


def persist(store, scope, board, image, detections, model, correction=None):
    index = nodes(board)
    page = image["intake"]["pages"][0]
    with store.connect() as db:
        db.execute("SELECT id FROM documents WHERE id=%s FOR UPDATE", (scope.board_id,))
        existing = {v["region_id"]: v for v in links(db, scope)}
        for d, candidates, reason in resolve(index, detections):
            key = hashlib.sha256(d.model_dump_json().encode() + model.encode()).hexdigest()
            old = None
            target = None
            if correction:
                key = correction.region_id or uuid4().hex
                old = existing.get(key)
                if (correction.region_id and not old) or (old or {}).get(
                    "version", 0
                ) != correction.version:
                    raise HTTPException(409, "Region changed. Reload before review.")
                target = correction.target
                if target and target not in index:
                    raise HTTPException(422, "Select an existing component or rail.")
            elif key in existing:
                continue
            if not old and len(existing) >= 300:
                raise HTTPException(409, "At most 300 regions per drawing and board.")
            duplicate = any(
                v["region_id"] != key
                and v["status"] != "rejected"
                and iou(d.region, Region.model_validate(v["region"])) > 0.85
                for v in existing.values()
            )
            if not candidates and not correction:
                # A region can contain several reference tokens. Never select one automatically.
                hints = set()
                for v in existing.values():
                    if v["status"] == "rejected":
                        continue
                    token = Region.model_validate(v["region"])
                    if (
                        d.region.left <= (token.left + token.right) / 2 <= d.region.right
                        and d.region.top <= (token.top + token.bottom) / 2 <= d.region.bottom
                    ):
                        if v["target"]:
                            hints.add(v["target"])
                        elif v["provenance"] == "reference":
                            hints.update(v["candidates"])
                if hints:
                    candidates = sorted(hints)
                    reason = "ambiguous" if len(hints) > 1 else "spatial candidate"
            body = dict(
                region_id=key,
                document_id=scope.image_id,
                board_id=scope.board_id,
                revision=board["source"]["revision"],
                page=1,
                width=page["width"],
                height=page["height"],
                coordinates="normalized-xyxy",
                model=model,
                **d.model_dump(),
                candidates=candidates,
                provenance="overlap" if duplicate and reason != "ambiguous" else reason,
                version=1,
                status="pending",
                target=None,
            )
            if correction:
                body = {
                    **(old or body),
                    "region": correction.region.model_dump(),
                    "target": target,
                    "original": (old or {}).get(
                        "original",
                        d.model_dump()
                        if not old
                        else {k: old[k] for k in ("region", "label", "confidence")},
                    ),
                    "confidence": None,
                    "reviewer": correction.reviewer,
                    "version": correction.version + 1,
                    "status": "confirmed" if target else "rejected",
                }
            db.execute(
                """INSERT INTO visual_links(board_id,image_id,region_id,target,body)
                       VALUES (%s,%s,%s,%s,%s) ON CONFLICT(board_id,image_id,region_id)
                       DO UPDATE SET body=excluded.body,target=excluded.target,updated_at=now()""",
                (scope.board_id, scope.image_id, key, target, Jsonb(body)),
            )
            existing[key] = body
        return links(db, scope)


def project(store, scope):
    board, image = context(store, scope)
    with store.connect() as db:
        regions = links(db, scope)
        bom = {
            r["ref"]: r for r in db.execute("SELECT * FROM board_bom WHERE board_id=%s", (scope.board_id,))
        }
    nets = board["intake"].get("nets", [])
    entities = []
    for ref, node in nodes(board["packet"]).items():
        pins = [
            {**p, "net": net["name"], "rail": net["rail_id"]}
            for net in nets
            for p in net["terminals"]
            if p["ref"] == ref
        ]
        entities.append(
            {
                **node,
                "bom": bom.get(ref),
                "terminals": pins,
                "visual_regions": [r["region_id"] for r in regions if r["target"] == ref],
            }
        )
    return dict(
        drawing=image["filename"],
        entities=entities,
        regions=regions,
        nets=nets,
        revision=board["packet"]["source"]["revision"],
        measurements=store.measurements(scope.board_id),
        edges=[r for r in board["packet"]["records"] if r["kind"] == "edge"],
        warnings=image["intake"]["candidates"]["warnings"],
    )
