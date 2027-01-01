from datetime import UTC, datetime
from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4

from pydantic import (
    AwareDatetime,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from ...schemas import Identifier, Label, Model
from ..contracts import Mode

Scenario = Literal[
    "normal",
    "droop",
    "drop",
    "spike",
    "intermittent",
    "heat",
    "correlated",
    "missing",
    "disconnected",
    "invalid",
    "delayed",
    "out_of_order",
]
Quality = Literal["valid", "missing", "invalid", "disconnected", "delayed", "out_of_order"]

# PostgreSQL JSON cannot store NUL. Other control characters have no place in typed text.
Prose = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=500, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]*$"
    ),
]


def now():
    return datetime.now(UTC)


class Frame(Model):
    seq: int = Field(ge=1, le=2**53 - 1)
    timestamp: AwareDatetime
    voltage: float | None = Field(default=None, allow_inf_nan=False, ge=-1e6, le=1e6)
    current: float | None = Field(default=None, allow_inf_nan=False, ge=-1e6, le=1e6)
    temperature: float | None = Field(default=None, allow_inf_nan=False, ge=-1e4, le=1e4)
    voltage_unit: Literal["V", "mV"] = "V"
    current_unit: Literal["A", "mA"] = "A"
    temperature_unit: Literal["C", "F"] = "C"
    quality: Quality = "valid"

    @field_validator("seq", "voltage", "current", "temperature", "timestamp", mode="before")
    @classmethod
    def reject_bool(cls, value):
        if isinstance(value, bool):
            raise ValueError("Booleans are not readings.")  # noqa: TRY004 -- Pydantic reports ValueError as 422
        return value


class Config(Model):
    board_id: Identifier
    rail: Identifier
    component: Identifier | None = None
    revision: Label | None = None
    source: Literal["synthetic", "csv", "manual", "serial", "scpi", "mock"] = "synthetic"
    source_id: Identifier = "simulator-01"
    rate: int = Field(default=20, ge=1, le=10000)
    seed: int = Field(default=7, ge=0, le=2**31)
    nominal: float = Field(default=2, gt=0, le=1000, allow_inf_nan=False)
    scenario: Scenario = "normal"
    mode: Mode = "offline"
    debounce: int = Field(default=2, ge=1, le=100)
    hysteresis_mv: int = Field(default=15, ge=0, le=1000)
    freshness: float = Field(default=5, gt=0, le=3600)
    csv: str | None = Field(default=None, max_length=524288)

    @model_validator(mode="before")
    @classmethod
    def identify(cls, values):
        if (
            isinstance(values, dict)
            and "source_id" not in values
            and values.get("source", "synthetic") != "synthetic"
        ):
            return {**values, "source_id": str(values["source"]) + "-01"}
        return values

    @model_validator(mode="after")
    def check_source(self):
        if (self.source == "csv") != bool(self.csv):
            raise ValueError("Only CSV sessions require CSV text.")
        return self


class Event(Model):
    schema_version: Literal[1] = 1
    event_id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    board_id: Identifier
    cursor: int = Field(gt=0)
    received: AwareDatetime = Field(default_factory=now)
    kind: Literal[
        "samples", "control", "incident", "instruction", "investigation", "tool", "review", "gap", "note"
    ]
    data: dict

    @model_validator(mode="after")
    def payload(self):
        required = {
            "samples": {"rows", "source", "source_id", "rail"},
            "incident": {"id", "component", "status", "first", "spec"},
            "review": {"id", "action", "status"},
            "control": {"action"},
            "instruction": {"question"},
            "investigation": {"version", "through", "status", "question"},
            "tool": {"version", "tool", "arguments", "error"},
            "gap": set(),
            "note": {"id", "action", "text"},
        }
        if required[self.kind].difference(self.data):
            raise ValueError("Incomplete event payload.")
        if self.kind == "gap" and not ({"reason", "missing", "duplicates"} & self.data.keys()):
            raise ValueError("Missing gap details.")
        if self.kind == "samples" and not 1 <= len(self.data["rows"]) <= 1000:
            raise ValueError("Invalid frame count.")
        return self


class MeasurementSource(Protocol):
    def read(self, start: int, count: int, timestamp: datetime) -> list[Frame]: ...
