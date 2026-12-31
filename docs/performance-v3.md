# Local telemetry measurements

Apple M4 Pro, 64 GiB, macOS 27.4 arm64, Python 3.13.12, local Docker PostgreSQL with pgvector. [Protocol](benchmark-methodology.md) and [raw run](../evaluation/live/load.json). A concurrent low-rate soak and optional inference run shared this development machine.

| Offered frames/s | Frames | Actual frames/s | Batch delivery P50 / P95 / P99 ms | Gaps |
|---|---:|---:|---|---:|
| 1,000 | 20,000 | 999.87 | 16.78 / 21.32 / 22.85 | 0 |
| 10,000 | 50,000 | 9,986.39 | 33.19 / 42.22 / 88.10 | 0 |

13,000 single-frame processor calls measured 0.0024 / 0.0061 / 0.0098 ms. This meets the local rule target on one fixture. The timed workloads fell slightly short of the exact offered rates. Peak client and application process RSS reached 194,936,832 bytes. The 250 ms dashboard budget requires a separate browser measurement. Rendering can be capped at 10, 15, 20 or 30 Hz. Rate selection is not a measured frame rate.

An [actual local model call](../evaluation/live/model.json) selected ambient in 12.43 s using qwen4:35b-a3b-nvfp4 (installed ID 3586b16b4539). Selection is constrained to four follow-up checks. This single call establishes integration only. The investigator is asynchronous, and the model cannot set a measurement verdict.
