"""Streaming parser for German AdV LoD2 CityGML (CityGML 1.0 AdV profile; CityGML 2.0 tolerated).

Reads ``bldg:Building`` (and nested ``bldg:BuildingPart``) one at a time with
``lxml.etree.iterparse`` and clears each object after use, so state-wide tiles
of several hundred MB stream in constant memory.

Geometry source
---------------
AdV LoD2 files carry the real polygons in the thematic boundary surfaces
(``bldg:boundedBy/bldg:RoofSurface|WallSurface|GroundSurface|ClosureSurface/
lod2MultiSurface``); ``lod2Solid`` only references them by ``xlink:href``.
We therefore read the boundary surfaces. Only if a building (part) has *no*
boundary surface, inline polygons of ``lod2Solid`` / ``lod2MultiSurface`` are
used as surfaces of kind ``"other"`` (never both, so nothing is counted twice).

Security: files are untrusted. The parser resolves no entities, loads no DTD,
uses no network and keeps lxml's ``huge_tree`` protection on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import numpy as np
from lxml import etree

_CITYGML = ("http://www.opengis.net/citygml/1.0", "http://www.opengis.net/citygml/2.0")
_BLDG = ("http://www.opengis.net/citygml/building/1.0", "http://www.opengis.net/citygml/building/2.0")
_GEN = ("http://www.opengis.net/citygml/generics/1.0", "http://www.opengis.net/citygml/generics/2.0")
_GML = "http://www.opengis.net/gml"
_XAL = "urn:oasis:names:tc:ciq:xsdschema:xAL:2.0"
_GML_ID = f"{{{_GML}}}id"

SURFACE_KINDS = {"RoofSurface": "roof", "WallSurface": "wall", "GroundSurface": "ground",
                 "ClosureSurface": "closure", "OuterCeilingSurface": "roof", "OuterFloorSurface": "ground"}


@dataclass
class Surface:
    """One thematic boundary surface; ``polygons`` = list of rings lists [(n,3) exterior, holes...]."""
    kind: str                     # roof | wall | ground | closure | other
    gml_id: str
    polygons: list[list[np.ndarray]] = field(default_factory=list)


@dataclass
class BuildingPart:
    gml_id: str
    roof_type: str | None
    measured_height: float | None
    surfaces: list[Surface] = field(default_factory=list)


@dataclass
class LoD2Building:
    gml_id: str
    function: str | None
    roof_type: str | None
    measured_height: float | None
    generic: dict[str, str]
    address: str
    external_ref: str | None
    parts: list[BuildingPart]     # parts[0] is the Building itself (may have no surfaces)
    source_file: str = ""

    def all_surfaces(self) -> list[Surface]:
        return [s for p in self.parts for s in p.surfaces]


def _ns(el) -> tuple[str, str]:
    q = etree.QName(el)
    return q.namespace or "", q.localname


def _is(el, names: tuple, local: str) -> bool:
    ns, ln = _ns(el)
    return ln == local and ns in names


def _parse_coords(ring_el) -> np.ndarray | None:
    """gml:LinearRing with gml:posList (srsDimension 3) or a sequence of gml:pos."""
    pl = ring_el.find(f"{{{_GML}}}posList")
    if pl is not None and pl.text:
        dim = int(pl.get("srsDimension") or pl.get("dimension") or 3)
        v = np.array(pl.text.split(), dtype=np.float64)
    else:
        pos = ring_el.findall(f"{{{_GML}}}pos")
        if not pos:
            coords = ring_el.find(f"{{{_GML}}}coordinates")  # GML 2 style "x,y,z x,y,z"
            if coords is None or not coords.text:
                return None
            v = np.array(coords.text.replace(",", " ").split(), dtype=np.float64)
            dim = 3
        else:
            dim = 3
            v = np.array(" ".join(p.text or "" for p in pos).split(), dtype=np.float64)
    if dim != 3 or len(v) % 3 or len(v) < 9:
        return None
    return v.reshape(-1, 3)


def _polygons(el) -> list[list[np.ndarray]]:
    """All gml:Polygon below ``el`` -> list of [exterior, *interiors] (closing point kept)."""
    out = []
    for poly in el.iter(f"{{{_GML}}}Polygon"):
        rings = []
        ext = poly.find(f"{{{_GML}}}exterior")
        if ext is None:
            continue
        lr = ext.find(f"{{{_GML}}}LinearRing")
        r = _parse_coords(lr) if lr is not None else None
        if r is None:
            continue
        rings.append(r)
        for itr in poly.findall(f"{{{_GML}}}interior"):
            lr = itr.find(f"{{{_GML}}}LinearRing")
            r = _parse_coords(lr) if lr is not None else None
            if r is not None:
                rings.append(r)
        out.append(rings)
    return out


def _float(text) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _direct(el, names: tuple, local: str):
    for c in el:
        if isinstance(c.tag, str) and _is(c, names, local):
            return c
    return None


def _parse_part(el) -> BuildingPart:
    rt = _direct(el, _BLDG, "roofType")
    mh = _direct(el, _BLDG, "measuredHeight")
    part = BuildingPart(el.get(_GML_ID, ""), rt.text.strip() if rt is not None and rt.text else None,
                        _float(mh.text) if mh is not None else None)
    for c in el:
        if not isinstance(c.tag, str):
            continue
        ns, ln = _ns(c)
        if ns in _BLDG and ln == "boundedBy":
            for s in c:
                if not isinstance(s.tag, str):
                    continue
                sns, sln = _ns(s)
                if sns in _BLDG and sln in SURFACE_KINDS:
                    polys = _polygons(s)
                    if polys:
                        part.surfaces.append(Surface(SURFACE_KINDS[sln], s.get(_GML_ID, ""), polys))
    if not part.surfaces:  # fallback: inline geometry without thematic surfaces
        for c in el:
            if not isinstance(c.tag, str):
                continue
            ns, ln = _ns(c)
            if ns in _BLDG and ln in ("lod2Solid", "lod2MultiSurface"):
                polys = _polygons(c)
                if polys:
                    part.surfaces.append(Surface("other", part.gml_id + "_" + ln, polys))
    return part


def _address(el) -> str:
    """Street + number, locality from xAL (CityGML core:Address)."""
    out = []
    for adr in el.iter(f"{{{_XAL}}}AddressDetails"):
        street = adr.findtext(f".//{{{_XAL}}}ThoroughfareName") or ""
        num = adr.findtext(f".//{{{_XAL}}}ThoroughfareNumber") or ""
        loc = adr.findtext(f".//{{{_XAL}}}LocalityName") or ""
        s = " ".join(v for v in (street.strip(), num.strip()) if v)
        if loc.strip():
            s = f"{s}, {loc.strip()}" if s else loc.strip()
        if s and s not in out:
            out.append(s)
    return "; ".join(out)


def _parse_building(el, source_file: str) -> LoD2Building:
    fn = _direct(el, _BLDG, "function")
    generic = {}
    for c in el:
        if isinstance(c.tag, str) and _ns(c)[0] in _GEN and _ns(c)[1].endswith("Attribute"):
            v = c.find("{*}value")
            if c.get("name") and v is not None and v.text is not None:
                generic[c.get("name")] = v.text.strip()
    ext = None
    for c in el:
        if isinstance(c.tag, str) and _ns(c)[1] == "externalReference" and _ns(c)[0] in _CITYGML:
            ext = (c.findtext("{*}externalObject/{*}name") or "").strip() or None
    main = _parse_part(el)
    parts = [main]
    # BuildingPart may be nested (consistsOfBuildingPart/BuildingPart), parts of parts included
    for bp in el.iter(*(f"{{{n}}}BuildingPart" for n in _BLDG)):
        parts.append(_parse_part(bp))
    # address: building level only (parts may repeat it)
    adr_el = [c for c in el if isinstance(c.tag, str) and _ns(c)[1] == "address"]
    address = "; ".join(a for a in (_address(a) for a in adr_el) if a)
    rt_parts = [p.roof_type for p in parts if p.roof_type]
    mh_parts = [p.measured_height for p in parts if p.measured_height is not None]
    return LoD2Building(
        gml_id=el.get(_GML_ID, ""), function=fn.text.strip() if fn is not None and fn.text else None,
        roof_type=main.roof_type or (rt_parts[0] if len(set(rt_parts)) == 1 else
                                     (";".join(dict.fromkeys(rt_parts)) if rt_parts else None)),
        measured_height=main.measured_height if main.measured_height is not None
        else (max(mh_parts) if mh_parts else None),
        generic=generic, address=address, external_ref=ext, parts=parts, source_file=source_file)


def read_srs(path: str | Path) -> str | None:
    """srsName of the first gml:Envelope (or any element with srsName) in the file header."""
    for _, el in etree.iterparse(str(path), events=("start",), resolve_entities=False, no_network=True,
                                 load_dtd=False, huge_tree=False):
        if el.get("srsName"):
            return el.get("srsName")
        if _ns(el)[1] in ("Building", "cityObjectMember"):
            return None
    return None


def iter_buildings(path: str | Path) -> Iterator[LoD2Building]:
    """Yield every top-level bldg:Building of a CityGML file (streaming)."""
    path = Path(path)
    tags = [f"{{{n}}}Building" for n in _BLDG]
    ctx = etree.iterparse(str(path), events=("end",), tag=tags, resolve_entities=False, no_network=True,
                          load_dtd=False, huge_tree=False, remove_comments=True)
    for _, el in ctx:
        parent = el.getparent()
        # top-level only: a Building nested in another Building does not exist in CityGML 1/2,
        # but guard anyway
        if parent is not None and any(_is(a, _BLDG, "Building") for a in el.iterancestors()):
            continue
        yield _parse_building(el, path.name)
        el.clear()
        # free already processed siblings (cityObjectMember wrappers)
        target = parent if parent is not None and _ns(parent)[1] == "cityObjectMember" else el
        while target.getparent() is not None and target.getprevious() is not None:
            del target.getparent()[0]
