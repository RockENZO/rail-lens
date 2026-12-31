from datetime import datetime, timezone
from typing import Literal, Protocol
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, model_validator

from ...schemas import Identifier, Label, Model
from ..contracts import Mode

Scenario = Literal['normal','droop','drop','spike','intermittent','heat','correlated','missing','disconnected','invalid','delayed','out_of_order']
Quality = Literal['valid','missing','invalid','disconnected','delayed','out_of_order']


def now():
    return datetime.now(timezone.utc)


class Frame(Model):
    seq: int = Field(ge=1,le=2**53-1)
    timestamp: AwareDatetime
    voltage: float|None = Field(default=None,allow_inf_nan=False,ge=-1e6,le=1e6)
    current: float|None = Field(default=None,allow_inf_nan=False,ge=-1e6,le=1e6)
    temperature: float|None = Field(default=None,allow_inf_nan=False,ge=-1e4,le=1e4)
    voltage_unit: Literal['V','mV']='V'
    current_unit: Literal['A','mA']='A'
    temperature_unit: Literal['C','F']='C'
    quality: Quality='valid'


class Config(Model):
    board_id: Identifier
    rail: Identifier
    component: Identifier|None=None
    revision: Label|None=None
    source: Literal['synthetic','csv','manual','serial','scpi','mock']='synthetic'
    source_id: Identifier='simulator-01'
    rate: int=Field(default=20,ge=1,le=10000)
    seed: int=Field(default=7,ge=0,le=2**31)
    nominal: float=Field(default=2,gt=0,le=1000,allow_inf_nan=False)
    scenario: Scenario='normal'
    mode: Mode='offline'
    debounce: int=Field(default=2,ge=1,le=100)
    hysteresis_mv: int=Field(default=15,ge=0,le=1000)
    freshness: float=Field(default=5,gt=0,le=3600)
    csv: str|None=Field(default=None,max_length=524288)

    @model_validator(mode='after')
    def check_source(self):
        if (self.source=='csv') != bool(self.csv):
            raise ValueError('Only CSV sessions require CSV text.')
        return self


class Event(Model):
    schema_version: Literal[1]=1
    event_id: UUID=Field(default_factory=uuid4)
    session_id: UUID
    board_id: Identifier
    cursor: int=Field(gt=0)
    received: AwareDatetime=Field(default_factory=now)
    kind: Literal['samples','control','incident','instruction','investigation','review','gap']
    data: dict


class MeasurementSource(Protocol):
    def read(self, start:int, count:int, timestamp:datetime)->list[Frame]: ...
