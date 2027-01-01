# Live Testing architecture

~~~mermaid
flowchart LR
 Sources --> Frames --> Rules --> Journal[(PostgreSQL)]
 Journal --> Socket --> Scope[Live Testing]
 Journal --> Investigation --> Retrieval
 Investigation --> Journal
 Human --> Controls --> Journal
~~~

The static API and Node subprocess remain available for reference checks. A live session snapshots approved direct-load rules once. One frame represents simultaneous voltage, current and ambient channels, with missing values explicit. A journal event carries a version, UUID, session, board, server cursor, timestamp and typed payload. Frames have independent source sequences. Event order follows commits rather than device clocks. Apply additive CREATE TABLE IF NOT EXISTS statements under Store.init's existing transaction lock. No backfill or destructive downgrade. Stop the single writer before changing versions.

## Execution boundaries

~~~mermaid
sequenceDiagram
    participant Engineer
    participant Session
    participant Database
    participant Browser
    participant Agent
    Engineer->>Session: Start or post validated batch
    Session->>Session: Normalize, check and update incidents
    Session->>Database: Atomically append events and advance snapshot
    Session-->>Browser: Wake cursor consumer
    Session-->>Agent: Submit versioned incident
    Agent->>Database: Read history through fixed cursor
    Engineer->>Session: Redirect or cancel
    Session->>Database: Journal supersession or cancellation
    Agent-->>Session: Complete only if version is current
    Browser->>Database: Request report via API at committed cursor
~~~

- [service.py](../backend/workbench/live/service.py) mounts one Hub per FastAPI lifespan. The hub retains running sessions and uses weak references for idle sessions. At most 16 acquisitions run concurrently. Session.lock serializes controls, writes and publication. Session.produce paces by monotonic time and awaits durable commits. Push clients must wait for the HTTP receipt. Each batch is capped at 1,000 frames.
- [journal.py](../backend/workbench/live/journal.py) atomically checks the old cursor and writes the snapshot and contiguous events. live_sessions.board_id references an approved review. live_events has a composite session and cursor key and a kind index. The last 32 events form a bounded delivery cache. Slower readers fetch eight at a time from PostgreSQL. No unbounded subscriber queue or external broker. Each socket send has a five-second deadline. Idle heartbeats arrive about every two seconds.
- [rules.py](../backend/workbench/live/rules.py) snapshots supply_index results for the exact component, pin and document revision. It records physical KiCad terminals and confirmed visual links for the approved board. The direct-load verdict can pass with a separately unknown board design window. A new session is required to apply revised approvals. Only the selected rail has readings. Downstream reachability is potential impact.
- [agent.py](../backend/workbench/live/agent.py) analyzes a committed window asynchronously with two execution slots. Engineer requests are admitted before automatic work. The tool plan has four common calls and up to two comparisons. A 15-second context deadline and 35-second model deadline limit waiting. Transient transport failures or server errors permit one retry with a 200 ms delay. In local model mode, the model may add up to three validated read-only calls from [tools.py](../backend/workbench/live/tools.py) within 60 seconds, then selects a diagnostic check. Each finished call is journaled as a tool event, so a cancelled investigation can still be reconstructed. Retrieved text cannot authorize actions. A newer request supersedes the previous one. Human work defers automatic analysis. Changes within a batch are grouped, and the latest incident is the focus. All transitions remain in the journal.
- [Live.tsx](../ui/src/live/Live.tsx) bootstraps with recent history and resumes by cursor. It caps the rolling buffer at 20,000 frames and 120 non-sample events. A held view is a separate bounded snapshot. The scope draws synchronized minimum and maximum envelopes. Times are UTC and horizontal spacing is elapsed source time. A frame flagged delayed or out of order is spaced between its valid neighbours instead of using its own timestamp. The line breaks where sequence numbers are missing, and sparse samples are drawn as points. Inspecting an incident or history event shows its whole excerpt. Older events remain available through history, replay and exports.

