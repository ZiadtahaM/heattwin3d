"""Adapter for "B-Plan pilot" JSON (Wärme-Kälte-Atlas, e.g. Ehingen (Donau)).

Input (``bplan_pilot_<city>.json``): plans from an INSPIRE PLU service with
ONE simplified outline ring per plan (lon/lat) and a list ``zonen`` whose
values were read from the Planzeichnung by image analysis/OCR. There are
**no zone polygons**, so everything zone-specific is only known per plan.
The data is labelled "nicht rechtsverbindlich - Hinweis".

Envelope rule (per plan, documented in the README):

* zone height limit: for each roof variant (plain, ``_fd`` flat roof, ``_sd``
  pitched roof) take the first available of ``gh`` (Gebäudehöhe), ``fh``
  (Firsthöhe), ``th`` (Traufhöhe); ranges such as "9,5-12,5" use the upper
  bound; the zone limit is the maximum over the roof variants. Only if no
  height is given: ``vg`` (Roman numeral storeys, upper bound) x storey height.
* plan envelope height = max over its zone limits; min/max are kept.
* no derivable height -> no envelope height (noData), a 0.5 m outline slab is
  drawn for picking and ``data_gap`` says so. No number is ever invented.

Existing buildings (GeoPackage with LoD2-derived ``height_m`` and calibrated
heat demand) are compared with the plan's min/max zone limits:
``within_all_zone_limits`` (h <= min), ``exceeds_all_zone_limits`` (h > the highest
total-height cap of all zones; only possible if every zone has a gh/fh/vg cap - a Traufhöhe
does not limit the ridge, so it is never used to report "exceeds"), ``depends_on_zone``
(between min and max), ``no_limit_known`` (no limit, no height, or not decidable),
``outside_plans``.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import Polygon
import numpy as np
import shapely
from shapely.ops import unary_union
from shapely.strtree import STRtree

from . import DEFAULT_STOREY_HEIGHT_M

PILOT_SOURCE = "INSPIRE PLU Ehingen (Donau) WFS; Planzeichnung-Bildauswertung/OCR"
PILOT_LEGAL_REF = "BauGB §9 Abs.1 Nr.1; BauNVO §16, §18 (Höhe), §19 (GRZ), §20 (GFZ, Vollgeschosse)"
NOT_BINDING = "not legally binding - Hinweis"
OUTLINE_ONLY = "zone polygons unavailable; plan outline only"
GAP_SEP = " | "  # items may themselves contain ';' (e.g. OUTLINE_ONLY)
SLAB_HEIGHT_M = 0.5  # display height of plans without any height limit (flagged)

HEIGHT_KINDS = (("gh", "Gebäudehöhe"), ("fh", "Firsthöhe"), ("th", "Traufhöhe"))
ROOF_VARIANTS = (("", ""), ("_fd", "Flachdach"), ("_sd", "Satteldach"))
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
         "XI": 11, "XII": 12}
_NUM = re.compile(r"\d+(?:[.,]\d+)?")

HEIGHT_CHECK = ["within_all_zone_limits", "exceeds_all_zone_limits", "depends_on_zone",
                "no_limit_known", "outside_plans"]


# ----------------------------------------------------------------------------- parsing helpers

def upper_number(v) -> tuple[float | None, bool]:
    """Number or string ('9,5-12,5', '9.0') -> (upper bound, was_range). None if no number."""
    if v is None or isinstance(v, bool):
        return None, False
    if isinstance(v, (int, float)):
        return (float(v), False) if math.isfinite(v) else (None, False)
    nums = [float(n.replace(",", ".")) for n in _NUM.findall(str(v))]
    if not nums:
        return None, False
    return max(nums), len(nums) > 1


def roman_upper(v) -> int | None:
    """'II' -> 2, 'III-IV' -> 4, 3 -> 3; None if unparseable."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    parts = [ROMAN.get(p.strip().upper()) for p in re.split(r"[-–/,\s]+", str(v)) if p.strip()]
    parts = [p for p in parts if p]
    return max(parts) if parts else None


