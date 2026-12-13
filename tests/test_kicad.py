from pathlib import Path
import hashlib

import pytest

from backend.workbench.kicad import build_xml

RAW = Path("demo/sensor.xml").read_bytes()


def build(raw=RAW, revision=None):
    return build_xml(dict(content=raw, supplied_revision=revision, id="example",
                          filename="sensor.xml", public_url=None))


def test_incidence_and_flow_are_distinct():
    result = build()
    assert result.source.sha256 == hashlib.sha256(RAW).hexdigest()
    assert result.source.revision == "A"
    assert result.nets[1].terminals[0].number == "3"
    assert result.nets[1].rail_id is None
    assert [(r.source, r.target, r.pin) for r in result.candidates.records if r.kind == "edge"] == [
        ("U7", "VDD", "OUT"), ("VDD", "U9", "V+")]
    assert result.candidates.records[-1].evidence.excerpt.startswith("/export/nets/net[1]/node[2]")
    assert build(RAW.replace(b'name="VDD"', b'name="/PWR"')).nets[0].rail_id == "net.1"


@pytest.mark.parametrize("old,new", [
    (b'power_in', b'power_out'), (b'power_out', b'passive'), (b' pinfunction="V+"', b''),
    (b' pintype="power_in"', b''), (b'ALERT" pintype', b'V+" pintype'),
])
def test_ambiguous_keeps_only_connectivity(old, new):
    result = build(RAW.replace(old, new))
    assert len(result.nets[0].terminals) == 2
    assert all(r.kind == "component" for r in result.candidates.records)


@pytest.mark.parametrize("raw", [
    b"<export>", b"<!DOCTYPE export>" + RAW, RAW.replace(b'<export', b'<!DOCTYPE export><export'),
    RAW.replace(b'pin="3"', b'pin="2"'), RAW.replace(b'pin="2"', b''),
    RAW.replace(b'comp ref="U9"', b'comp ref="U7"'), RAW.replace(b'node ref="U9"', b'node ref="X"'),
    RAW.replace(b'code="2"', b'code="1"'), RAW.replace(b'/ALERT', b'VDD'),
    b' ' * 1048577, RAW.replace(b'VDD', b'\xff'),
])
def test_invalid_netlist(raw):
    with pytest.raises(ValueError):
        build(raw)


def test_conflict():
    with pytest.raises(ValueError, match="Revision"):
        build(revision="B")


@pytest.mark.parametrize("name", [b"link.1.1", b".", b"..", b"U7"])
def test_rail_ids_do_not_collide_with_components_or_edges(name):
    result = build(RAW.replace(b'name="VDD"', b'name="' + name + b'"'))
    rail = result.nets[0].rail_id
    ids = [r.id for r in result.candidates.records]
    assert len(ids) == len(set(ids))
    assert rail not in {"U7", "U9", ".", ".."}
    assert {r.target for r in result.candidates.records if r.kind == "edge" and r.source == rail} == {"U9"}
    assert next(r.label for r in result.candidates.records if r.id == rail) == name.decode()


def test_multiline_xml_value_preserves_evidence_row_alignment():
    result = build(RAW.replace(b"REG-DEMO", b"REG\nDEMO"))
    page = result.pages[0]
    rows = page.text.splitlines()
    assert len(rows) == len(page.text_blocks)
    for record in result.candidates.records:
        assert rows[round(record.evidence.region.top * len(rows))].startswith(record.evidence.excerpt)


def test_fallback_keeps_other_net_names_reserved():
    raw = RAW.replace(b'name="VDD"', b'name="/PWR"').replace(b'name="/ALERT"', b'name="net.1"')
    result = build(raw)
    assert result.nets[0].rail_id == "net.1.1"
