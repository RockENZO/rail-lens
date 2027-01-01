import asyncio
import csv
import logging
from collections import deque
from datetime import datetime, timedelta
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4
from weakref import WeakValueDictionary

from fastapi import HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import Field

from ...schemas import Model
from .agent import (
    Decision,
    LocalModel,
    Note,
    Question,
    Slots,
    annotate,
    decide,
    lookup,
    schedule,
    terminate,
    withdraw,
)
from .contracts import Config, Event, Frame, Scenario, now
from .journal import Journal
from .rules import Processor, compile_rules
from .sources import Simulator, normalize, parse

log = logging.getLogger(__name__)


class Control(Model):
    scenario: Scenario | None = None
    speed: float = Field(default=1, ge=0.1, le=10)
    after: int = Field(default=0, ge=0)


class Session:
    def __init__(self, hub, config, rules, sid=None, state=None):
        self.hub = hub
        self.id = sid or uuid4()
        self.config = config
        self.rules = rules
        self.state = state or {
            "status": "created",
            "cursor": 0,
            "count": 0,
            "seq": 0,
            "gaps": 0,
            "duplicates": 0,
            "scenario": config.scenario,
            "origin": 0,
            "automatic": True,
            "version": 0,
        }
        self.lock = asyncio.Lock()
        self.cache = deque(maxlen=32)
        self.changed = asyncio.Event()
        self.task = None
        self.analysis = None
        self.csv = parse(config.csv) if config.csv else None
        self.sim = Simulator(config)
        self.sim.scenario = self.state["scenario"]
        self.sim.origin = self.state["origin"]

    def public(self):
        return {
            "id": str(self.id),
            "config": self.config.model_dump(exclude={"csv"}),
            "state": self.state,
            "rules": self.rules,
        }

    async def save(self, items, **updates):
        # Caller holds the session lock. Subscribers only see committed frames.
        events = [
            Event(
                session_id=self.id,
                board_id=self.config.board_id,
                cursor=self.state["cursor"] + i,
                kind=k,
                data=d,
            ).model_dump(mode="json")
            for i, (k, d) in enumerate(items, 1)
        ]
        new = {**self.state, **updates, "cursor": events[-1]["cursor"]}
        await asyncio.to_thread(self.hub.db.commit, self.id, new, events)
        self.state = new
        if new["status"] == "running":
            self.hub.running[self.id] = self
        else:
            self.hub.running.pop(self.id, None)
        self.cache.extend(events)
        self.changed.set()
        self.changed = asyncio.Event()
        return events

    async def ingest(self, frames):
        s = self.state
        last = s["seq"]
        previous = datetime.fromisoformat(s["latest_time"]) if s.get("latest_time") else None
        rows = []
        received = now()
        gaps = duplicates = 0
        for frame in frames:
            if frame.seq <= last:
                duplicates += 1
                continue
            gaps += frame.seq - last - 1
            last = frame.seq
            row = normalize(frame, received, previous, self.config.freshness, self.csv is not None)
            if row["quality"] == "valid":
                previous = frame.timestamp
            rows.append(row)
        items = []
        if gaps or duplicates:
            items.append(
                ("gap", {"missing": gaps, "duplicates": duplicates, "previous": s["seq"], "last": last})
            )
        processor = Processor(self.config, self.rules, s)
        incidents = []
        if rows:
            cursor = s["cursor"] + len(items) + 1
            for p in rows:
                incidents.extend(processor.process(p, cursor))
            items.append(
                (
                    "samples",
                    {
                        "rows": rows,
                        "source": self.config.source,
                        "source_id": self.config.source_id,
                        "rail": self.config.rail,
                        "component": self.config.component,
                        "scenario": s["scenario"],
                    },
                )
            )
        items.extend(incidents)
        totals = self.state.get("totals", {"PASS": 0, "FAIL": 0, "UNKNOWN": 0}).copy()
        for row in rows:
            totals[row["status"]] += 1
        await self.save(
            items,
            totals=totals,
            **processor.snapshot(),
            seq=last,
            count=s["count"] + len(rows),
            processed=s.get("processed", s["count"]) + len(frames),
            gaps=s["gaps"] + gaps,
            duplicates=s["duplicates"] + duplicates,
            latest_time=previous.isoformat() if previous else None,
        )
        if incidents and self.state["automatic"] and not self.hub.closing:
            await schedule(
                self,
                "Investigate the changed incident",
                incidents[-1][1],
                True,
                changed=[event["id"] for _, event in incidents],
            )
        return {
            "accepted": len(rows),
            "duplicates": duplicates,
            "gaps": gaps,
            "cursor": self.state["cursor"],
        }

    async def produce(self):
        start = monotonic()
        wall = now()
        offset = self.state.get("processed", self.state["count"])
        try:
            while self.state["status"] == "running" and not self.hub.closing:
                await asyncio.sleep(min(0.1, max(0.05, 2 / self.config.rate)))
                async with self.lock:
                    if self.state["status"] != "running" or self.task != asyncio.current_task():
                        break
                    n = self.state.get("processed", self.state["count"])
                    due = int((monotonic() - start) * self.config.rate) + offset - n
                    if due <= 0:
                        continue
                    batch = min(due, 1000)
                    if self.csv:
                        frames = self.csv[n : n + batch]
                    else:
                        # Stamp on the sampling grid. Polling jitter would distort the measured slope.
                        stamp = wall + timedelta(seconds=(n + batch - offset) / self.config.rate)
                        behind = now() - stamp
                        if abs(behind.total_seconds()) > min(1, self.config.freshness / 2):
                            wall += behind
                            stamp += behind
                        frames = self.sim.read(n + 1, batch, stamp)
                    if not frames:
                        await self.save([("control", {"action": "eof"})], status="stopped")
                        break
                    await self.ingest(frames)
        except Exception:
            log.exception("Acquisition failure %s", self.id)
            async with self.lock:
                await self.save([("gap", {"reason": "acquisition failed, check source"})], status="paused")

    async def control(self, action, body):
        async with self.lock:
            status = self.state["status"]
            if action == "scenario" and body.scenario and self.config.source == "synthetic":
                await self.save(
                    [("control", {"action": action, "scenario": body.scenario})],
                    scenario=body.scenario,
                    origin=self.state["count"],
                )
                self.sim.scenario = body.scenario
                self.sim.origin = self.state.get("processed", self.state["count"])
            elif action in ("start", "resume") and status == ("created" if action == "start" else "paused"):
                if len(self.hub.running) >= 16:
                    raise HTTPException(429, "Pause another session before starting this one.")
                self.hub.running[self.id] = self
                try:
                    await self.save([("control", {"action": action})], status="running")
                except BaseException:
                    self.hub.running.pop(self.id, None)
                    raise
                if self.config.source in ("synthetic", "csv"):
                    self.task = asyncio.create_task(self.produce())
            elif (action == "pause" and status == "running") or (
                action == "stop" and status in ("running", "paused")
            ):
                await self.save(
                    [("control", {"action": action})], status="paused" if action == "pause" else "stopped"
                )
            else:
                raise HTTPException(409, "Invalid session transition or source.")
            return self.public()


