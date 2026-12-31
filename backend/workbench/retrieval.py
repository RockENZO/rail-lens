import hashlib
import http.client
import json
import math
import os
import re
import struct
from dataclasses import dataclass
from typing import Iterable


class ModelError(RuntimeError):
    pass


def ollama(endpoint: str, payload: dict, timeout: int = 90) -> dict:
    client = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        client.request("POST", endpoint, json.dumps(payload), {"Content-Type": "application/json"})
        response = client.getresponse()
        raw = response.read(2_000_001)
        if response.status != 200 or len(raw) > 2_000_000:
            raise ModelError(f"Local model request failed (HTTP {response.status}).")
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ModelError("Local model returned an invalid message.")
        return body
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise ModelError("Local model timed out or returned an unreadable message.") from error
    finally:
        client.close()


def hash_vector(text: str) -> list[float]:
    """Reproducible lexical feature hashing for the offline fixture mode."""
    vector = [0.0] * 128
    for token in re.findall(r"\w+[+-]?", text.casefold()):
        digest = hashlib.blake2b(token.encode(), digest_size=2).digest()
        vector[digest[0] % len(vector)] += 1 if digest[1] % 2 else -1
    return vector if any(vector) else [1.0, *vector[1:]]


def embeddings(texts: list[str], model: str, timeout: int = 60) -> list[list[float]]:
    if model == "offline-hash-v1":
        return [hash_vector(text) for text in texts]
    response = ollama("/api/embed", {"model": model, "input": texts, "truncate": False}, timeout=timeout)
    rows = response.get("embeddings")
    invalid = "Local embedding response failed validation."
    if not isinstance(rows, list) or len(rows) != len(texts) or any(
        not isinstance(row, list) or not 1 <= len(row) <= 4096 for row in rows
    ) or len({len(row) for row in rows}) > 1:
        raise ModelError(invalid)
    vectors = []
    for row in rows:
        if any(type(value) not in (int, float) for value in row):
            raise ModelError(invalid)
        # pgvector stores float32 values. Normalize before writing to keep cosine norms finite.
        format_string = f"={len(row)}f"
        try:
            values = struct.unpack(format_string, struct.pack(format_string, *row))
        except (OverflowError, struct.error) as error:
            raise ModelError(invalid) from error
        norm = math.hypot(*values)
        if not math.isfinite(norm) or norm == 0:
            raise ModelError(invalid)
        unit = struct.pack(format_string, *(value / norm for value in values))
        vectors.append(list(struct.unpack(format_string, unit)))
    return vectors


@dataclass(frozen=True)
class Chunk:
    page: int
    region: dict | None
    text: str


def chunks_for(intake) -> Iterable[Chunk]:
    prefix = f"{intake.source.filename} {intake.source.revision or ''}\n"
    for page in intake.pages:
        for table in page.tables:
            rows = [" | ".join(cell or "" for cell in row) for row in table.rows]
            for offset in range(0, len(rows), 8):
                text = "\n".join(rows[offset:offset + 8])
                if text.strip():
                    yield Chunk(page.number, table.region.model_dump(), prefix + text[:2500])
        blocks = page.text_blocks
        for offset in range(0, len(blocks), 12):
            group = blocks[offset:offset + 12]
            box = {
                "left": min(block.region.left for block in group), "top": min(block.region.top for block in group),
                "right": max(block.region.right for block in group), "bottom": max(block.region.bottom for block in group),
            }
            yield Chunk(page.number, box, prefix + "\n".join(block.text for block in group)[:2500])

def reviewed_chunks(approval):
    for row in approval.records:
        evidence = row.evidence
        fields = row.model_dump(mode="json", exclude={"evidence", "uncertainties"})
        subject = "recommended supply voltage" if row.kind == "spec" else row.kind
        text = f"{approval.source.filename} {approval.source.revision} {subject} "
        text += json.dumps(fields, ensure_ascii=False)
        if evidence.excerpt:
            text += "\n" + evidence.excerpt
        yield Chunk(evidence.page, evidence.region.model_dump() if evidence.region else None, text[:2500])


def embedding_model(mode: str) -> str:
    if mode == "offline":
        return "offline-hash-v1"
    return os.environ.get("RAIL_LENS_EMBED_MODEL", "").strip()


def rrf(rankings: list[list[dict]], size: int) -> list[dict]:
    hits: dict[tuple, dict] = {}
    scores: dict[tuple, float] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, 1):
            key = hit["document_id"], hit["ordinal"]
            scores[key] = scores.get(key, 0) + 1 / (60 + rank)
            hits[key] = hit
    return [{**hits[key], "score": scores[key]} for key in
            sorted(scores, key=lambda key: (-scores[key], key))[:size]]


def rerank(query, hits):
    """Optional isolated model. Preserve RRF scores and order if it cannot run."""
    import subprocess
    from pathlib import Path
    python = os.getenv('RAIL_RANK_PYTHON')
    checkpoint = os.getenv('RAIL_RANK_MODEL')
    if not (python and checkpoint and len(hits)>1):
        return hits,None
    script = Path(__file__).resolve().parents[2]/'scripts/rerank.py'
    try:
        result = subprocess.run([python,str(script),checkpoint],input=json.dumps([query,[h['body'] for h in hits]]),
                                capture_output=True,text=True,timeout=12,check=True)
        scores=json.loads(result.stdout)
        if not isinstance(scores,list) or len(scores)!=len(hits) or not all(math.isfinite(s) for s in scores):
            raise ValueError()
        ranked=[dict(h,rerank_score=s) for h,s in zip(hits,scores,strict=True)]
        return sorted(ranked,key=lambda h:-h['rerank_score']),None
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):
        return hits,'Cross-encoder unavailable. Preserving hybrid order.'
