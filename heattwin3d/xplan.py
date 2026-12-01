"""Minimal, namespace-agnostic XPlanGML 5.x reader for Bebauungspläne.

Reads ``BP_Plan`` (id/name), ``BP_BaugebietsTeilFlaeche`` (zones) and,
optionally, buildable-area limits (``BP_UeberbaubareGrundstuecksFlaeche``
polygons and ``BP_BauGrenze`` / ``BP_BaugrenzeLinie`` given as polygons or
closed lines). Only gml:Polygon / gml:Surface(PolygonPatch) /
gml:MultiSurface geometries in EPSG:25832 are supported.

Matching is done on XML *local names*, so XPlanung 5.0 ... 5.4 namespaces
(``http://www.xplanung.de/xplangml/5/x``) all work. External entities and
network access are disabled (files are treated as untrusted input).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import polygonize, unary_union
from shapely.validation import make_valid

GML_NS_PREFIX = "http://www.opengis.net/gml"

# XPlanung 5.x code lists (XP_AllgArtDerBaulNutzung / XP_BesondereArtDerBaulNutzung)
ALLG_ART = {
    "1000": ("W", "Wohnbaufläche"),
    "2000": ("M", "Gemischte Baufläche"),
    "3000": ("G", "Gewerbliche Baufläche"),
    "4000": ("S", "Sonderbaufläche"),
    "9999": ("SONST", "Sonstige Baufläche"),
}
BES_ART = {
    "1000": ("WS", "Kleinsiedlungsgebiet"),
    "1100": ("WR", "Reines Wohngebiet"),
    "1200": ("WA", "Allgemeines Wohngebiet"),
    "1300": ("WB", "Besonderes Wohngebiet"),
    "1400": ("MD", "Dorfgebiet"),
    "1450": ("MDW", "Dörfliches Wohngebiet"),
    "1500": ("MI", "Mischgebiet"),
    "1550": ("MU", "Urbanes Gebiet"),
    "1600": ("MK", "Kerngebiet"),
    "1700": ("GE", "Gewerbegebiet"),
    "1800": ("GI", "Industriegebiet"),
    "2000": ("SO", "Sondergebiet Erholung"),
    "2100": ("SO", "Sonstiges Sondergebiet"),
    "3000": ("SO", "Wochenendhausgebiet"),
    "4000": ("SO", "Sondergebiet"),
    "9999": ("SONST", "Sonstiges Gebiet"),
}

# XP_ArtHoehenbezug: codes < 2000 are absolute (NHN/NN/DHHN), >= 2000 relative.
ABSOLUTE_HOEHENBEZUG = {"1000", "1100", "1200"}


@dataclass
class Hoehenangabe:
    """Parsed XP_Hoehenangabe. All heights in metres."""

    h: float | None = None
    h_min: float | None = None
    h_max: float | None = None
    h_zwingend: float | None = None
    hoehenbezug: str | None = None
    bezugspunkt: str | None = None

    @property
    def upper(self) -> float | None:
        """Upper limit: hMax, else hZwingend, else h."""
        for v in (self.h_max, self.h_zwingend, self.h):
            if v is not None:
                return v
        return None

    @property
    def is_absolute(self) -> bool:
        return self.hoehenbezug in ABSOLUTE_HOEHENBEZUG


@dataclass
class Zone:
    gml_id: str
    geometry: Polygon | MultiPolygon
    grz: float | None = None
    gfz: float | None = None
    z: int | None = None
    z_max: int | None = None
    z_zwingend: int | None = None
    hoehenangaben: list[Hoehenangabe] = field(default_factory=list)
    allg_art: str | None = None  # code
    bes_art: str | None = None  # code

    @property
    def z_upper(self) -> int | None:
        """Max number of full storeys: Zmax, else Z, else Zzwingend."""
        for v in (self.z_max, self.z, self.z_zwingend):
            if v is not None:
                return v
        return None

    @property
    def gebiet_kurz(self) -> str | None:
        if self.bes_art in BES_ART:
            return BES_ART[self.bes_art][0]
        if self.allg_art in ALLG_ART:
            return ALLG_ART[self.allg_art][0]
        return None

    @property
    def gebiet_art(self) -> str:
        """Human-readable type of land use, e.g. 'WA (Allgemeines Wohngebiet)'."""
        if self.bes_art in BES_ART:
            k, n = BES_ART[self.bes_art]
            return f"{k} ({n})"
        if self.allg_art in ALLG_ART:
            k, n = ALLG_ART[self.allg_art]
            return f"{k} ({n})"
        return "unbekannt"


@dataclass
class Plan:
    gml_id: str
    name: str
    source_file: str
    zones: list[Zone]
    buildable_limits: list[Polygon]  # Baugrenze / überbaubare Grundstücksfläche polygons
    srs_name: str | None = None


# --------------------------------------------------------------------------- helpers

def _local(el) -> str:
    return etree.QName(el).localname


def _gml_id(el) -> str:
    for k, v in el.attrib.items():
        if etree.QName(k).localname == "id":
            return v
    return ""


def _children(el, name: str):
    """Direct children with a given local name (case-insensitive)."""
    lname = name.lower()
    return [c for c in el if isinstance(c.tag, str) and _local(c).lower() == lname]


def _child_text(el, name: str) -> str | None:
    for c in _children(el, name):
        if c.text and c.text.strip():
            return c.text.strip()
    return None


def _child_float(el, name: str) -> float | None:
    t = _child_text(el, name)
    if t is None:
        return None
    try:
        return float(t.replace(",", "."))
    except ValueError:
        return None


def _child_int(el, name: str) -> int | None:
    v = _child_float(el, name)
    return None if v is None else int(round(v))


def _descendants(el, name: str):
    return [d for d in el.iter() if isinstance(d.tag, str) and _local(d) == name]


def _parse_coords(ring_el) -> list[tuple[float, float]]:
    """Coordinates of a gml:LinearRing / LineString (posList or pos)."""
    pts: list[tuple[float, float]] = []
    pos_list = _descendants(ring_el, "posList")
    if pos_list:
        pl = pos_list[0]
        dim = int(pl.get("srsDimension") or ring_el.get("srsDimension") or 2)
        vals = [float(v) for v in (pl.text or "").split()]
        for i in range(0, len(vals) - dim + 1, dim):
            pts.append((vals[i], vals[i + 1]))
    else:
        for p in _descendants(ring_el, "pos"):
            vals = [float(v) for v in (p.text or "").split()]
            pts.append((vals[0], vals[1]))
        for c in _descendants(ring_el, "coordinates"):  # legacy GML 2 style
            for tup in (c.text or "").split():
                xy = tup.split(",")
                pts.append((float(xy[0]), float(xy[1])))
    return pts


def _parse_polygon_like(el) -> Polygon | None:
    """gml:Polygon or gml:PolygonPatch -> shapely Polygon."""
    ext = _children(el, "exterior") or _children(el, "outerBoundaryIs")
    if not ext:
        return None
    shell = _parse_coords(ext[0])
    holes = [_parse_coords(i) for i in (_children(el, "interior") + _children(el, "innerBoundaryIs"))]
    if len(shell) < 3:
        return None
    return Polygon(shell, [h for h in holes if len(h) >= 3])


def parse_geometry(container) -> Polygon | MultiPolygon | None:
    """Collect all polygons below an XPlan ``position`` element."""
    polys: list[Polygon] = []
    for name in ("Polygon", "PolygonPatch"):
        for el in _descendants(container, name):
            p = _parse_polygon_like(el)
            if p is not None and not p.is_empty:
                polys.append(p)
    if not polys:
        return None
    geom = unary_union([p if p.is_valid else make_valid(p) for p in polys])
    geom = _polygonal(geom)
    return geom


def _polygonal(geom):
    """Keep only polygonal parts of a geometry."""
    if geom.is_empty:
        return None
    if isinstance(geom, (Polygon, MultiPolygon)):
        return geom
    parts = [g for g in getattr(geom, "geoms", []) if isinstance(g, (Polygon, MultiPolygon))]
    if not parts:
        return None
    return unary_union(parts)


def _parse_closed_lines(container) -> list[Polygon]:
    """Closed gml:LineString / gml:LinearRing curves -> polygons (Baugrenze as line)."""
    from shapely.geometry import LineString

    lines = []
    for name in ("LineString", "LineStringSegment"):
        for el in _descendants(container, name):
            pts = _parse_coords(el)
            if len(pts) >= 2:
                lines.append(LineString(pts))
    if not lines:
        return []
    return [p for p in polygonize(unary_union(lines)) if p.area > 0]


def _parse_hoehenangaben(zone_el) -> list[Hoehenangabe]:
    out = []
    for ha in _children(zone_el, "hoehenangabe"):
        for xp in [d for d in ha if isinstance(d.tag, str)] or [ha]:
            out.append(
                Hoehenangabe(
                    h=_child_float(xp, "h"),
                    h_min=_child_float(xp, "hMin"),
                    h_max=_child_float(xp, "hMax"),
                    h_zwingend=_child_float(xp, "hZwingend"),
                    hoehenbezug=_child_text(xp, "hoehenbezug"),
                    bezugspunkt=_child_text(xp, "bezugspunkt"),
                )
            )
    return out


# --------------------------------------------------------------------------- main API

def parse_xplan(path: str | Path) -> Plan:
    """Parse an XPlanGML 5.x file into a :class:`Plan`."""
    path = Path(path)
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, load_dtd=False)
    root = etree.parse(str(path), parser).getroot()

    plan_el = next(iter(_descendants(root, "BP_Plan")), None)
    plan_id = _gml_id(plan_el) if plan_el is not None else path.stem
    plan_name = (_child_text(plan_el, "name") if plan_el is not None else None) or path.stem

    srs = None
    for el in root.iter():
        if isinstance(el.tag, str) and el.get("srsName"):
            srs = el.get("srsName")
            break

    zones: list[Zone] = []
    for z_el in _descendants(root, "BP_BaugebietsTeilFlaeche"):
        pos = _children(z_el, "position")
        geom = parse_geometry(pos[0]) if pos else None
        if geom is None:
            continue
        zones.append(
            Zone(
                gml_id=_gml_id(z_el) or f"zone_{len(zones) + 1}",
                geometry=geom,
                # GRZ/GFZ: exact value, else the upper bound (…max)
                grz=_child_float(z_el, "GRZ") if _child_float(z_el, "GRZ") is not None else _child_float(z_el, "GRZmax"),
                gfz=_child_float(z_el, "GFZ") if _child_float(z_el, "GFZ") is not None else _child_float(z_el, "GFZmax"),
                z=_child_int(z_el, "Z"),
                z_max=_child_int(z_el, "Zmax"),
                z_zwingend=_child_int(z_el, "Zzwingend"),
                hoehenangaben=_parse_hoehenangaben(z_el),
                allg_art=_child_text(z_el, "allgemeineArtDerBaulNutzung"),
                bes_art=_child_text(z_el, "besondereArtDerBaulNutzung"),
            )
        )

    limits: list[Polygon] = []
    for name in ("BP_UeberbaubareGrundstuecksFlaeche", "BP_BauGrenze", "BP_BaugrenzeLinie"):
        for el in _descendants(root, name):
            pos = _children(el, "position")
            if not pos:
                continue
            g = parse_geometry(pos[0])
            if g is not None:
                limits.extend(list(g.geoms) if isinstance(g, MultiPolygon) else [g])
            else:
                limits.extend(_parse_closed_lines(pos[0]))

    return Plan(gml_id=plan_id, name=plan_name, source_file=path.name, zones=zones,
                buildable_limits=limits, srs_name=srs)
