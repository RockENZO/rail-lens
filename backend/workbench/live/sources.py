import csv
import io
import math
import random
from datetime import UTC, timedelta
from decimal import Decimal

from .contracts import Frame


def parse(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("Missing or duplicated CSV headers")
    rows = [Frame.model_validate({k: v for k, v in r.items() if v != ""}) for r in reader]
    if not rows or len(rows) > 10000:
        raise ValueError("Use 1–10000 timestamped CSV records.")
    return rows


class Simulator:
    def __init__(self, config):
        self.config = config
        self.scenario = config.scenario
        self.origin = 0

    def read(self, start, count, timestamp):
        c = self.config
        result = []
        for i in range(start, start + count):
            t = (i - self.origin - 1) / c.rate
            r = random.Random((c.seed << 54) + i)
            v = round(c.nominal + 0.008 * math.sin(t * 4) + r.uniform(-0.004, 0.004), 3)
            a = round(0.12 + 0.01 * math.sin(t * 3) + r.uniform(-0.004, 0.004), 5)
            temp = round(25 + 0.4 * math.sin(t), 2)
            stamp = timestamp - timedelta(seconds=(start + count - 1 - i) / c.rate)
            q = "valid"
            s = self.scenario
            if s in ("heat", "correlated"):
                temp += min(140, t * 10)
            if s == "droop" or (s == "correlated" and t > 2):
                v -= min(0.36, (t if s == "droop" else t - 2) * 0.12)
            if s == "drop" or (s == "intermittent" and 3 <= t % 8 < 5):
                v -= 0.36
            if s == "spike" and (i - self.origin - 1) % (4 * c.rate) == 0:
                v += 4
            if s in ("missing", "invalid", "disconnected", "delayed", "out_of_order"):
                q = s
                if s in ("missing", "disconnected"):
                    v = a = temp = None
                if s in ("delayed", "out_of_order"):
                    stamp -= timedelta(seconds=10)
            result.append(
                Frame(
                    seq=i,
                    timestamp=stamp,
                    voltage=round(v, 3) if v is not None else None,
                    current=a,
                    temperature=temp,
                    quality=q,
                )
            )
        return result


def normalize(frame, received, previous, freshness, historical=False):
    stamp = frame.timestamp.astimezone(UTC)
    q = frame.quality
    age = (received - stamp).total_seconds()
    if q == "valid":
        if previous and stamp < previous:
            q = "out_of_order"
        elif not historical and abs(age) > freshness:
            q = "delayed"
        elif frame.voltage is None:
            q = "missing"
    mv = None
    if frame.voltage is not None:
        value = Decimal(str(frame.voltage)) * (1000 if frame.voltage_unit == "V" else 1)
        if value == value.to_integral_value():
            mv = int(value)
        elif q == "valid":
            q = "invalid"
    a = frame.current
    temp = frame.temperature
    return {
        "seq": frame.seq,
        "time": stamp.isoformat(),
        "mv": mv,
        "ma": None if a is None else round(a * (1000 if frame.current_unit == "A" else 1), 6),
        "c": (temp - 32) * 5 / 9 if temp is not None and frame.temperature_unit == "F" else temp,
        "quality": q,
    }
