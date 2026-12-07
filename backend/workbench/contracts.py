from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from ..review import millivolt_precision
from ..schemas import Identifier, Label, Model, Number

Mode = Literal["offline", "ollama"]
Tool = Literal["search_documents", "lookup_component_spec", "trace_upstream", "trace_downstream",
               "verify_voltage", "analyse_measurements", "generate_review_report"]


class Measurement(Model):
    rail: Identifier
    voltage: Number | None
    unit: Literal["V", "mV"] | None
    ambient_c: Annotated[float, Field(allow_inf_nan=False)] | None
    label: Label

    @model_validator(mode="after")
    def validate_voltage(self):
        if self.voltage is not None and (
            self.unit is None or not millivolt_precision(self.voltage, self.unit)
        ):
            raise ValueError("Supply V or mV and a voltage representable in whole millivolts.")
        return self


class Question(Model):
    board_id: Identifier
    rail: Identifier
    measurement_id: Annotated[int, Field(ge=1)] | None = None
    part: Label | None = None
    pin: Label | None = None
    revision: Label | None = None
    mode: Mode = "offline"
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Plan(Model):
    tools: tuple[Tool, ...] = Field(min_length=1, max_length=5)


class Explanation(Model):
    """A presentation choice over grounded fragments, with no untrusted numeric text."""
    sections: tuple[Literal["verification", "specifications", "paths", "measurements", "sources"], ...] = Field(
        min_length=1, max_length=5
    )