class Hub:
    def __init__(self, store, board):
        self.store = store
        self.db = Journal(store)
        self.board = board
        # Inactive sessions live only while a socket, request or investigation owns them.
        self.sessions = WeakValueDictionary()
        self.running = {}
        self.slots = Slots(2)
        self.model = LocalModel()
        self.closing = False

    async def get(self, sid):
        session = self.sessions.get(sid)
        if session is None:
            row = await asyncio.to_thread(self.db.fetch, sid)
            session = self.sessions.get(sid)
            if session is None:
                session = Session(
                    self, Config.model_validate(row["config"]), row["rules"], sid, row["state"]
                )
                self.sessions[sid] = session
                async with session.lock:
                    if session.state.get("active"):
                        await terminate(session, "interrupted")
                    if session.state["status"] == "running":
                        await session.save(
                            [("gap", {"reason": "server restarted, resume explicitly"})], status="paused"
                        )
        return session

    async def create(self, config: Config):
        board = await asyncio.to_thread(self.board, config.board_id)
        if not any(r["kind"] == "rail" and r["id"] == config.rail for r in board["records"]):
            raise HTTPException(422, "Select a reviewed rail.")
        loads = [r for r in board["records"] if r["kind"] == "edge" and r["source"] == config.rail]
        if config.component and not any(r["target"] == config.component for r in loads):
            raise HTTPException(422, "Component must be a direct reviewed load.")
        rules = await asyncio.to_thread(compile_rules, self.store, board, config)
        try:
            session = Session(self, config, rules)
        except (ValueError, csv.Error) as exc:
            raise HTTPException(
                422, "Invalid telemetry CSV. Check header, timestamp, units and sequence."
            ) from exc
        await asyncio.to_thread(self.db.create, session)
        self.sessions[session.id] = session
        return session.public()

    async def close(self):
        self.closing = True
        for s in list(self.sessions.values()):
            async with s.lock:
                await terminate(s, "interrupted")
                if s.state["status"] == "running":
                    await s.save([("control", {"action": "shutdown"})], status="paused")
            if s.task:
                await s.task


