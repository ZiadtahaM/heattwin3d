"""Regulatory envelope and headroom calculation.

For every BP_BaugebietsTeilFlaeche ("zone"):

* ``area_m2``            zone area (proxy for the Grundstücksfläche to which GRZ/GFZ refer)
* ``footprint``          zone polygon, clipped by Baugrenze/überbaubare Grundstücksfläche if present
* ``buildable_area_m2``  min(GRZ * area, footprint area)  (BauNVO §19)
* ``height_max_m``       min(Hmax, Z * storey_height) of whichever is given (BauNVO §16, §18, §20)
* ``gfa_allowed_m2``     GFZ * area  (BauNVO §20)
* ``envelope_volume_m3`` footprint area * height_max_m (the extruded 3D envelope)

Missing attributes are *defaulted*, never silently: every defaulted value
is listed in ``data_gap`` and lowers ``confidence``:

* 0 of {GRZ, GFZ, height} defaulted -> high, 1 -> medium, >= 2 -> low
* a default that could not use the Gebietsart (unknown type) -> low

Defaults for GRZ/GFZ are the BauNVO §17 "Orientierungswerte für Obergrenzen"
for the Baugebiet type. Default height if neither Z nor a usable
Hoehenangabe exists: Z = ceil(GFZ / GRZ) storeys (a geometric consequence of
the two ratios, not a legal value).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree
from shapely.validation import make_valid

from . import DEFAULT_STOREY_HEIGHT_M, LEGAL_REF
from .xplan import Plan, Zone

# BauNVO §17 (Fassung 2021) Orientierungswerte: (GRZ, GFZ) per Baugebiet
BAUNVO_17 = {
    "WS": (0.2, 0.4),
    "WR": (0.4, 1.2),
    "WA": (0.4, 1.2),
    "WB": (0.6, 1.6),
    "MD": (0.6, 1.2),
    "MDW": (0.6, 1.2),
    "MI": (0.6, 1.2),
    "MU": (0.8, 3.0),
    "MK": (1.0, 3.0),
    "GE": (0.8, 2.4),
    "GI": (0.8, 2.4),
    "SO": (0.8, 2.4),  # §17 lists 0.8/2.4 for "sonstige Sondergebiete"
    # Bauflächen (allgemeine Art) -> most permissive typical Baugebiet of that class is NOT
    # used; we use the most common one to stay conservative and flag it as defaulted.
    "W": (0.4, 1.2),
    "M": (0.6, 1.2),
    "G": (0.8, 2.4),
    "S": (0.8, 2.4),
}
FALLBACK_GRZ_GFZ = (0.4, 1.2)  # used only when the Gebietsart is unknown


@dataclass
class ZoneResult:
    zone: Zone
    plan_id: str
    source: str
    footprint: Polygon | MultiPolygon
    area_m2: float
    footprint_area_m2: float
    buildable_area_m2: float
    grz: float
    gfz: float
    z_max: int | None  # None = not given and not derivable
    height_max_m: float
    gfa_allowed_m2: float
    envelope_volume_m3: float
    existing_volume_m3: float = 0.0
    existing_floor_area_m2: float = 0.0
    existing_building_ids: list[str] = field(default_factory=list)
    defaulted: list[str] = field(default_factory=list)  # attribute names that were defaulted
    notes: list[str] = field(default_factory=list)  # data_gap free-text items
    unknown_type_default: bool = False

    @property
    def zone_id(self) -> str:
        return self.zone.gml_id

    @property
    def headroom_m3(self) -> float:
        return max(0.0, self.envelope_volume_m3 - self.existing_volume_m3)

    @property
    def headroom_gfa_m2(self) -> float:
        return max(0.0, self.gfa_allowed_m2 - self.existing_floor_area_m2)

    @property
    def confidence(self) -> str:
        n = len(self.defaulted)
        if n == 0 and not self.unknown_type_default:
            return "high"
        if n == 1 and not self.unknown_type_default:
            return "medium"
        return "low"

    @property
    def data_gap(self) -> str:
        return "; ".join(self.notes)

    def record(self) -> dict:
        """Flat property record (matches schema/xplan_zone.schema.json)."""
        return {
            "plan_id": self.plan_id,
            "zone_id": self.zone_id,
            "gebiet_art": self.zone.gebiet_art,
            "grz": round(self.grz, 4),
            "gfz": round(self.gfz, 4),
            "z_max": self.z_max if self.z_max is not None else -1,
            "height_max_m": round(self.height_max_m, 3),
            "area_m2": round(self.area_m2, 2),
            "footprint_area_m2": round(self.footprint_area_m2, 2),
            "buildable_area_m2": round(self.buildable_area_m2, 2),
            "gfa_allowed_m2": round(self.gfa_allowed_m2, 2),
            "envelope_volume_m3": round(self.envelope_volume_m3, 2),
            "existing_volume_m3": round(self.existing_volume_m3, 2),
            "existing_floor_area_m2": round(self.existing_floor_area_m2, 2),
            "headroom_m3": round(self.headroom_m3, 2),
            "headroom_gfa_m2": round(self.headroom_gfa_m2, 2),
            "source": self.source,
            "legal_ref": LEGAL_REF,
            "confidence": self.confidence,
            "data_gap": self.data_gap,
        }


def storeys_from_height(height_m: float, storey_height: float = DEFAULT_STOREY_HEIGHT_M) -> int:
    """Estimated number of storeys of an existing building: round(h / storey), at least 1."""
    return max(1, int(round(height_m / storey_height)))


def compute_zone(zone: Zone, plan: Plan, storey_height: float = DEFAULT_STOREY_HEIGHT_M,
                 ground_nhn: float | None = None, limits_index=None) -> ZoneResult:
    """Apply GRZ/GFZ/Z/H logic to one zone (no existing buildings yet)."""
    defaulted: list[str] = []
    notes: list[str] = []
    unknown_type = False
    kurz = zone.gebiet_kurz
    d_grz, d_gfz = BAUNVO_17.get(kurz, FALLBACK_GRZ_GFZ) if kurz else FALLBACK_GRZ_GFZ

    if kurz is None:
        notes.append("allgemeineArtDerBaulNutzung/besondereArtDerBaulNutzung missing")

    grz = zone.grz
    if grz is None:
        grz = d_grz
        defaulted.append("GRZ")
        unknown_type |= kurz is None
        notes.append(f"GRZ missing -> BauNVO §17 Orientierungswert {d_grz} ({kurz or 'type unknown, fallback'})")
    gfz = zone.gfz
    if gfz is None:
        gfz = d_gfz
        defaulted.append("GFZ")
        unknown_type |= kurz is None
        notes.append(f"GFZ missing -> BauNVO §17 Orientierungswert {d_gfz} ({kurz or 'type unknown, fallback'})")

    # --- height: min(Hmax, Z * storey height) of whatever is available
    h_candidates: list[float] = []
    for ha in zone.hoehenangaben:
        up = ha.upper
        if up is None:
            continue
        if ha.is_absolute:
            if ground_nhn is None:
                notes.append(f"Hoehenangabe {up} m is absolute (hoehenbezug={ha.hoehenbezug}); "
                             "no ground height given -> ignored")
                continue
            up = up - ground_nhn
        if up > 0:
            h_candidates.append(up)
    z_max = zone.z_upper
    if z_max is not None:
        h_candidates.append(z_max * storey_height)
    if not h_candidates:
        z_max = max(1, math.ceil(round(gfz / grz, 6))) if grz > 0 else 1
        h_candidates.append(z_max * storey_height)
        defaulted.append("Z/H")
        notes.append(f"Z and Hoehenangabe missing -> Z derived as ceil(GFZ/GRZ) = {z_max}")
    height = min(h_candidates)

    # --- footprint (optionally clipped by Baugrenze)
    geom = zone.geometry if zone.geometry.is_valid else make_valid(zone.geometry)
    area = geom.area
    footprint = geom
    if limits_index is not None:
        tree, polys = limits_index
        hits = [polys[i] for i in tree.query(geom, predicate="intersects")]
        if hits:
            clipped = geom.intersection(unary_union(hits))
            clipped = _keep_polygons(clipped)
            if clipped is not None and clipped.area > 0.5:
                footprint = clipped
    fp_area = footprint.area

    return ZoneResult(
        zone=zone,
        plan_id=plan.gml_id,
        source=f"{plan.source_file}#{zone.gml_id}",
        footprint=footprint,
        area_m2=area,
        footprint_area_m2=fp_area,
        buildable_area_m2=min(grz * area, fp_area),
        grz=grz,
        gfz=gfz,
        z_max=z_max,
        height_max_m=height,
        gfa_allowed_m2=gfz * area,
        envelope_volume_m3=fp_area * height,
        defaulted=defaulted,
        notes=notes,
        unknown_type_default=unknown_type,
    )


def _keep_polygons(g):
    if g.is_empty:
        return None
    if isinstance(g, (Polygon, MultiPolygon)):
        return g
    parts = [p for p in getattr(g, "geoms", []) if isinstance(p, (Polygon, MultiPolygon))]
    return unary_union(parts) if parts else None


@dataclass
class Building:
    building_id: str
    footprint: Polygon | MultiPolygon
    height_m: float
    source: str
    defaulted_height: bool = False

    @property
    def confidence(self) -> str:
        return "low" if self.defaulted_height else "high"

    @property
    def data_gap(self) -> str:
        return "height_m missing or invalid -> default height used" if self.defaulted_height else ""

    def record(self) -> dict:
        return {
            "building_id": self.building_id,
            "height_m": round(self.height_m, 3),
            "footprint_area_m2": round(self.footprint.area, 2),
            "source": self.source,
            "confidence": self.confidence,
            "data_gap": self.data_gap,
        }


def load_buildings(geojson: dict, source_name: str, default_height: float = 9.0) -> list[Building]:
    """GeoJSON FeatureCollection (EPSG:25832 coordinates) -> buildings."""
    out = []
    for i, f in enumerate(geojson.get("features", [])):
        g = f.get("geometry")
        if not g or g.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        geom = shape(g)
        if not geom.is_valid:
            geom = _keep_polygons(make_valid(geom))
            if geom is None:
                continue
        props = f.get("properties") or {}
        bid = str(props.get("building_id") or props.get("id") or f.get("id") or f"b{i}")
        h = props.get("height_m")
        try:
            h = float(h)
            ok = math.isfinite(h) and h > 0
        except (TypeError, ValueError):
            ok = False
        out.append(Building(bid, geom, h if ok else default_height,
                            f"{source_name}#{bid}", defaulted_height=not ok))
    return out


def attach_buildings(results: list[ZoneResult], buildings: list[Building],
                     storey_height: float = DEFAULT_STOREY_HEIGHT_M) -> None:
    """Add existing volume/floor area of buildings to each zone (clipped to the zone)."""
    if not buildings:
        return
    tree = STRtree([b.footprint for b in buildings])
    for r in results:
        zone_geom = r.zone.geometry
        for idx in tree.query(zone_geom, predicate="intersects"):
            b = buildings[idx]
            a = b.footprint.intersection(zone_geom).area
            if a <= 0:
                continue
            r.existing_volume_m3 += a * b.height_m
            r.existing_floor_area_m2 += a * storeys_from_height(b.height_m, storey_height)
            r.existing_building_ids.append(b.building_id)
            if b.defaulted_height and "existing building height defaulted" not in r.notes:
                r.notes.append("existing building height defaulted")


def compute_plan(plan: Plan, buildings: list[Building] | None = None,
                 storey_height: float = DEFAULT_STOREY_HEIGHT_M,
                 ground_nhn: float | None = None) -> list[ZoneResult]:
    limits_index = None
    if plan.buildable_limits:
        limits_index = (STRtree(plan.buildable_limits), plan.buildable_limits)
    results = [compute_zone(z, plan, storey_height, ground_nhn, limits_index) for z in plan.zones]
    attach_buildings(results, buildings or [], storey_height)
    return results