## HTTP and WebSocket contract v1

Use the same origin as the UI. JSON requests require a bounded Content-Length. Replace BOARD_ID with an approved board identifier and SID with the returned session UUID. Here is a scripted manual example for the demo board.

~~~sh
base=http://127.0.0.1:8000/api/sessions
curl -fsS "$base"
curl -fsS "$base" -H 'Content-Type: application/json' -d '{"board_id":"BOARD_ID","rail":"VDD","revision":"DEMO-A","source":"manual","source_id":"bench-1"}'
curl -fsS -X POST "$base/SID/start" -d ''
stamp=$(date -u +%FT%TZ)
curl -fsS "$base/SID/measurements" -H 'Content-Type: application/json' -d "[{\"seq\":1,\"timestamp\":\"$stamp\",\"voltage\":2,\"temperature\":25}]"
curl -fsS "$base/SID/ask" -H 'Content-Type: application/json' -d '{"question":"What changed in the last 30 seconds?"}'
curl -fsS "$base/SID/measurements?after=0&only=incident,investigation"
curl -fsS -X POST "$base/SID/stop" -d ''
curl -fsS "$base/SID/report?format=html" -o report.html
~~~

| Relative to /api/sessions/SID | Behavior |
|---|---|
| GET session root | id, config without raw CSV, state and frozen rules |
| POST start, pause, resume, stop | Lifecycle transitions. Invalid transitions return 409. A server restart pauses surviving running sessions when next loaded. |
| POST reset | Stops active acquisition, creates a new session and retains prior history |
| POST scenario | `{"scenario":"droop"}` changes a synthetic generator |
| POST measurements | One to 1,000 timestamped frames. Example receipt `{"accepted":1,"duplicates":0,"gaps":0,"cursor":2}`. |
| GET measurements | Event pages in ascending order. after is exclusive, until inclusive, limit 1–100. latest=true selects the tail. only accepts comma-separated kinds. |
| POST ask | question and optional incident_id. Returns the scheduled version and evidence cutoff. |
| POST decision | action is cancel with version, auto_on, auto_off, acknowledge, suspect or resolve. Incident operations require incident_id and may add note. |
| POST notes | `{"text":"Load step to 200 mA"}` attaches test context, up to 500 characters and 10 current notes. Later investigations snapshot it as an unverified statement. |
| POST notes/NOTE_ID/withdraw | Stops using a note. The journal and finished investigations keep it. |
| POST replay | `{"after":0,"speed":2}` freezes an inclusive upper cursor. Open the socket with after, until and speed. |
| GET report | format=json or html. Streaming export through the snapshot cursor with escaped HTML and no embedded scripts. |

Connect to `ws://127.0.0.1:8000/ws/sessions/SID?after=0`. A committed event has schema_version 1, event_id, session_id, board_id, cursor, received, kind and data. The kinds are samples, control, gap, instruction, incident, review, tool, note and investigation. A tool body has version, tool, arguments, output, error and duration_ms, plus selected_by when a model chose the call. A samples body includes source, source_id, scenario, rail, optional component and rows. Rows expose seq, time, mv, ma, c, quality, flags, status and indexed decisions. A decision pair points to its check by position and its applicable evidence row by zero-based index, or null when unavailable. A heartbeat has heartbeat and status only. Persist the last contiguous cursor and reconnect after it. An impossible cursor closes with 1008. Replay caps individual idle gaps at two seconds before applying speed.

CSV requires seq and an offset-aware timestamp. Optional columns are voltage, current, temperature, voltage_unit, current_unit, temperature_unit and quality. Use V or mV, A or mA, C or F. Empty readings remain missing. Replay uses the selected rate and preserves original timestamps. Up to 10,000 rows and 524,288 characters. See [contracts.py](../backend/workbench/live/contracts.py) for allowed scenarios. Historical CSV is exempt from current wall-clock age checks. Sequence jumps and old or duplicate sequence numbers create gap events. The last accepted reading cannot be silently overwritten.
