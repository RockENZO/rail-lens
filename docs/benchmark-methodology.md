# Live benchmark protocol v1

Run from the root after setup with the project PostgreSQL instance running. Override RAIL_LENS_DATABASE_URL to select an isolated development database. Each process creates a fresh schema and drops only that schema on exit.

```sh
uv run --locked python -m evaluation.live.benchmark
RAIL_LENS_CHAT_MODEL=qwen4:35b-a3b-nvfp4 uv run --locked python -m evaluation.live.benchmark --model
uv run --locked python -m evaluation.live.soak 1800 20
```

[benchmark.py](../evaluation/live/benchmark.py) uses the reviewed fixture XML and DEMO-A transcription. The hashes and runtime versions accompany the output. The workload feeds synchronous TestClient POST batches at 10 Hz. Each frame contains voltage, current and ambient temperature. Time begins before building the batch and ends when the socket consumer decodes it. The loop checks every sequence and PASS, then compares the persisted count. A late batch reduces measured throughput. Quantiles use nearest rank. There is no real network, chart or model in this timing. In-process delivery bypasses browser overhead.

The rule microbenchmark replays 13 hand-labeled frames 1,000 times to measure cost, including boundary values, missing inputs, transient and sustained faults, and recovery. Positive means a failed frame. UNKNOWN is a distinct class in accuracy and a negative for FAIL detection. Transitions report the first cycle sequence numbers. Repetition improves timing resolution only. The separate investigation posts two failed frames and records evidence match, retrieval count and downstream node. The optional model run records validated output and call time. The exact prompt lives in LocalModel.advise. A failed call is visible as a deterministic provider with a trace error.

[soak.py](../evaluation/live/soak.py) runs the real clock simulator and decodes its events for 1,800 seconds, sampling peak process RSS once a minute. It excludes Docker, the browser and model servers. On macOS ru_maxrss uses bytes. On Linux it uses KiB. A test asserts continuity until the consumer deadline. A producer can commit additional rows before stop. A full run writes evaluation/live/soak.json.

Use tests/test_live.py for deterministic failure injection, concurrency, rejection and reconnection checks. Their outcomes are assertions, not AI accuracy estimates. Repeat on the intended hardware and representative channel counts before setting service objectives.
