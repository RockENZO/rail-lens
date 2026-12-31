"""One snapshot and a contiguous event range commit together. Cursors are session-local."""

from fastapi import HTTPException
from psycopg.types.json import Jsonb


class Journal:
    def __init__(self, store):
        self.store = store

    def create(self, session):
        with self.store.connect() as db:
            db.execute(
                "INSERT INTO live_sessions(id,board_id,config,rules,state) VALUES(%s,%s,%s,%s,%s)",
                (
                    session.id,
                    session.config.board_id,
                    Jsonb(session.config.model_dump()),
                    Jsonb(session.rules),
                    Jsonb(session.state),
                ),
            )

    def commit(self, sid, state, events):
        with self.store.connect() as db:
            if not db.execute(
                """UPDATE live_sessions SET state=%s WHERE id=%s
                        AND (state->>'cursor')::bigint=%s""",
                (Jsonb(state), sid, events[0]["cursor"] - 1),
            ).rowcount:
                raise RuntimeError("Session cursor changed")
            with db.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO live_events VALUES(%s,%s,%s,%s)",
                    [(sid, e["cursor"], e["kind"], Jsonb(e)) for e in events],
                )

    def fetch(self, sid):
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM live_sessions WHERE id=%s", (sid,)).fetchone()
            if not row:
                raise HTTPException(404, "Session not found")
            return row

    def recent(self):
        with self.store.connect() as db:
            return db.execute("""SELECT id,board_id,config-'csv' AS config,created,
                              state->>'status' AS status FROM live_sessions ORDER BY created DESC LIMIT 100""").fetchall()

    def events(self, sid, after=0, limit=50, reverse=False, kinds=None, until=None):
        order = "DESC" if reverse else "ASC"
        with self.store.connect() as db:
            rows = db.execute(
                f"""SELECT body FROM live_events WHERE session_id=%s AND cursor>%s
                         AND (%s::text[] IS NULL OR kind=ANY(%s::text[]))
                         AND (%s::bigint IS NULL OR cursor<=%s)
                         ORDER BY cursor {order} LIMIT %s""",
                (sid, after, kinds, kinds, until, until, limit),
            ).fetchall()
        return [r["body"] for r in rows]