def zone_height_limit(z: dict, storey_height: float = DEFAULT_STOREY_HEIGHT_M):
    """Height limit of one zone -> (value_m | None, basis str, data-gap notes, total_cap_m).

    ``total_cap_m`` is the cap on the *total* building height that can be compared with a
    LoD2 height: equal to the value for gh/fh/vg limits, ``inf`` if any roof variant is only
    limited by a Traufhöhe (eaves) or if no limit is known.
    """
    notes: list[str] = []
    zname = z.get("z", "?")
    best = None
    bases = []
    eaves_only = False
    for suffix, roof in ROOF_VARIANTS:
        for kind, label in HEIGHT_KINDS:
            key = f"{kind}{suffix}_m"
            val, was_range = upper_number(z.get(key))
            if val is None:
                continue
            if was_range:
                notes.append(f"{zname}: {key} '{z.get(key)}' is a range -> upper bound {val:g} m")
            if kind == "th":
                eaves_only = True
                notes.append(f"{zname}: only Traufhöhe ({key}) given - ridge height not limited in extracted data")
            bases.append(f"{key}={val:g}")
            best = val if best is None else max(best, val)
            break  # first available kind for this roof variant
    if best is not None:
        return best, ", ".join(bases), notes, (math.inf if eaves_only else best)
    vg = roman_upper(z.get("vg"))
    if vg:
        notes.append(f"{zname}: height derived from storeys vg={z.get('vg')} x {storey_height:g} m")
        return vg * storey_height, f"vg={z.get('vg')}x{storey_height:g}m", notes, vg * storey_height
    why = z.get("hinweis") or z.get("grz_hinweis")
    notes.append(f"{zname}: no numeric height limit" + (f" ({why})" if why else ""))
    return None, "", notes, math.inf


# ----------------------------------------------------------------------------- data model

@dataclass
class PilotPlan:
    idx: int
    name: str
    raw: dict
    outline: Polygon  # EPSG:25832
    zone_limits: list[tuple[str, float | None, str]] = field(default_factory=list)
    zone_caps: list[float] = field(default_factory=list)  # comparable total-height caps (inf = none)
    notes: list[str] = field(default_factory=list)
    n_buildings: int = 0
    n_exceeds: int = 0
    n_depends: int = 0
    n_within: int = 0
    heat_cal_kwh_a: float = 0.0

    @property
    def limits(self) -> list[float]:
        return [v for _, v, _ in self.zone_limits if v is not None]

    @property
    def h_min(self):
        return min(self.limits) if self.limits else None

    @property
    def h_max(self):
        return max(self.limits) if self.limits else None

    @property
    def total_cap(self) -> float:
        """Highest comparable total-height cap over all zones (inf if any zone is uncapped)."""
        return max(self.zone_caps) if self.zone_caps else math.inf

    @property
    def confidence(self) -> str:
        # outline-only + OCR => never "high"; medium only if every zone has a numeric limit that
        # caps the total height (gh/fh/vg); Traufhöhe-only or missing values -> low
        if self.zone_limits and all(v is not None for _, v, _ in self.zone_limits) \
                and math.isfinite(self.total_cap):
            return "medium"
        return "low"

    def record(self, source_file: str, label: str) -> dict:
        r = self.raw
        zones = r.get("zonen") or []

        def vals(key):
            out = []
            for z in zones:
                v, _ = upper_number(z.get(key))
                if v is not None and f"{v:g}" not in out:
                    out.append(f"{v:g}")
            return ", ".join(out)

        return {
            "plan_name": self.name,
            "plan_idx": int(self.idx),
            "valid_from": str(r.get("validFrom") or ""),
            "art": str(r.get("art") or ""),
            "legal_status": label,
            "zones_json": json.dumps(zones, ensure_ascii=False, separators=(",", ":")),
            "zone_limits_json": json.dumps([{"z": z, "height_limit_m": v, "basis": b}
                                            for z, v, b in self.zone_limits],
                                           ensure_ascii=False, separators=(",", ":")),
            "zone_count": len(zones),
            "height_limit_min_m": round(self.h_min, 2) if self.h_min is not None else -1.0,
            "height_limit_max_m": round(self.h_max, 2) if self.h_max is not None else -1.0,
            "envelope_height_m": round(self.h_max, 2) if self.h_max is not None else -1.0,
            "grz_values": vals("grz"),
            "gfz_values": vals("gfz"),
            "pv_rule": str(r.get("pv") or ""),
            "heat_pump_rule": str(r.get("wp") or ""),
            "geothermal_rule": str(r.get("geothermie") or ""),
            "area_m2": round(self.outline.area, 1),
            "n_buildings": self.n_buildings,
            "n_within": self.n_within,
            "n_depends_on_zone": self.n_depends,
            "n_exceeds": self.n_exceeds,
            "heat_demand_cal_mwh_a": round(self.heat_cal_kwh_a / 1000.0, 1),
            "source": f"{PILOT_SOURCE} ({source_file}#idx={self.idx})",
            "legal_ref": PILOT_LEGAL_REF,
            "confidence": self.confidence,
            "data_gap": GAP_SEP.join(self.notes),
        }


