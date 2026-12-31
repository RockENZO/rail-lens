# Local telemetry measurements

Apple M4 Pro, 64 GiB, macOS 27.4 arm64, Python 3.13.12, local Docker PostgreSQL with pgvector. [Protocol](benchmark-methodology.md) and [raw run](../evaluation/live/load.json). A concurrent low-rate soak and optional inference run shared this development machine.

| Offered frames/s | Frames | Actual frames/s | Batch delivery P50 / P95 / P99 ms | Gaps |
|---|---:|---:|---|---:|
| 1,000 | 20,000 | 999.87 | 16.78 / 21.32 / 22.85 | 0 |
| 10,000 | 50,000 | 9,986.39 | 33.19 / 42.22 / 88.10 | 0 |

13,000 single-frame processor calls measured 0.0024 / 0.0061 / 0.0098 ms. This meets the local rule target on one fixture. The timed workloads fell slightly short of the exact offered rates. Peak client and application process RSS reached 194,936,832 bytes. The 250 ms dashboard budget requires a separate browser measurement. Rendering can be capped at 10, 15, 20 or 30 Hz. Rate selection is not a measured frame rate.

An [actual local model call](../evaluation/live/model.json) selected ambient in 12.43 s using qwen4:35b-a3b-nvfp4 (installed ID 3586b16b4539). Selection is constrained to four follow-up checks. This single call establishes integration only. The investigator is asynchronous, and the model cannot set a measurement verdict.

## Browser timing

[Headless Chrome draw samples](../evaluation/live/draw.json) measured 12 seconds of the real synthetic source configured at 1,000 frames/s with a 15 Hz rendering cap. P95 age of the newest frame at the end of the Canvas draw was 76 ms. The browser and Python server shared the same machine clock. This met the local 250 ms objective for this run. It excludes display scan-out and does not measure the oldest sample in the batch. The interrupt test uses a waiting provider double. No model participates in this timing.

Run `RAIL_LIVE_LATENCY=/tmp/rail-draw.json TMP116_PDF=/path/to/tmp116.pdf make browser`. The Playwright observer records the timestamp placed on the canvas after drawing. For screenshots also set RAIL_LIVE_SHOTS=1. The desktop screenshot replaces docs/screens/live.png.

## Endurance

Two 30-minute runs of [soak.py](../evaluation/live/soak.py) at commit f845747 on 2026-12-31. Linux x86_64, four CPU cores, 15 GiB, Python 3.13, native PostgreSQL 16 with pgvector 0.6.

| Rate | Frames received | Stored | Missing | Peak RSS after 1 min | Peak RSS after 30 min |
|---|---:|---:|---:|---:|---:|
| [20/s](../evaluation/live/soak-20.json) | 36,001 | 36,001 | 0 | 96.4 MiB | 96.4 MiB |
| [1,000/s](../evaluation/live/soak-1000.json) | 1,799,990 | 1,799,990 | 0 | 93.5 MiB | 94.9 MiB |

Every received frame was in sequence and PASS. The peak stayed flat, so the server process held a bounded history at both rates. Both runs shared the machine with each other, the test suites and a local model. They cover the Python server and WebSocket consumer without faults, investigations or a browser. Browser memory over 30 minutes is still unmeasured. The model-selected tools were added after this commit.
