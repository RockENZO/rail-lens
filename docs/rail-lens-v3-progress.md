# Live Testing progress

## Phase 0 · baseline

Remote main a9e5d7c, local visual workbench 3aed959. Existing Node 5/5, Python 43/43 including isolated pgvector, TypeScript and Vite build, Chrome 2/2 with TMP116 passed. Existing retrieval has revision filters, pgvector and RRF. KiCad records require review. CSV is a batch of 100 samples and the board list returns 100 recent readings. copilot.engine starts Node per call. That path is unsuitable for streaming. Prior diagram inference misclassified rails and missed literal terminal functions. Use approved edges only. Next implement acquisition and durable cursors.

## Phase 1

Three live tests passed with pgvector including lifecycle, retained cursors and WebSocket replay. TestClient initially supplied a disallowed Host. Tests now use localhost without weakening origin checks. Next build synchronized charts.

## Phase 2

TypeScript build, six Node tests and live Chrome acquisition, freeze, reconnect, pause, stop and replay passed. Canvas uses bounded min/max envelopes. Next add streaming decisions.

## Phase 3

Four phase tests passed. In-process millivolt checks snapshot reviewed specifications, track a 64-frame window and group violations without suppressing individual FAIL results. Started a separate 1800 s acquisition soak. Next isolate investigation work.

## Phase 4

Six live tests pass including automatic investigation, model fallback, graph and time-window calls. Snapshots include the exact committed cursor and approved sources. Next exercise human priority and stale responses.

## Phase 5

Seven phase tests passed including late provider completion and recovery races. Chrome exposed lost rapid control changes. Serialized UI actions and verified acquisition, incident review, human questions, recovery and replay. Next trace selected evidence.

## Phase 6

Reviewed terminal and region mapping with interactive live network and page navigation. 32 live and KiCad tests and one Chromium flow passed. Instrument coverage next.

## Phase 7

Opt-in passive serial, fixed VISA queries and mock feed verified via test doubles. Nine live tests passed after correcting the HTTP client import to httpx2. Physical devices untested. Next benchmark.

## Phase 8

Versioned load and local model results recorded. Rechecked changed TPS7A20 revision and VIN coordinates, then reproduced 4/4 specifications and 2/2 Recall@6. Soak in progress. Next add export.

## Phase 9

Integrated live demo, incident replay and escaped HTML and JSON downloads. Ten live tests and all three Chrome scenarios passed. Inspected desktop and narrow layouts. Next harden resource limits, latency, documentation and CI.

## Phase 10 · local integration verified, endurance and remote CI pending

- [x] Added limits on resident sessions and event caches, deferred automatic work during user questions, prior-run comparison and per-event inspection. Tested restart, history beyond cache, two simultaneous loads, all simulator scenarios, timeouts and contradictory specifications.
- [x] Real Chromium workflow exercised the controls, source navigation, historical replay and both downloads. A controlled waiting provider enabled interruption and redirection. Latest sample age at draw measured 76 ms P95 in the 12-second browser run.
- [x] make setup, make dev on loopback and HTTP mock reader verified. 12 frames passed. Server shut down gracefully. make test passed 60 Python and 7 Node tests including PostgreSQL, TypeScript build and live module checks. make browser passed all 3 workflows.
- [x] Added operational scripts, API protocol, diagrams, learning guide, instrument instructions and performance records.
- [x] Acquisition soak finished on Linux and remote CI passed.
- [ ] Confirm test database shutdown with the Compose volume intact.

## Review follow-up · 2026-12-31

- [x] Voltage slope uses elapsed source time. Simulated frames are stamped on the sampling grid.
- [x] Live investigation windows use receipt time and valid timestamps. Recorded CSV uses its own valid timestamps.
- [x] A cancelled investigation keeps its slot until its context thread exits. Engineer requests go ahead of automatic work.
- [x] 67 Python tests with PostgreSQL 16 and pgvector 0.6, 7 Node tests, the UI build and the live Chromium flow passed on Linux. The two flows that need the TMP116 PDF run in CI.

## Model-selected tools · 2026-12-31

- [x] Seven typed read-only tools with argument validation, reviewed scope, a step and time budget, repeat detection and journaled calls.
- [x] Real model runs on development and held-out questions. See [evaluation](evaluation-v3.md#tool-choice-by-a-local-model).
- [x] 30-minute soaks at 20 and 1,000 frames/s with no missing frames and flat peak memory. See [performance](performance-v3.md#endurance).

## Time axis · 2027-01-01

- [x] The chart positions samples, cursor, panning and downsampling bins by source time. Missing sequences break the line.
- [x] 16 Node tests, the UI build and the live Chromium flow passed. P95 age of the newest drawn sample was 88 ms in one 12-second run at 1,000 frames/s on a four-core Linux container.

## Engineer notes · 2027-01-02

- [x] An engineer can attach up to ten notes to a session. Each later investigation stores the notes it was given and shows them as not measured. Withdrawing a note keeps the history. Verdicts, limits and fixed answers do not read notes.
- [x] Control characters in a question, note or review comment return 422. A NUL in a question used to cause a server error.
- [x] 77 Python tests, 16 Node tests, the UI build and the live Chromium flow passed locally. The effect of notes on the choices of a real local model is not measured.

## Backlog in order

1. Include the incident window in the exported waveform. The report only draws the last 64 valid readings.
2. Compare two sessions numerically side by side. The current tool finds the previous successful run and reports its passing frames only.
3. Support Chinese questions in the fixed planner. It matches English words only.
4. Test WebSocket interruption, database stalls and contradictory evidence as versioned end-to-end scenarios with recorded recovery latency.
5. Enlarge the retrieval set. Recall@6 rests on two queries.
6. Monitor more than one rail per session.
7. Provide a documented start command for machines without Docker.
8. Measure browser memory over 30 minutes.
9. Answer questions about lost or duplicated samples. The held-out model run missed this one.

Limits include one local writer, one monitored rail per session, a bounded English intent planner, diagnostic choice only for local inference, no physical device validation and no measured guarantee of sustained exact stress throughput. No hosted service or distributed database required.
