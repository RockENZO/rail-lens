from contextlib import contextmanager
from pathlib import Path
import json

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .retrieval import ModelError, embedding_model, embeddings, reviewed_chunks, rrf

SCHEMA = Path(__file__).with_name("schema.sql")
CHUNK_COLUMNS = "c.document_id,c.ordinal,c.page,c.region,c.body,d.filename,r.revision"


class Store:
    def __init__(self, dsn: str):
        self.dsn = dsn

    @contextmanager
    def connect(self):
        with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5) as connection:
            yield connection

    def init(self):
        with self.connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(2936241)")
            db.execute(SCHEMA.read_text())

    def enqueue(self, values, reuse=False):
        with self.connect() as db:
            if reuse:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(values[3],))
                existing = db.execute("""SELECT id,status FROM documents WHERE sha256=%s
                    AND public_url IS NOT DISTINCT FROM %s AND supplied_revision IS NOT DISTINCT FROM %s
                    AND focus_page IS NOT DISTINCT FROM %s AND mode=%s AND status<>'failed'
                    ORDER BY created_at LIMIT 1""",values[3:]).fetchone()
                if existing:
                    return existing
            db.execute(
                """INSERT INTO documents (id,filename,content,sha256,public_url,supplied_revision,focus_page,mode)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", values,
            )

        return {"id":values[0],"status":"queued"}

    def list(self):
        with self.connect() as db:
            return db.execute(
                """SELECT d.id,d.filename,d.status,d.error,d.attempts,r.revision,
                          d.intake->'source'->>'format' AS format,
                          d.intake->'source'->>'revision' AS source_revision,
                          EXISTS (SELECT 1 FROM engineering_records e
                              WHERE e.document_id=d.id AND e.kind='rail') AS board
                   FROM documents d LEFT JOIN reviews r ON r.document_id=d.id
                   ORDER BY d.created_at DESC,d.id LIMIT 100"""
            ).fetchall()

    def document(self, id):
        with self.connect() as db:
            return db.execute(
                """SELECT d.id,d.filename,d.status,d.error,d.intake,d.attempts,d.mode,r.packet
                   FROM documents d LEFT JOIN reviews r ON r.document_id=d.id WHERE d.id=%s""", (id,)
            ).fetchone()

    def source(self, id):
        with self.connect() as db:
            return db.execute("SELECT filename,content,sha256 FROM documents WHERE id=%s", (id,)).fetchone()

    def claim(self):
        with self.connect() as db:
            db.execute("""UPDATE documents SET status='failed',error='Worker lease expired',lease_until=NULL
                          WHERE status='running' AND lease_until<now() AND attempts>=2""")
            return db.execute(
                """WITH candidate AS (
                        SELECT id FROM documents WHERE attempts<2 AND
                          ((status='queued' AND available_at<=now()) OR
                           (status='running' AND lease_until<now()))
                        ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
                   UPDATE documents d SET status='running',attempts=attempts+1,
                          lease_until=now()+interval '10 minutes',error=NULL
                   FROM candidate WHERE d.id=candidate.id RETURNING d.*"""
            ).fetchone()

    def fail(self, job, error, retry=False):
        with self.connect() as db:
            db.execute(
                """UPDATE documents SET status=%s,error=%s,available_at=now()+interval '2 seconds',
                          lease_until=NULL WHERE id=%s AND attempts=%s AND status='running'""",
                ("queued" if retry and job["attempts"] < 2 else "failed", error[:500], job["id"], job["attempts"]),
            )

    def finish(self, job, intake, chunks, vectors, model, warning):
        with self.connect() as db:
            changed = db.execute(
                """UPDATE documents SET status='ready',intake=%s,error=%s,lease_until=NULL
                   WHERE id=%s AND attempts=%s AND status='running'""",
                (Jsonb(intake), warning, job["id"], job["attempts"]),
            ).rowcount
            if not changed:
                return
            with db.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO chunks(document_id,ordinal,page,region,body,embedding,embedding_model)
                       VALUES(%s,%s,%s,%s,%s,%s::vector,%s)""",
                    [(job["id"], i, chunk.page, Jsonb(chunk.region), chunk.text,
                      json.dumps(vector) if vector else None, model)
                     for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))],
                )

    def save_review(self, id, approval, mode):
        packet = approval.model_dump(mode="json")
        chunks = list(reviewed_chunks(approval))
        model = embedding_model(mode)
        warning = None
        vectors = []
        if model:
            try:
                vectors = embeddings([chunk.text for chunk in chunks], model, timeout=12)
            except ModelError:
                warning = "Review saved. Approved records are searchable by keywords while embeddings are unavailable."
        vectors.extend([None] * (len(chunks) - len(vectors)))
        with self.connect() as db:
            result = db.execute(
                """INSERT INTO reviews(document_id,revision,packet) VALUES (%s,%s,%s)
                   ON CONFLICT DO NOTHING""", (id, approval.source.revision, Jsonb(packet))
            )
            if not result.rowcount:
                return False
            with db.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO chunks(document_id,ordinal,page,region,body,embedding,embedding_model)
                       VALUES(%s,%s,%s,%s,%s,%s::vector,%s)""",
                    [(id, -i - 1, chunk.page, Jsonb(chunk.region), chunk.text,
                      json.dumps(vector) if vector else None, model)
                     for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))],
                )
            if warning:
                db.execute("UPDATE documents SET error=concat_ws(' ', error, %s) WHERE id=%s", (warning, id))
            for record in packet["records"]:
                db.execute(
                    """INSERT INTO engineering_records(document_id,record_id,kind,part,pin,body)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (id, record["id"], record["kind"], record.get("part"), record.get("pin"), Jsonb(record)),
                )
                if record["kind"] == "component":
                    with db.cursor() as cursor:
                        cursor.executemany("INSERT INTO component_pins VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                                           [(id, record["id"], pin) for pin in record["pins"]])
            return True

    def specs(self, part, pin=None, revision=None):
        with self.connect() as db:
            return db.execute(
                """SELECT e.document_id,e.body,r.packet->'source' AS source,
                          r.packet->>'reviewer' AS reviewer,r.packet->>'reviewed_at' AS reviewed_at
                   FROM engineering_records e JOIN reviews r ON r.document_id=e.document_id
                   WHERE e.kind='spec' AND e.part=%s
                         AND (r.revision<>'DEMO-A' OR %s::text='DEMO-A') AND (%s::text IS NULL OR e.pin=%s)
                         AND (%s::text IS NULL OR r.revision=%s)
                   ORDER BY e.pin,r.revision,e.document_id,e.record_id LIMIT 121""",
                (part, revision, pin, pin, revision, revision),
            ).fetchall()

    def search(self, query, mode, revision=None, document_id=None, size=6, timeout=60):
        model = embedding_model(mode)
        vector, warning = None, None
        if model and query.strip():
            try:
                vector = embeddings([query], model, timeout=timeout)[0]
            except ModelError:
                warning = "Semantic search unavailable. Returning keyword matches."
        where = """WHERE ((%s::text IS NULL AND r.revision<>'DEMO-A') OR r.revision=%s)
                   AND (%s::text IS NULL OR d.id=%s)"""
        params = (revision, revision, document_id, document_id)
        joins = "FROM chunks c JOIN reviews r ON r.document_id=c.document_id JOIN documents d ON d.id=c.document_id"
        with self.connect() as db:
            lexical = db.execute(
                f"""SELECT {CHUNK_COLUMNS} {joins} {where}
                   AND (c.lexical @@ plainto_tsquery('simple', %s) OR strpos(lower(c.body),lower(%s))>0)
                   ORDER BY ts_rank_cd(c.lexical,plainto_tsquery('simple',%s)) DESC,(c.ordinal<0) DESC,c.document_id,c.ordinal
                   LIMIT %s""", (*params, query, query, query, size * 3),
            ).fetchall()
            semantic = []
            if vector:
                semantic = db.execute(
                    f"""WITH compatible AS MATERIALIZED (
                         SELECT {CHUNK_COLUMNS}, c.embedding {joins} {where}
                         AND c.embedding_model=%s AND vector_dims(c.embedding)=%s
                       )
                       SELECT document_id,ordinal,page,region,body,filename,revision FROM compatible
                       ORDER BY embedding <=> %s::vector,document_id,ordinal LIMIT %s""",
                    (*params, model, len(vector), json.dumps(vector), size * 3),
                ).fetchall()
        hits = rrf([lexical, semantic], size)
        for hit in hits:
            reviewed = hit["ordinal"] < 0
            hit.update(method="reviewed record" if reviewed else "source layout",
                       review_status="approved" if reviewed else "source only")
        return {"hits": hits, "embedding": model or None, "warning": warning}

    def add_measurements(self, board_id, rows, original=None):
        with self.connect() as db:
            file_id = None
            if original is not None:
                file_id = db.execute(
                    "INSERT INTO measurement_files(board_id,filename,content,sha256) VALUES(%s,%s,%s,%s) RETURNING id",
                    (board_id, *original),
                ).fetchone()["id"]
            return [db.execute(
                """INSERT INTO measurements(board_id,rail,voltage,unit,ambient_c,sample_label,file_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (board_id, row.rail, format(row.voltage.normalize(), 'f') if row.voltage is not None else None,
                 row.unit, row.ambient_c, row.label, file_id),
            ).fetchone()["id"] for row in rows]

    def measurements(self, board_id, rail=None):
        with self.connect() as db:
            return db.execute(
                """SELECT m.id,m.rail,m.voltage,m.unit,m.ambient_c,m.sample_label,f.sha256 AS source_sha256,count(*) OVER () AS scoped_total
                   FROM measurements m LEFT JOIN measurement_files f ON f.id=m.file_id
                   WHERE m.board_id=%s AND (%s::text IS NULL OR m.rail=%s) ORDER BY m.id DESC LIMIT 100""",
                (board_id, rail, rail),
            ).fetchall()

    def measurement(self, board_id, rail, id):
        with self.connect() as db:
            return db.execute(
                """SELECT m.id,m.rail,m.voltage,m.unit,m.ambient_c,m.sample_label,f.sha256 AS source_sha256
                   FROM measurements m LEFT JOIN measurement_files f ON f.id=m.file_id
                   WHERE m.id=%s AND m.board_id=%s AND m.rail=%s""", (id, board_id, rail),
            ).fetchone()

    def report(self, report_id):
        with self.connect() as db:
            return db.execute("SELECT body FROM reports WHERE id=%s", (report_id,)).fetchone()

    def save_report(self, board_id, body):
        with self.connect() as db:
            return db.execute("INSERT INTO reports(board_id,body) VALUES (%s,%s) RETURNING id",
                              (board_id, Jsonb(body))).fetchone()["id"]
