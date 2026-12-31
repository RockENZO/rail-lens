import json
import logging
import os
import re
from collections import defaultdict
from itertools import islice
from pathlib import Path

from fastapi import HTTPException
from pydantic import HttpUrl

from ..adapters import OllamaExtractor, TemplateExtractor
from ..main import build_intake
from ..schemas import Component, Edge, Evidence, Extraction, Interval, Rail, Region, Spec
from .kicad import build_xml
from .retrieval import ModelError, chunks_for, embedding_model, embeddings

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "demo/diagram.json"
MAX_WORKBENCH_FILE = 12 * 1024 * 1024
LOGGER = logging.getLogger(__name__)
NUM = r"(\d+(?:\.\d+)?)"
LAYOUTS = {
    "SBVS338H": ("TPS7A20", "VIN", re.compile(r"VIN\s+Input supply voltage\s+" + NUM + r"\s+" + NUM + r"\s+V")),
    "SBOS740A": ("TMP116", "V+", re.compile(r"V\+\s+Supply\s*voltage\s+" + NUM + r"\s+\d+(?:\.\d+)?\s+" + NUM + r"\s+V")),
}


class OfflineExtractor:
    def __init__(self, sha256):
        self.sha256 = sha256

    def extract(self, source, document):
        if self.sha256 == "7dbf2364947b1cbb50fca0372b1669aff6d480cbc1f781438491407b072747db" and source.revision == "DEMO-A":
            return Extraction(records=(Spec(id="demo-vplus",kind="spec",part="TMP116",pin="V+",
                voltage=Interval(minimum="1.9",maximum="5.5"),unit="V",rating="recommended",
                conditions="ambient_temperature",ambient_c=Interval(minimum="-55",maximum="150"),
                condition_text="Free-air temperature -55 to 150 °C",
                evidence=Evidence(page=1,region=Region(left=.045,top=.44,right=.955,bottom=.69),
                                  excerpt="Offline transcription · SBOS740A §6.3 p.4 · V+ 1.9 to 5.5 V")),))
        if source.format == "image" and FIXTURE.is_file():
            fixture = json.loads(FIXTURE.read_text())
            if self.sha256 == fixture["sha256"]:
                return Extraction.model_validate(fixture["extraction"])
        if source.revision not in LAYOUTS:
            return TemplateExtractor().extract(source, document)
        part, pin, pattern = LAYOUTS[source.revision]
        rows = []
        for page in document.pages:
            active = False
            voltage = None
            temperature = None
            junction = None
            for line in page.text_blocks:
                if re.match(r"^\d+\.\d+\s", line.text):
                    if active:
                        break
                    active = bool(re.fullmatch(r"\d+\.\d+ Recommended Operating Conditions", line.text))
                if not active:
                    continue
                if match := pattern.fullmatch(line.text):
                    voltage = (match.groups(), line)
                if match := re.fullmatch(
                    r"T\s*A?\s+Operating\s*free-air\s*temperature\s+([−–-]?\d+)\s+([−–-]?\d+)\s+°C", line.text,
                ):
                    limits = tuple(value.replace("−", "-").replace("–", "-") for value in match.groups())
                    temperature = (limits, line)
                if re.fullmatch(r"TJ Operating junction temperature [−–-]?\d+\s+\d+\s+°C", line.text):
                    junction = line
            if not voltage:
                continue
            (minimum, maximum), line = voltage
            ambient = None
            condition = "other" if part == "TPS7A20" else "unknown"
            text = "Applicable operating conditions require review."
            region = line.region
            condition_line = junction
            if temperature:
                (low, high), condition_line = temperature
                ambient = Interval(minimum=low, maximum=high)
                condition = "ambient_temperature"
            if condition_line:
                text = condition_line.text
                region = Region(left=min(region.left, condition_line.region.left),
                                top=min(region.top, condition_line.region.top),
                                right=max(region.right, condition_line.region.right),
                                bottom=max(region.bottom, condition_line.region.bottom))
            rows.append(Spec(
                id=f"{part}-p{page.number}-{len(rows)+1}", kind="spec", part=part, pin=pin,
                voltage=Interval(minimum=minimum, maximum=maximum),
                unit="V", rating="recommended", conditions=condition,
                ambient_c=ambient, condition_text=text,
                evidence=Evidence(page=page.number, region=region, excerpt=line.text),
            ))
        return Extraction(records=tuple(rows), warnings=() if rows else (
            "No supported operating-condition row matched. Review the original document.",
        ))


