# Explicit instrument readers

Create a session in Live Testing, choose mock, serial or scpi, then Start. Copy the session UUID from the session details or GET /api/sessions. Run one local writer per session. Replace UUID and port with your local values.

```sh
uv run python -m backend.workbench.live.instrument UUID --kind mock --port 8000
uv run --with pyserial python -m backend.workbench.live.instrument UUID --kind serial --device /dev/ttyUSB0 --baud 115200
uv run --with pyvisa python -m backend.workbench.live.instrument UUID --kind scpi --device 'USB0::vendor::product::serial::INSTR'
```

Only the first command needs no equipment. Physical drivers are optional and unverified. Check instrument compatibility before connecting. Serial reads at most 4096 bytes per newline-delimited JSON object, e.g. `{"voltage":2,"temperature":25}`. Opening a serial port may toggle control lines on some systems. Use a receive-only isolated connection where this matters. VISA requires a compatible installed backend and a preconfigured DC voltmeter returning a single value in volts. Only *IDN? and FETCh? are sent. No discovery or configuration commands. A fetch alone cannot supply ambient conditions. Missing conditions yield UNKNOWN.

The companion prints identification locally. Use a stable source_id in session configuration. Polling is capped at 100 Hz with roughly 100 ms batches at higher rates. Read timeout is one second. A failed read emits disconnected and retries after a delay. An invalid value emits invalid. Ctrl-C closes the reader. Pausing acquisition rejects subsequent uploads, so restart the reader on resume. HTTP errors stop the reader visibly. Tests exercise three in-memory devices, disconnection and reconnect via the actual batch endpoint. No physical device was contacted.
