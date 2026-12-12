from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, PlainSerializer, StringConstraints, model_validator

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.+-]+$")]
Number = Annotated[
    Decimal,
    Field(allow_inf_nan=False, max_digits=10, decimal_places=6),
    PlainSerializer(lambda value: format(value.normalize(), "f"), return_type=str, when_used="json"),
]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Region(Model):
    """Normalized [left, top, right, bottom], relative to the original page or image."""

    left: Annotated[float, Field(ge=0, lt=1)]
    top: Annotated[float, Field(ge=0, lt=1)]
    right: Annotated[float, Field(gt=0, le=1)]
    bottom: Annotated[float, Field(gt=0, le=1)]

    @model_validator(mode="after")
    def ordered(self):
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("Region must have positive width and height")
        return self


class Evidence(Model):
    page: Annotated[int, Field(ge=1, le=100)]
    region: Region | None
    excerpt: Label | None = None


class Interval(Model):
    minimum: Number | None
    maximum: Number | None

    @model_validator(mode="after")
    def ordered(self):
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("Minimum exceeds maximum")
        return self


class Candidate(Model):
    id: Identifier
    evidence: Evidence
    uncertainties: tuple[Label, ...] = Field(default=(), max_length=20)


class Component(Candidate):
    kind: Literal["component"]
    part: Label | None
    label: Label | None
    pins: tuple[Label, ...] = Field(max_length=100)


class Rail(Candidate):
    kind: Literal["rail"]
    label: Label | None
    voltage: Interval | None
    nominal: Number | None
    unit: Literal["V", "mV"] | None


class Edge(Candidate):
    kind: Literal["edge"]
    source: Identifier | None
    target: Identifier | None
    pin: Label | None


class Spec(Candidate):
    kind: Literal["spec"]
    part: Label | None
    pin: Label | None
    voltage: Interval
    unit: Literal["V", "mV"] | None
    rating: Literal["recommended", "absolute_maximum", "unknown"]
    conditions: Literal["unconditional", "ambient_temperature", "other", "unknown"]
    condition_text: Label | None
    ambient_c: Interval | None


Record = Annotated[Component | Rail | Edge | Spec, Field(discriminator="kind")]


class Extraction(Model):
    records: tuple[Record, ...] = Field(max_length=120)
    warnings: tuple[Label, ...] = Field(default=(), max_length=20)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({record.id for record in self.records}) != len(self.records):
            raise ValueError("Duplicate record IDs")
        return self


class TextBlock(Model):
    region: Region
    text: str


class Table(Model):
    region: Region
    rows: tuple[tuple[str | None, ...], ...]


class Page(Model):
    number: int
    width: float
    height: float
    text: str
    text_blocks: tuple[TextBlock, ...] = ()
    tables: tuple[Table, ...] = ()
    warnings: tuple[Label, ...] = ()


class Source(Model):
    id: str
    filename: Label
    format: Literal["pdf", "image", "kicad"]
    sha256: str
    public_url: HttpUrl | None
    revision: Label | None


class Review(Model):
    reviewer: Label
    revision: Label
    # Full replacement lets a reviewer correct a candidate or transcribe a missing record.
    records: tuple[Record, ...] = Field(max_length=120)


class Approved(Model):
    schema_version: Literal[1] = 1
    source: Source
    reviewer: Label
    reviewed_at: str
    records: tuple[Record, ...]


class Terminal(Model):
    ref: Identifier
    number: Label
    function: Label | None
    role: Label | None
    locator: Label


class Net(Model):
    code: Label
    name: Label
    terminals: tuple[Terminal, ...]
    rail_id: Identifier | None