def mount(app, store, board):
    hub = Hub(store, board)
    app.state.live = hub
    base = "/api/sessions"
    path = base + "/{sid}"
    app.post(base)(hub.create)
    app.get(base)(hub.db.recent)

    @app.get(path)
    async def read(sid: UUID):
        return (await hub.get(sid)).public()

    @app.get(path + "/report")
    async def report(sid: UUID, format: Literal["json", "html"] = "json"):
        from .report import export

        session = await hub.get(sid)
        return export(hub.db, sid, session.public(), format)

    @app.get(path + "/measurements")
    def history(
        sid: UUID,
        after: int = Query(0, ge=0),
        limit: int = Query(30, ge=1, le=100),
        latest: bool = False,
        until: int | None = None,
        only: str | None = None,
    ):
        rows = hub.db.events(sid, after, limit, latest, only.split(",") if only else None, until)
        return rows[::-1] if latest else rows

    @app.post(path + "/measurements")
    async def ingest(sid: UUID, frames: list[Frame]):
        session = await hub.get(sid)
        if not 1 <= len(frames) <= 1000:
            raise HTTPException(422, "Supply 1–1000 frames.")
        async with session.lock:
            if session.state["status"] != "running" or session.config.source not in (
                "manual",
                "serial",
                "scpi",
                "mock",
            ):
                raise HTTPException(409, "Start a push source first.")
            return await session.ingest(frames)

    @app.post(path + "/ask")
    async def ask(sid: UUID, body: Question):
        s = await hub.get(sid)
        async with s.lock:
            incident = await lookup(s, body.incident_id) if body.incident_id else None
            await schedule(s, body.question, incident)
            return s.state["active"]

    @app.post(path + "/decision")
    async def decision(sid: UUID, body: Decision):
        s = await hub.get(sid)
        async with s.lock:
            return await decide(s, body)

    @app.post(path + "/notes")
    async def note(sid: UUID, body: Note):
        s = await hub.get(sid)
        async with s.lock:
            return await annotate(s, body.text)

    @app.post(path + "/notes/{note_id}/withdraw")
    async def remove(sid: UUID, note_id: UUID):
        s = await hub.get(sid)
        async with s.lock:
            return await withdraw(s, str(note_id))

    @app.post(path + "/{action}")
    async def control(
        sid: UUID,
        action: Literal["start", "stop", "pause", "resume", "scenario", "reset", "replay"],
        body: Control | None = None,
    ):
        s = await hub.get(sid)
        body = body or Control()
        if action == "reset":
            if s.state["status"] == "running":
                await s.control("stop", body)
            return await hub.create(s.config)
        if action == "replay":
            if body.after > s.state["cursor"]:
                raise HTTPException(422, "Replay cursor is ahead of the journal.")
            return {"after": body.after, "speed": body.speed, "until": s.state["cursor"]}
        return await s.control(action, body)

    @app.websocket("/ws/sessions/{sid}")
    async def stream(
        ws: WebSocket,
        sid: UUID,
        after: int = Query(0, ge=0),
        until: int | None = Query(None, ge=0),
        speed: float = Query(1, ge=0.1, le=10),
    ):
        if ws.headers.get("origin") not in (None, "http://" + ws.headers.get("host", "")):
            return await ws.close(1008)
        try:
            s = await hub.get(sid)
        except HTTPException:
            return await ws.close(1008)
        await ws.accept()
        previous = None
        try:
            while True:
                signal = s.changed
                top = s.state["cursor"]
                if after > top or (until is not None and until > top):
                    return await ws.close(1008)
                if until is not None and after >= until:
                    return await ws.close()
                if after == top:
                    try:
                        await asyncio.wait_for(signal.wait(), 2)
                    except TimeoutError:
                        await ws.send_json({"heartbeat": top, "status": s.state["status"]})
                    continue
                if s.cache and s.cache[0]["cursor"] <= after + 1:
                    events = [e for e in s.cache if e["cursor"] > after][:8]
                else:
                    events = await asyncio.to_thread(hub.db.events, sid, after, 8)
                for event in events:
                    if event["cursor"] != after + 1:
                        return await ws.close(1011)
                    if until is not None:
                        t = datetime.fromisoformat(event["received"])
                        if previous:
                            await asyncio.sleep(max(0, min(2, (t - previous).total_seconds()) / speed))
                        previous = t
                    await asyncio.wait_for(ws.send_json(event), 5)
                    after = event["cursor"]
                    if after == until:
                        return await ws.close()
        except (TimeoutError, WebSocketDisconnect, OSError):
            return

    return hub