def load_pilot(path: str | Path, storey_height: float = DEFAULT_STOREY_HEIGHT_M):
    """Read the pilot JSON -> (list[PilotPlan], meta dict)."""
    src = json.loads(Path(path).read_text(encoding="utf-8"))
    crs = src.get("crs", "EPSG:4326")
    tf = Transformer.from_crs(crs, "EPSG:25832", always_xy=True)
    open_items = src.get("open") or []
    plans = []
    for p in src.get("plans", []):
        ring = p.get("ring") or []
        if len(ring) < 3:
            continue
        outline = shapely.transform(Polygon(ring), lambda c: np.column_stack(tf.transform(c[:, 0], c[:, 1])))
        if not outline.is_valid:
            outline = outline.buffer(0)
        plan = PilotPlan(idx=p.get("idx", len(plans)), name=str(p.get("name", "")), raw=p, outline=outline)
        plan.notes += [OUTLINE_ONLY, NOT_BINDING,
                       "values read from Planzeichnung/Textteil by image analysis/OCR - check against original plan"]
        if src.get("geometry_note"):
            plan.notes.append(f"outline: {src['geometry_note']}")
        for z in p.get("zonen") or []:
            v, basis, n, cap = zone_height_limit(z, storey_height)
            plan.zone_limits.append((str(z.get("z", "?")), v, basis))
            plan.zone_caps.append(cap)
            plan.notes += n
            if z.get("grz") is None:
                plan.notes.append(f"{z.get('z', '?')}: GRZ not available"
                                  + (f" ({z['grz_hinweis']})" if z.get("grz_hinweis") else ""))
        if not p.get("zonen"):
            plan.notes.append("no zone attributes extracted")
        if plan.h_max is None:
            plan.notes.append(f"no height limit derivable -> no envelope height "
                              f"(drawn as {SLAB_HEIGHT_M} m outline slab)")
        if p.get("grz_note"):
            plan.notes.append(f"grz_note: {p['grz_note']}")
        if str(p.get("validFrom", "")).endswith("?"):
            plan.notes.append("validFrom uncertain")
        stem = plan.name.split(" (")[0].split(" 1. ")[0].strip().lower()
        plan.notes += [f"open: {o}" for o in open_items if stem and o.lower().startswith(stem[:12])]
        plans.append(plan)
    meta = {"city": src.get("city", ""), "source": src.get("source", ""),
            "label": src.get("label", NOT_BINDING), "note": src.get("note", ""), "open": open_items}
    return plans, meta


# ----------------------------------------------------------------------------- buildings

