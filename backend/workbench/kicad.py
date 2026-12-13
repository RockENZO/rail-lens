"""Small KiCad XML exports. Electrical incidence is independent of power flow."""
import hashlib
import re
from collections import Counter, defaultdict
from xml.etree import ElementTree as ET

from ..main import Intake
from ..schemas import Component, Edge, Evidence, Extraction, Net, Page, Rail, Region, Source, Terminal, TextBlock

MAX_XML = 1024 * 1024
RECORD_ID = re.compile(r"[A-Za-z0-9_.+-]{1,64}")


def required(value):
    if not value or not value.strip() or value != value.strip() or len(value) > 200:
        raise ValueError("Missing or malformed XML identifier or value.")
    return value


def parse(raw):
    if len(raw) > MAX_XML or b"\x00" in raw:
        raise ValueError("Use UTF-8 XML up to 1 MiB.")
    text = raw.decode("utf-8-sig")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("XML declarations for DTDs and entities are unsupported.")
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, LookupError) as error:
        raise ValueError("Malformed netlist XML.") from error
    if root.tag != "export" or root.get("version") not in ("D", "E"):
        raise ValueError("Expected KiCad XML export D or E.")
    if any(len(root.findall(tag)) != 1 for tag in ("components", "nets")):
        raise ValueError("Expected one components and one nets section.")
    parts = {}
    for comp in root.find("components"):
        ref = required(comp.get("ref"))
        if (comp.tag != "comp" or ref in parts or ref in {".", ".."}
                or len(comp.findall("value")) != 1 or len(comp.find("value"))):
            raise ValueError("Invalid or duplicate component.")
        parts[ref] = required(comp.findtext("value"))
    names, codes, pins = set(), set(), set()
    nets = []
    for i, net in enumerate(root.find("nets"), 1):
        name, code = required(net.get("name")), required(net.get("code"))
        if net.tag != "net" or name in names or code in codes:
            raise ValueError("Invalid or duplicate net name or code.")
        names.add(name)
        codes.add(code)
        terminals = []
        for j, node in enumerate(net, 1):
            ref, number = required(node.get("ref")), required(node.get("pin"))
            if node.tag != "node" or len(node) or ref not in parts or (ref, number) in pins:
                raise ValueError("Unknown component or duplicate physical pin.")
            pins.add((ref, number))
            terminals.append(Terminal(ref=ref, number=number, function=node.get("pinfunction") or None,
                                      role=node.get("pintype") or None,
                                      locator=f"/export/nets/net[{i}]/node[{j}]"))
        if not terminals or len(pins) > 500:
            raise ValueError("Use populated nets and at most 500 terminals.")
        nets.append(Net(code=code, name=name, terminals=terminals, rail_id=None))
    if not parts or not nets or len(parts) > 120:
        raise ValueError("Expected 1–120 components and at least one net.")
    revisions = {v.text.strip() for v in root.findall("./design/sheet/title_block/rev") if v.text and v.text.strip()}
    if len(revisions) > 1:
        raise ValueError("Conflicting sheet revisions.")
    return parts, nets, next(iter(revisions), None)


def rail_ids(parts, nets):
    """Reserve original names before giving colliding names stable fallbacks."""
    occupied = set(parts) | {".", ".."}
    occupied.update(
        f"link.{i}.{j}"
        for i, net in enumerate(nets, 1)
        for j in range(1, len(net.terminals) + 1)
    )
    preferred = {
        i: net.name for i, net in enumerate(nets, 1)
        if RECORD_ID.fullmatch(net.name) and net.name not in occupied
    }
    occupied.update(preferred.values())
    for i in range(1, len(nets) + 1):
        if i not in preferred:
            candidate = f"net.{i}"
            suffix = 0
            while candidate in occupied:
                suffix += 1
                candidate = f"net.{i}.{suffix}"
            preferred[i] = candidate
            occupied.add(candidate)
    return preferred


def build_xml(job):
    parts, nets, rev = parse(job["content"])
    if rev and job["supplied_revision"] and rev != job["supplied_revision"]:
        raise ValueError("Revision conflicts with XML.")
    source = Source(id=job["id"], filename=job["filename"], format="kicad",
                    sha256=hashlib.sha256(job["content"]).hexdigest(),
                    public_url=job["public_url"], revision=rev or job["supplied_revision"])
    by_ref = defaultdict(list)
    for net in nets:
        for pin in net.terminals:
            by_ref[pin.ref].append(pin)
    counts = Counter((p.ref, p.function) for net in nets for p in net.terminals)
    # A virtual page has one normalized row per component, net and terminal.
    height = len(parts) + len(nets) + sum(len(n.terminals) for n in nets)
    blocks = []

    def cite(text):
        text = " ".join(text.split())
        index = len(blocks)
        region = Region(left=0, right=1, top=index / height, bottom=(index + 1) / height)
        blocks.append(TextBlock(region=region, text=text))
        return Evidence(page=1, region=region, excerpt=text[:200])

    records = []
    ids = rail_ids(parts, nets)
    for i, (ref, part) in enumerate(parts.items(), 1):
        pins = tuple(dict.fromkeys(p.function for p in by_ref[ref] if p.function))
        records.append(Component(kind="component", id=ref, label=ref, part=part, pins=pins,
                                 evidence=cite(f"/export/components/comp[{i}] {ref} {part}")))
    for i, net in enumerate(nets, 1):
        evidence = cite(f"/export/nets/net[{i}] {net.code} {net.name}")
        roles = Counter(p.role for p in net.terminals)
        eligible = (roles["power_out"] == 1 and roles["power_in"] >= 1
                    and set(roles) == {"power_out", "power_in"}
                    and len({p.ref for p in net.terminals}) == len(net.terminals)
                    and all(p.function and counts[p.ref, p.function] == 1 for p in net.terminals))
        rail = ids[i]
        if eligible:
            nets[i-1] = net.model_copy(update={"rail_id": rail})
            records.append(Rail(kind="rail", id=rail, label=net.name, voltage=None, nominal=None,
                                unit=None, evidence=evidence))
        for j, pin in enumerate(net.terminals, 1):
            location = cite(f"{pin.locator} {pin.ref}.{pin.number} {pin.function or '?'} {pin.role or '?'}")
            if eligible:
                start, end = (pin.ref, rail) if pin.role == "power_out" else (rail, pin.ref)
                records.append(Edge(kind="edge", id=f"link.{i}.{j}", source=start, target=end,
                                    pin=pin.function, evidence=location))
    page = Page(number=1, width=1, height=height, text="\n".join(b.text for b in blocks), text_blocks=blocks)
    return Intake(source=source, pages=(page,), nets=nets, extractor="KiCad XML · normalized rows",
                  candidates=Extraction(records=records, warnings=(
                      "Verify component values as part numbers and confirm each proposed power direction.",
                      "Nets without a rail ID are connectivity only. Pin numbers are source identifiers.",
                  )))
