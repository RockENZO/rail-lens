# From a voltage sample to an investigation

Start with [the demo](demo-walkthrough.md#investigating-an-intermittent-power-rail-failure). Trigger a droop, download JSON and find the first failing row. Its seq is the instrument's sequence. Its parent event cursor orders that entire batch among human actions, investigations and incident transitions. These numbers answer different questions.

## 1. Why stream

Polling once a second makes a short fault hard to see. Polling history by cursor can recover it, at the cost of repeated requests. Server-sent events (SSE) provide one-way text delivery and reconnection. WebSocket provides a persistent message channel with explicit close codes and playback pacing. Rail Lens uses the socket for observation. Independent HTTP requests carry control commands, so a slow chart reader need not block a human stop request.

Read [contracts.py](../backend/workbench/live/contracts.py) and [sources.py](../backend/workbench/live/sources.py). Simulator.read seeds each frame using the session seed and sequence. Changing batch boundaries preserves the generated values. A CSV supplies historical timestamps. Manual inputs and [instruments](hardware-adapters.md) use the same validated Frame. normalize converts volts to integral millivolts, amps to milliamps and Fahrenheit to Celsius. A measurement that cannot be represented exactly in whole millivolts becomes invalid. Sensor time, receipt time and quality remain separate.

## 2. Follow the producer

In [service.py](../backend/workbench/live/service.py), asyncio schedules coroutines cooperatively. Each await can let another task run. Blocking database operations go through asyncio.to_thread so the loop can handle WebSocket traffic. A per-session lock defines a total order for updates. Session.produce computes a due count from elapsed monotonic time and awaits Session.ingest before generating another batch. Backpressure here means waiting for the sink to catch up. A slow database can delay the simulator. The simulation does not model an instrument's internal hardware FIFO.

Session.save creates events, awaits a transaction, then wakes consumers. A short deque holds recent committed events. When a consumer lags, it reads older pages from the journal. This turns a bound on RAM into extra disk reads. Real instruments that overrun their buffers must expose gaps or quality information at the source. A missing sequence and a missing voltage field are distinct.

## 3. Read the time series

[Journal.commit](../backend/workbench/live/journal.py) updates live_sessions only when the previous cursor matches. Each live_events record stores a batch or a transition as JSONB. Grouping samples shares database round trips and WAL overhead. The key (session_id, cursor) makes forward reads cheap. For a large multi-user warehouse, typed columns, partitioning by time, retention and rollups can reduce storage and aggregation costs. This release keeps all events until the operator manages storage.

A repeated source sequence cannot double-count a reading. The gap record still audits retries. A new sequence bearing an old timestamp is kept with downgraded quality. Reconnecting clients use the last consumed event cursor, and replay fixes an upper cursor to prevent newly arriving data from extending the playback. Reset creates a separate run. [report.py](../backend/workbench/live/report.py) uses a server cursor to stream a consistent export without assembling every sample in memory.

## 4. Derive a decision

A KiCad net groups electrically connected pins. A directed supply edge adds reviewed direction. Follow [compile_rules](../backend/workbench/live/rules.py) into [supply_index](../backend/workbench/copilot.py). Exact part, pin and revision select approved recommended operating records. Conflicting records with identical conditions block that lookup. Overlapping temperature intervals can describe alternative valid ranges under the existing static semantics. An absolute maximum rating cannot establish a recommended window.

Processor.process checks bounds inclusively. It returns UNKNOWN for absent required ambient information or unreliable readings. Voltage measured before a converter does not establish the output. A failed reading on the monitored rail warns of exposure at the load. It does not demonstrate a broken component.

The window contains the last 64 valid voltage readings. Each monotonic deque removes dominated values at its tail and expired samples at its head. Every value enters and leaves once, so maintenance within a batch is amortized constant time. Rebuilding the small deques from the saved snapshot costs at most 64 insertions per batch. The slope flag divides the change by the elapsed source time between consecutive valid readings. Equal timestamps produce no slope. Sequence numbers only count frames, so they never stand in for time.

A first failure is visible immediately. By default two consecutive failures open an incident. An excursion of at least 500 mV from the rolling mean can open a failing spike immediately. Acknowledgment records human attention. Recovery requires consecutive passing readings inside the hysteresis margin. A human can resolve a recovered incident. Choosing a margin larger than half the window can prevent recovery. These defaults are demo policy and need calibration for a real board.

## 5. Separate evidence and inference

[agent.py](../backend/workbench/live/agent.py) builds typed Tool objects from a bounded question plan. context reads through a fixed committed cursor, with a 20,000-frame cap. graph uses a queue and a visited set to trace both directions in O(vertices + edges). Measurement and graph tools cannot command equipment. compare tests whether a rise of at least 1 °C preceded undervoltage. Common causes and sensor artifacts remain possible even when timing aligns.

Search combines text matches and optional pgvector neighbors. In [Store.search](../backend/workbench/store.py) approved document and revision filters run before ranking. Reciprocal rank fusion adds a term 1/(k + rank) for each result list containing the passage. This allows unlike score scales to contribute without treating a similarity as a probability. Search passages provide context. Only structured approved rows define the numeric rules.

The deterministic tool trace contains arguments, outputs and durations. In local model mode the fixed plan always runs first. explore then lets the model request up to three more reads within 60 seconds. [tools.py](../backend/workbench/live/tools.py) defines each call as a typed variant. validate refuses unknown tools, extra or out-of-range arguments, and any component or node outside the reviewed snapshot. A refusal is recorded and uses up a step. A repeated call ends the loop. render turns each result into a fixed sentence, so the model decides what to look at and never writes a number or a citation. Free text from the model is dropped. digest withholds document text from the prompt because an uploaded page could contain instructions. LocalModel.advise then selects one follow-up check. A model outage leaves the same numeric verdict and the fixed evidence.

An engineer can attach notes such as a load step or a supply change. schedule copies the current notes into the job, so a later edit cannot change what a finished investigation saw. They appear beside the findings as statements and reach the local model as unverified evidence. Limits, verdicts and fixed answers never read them.

The first version constrained the model with one JSON grammar covering every tool. A 3B model then chose compare_sessions for every question. Native tool calling with the same model and questions fixed this, which is why select uses it. Only a run against a real model exposed the problem. For broader model and diagram concepts see the [visual learning guide](learning-guide-v3.md) and [Chinese edition](learning-guide-v3.zh-CN.md).

## 6. Interrupt safely

schedule assigns a version before launching investigate. A new question cancels prior work. A late provider may still return, so publication checks the active job under the same lock used to cancel it. A cancelled thread may finish its current read in the background. Lease keeps the investigation slot until that thread exits, so repeated redirects cannot pile up workers beside the ones that commit measurements. Slots is a priority queue that admits an engineer's request before automatic work. A result lacking current ownership cannot replace the new analysis. See test_human_priority in [test_live.py](../tests/test_live.py). A browser freeze, acquisition pause, auto-analysis pause and individual cancellation change four independent states.

## 7. Measure and scale

[Scope.tsx](../ui/src/live/Scope.tsx) draws all channels against one cursor. [data.ts](../ui/src/live/data.ts) keeps a ring buffer and preserves extrema, invalid bins and decision markers during downsampling. Larger windows trade temporal resolution for context. Timing at the WebSocket boundary excludes drawing. [Performance measurements](performance-v3.md) distinguish these costs.

One local process owns the running sessions. Adding workers without ownership would risk duplicate producers and spurious restart handling. First measure database serialization, loop delay, history query times and consumer lag. For multiple machines, assign a fenced owner per session, add durable wakeups for other readers and isolate model jobs on a bounded scheduler. Keep the event cursor and approved snapshot as the recovery contract.