@dataclass
class PilotBuilding:
    building_id: str
    geometry: object
    height_m: float | None
    heat_cal_kwh_a: float | None
    building_type: str
    address: str
    fid: int
    plan: PilotPlan | None = None
    height_check: str = "outside_plans"
    near_boundary: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def confidence(self) -> str:
        if self.height_m is None:
            return "low"
        if self.height_check == "outside_plans":
            return "medium" if self.near_boundary else "high"
        if self.height_check in ("within_all_zone_limits", "exceeds_all_zone_limits"):
            return "medium"
        return "low"

    def record(self, source_file: str) -> dict:
        return {
            "building_id": self.building_id,
            "building_type": self.building_type,
            "address": self.address,
            "height_m": round(self.height_m, 2) if self.height_m is not None else -1.0,
            "heat_demand_cal_kwh_a": round(self.heat_cal_kwh_a, 0) if self.heat_cal_kwh_a is not None else -1.0,
            "plan_name": self.plan.name if self.plan else "",
            "height_check": self.height_check,
            "source": f"{source_file}#fid={self.fid} (LoD2 height, calibrated heat demand)",
            "confidence": self.confidence,
            "data_gap": GAP_SEP.join(self.notes),
        }


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def select_buildings(plans: list[PilotPlan], rows: list[dict], attr_rows: list[dict] | None,
                     buffer_m: float = 120.0) -> tuple[list[PilotBuilding], dict]:
    """Buildings intersecting the plan outlines buffered by ``buffer_m``, classified per plan."""
    stats = {"attr_join": "none"}
    if attr_rows is not None:
        same = len(attr_rows) == len(rows) and all(
            a["geometry"] is not None and b["geometry"] is not None
            and a["geometry"].equals_exact(b["geometry"], 1e-6) for a, b in zip(rows, attr_rows))
        stats["attr_join"] = "row order verified by geometry equality" if same else "skipped: geometries differ"
        if not same:
            attr_rows = None
    area = unary_union([p.outline for p in plans]).buffer(buffer_m)
    tree = STRtree([p.outline for p in plans])
    out = []
    for i, r in enumerate(rows):
        g = r["geometry"]
        if g is None or g.is_empty or not g.intersects(area):
            continue
        a = attr_rows[i] if attr_rows is not None else {}
        bid = a.get("GEBID")
        addr = " ".join(str(x) for x in (a.get("STN"), a.get("HNR")) if x not in (None, ""))
        if a.get("OTL"):
            addr = f"{addr}, {a['OTL']}" if addr else str(a["OTL"])
        b = PilotBuilding(building_id=str(bid) if bid not in (None, "") else f"fid{r['fid']}",
                          geometry=g, height_m=_num(r.get("height_m")),
                          heat_cal_kwh_a=_num(r.get("heat_demand_cal_kwh_a")),
                          building_type=str(a.get("GEBTYP_GEM") or ""), address=addr, fid=r["fid"])
        if bid in (None, ""):
            b.notes.append("GEBID missing -> fid used")
        if b.height_m is None or b.height_m <= 0:
            b.height_m = None
            b.notes.append("height_m missing - drawn with 3.0 m placeholder, no height check")
        if b.heat_cal_kwh_a is None:
            b.notes.append("calibrated heat demand missing")
        pt = g.representative_point()
        hits = [plans[j] for j in tree.query(pt, predicate="within")]
        if hits:
            b.plan = hits[0]
        near = min(p.outline.exterior.distance(pt) for p in plans) < 5.0 or any(
            p.outline.exterior.intersects(g) for p in plans)
        b.near_boundary = near
        if near:
            b.notes.append("building on/near a plan outline (outline simplified ~4 m)")
        if b.plan is None:
            b.height_check = "outside_plans"
        elif b.height_m is None or b.plan.h_max is None:
            b.height_check = "no_limit_known"
        elif b.height_m <= b.plan.h_min:
            b.height_check = "within_all_zone_limits"
        elif b.height_m > b.plan.total_cap:
            b.height_check = "exceeds_all_zone_limits"
        elif b.height_m > b.plan.h_max:
            # above every extracted value, but some zone has no comparable total-height cap
            # (Traufhöhe only, or no value) -> not decidable, never reported as "exceeds"
            b.height_check = "no_limit_known"
            b.notes.append(f"height {b.height_m:.1f} m above all extracted limits, but at least one zone has "
                           "no total-height cap (Traufhöhe only or missing) - not decidable")
        else:
            b.height_check = "depends_on_zone"
        if b.plan is not None:
            b.notes.append("plan height reference point (Bezugspunkt) and roof type not checked; "
                           "LoD2 height compared with zone limits of the whole plan (zone unknown)")
            p = b.plan
            p.n_buildings += 1
            p.n_within += b.height_check == "within_all_zone_limits"
            p.n_exceeds += b.height_check == "exceeds_all_zone_limits"
            p.n_depends += b.height_check == "depends_on_zone"
            p.heat_cal_kwh_a += b.heat_cal_kwh_a or 0.0
        out.append(b)
    stats["selected"] = len(out)
    stats["buffer_m"] = buffer_m
    return out, stats
