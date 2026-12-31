"""Explicit local reader. No instrument address or command comes from the HTTP server."""

import argparse
import time
from typing import Protocol
from uuid import UUID

import httpx2 as httpx

from .contracts import Frame, now


class Instrument(Protocol):
    identity: str

    def read(self) -> dict: ...
    def close(self) -> None: ...


class Serial:
    def __init__(self, port):
        self.port = port
        self.identity = port.name

    def read(self):
        import json

        line = self.port.read_until(b"\n", 4096)
        if not line.endswith(b"\n"):
            raise TimeoutError
        values = json.loads(line)
        if not isinstance(values, dict) or "seq" in values:
            raise ValueError
        return values

    def close(self):
        self.port.close()


class Scpi:
    def __init__(self, device):
        self.device = device
        try:
            self.identity = device.query("*IDN?").strip()[:120]
        except Exception:
            device.close()
            raise

    def read(self):
        return {"voltage": float(self.device.query("FETCh?"))}

    def close(self):
        self.device.close()


class Mock:
    identity = "synthetic bench"

    def read(self):
        return {"voltage": 2.0, "current": 0.12, "temperature": 25}

    def close(self):
        pass


def frames(connect, seq, interval):
    reader = None
    try:
        while True:
            started = time.monotonic()
            seq += 1
            try:
                if reader is None:
                    reader = connect()
                    print("Reader", ascii(reader.identity), flush=True)
                values = reader.read()
                point = Frame.model_validate({"timestamp": now(), **values, "seq": seq})
            except ValueError:
                point = Frame(seq=seq, timestamp=now(), quality="invalid")
            except Exception as exc:  # noqa: BLE001 -- driver exceptions depend on the VISA backend
                print("Reader unavailable", type(exc).__name__, flush=True)
                if reader:
                    try:
                        reader.close()
                    except Exception as close_error:  # noqa: BLE001 -- disconnected driver
                        print("Close failed", type(close_error).__name__, flush=True)
                reader = None
                point = Frame(seq=seq, timestamp=now(), quality="disconnected")
            yield point
            period = interval if reader else max(1, interval)
            time.sleep(max(0, period - (time.monotonic() - started)))
    finally:
        if reader:
            reader.close()


def forward(client, path, kind, connect, count=None):
    s = client.get(path).raise_for_status().json()
    if s["config"]["source"] != kind or s["state"]["status"] != "running":
        raise ValueError("Start a matching session first")
    rate = min(s["config"]["rate"], 100)
    points = frames(connect, s["state"]["seq"], 1 / rate)
    try:
        while count is None or count > 0:
            size = max(1, rate // 10)
            if count is not None:
                size = min(count, size)
                count -= size
            batch = [next(points).model_dump(mode="json") for _ in range(size)]
            result = client.post(path + "/measurements", json=batch).raise_for_status().json()
            if result["duplicates"]:
                raise RuntimeError("Concurrent writer detected")
    finally:
        points.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("session", type=UUID)
    cli.add_argument("--kind", choices=["mock", "scpi", "serial"], default="mock")
    cli.add_argument("--device")
    cli.add_argument("--baud", type=int, default=115200)
    cli.add_argument("--port", type=int, default=8000)
    args = cli.parse_args()
    if args.kind != "mock" and not args.device:
        cli.error("Explicit --device required")
    manager = None
    if args.kind == "serial":
        import serial

        def connect():
            port = serial.Serial(None, args.baud, timeout=1)
            port.dtr = port.rts = False
            port.port = args.device
            port.open()
            return Serial(port)
    elif args.kind == "scpi":
        import pyvisa

        manager = pyvisa.ResourceManager()

        def connect():
            return Scpi(manager.open_resource(args.device, timeout=1000, open_timeout=1000))
    else:
        connect = Mock
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", trust_env=False) as client:
            forward(client, "/api/sessions/" + str(args.session), args.kind, connect)
    finally:
        if manager:
            manager.close()


if __name__ == "__main__":
    main()
