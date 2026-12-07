from datetime import datetime, timezone
from decimal import Decimal

from .schemas import Approved, Component, Edge, Extraction, Rail, Review, Source, Spec


def complete(interval):
    return interval is not None and interval.minimum is not None and interval.maximum is not None


def millivolt_precision(value: Decimal, unit: str) -> bool:
    scaled = value * (1000 if unit == "V" else 1)
    return scaled == scaled.to_integral_value()


def validate_rail(rail: Rail) -> None:
    if not rail.label:
        raise ValueError(f"{rail.id}: enter a rail label.")
    minimum = rail.voltage.minimum if rail.voltage else None
    maximum = rail.voltage.maximum if rail.voltage else None
    values = [value for value in (minimum, rail.nominal, maximum) if value is not None]
    if values and (rail.unit is None or any(not millivolt_precision(value, rail.unit) for value in values)):
        raise ValueError(f"{rail.id}: supply a voltage unit and use whole millivolts.")
    # This ordered list also checks the nominal against either bound on a partial rail.
    if values != sorted(values):
        raise ValueError(f"{rail.id}: nominal voltage must be within the reviewed rail bounds.")


def approve(source: Source, page_count: int, review: Review) -> Approved:
    records = Extraction(records=review.records).records
    if not records:
        raise ValueError("Choose at least one record to approve.")
    if source.revision and source.revision != review.revision:
        raise ValueError("Review revision must match the intake revision.")
    nodes = {item.id: item for item in records if isinstance(item, (Component, Rail))}
    has_specs = any(isinstance(item, Spec) for item in records)
    url = source.public_url
    if has_specs and (url is None or url.scheme != "https" or url.username or url.password):
        raise ValueError("A public HTTPS document URL without credentials is required for a specification.")
    edges = set()
    for item in records:
        if item.uncertainties or not item.evidence.region or item.evidence.page > page_count:
            raise ValueError(f"{item.id}: resolve uncertainties and cite an existing page region.")
        if isinstance(item, Component) and not (item.part and item.label):
            raise ValueError(f"{item.id}: enter a component label and part number.")
        if isinstance(item, Rail):
            validate_rail(item)
        if isinstance(item, Edge):
            start, end = nodes.get(item.source), nodes.get(item.target)
            if start is None or end is None or type(start) is type(end):
                raise ValueError(f"{item.id}: include two distinct endpoints of opposite kinds.")
            component = start if isinstance(start, Component) else end
            if item.pin not in component.pins:
                raise ValueError(f"{item.id}: use a reviewed component pin.")
            connection = (item.source, item.target, item.pin)
            if connection in edges:
                raise ValueError(f"{item.id}: duplicate directed edge.")
            edges.add(connection)
        if isinstance(item, Spec):
            if not (item.part and item.pin and item.unit and complete(item.voltage)):
                raise ValueError(f"{item.id}: enter the part, pin, unit and both voltage bounds.")
            if not all(millivolt_precision(value, item.unit) for value in (item.voltage.minimum, item.voltage.maximum)):
                raise ValueError(f"{item.id}: voltage bounds must use whole millivolts.")
            if item.rating != "recommended":
                raise ValueError(f"{item.id}: only recommended operating limits can enter verification.")
            if item.conditions == "ambient_temperature" and complete(item.ambient_c) and item.condition_text:
                continue
            if item.conditions != "unconditional" or item.ambient_c is not None or item.condition_text is not None:
                raise ValueError(f"{item.id}: review the applicability or keep the specification pending.")

    return Approved(
        source=source.model_copy(update={"revision": review.revision}),
        reviewer=review.reviewer, reviewed_at=datetime.now(timezone.utc).isoformat(),
        records=records,
    )