def resolve_edge_references(extraction: Extraction) -> Extraction:
    """Normalize exact, unique visible aliases. Ambiguity stays in the draft."""
    nodes = {row.id: row for row in extraction.records if isinstance(row, (Component, Rail))}
    aliases = defaultdict(set)
    for id, node in nodes.items():
        if node.label:
            aliases[node.label].add(id)

    def resolve(endpoint):
        if endpoint in nodes:
            return endpoint
        choices = aliases.get(endpoint, set())
        return next(iter(choices)) if len(choices) == 1 else None

    records = []
    for item in extraction.records:
        if not isinstance(item, Edge):
            records.append(item)
            continue
        source, target = resolve(item.source), resolve(item.target)
        notices = list(item.uncertainties)
        if source is None or target is None:
            notices.insert(0, "An edge endpoint is missing or has no unique node ID or visible label.")
        if item.pin is None:
            notices.insert(0, "The edge has no literal pin token.")
        records.append(item.model_copy(update={
            "source": source,
            "target": target,
            "uncertainties": tuple(notices[:20]),
        }))
    return extraction.model_copy(update={"records": tuple(records)})


class WorkbenchVision(OllamaExtractor):
    def extract(self, source, document):
        extraction = super().extract(source, document)
        return resolve_edge_references(extraction) if source.format == "image" else extraction


def process_job(store, job):
    mode = job["mode"]
    model_name = os.environ.get("RAIL_LENS_OLLAMA_MODEL", "").strip()
    if mode == "ollama" and not model_name:
        store.fail(job, "Configure RAIL_LENS_OLLAMA_MODEL before selecting local AI.")
        return
    extractor = WorkbenchVision(model_name, bounded_vision=True) if mode == "ollama" else OfflineExtractor(job["sha256"])
    try:
        if job["content"].removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
            intake = build_xml(job)
        else:
            intake = build_intake(job["content"], job["filename"],
                                  HttpUrl(job["public_url"]) if job["public_url"] else None,
                                  job["supplied_revision"], job["focus_page"], extractor, job["id"], max_file=MAX_WORKBENCH_FILE)
    except ValueError as error:
        store.fail(job, str(error)[:300] if type(error) is ValueError else "Invalid XML fields or record limits.")
        return
    except HTTPException as error:
        store.fail(job, str(error.detail))
        return
    warning = None
    if mode == "ollama" and not intake.candidates.records and intake.candidates.warnings:
        warning = "; ".join(intake.candidates.warnings)
        if job["attempts"] < 2 and "transport limits" in warning:
            store.fail(job, warning, retry=True)
            return
    chunks = list(islice(chunks_for(intake), 501))
    if len(chunks) > 500:
        chunks.pop()
        warning = "; ".join(filter(None, [warning, "Only the first 500 chunks were indexed."]))
    embed_model = embedding_model(mode)
    vectors = []
    if embed_model:
        try:
            for offset in range(0, len(chunks), 32):
                vectors.extend(embeddings([chunk.text for chunk in chunks[offset:offset+32]], embed_model))
        except ModelError:
            warning = "; ".join(filter(None, [warning, "Embedding failed. Keyword indexing is available."]))
    vectors.extend([None] * (len(chunks) - len(vectors)))
    store.finish(job, intake.model_dump(mode="json"), chunks, vectors, embed_model, warning)


def worker(store, stop):
    while not stop.is_set():
        job = None
        try:
            job = store.claim()
            if job:
                process_job(store, job)
            else:
                stop.wait(0.25)
        except Exception:
            LOGGER.exception("Document job failed")
            if job:
                try:
                    store.fail(job, "Unexpected processing error. Inspect the local server log.", retry=True)
                except Exception:
                    LOGGER.exception("Could not record document job failure")
            stop.wait(1)
