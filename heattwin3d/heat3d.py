"""Deliverable D3: 3D heat-planning layers on top of the LoD2 city model.

    python3 -m heattwin3d heat3d --lod2 <out>/lod2 --out <out>/heat3d \
        --drilling <restrictions.gpkg> --heat-areas <areas.gpkg> --line-density <streets.gpkg> \
        [--scenario-summary <scenario_summary.json>] [--bplan-dir <out> --bplan-geojson <outlines.geojson>]

What it adds (all OGC 3D Tiles 1.1, EXT_mesh_features + EXT_structural_metadata, audit fields
source / confidence / data_gap on every feature):

* ``subsurface/``  Wasserschutzgebietszonen as underground volumes (Erdwärmesonde verboten / prüfen)
* ``probes/``      one Erdwärmesonden field per heated building: probes needed, depth, drilling class;
                   buildings where a probe is excluded get a short red "conflict" stub
* ``network/``     Wärmenetz trench segments (streets of the heat-network areas, ranked by
                   Wärmeliniendichte) with a build year 2030 / 2035 / 2040 (+ optional 2045)
* LoD2 enrichment  ``heat_path``, ``connect_year``, ``drill_class``, ``probes_needed``, ``heat_area_id``
                   written into the existing LoD2 property tables (geometry untouched, no re-tiling)
* B-Plan on terrain ``envelopes/tileset_terrain.json`` and ``buildings/tileset_terrain.json``: plan
                   envelopes and LoD1 blocks placed on the local ground instead of one mean height,
                   plus a per-plan check of the plan's Erdwärme rule against the LUBW zones
* ``summary.json`` year-by-year figures (trench km, connected buildings / heat) next to the CO2 path of
                   the municipal heat-planning model, all parameters (ASSUMPTION) and provenance

Every tileset exists twice like the LoD2 model: ``tileset.json`` (ellipsoidal heights = NHN + geoid
offset, for a terrain provider) and ``tileset_ellipsoid.json`` (flat: the local ground is height 0 on the
bare ellipsoid, like ``lod2/tileset_ellipsoid.json``, so everything lines up with the 2D basemap). Ground heights come from the LoD2 building
ground heights (inverse-distance interpolation) - no DGM is needed.
"""

from __future__ import annotations

import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import mapbox_earcut as earcut
import numpy as np
from pyproj import Transformer
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box as sbox, mapping, shape
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
import shapely
from shapely.strtree import STRtree

from . import __version__
from .geo import LocalFrame, enu_to_gltf, gltf_to_enu
from .glb import FLOAT, accessor_array, add_properties, build_glb_multi, read_glb, read_property_table, write_glb
from .gpkg import read_gpkg

PARAMS_FILE = Path(__file__).resolve().parent / "params" / "heat3d_params.json"
YEARS = [2025, 2030, 2035, 2040, 2045]
_LEAF_RE = re.compile(r"LoD2_\d+_(\d+)_(\d+)_1_", re.I)
DRILL_ORDER = ["frei", "pruefen", "eingeschraenkt", "verboten"]  # increasing strictness
LUBW_SOURCE = "LUBW Landesanstalt für Umwelt Baden-Württemberg - Wasserschutzgebietszonen (RIPS/UDO)"

# ---------------------------------------------------------------- metadata schema (Auditable 3D Tiles profile)


def _s(desc, required=True):
    p = {"type": "STRING", "required": required, "description": desc}
    if not required:
        p.update(noData="", default="")
    return p


def _n(ctype, desc, nodata=None):
    p = {"type": "SCALAR", "componentType": ctype, "required": nodata is None, "description": desc}
    if nodata is not None:
        p["noData"] = nodata
    return p


def _e(enum, desc):
    return {"type": "ENUM", "enumType": enum, "required": True, "description": desc}


ENUMS = {
    "DrillClass": {"valueType": "UINT8", "description": "Erdwärmesonde at this location by Wasserschutzgebietszone (LUBW).",
                   "values": [{"name": "frei", "value": 0, "description": "no Wasserschutzgebietszone (geology NOT checked)"},
                              {"name": "pruefen", "value": 1, "description": "Zone III/IIIA/IIIB: permit needed, case-by-case"},
                              {"name": "eingeschraenkt", "value": 2, "description": "Zone IIB: as a rule not permitted"},
                              {"name": "verboten", "value": 3, "description": "Zone I/II/IIA: excluded"}]},
    "HeatPath": {"valueType": "UINT8", "description": "Supply path of a building in the illustrative scenario.",
                 "values": [{"name": "netz", "value": 0, "description": "Wärmenetz (Eignungsgebiet), connection in connect_year"},
                            {"name": "netz_option", "value": 1, "description": "optional Wärmenetz extension (Prüfgebiet)"},
                            {"name": "ews", "value": 2, "description": "decentral, Erdwärmesonde possible (no WSG zone)"},
                            {"name": "ews_pruefen", "value": 3, "description": "decentral, Erdwärmesonde needs a permit (WSG III)"},
                            {"name": "luft_wp", "value": 4, "description": "decentral, Erdwärmesonde excluded -> air-source heat pump"},
                            {"name": "kein_bedarf", "value": 5, "description": "no heat demand record (unheated / not matched)"}]},
    "ProbeFit": {"valueType": "UINT8", "description": "Do the Erdwärmesonden needed fit on the cadastral parcel?",
                 "values": [{"name": "passt", "value": 0, "description": "fits with probes up to max_depth_m (100 m)"},
                            {"name": "passt_tiefer", "value": 1, "description": "fits only with deeper probes (> 100 m: "
                                                                                "notification under BBergG § 127)"},
                            {"name": "passt_nicht", "value": 2, "description": "the free parcel area is too small"},
                            {"name": "wsg_ausschluss", "value": 3, "description": "excluded by the protection zone"},
                            {"name": "kein_flurstueck", "value": 4, "description": "building not inside a parcel"},
                            {"name": "nicht_relevant", "value": 5, "description": "heat network or no heat demand"}]},
    "SourceKind": {"valueType": "UINT8", "values": [
        {"name": "abwaerme", "value": 0, "description": "industrial waste heat reported to the BfEE Plattform für Abwärme"},
        {"name": "klaeranlage", "value": 1, "description": "wastewater treatment plant (heat from effluent)"}]},
    "Confidence3D": {"valueType": "UINT8", "values": [{"name": "high", "value": 0}, {"name": "medium", "value": 1},
                                                      {"name": "low", "value": 2}]},
}
_AUDIT = {
    "source": _s("Provenance: data sets the feature was derived from."),
    "confidence": _e("Confidence3D", "high: official geometry + attributes; medium: derived; low: mostly assumption."),
    "data_gap": _s("' | '-separated list of assumptions and missing data; empty if none.", required=False),
}
HEAT3D_SCHEMA = {
    "id": "heattwin3d_heat3d",
    "name": "HeatTwin3D 3D heat-planning layers",
    "description": "Underground drilling restrictions, Erdwärmesonden fields and Wärmenetz trench segments "
                   "with a build-year scenario. Units: metres, kWh/a, MWh/a.",
    "version": __version__,
    "enums": ENUMS,
    "classes": {
        "DrillingRestrictionZone": {"description": "Wasserschutzgebietszone as an underground volume.", "properties": {
            "zone_id": _s("Running id of the (clipped) zone polygon."),
            "zone_raw": _s("Zone as delivered (e.g. 'Zone III und IIIA')."),
            "restriction_class": _e("DrillClass", "Consequence for an Erdwärmesonde."),
            "restriction_label": _s("Plain-language consequence."),
            "area_km2": _n("FLOAT32", "Area inside the LoD2 coverage."),
            "depth_m": _n("FLOAT32", "Drawn depth of the volume below ground (typical probe depth, ASSUMPTION)."),
            **_AUDIT}},
        "GeoProbeField": {"description": "Erdwärmesonden field of one cadastral parcel: borehole length needed for the "
                                         "heated decentral buildings on it, placed on the free parcel area.", "properties": {
            "parcel_id": _s("ALKIS Flurstückskennzeichen (INSPIRE CadastralParcel nationalCadastralReference)."),
            "parcel_label": _s("Flurstücksnummer.", required=False),
            "building_ids": _s("gml:id of the LoD2 buildings on the parcel served by the field (';'-separated)."),
            "address": _s("Address (ALKIS / heat atlas).", required=False),
            "drill_class": _e("DrillClass", "Strictest drilling class on the parcel."),
            "probe_fit": _e("ProbeFit", "Result of the placement on the parcel."),
            "restriction_label": _s("Wasserschutzgebiet consequence.", required=False),
            "zone_raw": _s("Wasserschutzgebietszone.", required=False),
            "heat_demand_cal_kwh_a": _n("FLOAT64", "Calibrated heat demand of the buildings (Wärmeatlas BW)."),
            "ground_heat_kwh_a": _n("FLOAT32", "Heat drawn from the ground = Q * (1 - 1/SPF)."),
            "borehole_length_m": _n("FLOAT32", "Total borehole length needed = ground heat / (W/m * full-load hours)."),
            "probes_needed": _n("UINT16", "Probes needed at max_depth_m."),
            "probes_placed": _n("UINT16", "Probes drawn (placed on the free parcel area)."),
            "probe_depth_m": _n("FLOAT32", "Depth of each drawn probe."),
            "probes_fit_max": _n("UINT16", "Probe positions available on the free parcel area at the spacing rule."),
            "coverage_share": _n("FLOAT32", "Share of the needed borehole length the placed probes provide (<= 1)."),
            "parcel_area_m2": _n("FLOAT32", "Parcel area (ALKIS)."),
            "free_area_m2": _n("FLOAT32", "Parcel area minus boundary strip and building footprints (+ clearance)."),
            "lon": _n("FLOAT64", "Longitude WGS84 of the field centre (lets a viewer show only nearby fields)."),
            "lat": _n("FLOAT64", "Latitude WGS84 of the field centre."),
            **_AUDIT}},
        "HeatSource": {"description": "Heat source for the heat network (reported waste heat, wastewater plant).",
                       "properties": {
            "source_id": _s("Running id."),
            "name": _s("Site / operator name."),
            "kind": _e("SourceKind", "Type of source."),
            "heat_mwh_a": _n("FLOAT64", "Reported waste heat per year (sum of all reported potentials); -1 unknown.",
                             nodata=-1.0),
            "power_kw": _n("FLOAT64", "Reported thermal power (sum); -1 unknown.", nodata=-1.0),
            "temps_c": _s("Reported temperature levels.", required=False),
            "entries": _n("UINT8", "Number of reported potentials at the site."),
            "distance_network_m": _n("FLOAT32", "Distance to the nearest heat-network segment of the scenario."),
            **_AUDIT}},
        "HeatNetworkSegment": {"description": "Wärmenetz trench along one street inside a heat-network area.", "properties": {
            "segment_id": _s("Running id."),
            "street_name": _s("Street.", required=False),
            "area_id": _s("Heat-network area (Wärmeversorgungsgebiet) id."),
            "area_name": _s("Heat-network area name."),
            "line_density_mwh_m_a": _n("FLOAT32", "Wärmeliniendichte of the street (heat atlas BW)."),
            "length_m": _n("FLOAT32", "Trench length inside the area."),
            "build_year": _n("UINT16", "Scenario build year (ASSUMPTION ranking by line density)."),
            "optional": {"type": "BOOLEAN", "required": True,
                         "description": "true: optional extension in a Prüfgebiet, not part of the base path."},
            "connected_buildings": _n("UINT16", "LoD2 buildings connected to this segment in the scenario."),
            "connected_heat_mwh_a": _n("FLOAT32", "Their calibrated heat demand."),
            "segment_kind": _s("verteilung (street in a network area) or zubringer (feeder from a heat source)."),
            **_AUDIT}},
    },
}
LOD2_PROPS = {
    "heat_path": _e("HeatPath", "D3 scenario: supply path of the building (see heat3d/summary.json)."),
    "connect_year": _n("UINT16", "D3 scenario: year of the Wärmenetz connection; 0 = none.", nodata=0),
    "heat_area_id": _s("D3: heat-network area (Wärmeversorgungsgebiet) containing the building.", required=False),
    "drill_class": _e("DrillClass", "D3: Erdwärmesonde class at the building (LUBW Wasserschutzgebietszonen)."),
    "probes_needed": _n("UINT16", "D3: Erdwärmesonden placed for the building's parcel; 0 if none / excluded."),
    "probe_fit": _e("ProbeFit", "D3: do the probes needed fit on the building's cadastral parcel?"),
}
PLAN_PROPS = {
    "ground_nhn_m": _n("FLOAT32", "D3: median ground height NHN of the plan area (LoD2 ground heights).", nodata=-9999.0),
    "lubw_drill_classes": _s("D3: share of the plan area per LUBW drilling class.", required=False),
    "geothermal_check": _s("D3: plan rule on Erdwärme vs. LUBW zones: consistent / plan_stricter / plan_silent / "
                           "plan_permits_but_lubw_restricts / zone_named / plan_names_zone_not_in_lubw / no_zone / no_outline."),
}


def load_params(path: str | None = None) -> dict:
    return json.loads(Path(path or PARAMS_FILE).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- LoD2 index + ground model

def _walk_leaves(node: dict):
    if "content" in node:
        yield node
    for c in node.get("children", []):
        yield from _walk_leaves(c)


def load_lod2(lod2_dir: Path) -> dict:
    """Building centroids (UTM), ground NHN, heat, function per LoD2 feature + 1 km leaf medians."""
    ts = json.loads((lod2_dir / "tileset.json").read_text(encoding="utf-8"))
    summ = json.loads((lod2_dir / "summary.json").read_text(encoding="utf-8"))
    off = float(summ["heights"]["geoid_offset_m"])
    to_utm = Transformer.from_crs("EPSG:4978", "EPSG:25832", always_xy=True)
    cols = ["building_id", "ground_nhn_m", "heat_demand_cal_kwh_a", "function_group", "address"]
    recs, leaves = [], []
    for leaf in _walk_leaves(ts["root"]):
        uri = leaf["content"]["uri"]
        js, binary = read_glb((lod2_dir / uri).read_bytes())
        prim = js["meshes"][0]["primitives"][0]
        enu = gltf_to_enu(accessor_array(js, binary, prim["attributes"]["POSITION"]).astype(np.float64))
        fid = accessor_array(js, binary, prim["attributes"]["_FEATURE_ID_0"]).astype(np.int64)
        tab = read_property_table(js, binary, 0, cols)
        n = len(tab["building_id"])
        cnt = np.bincount(fid, minlength=n).astype(float)
        mean = np.column_stack([np.bincount(fid, enu[:, k], minlength=n) for k in range(3)]) / np.maximum(cnt, 1)[:, None]
        m = np.array(leaf["transform"]).reshape(4, 4).T
        ecef = mean @ m[:3, :3].T + m[:3, 3]
        x, y, _ = to_utm.transform(ecef[:, 0], ecef[:, 1], ecef[:, 2])
        # footprint per building: convex hull of all its vertices (conservative for L-shaped buildings)
        ve = enu @ m[:3, :3].T + m[:3, 3]
        vx, vy, _ = to_utm.transform(ve[:, 0], ve[:, 1], ve[:, 2])
        hulls = shapely.convex_hull(shapely.multipoints(np.column_stack([vx, vy]), indices=fid))
        hull_ids = np.unique(fid)
        hull_of = dict(zip(hull_ids.tolist(), hulls))
        g = np.asarray(tab["ground_nhn_m"], float)
        mm = _LEAF_RE.search(uri)
        key = (int(mm.group(1)), int(mm.group(2))) if mm else (int(np.median(x) // 1000), int(np.median(y) // 1000))
        leaves.append({"uri": uri, "key": key, "median_nhn": float(np.median(g)), "n": n})
        for i in range(n):
            if cnt[i] == 0:
                continue
            h = float(tab["heat_demand_cal_kwh_a"][i])
            recs.append({"leaf": uri, "row": i, "building_id": tab["building_id"][i], "x": float(x[i]), "y": float(y[i]),
                         "ground": float(g[i]), "heat": h if h > 0 else 0.0, "function_group": tab["function_group"][i],
                         "address": tab["address"][i], "hull": hull_of.get(i)})
    cover = unary_union([sbox(k[0] * 1000.0, k[1] * 1000.0, k[0] * 1000.0 + 1000.0, k[1] * 1000.0 + 1000.0)
                         for k in {lf["key"] for lf in leaves}])
    return {"tileset": ts, "summary": summ, "offset": off, "buildings": recs, "leaves": leaves, "coverage": cover}


class Ground:
    """Ground height NHN from LoD2 building ground heights (inverse distance weighting, k neighbours)."""

    def __init__(self, x, y, z, k: int = 8, max_d: float = 400.0):
        self.xy = np.column_stack([x, y]).astype(np.float64)
        self.z = np.asarray(z, np.float64)
        self.k, self.max_d = min(k, len(self.z)), max_d
        self.fallback = float(np.median(self.z))

    def __call__(self, x, y) -> np.ndarray:
        q = np.column_stack([np.atleast_1d(x), np.atleast_1d(y)]).astype(np.float64)
        out = np.empty(len(q))
        for s in range(0, len(q), 2000):
            qq = q[s:s + 2000]
            d2 = ((qq[:, None, :] - self.xy[None, :, :]) ** 2).sum(-1)
            idx = np.argpartition(d2, self.k - 1, axis=1)[:, :self.k]
            dk = np.take_along_axis(d2, idx, 1)
            w = 1.0 / np.maximum(dk, 1.0)
            w[dk > self.max_d ** 2] = 0.0
            z = (w * self.z[idx]).sum(1) / np.maximum(w.sum(1), 1e-12)
            nearest = self.z[idx[np.arange(len(qq)), dk.argmin(1)]]
            res = np.where(w.sum(1) > 0, z, nearest)          # beyond max_d: nearest building ground
            res[np.sqrt(dk.min(1)) > 5 * self.max_d] = self.fallback
            out[s:s + 2000] = res
        return out


class Heights:
    """Ellipsoidal heights for the two tileset variants (see module docstring)."""

    def __init__(self, ground: Ground, leaves: list[dict], off: float):
        self.ground, self.off = ground, off
        self.med = {lf["key"]: lf["median_nhn"] for lf in leaves}
        self.keys = np.array(list(self.med.keys()), float)

    def leaf_median(self, x, y) -> np.ndarray:
        out = []
        for xx, yy in zip(np.atleast_1d(x), np.atleast_1d(y)):
            k = (int(xx // 1000), int(yy // 1000))
            if k not in self.med:
                j = int(np.argmin(((self.keys * 1000 + 500 - [xx, yy]) ** 2).sum(1)))
                k = tuple(int(v) for v in self.keys[j])
            out.append(self.med[k])
        return np.array(out)

    def h(self, x, y, dz, mode: str, ground_nhn=None) -> np.ndarray:
        g = self.ground(x, y) if ground_nhn is None else np.asarray(ground_nhn, float)
        if mode == "terrain":
            return g + self.off + dz
        # flat variant (no terrain): the local ground is the map plane, so every object keeps its depth or
        # height below / above its own ground and sits on the basemap like the flat LoD2 buildings
        return np.zeros_like(g, dtype=float) + dz


# ---------------------------------------------------------------- mesh primitives (local ENU, Z-up)

class Mesh:
    def __init__(self):
        self.pos, self.nrm, self.fid, self.idx, self.n = [], [], [], [], 0

    def add(self, pos, nrm, tris, fid):
        pos = np.asarray(pos, float)
        self.pos.append(pos)
        self.nrm.append(np.asarray(nrm, float))
        self.fid.append(np.full(len(pos), fid, np.float32))
        self.idx.append(np.asarray(tris, np.uint32).reshape(-1) + self.n)
        self.n += len(pos)

    def empty(self):
        return self.n == 0

    def arrays(self):
        return np.vstack(self.pos), np.vstack(self.nrm), np.concatenate(self.fid), np.concatenate(self.idx)

    def tube(self, pts: np.ndarray, r: float, fid: int, sides: int = 6):
        """Pipe along a polyline (smooth normals, open ends; consecutive segments overlap at joints)."""
        ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
        for a, b in zip(pts[:-1], pts[1:]):
            d = b - a
            ln = np.linalg.norm(d)
            if ln < 1e-3:
                continue
            d /= ln
            u = np.cross(d, [0.0, 0.0, 1.0])
            u = u / np.linalg.norm(u) if np.linalg.norm(u) > 1e-6 else np.array([1.0, 0, 0])
            v = np.cross(u, d)
            dirs = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
            ring_a, ring_b = a + r * dirs, b + r * dirs
            tris = []
            for i in range(sides):
                j = (i + 1) % sides
                tris += [i, j, sides + j, i, sides + j, sides + i]
            self.add(np.vstack([ring_a, ring_b]), np.vstack([dirs, dirs]), tris, fid)

    def vcyl(self, top: np.ndarray, bottom: np.ndarray, r: float, fid: int, sides: int = 6):
        """Vertical cylinder (probe) between two ENU points, with caps."""
        ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
        dirs = np.column_stack([np.cos(ang), np.sin(ang), np.zeros(sides)])
        tris = []
        for i in range(sides):
            j = (i + 1) % sides
            tris += [i, sides + i, sides + j, i, sides + j, j]  # top ring 0.., bottom ring sides..
        self.add(np.vstack([top + r * dirs, bottom + r * dirs]), np.vstack([dirs, dirs]), tris, fid)
        up = np.array([0.0, 0.0, 1.0])
        fan_t = [c for i in range(1, sides - 1) for c in (0, i, i + 1)]
        fan_b = [c for i in range(1, sides - 1) for c in (0, i + 1, i)]
        self.add(top + r * dirs, np.tile(up, (sides, 1)), fan_t, fid)
        self.add(bottom + r * dirs, np.tile(-up, (sides, 1)), fan_b, fid)

    def tub(self, rings_top: list[np.ndarray], rings_bot: list[np.ndarray], fid: int):
        """Underground volume: walls between top and bottom rings + bottom cap (top left open)."""
        for rt, rb in zip(rings_top, rings_bot):
            n = len(rt)
            pos, nrm, tris = [], [], []
            for i in range(n):
                j = (i + 1) % n
                a0, b0, a1, b1 = rb[i], rb[j], rt[i], rt[j]
                nn = np.cross(b0 - a0, a1 - a0)
                ln = np.linalg.norm(nn)
                if ln < 1e-9:
                    continue
                k = len(pos)
                pos += [a0, b0, b1, a1]
                nrm += [nn / ln] * 4
                tris += [k, k + 1, k + 2, k, k + 2, k + 3]
            if pos:
                self.add(np.array(pos), np.array(nrm), tris, fid)
        allb = np.vstack(rings_bot)
        ends = np.cumsum([len(r) for r in rings_bot]).astype(np.uint32)
        tri = earcut.triangulate_float64(allb[:, :2].copy(), ends).reshape(-1, 3)
        if len(tri):
            self.add(allb, np.tile([0.0, 0.0, -1.0], (len(allb), 1)), tri[:, [0, 2, 1]], fid)


def _reproject(geom, tr: Transformer):
    return shapely.transform(geom, lambda c: np.column_stack(tr.transform(c[:, 0], c[:, 1])))


def _densify(coords: np.ndarray, step: float) -> np.ndarray:
    out = []
    for a, b in zip(coords[:-1], coords[1:]):
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / step)))
        out.append(a + (b - a) * (np.arange(n)[:, None] / n))
    out.append(coords[-1:])
    return np.vstack(out)


def _polys(g):
    if g is None or g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    if isinstance(g, MultiPolygon):
        return list(g.geoms)
    return [p for p in getattr(g, "geoms", []) if isinstance(p, Polygon)]


def _lines(g):
    if g is None or g.is_empty:
        return []
    if isinstance(g, LineString):
        return [g]
    return [ln for part in getattr(g, "geoms", []) for ln in _lines(part)]


def _write_variant_tilesets(out: Path, name: str, build_mesh, cls: str, records: list[dict], heights: Heights,
                            x0: float, y0: float, extras: dict, alpha: float = 1.0) -> dict:
    """Build the mesh for both height modes and write tileset.json / tileset_ellipsoid.json."""
    out.mkdir(parents=True, exist_ok=True)
    info = {}
    for mode, fname in (("terrain", "tileset.json"), ("ellipsoid", "tileset_ellipsoid.json")):
        h0 = float(heights.h([x0], [y0], 0.0, mode)[0])
        frame = LocalFrame(x0, y0, h0)
        mesh = build_mesh(frame, mode)
        if mesh.empty():
            return {"features": 0}
        enu, nrm, fid, idx = mesh.arrays()
        glb = build_glb_multi(enu_to_gltf(enu), enu_to_gltf(nrm), [(fid, 0, cls, len(records))], idx, HEAT3D_SCHEMA,
                              [(cls, records)], base_color=(1.0, 1.0, 1.0, alpha), name=name, compact=True,
                              double_sided=True)
        uri = f"{name}_{mode}.glb"
        (out / uri).write_bytes(glb)
        lo, hi = enu.min(0) - 0.5, enu.max(0) + 0.5
        c, hh = (lo + hi) / 2, (hi - lo) / 2
        ts = {"asset": {"version": "1.1", "generator": f"HeatTwin3D {__version__}",
                        "extras": {**extras, "height_mode": mode}},
              "geometricError": round(float(np.linalg.norm(hi - lo)), 1),
              "root": {"transform": frame.transform_matrix(),
                       "boundingVolume": {"box": [*map(float, c), float(hh[0]), 0, 0, 0, float(hh[1]), 0, 0, 0, float(hh[2])]},
                       "geometricError": 0.0, "refine": "ADD", "content": {"uri": uri}}}
        (out / fname).write_text(json.dumps(ts, indent=1, ensure_ascii=False), encoding="utf-8")
        info[mode] = {"glb": uri, "bytes": len(glb), "vertices": int(len(enu)), "triangles": int(len(idx) // 3)}
    info["features"] = len(records)
    return info


def _box(lo, hi) -> list[float]:
    c, hh = (lo + hi) / 2, (hi - lo) / 2
    return [*map(float, c), float(hh[0]), 0, 0, 0, float(hh[1]), 0, 0, 0, float(hh[2])]


def _write_tiled_tilesets(out: Path, name: str, tiles: list[dict], cls: str, heights: Heights, extras: dict,
                          root_error: float = 400.0) -> dict:
    """Like :func:`_write_variant_tilesets`, but one content per 1 km tile (own ENU frame and property table).

    ``tiles``: ``{"key": str, "x": .., "y": .., "records": [...], "build_mesh": f(frame, mode)}``. The root has
    no content; its geometric error makes clients load a tile only when it is in view and near enough.
    """
    (out / "tiles").mkdir(parents=True, exist_ok=True)
    info = {"tiles": 0, "features": sum(len(t["records"]) for t in tiles)}
    for mode, fname in (("terrain", "tileset.json"), ("ellipsoid", "tileset_ellipsoid.json")):
        kids, corners, nbytes = [], [], 0
        for t in tiles:
            frame = LocalFrame(t["x"], t["y"], float(heights.h([t["x"]], [t["y"]], 0.0, mode)[0]))
            mesh = t["build_mesh"](frame, mode)
            if mesh.empty():
                continue
            enu, nrm, fid, idx = mesh.arrays()
            glb = build_glb_multi(enu_to_gltf(enu), enu_to_gltf(nrm), [(fid, 0, cls, len(t["records"]))], idx,
                                  HEAT3D_SCHEMA, [(cls, t["records"])], base_color=(1.0, 1.0, 1.0, 1.0), name=name,
                                  compact=True, double_sided=True)
            uri = f"tiles/{name}_{t['key']}_{mode}.glb"
            (out / uri).write_bytes(glb)
            nbytes += len(glb)
            lo, hi = enu.min(0) - 0.5, enu.max(0) + 0.5
            kids.append({"transform": frame.transform_matrix(), "boundingVolume": {"box": _box(lo, hi)},
                         "geometricError": 0.0, "refine": "ADD", "content": {"uri": uri}})
            cc = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            corners.append(frame.enu_to_ecef(cc))
        if not kids:
            return {"features": 0}
        allc = np.vstack(corners)
        cx, cy = np.mean([t["x"] for t in tiles]), np.mean([t["y"] for t in tiles])
        rf = LocalFrame(cx, cy, 0.0)
        renu = (allc - rf.origin) @ rf.R
        rbox = _box(renu.min(0) - 1.0, renu.max(0) + 1.0)
        # root box in the root ENU frame expressed without a transform: convert its centre/axes to ECEF
        c = rf.enu_to_ecef(np.array(rbox[:3])[None, :])[0]
        axes = np.array(rbox[3:]).reshape(3, 3) @ rf.R.T
        ts = {"asset": {"version": "1.1", "generator": f"HeatTwin3D {__version__}", "extras": {**extras, "height_mode": mode}},
              "geometricError": root_error * 2,
              "root": {"boundingVolume": {"box": [*map(float, c), *map(float, axes.reshape(-1))]},
                       "geometricError": root_error, "refine": "ADD", "children": kids}}
        (out / fname).write_text(json.dumps(ts, indent=1, ensure_ascii=False), encoding="utf-8")
        info[mode] = {"tiles": len(kids), "bytes": nbytes}
        info["tiles"] = len(kids)
    return info


# ---------------------------------------------------------------- analysis

def _drill_lookup(zones: list[dict]):
    tree = STRtree([z["geometry"] for z in zones])

    def at(pt: Point) -> dict | None:
        best = None
        for j in tree.query(pt, predicate="intersects"):
            z = zones[int(j)]
            if best is None or DRILL_ORDER.index(z["restriction_class"]) > DRILL_ORDER.index(best["restriction_class"]):
                best = z
        return best
    return at


def _stage_year(share: float, stages: list) -> int:
    for year, upto in stages:
        if share <= upto + 1e-9:
            return int(year)
    return int(stages[-1][0])


def build_heat3d(args) -> int:
    t0 = time.time()
    log = (lambda *a: None) if getattr(args, "quiet", False) else (lambda *a: print(*a, flush=True))
    P = load_params(args.params)
    lod2_dir, out = Path(args.lod2), Path(args.out)
    L = load_lod2(lod2_dir)
    blds = L["buildings"]
    log(f"  LoD2: {len(blds)} buildings in {len(L['leaves'])} leaves, geoid offset {L['offset']} m")
    ground = Ground([b["x"] for b in blds], [b["y"] for b in blds], [b["ground"] for b in blds],
                    P["ground"]["idw_neighbours"], P["ground"]["idw_max_distance_m"])
    H = Heights(ground, L["leaves"], L["offset"])
    cover = L["coverage"]
    x0, y0 = cover.centroid.x, cover.centroid.y
    data_gaps_common = ["ground height interpolated from LoD2 building ground heights (no DGM)"]

    # ---- inputs
    zones_raw, _ = read_gpkg(args.drilling)
    areas, _ = read_gpkg(args.heat_areas)
    lines, _ = read_gpkg(args.line_density)
    zone_attr = (zones_raw[0].get("source_attribution") if zones_raw else "") or LUBW_SOURCE
    line_attr = (lines[0].get("source_attribution") if lines else "") or "Wärmeatlas BW"

    # ---- 1) drilling zones (clipped to the LoD2 coverage)
    zones = []
    for z in zones_raw:
        g = z["geometry"].intersection(cover) if z["geometry"] is not None else None
        for p in _polys(g):
            if p.area < 50:
                continue
            zones.append({"zone_id": f"WSG{len(zones) + 1:03d}", "zone_raw": z.get("zone_raw") or "",
                          "restriction_class": z.get("restriction_class") or "pruefen",
                          "restriction_label": z.get("restriction_label") or "", "geometry": p})
    drill_at = _drill_lookup(zones) if zones else (lambda pt: None)
    Ps = P["subsurface"]
    zrec = [{"zone_id": z["zone_id"], "zone_raw": z["zone_raw"], "restriction_class": z["restriction_class"],
             "restriction_label": z["restriction_label"], "area_km2": round(z["geometry"].area / 1e6, 4),
             "depth_m": Ps["depth_m"], "source": zone_attr, "confidence": "high",
             "data_gap": " | ".join(["zone boundaries official (LUBW); drawn depth = typical probe depth (ASSUMPTION)",
                                     "clipped to the LoD2 coverage", *data_gaps_common])} for z in zones]

    def zone_mesh(frame, mode):
        m = Mesh()
        for i, z in enumerate(zones):
            p = orient(z["geometry"].simplify(1.0), 1.0)
            rings = [np.asarray(p.exterior.coords)] + [np.asarray(r.coords) for r in p.interiors]
            top, bot = [], []
            for r in rings:
                r = _densify(r[:, :2], Ps["densify_m"])[:-1]
                if len(r) < 3:
                    continue
                g = ground(r[:, 0], r[:, 1])
                ht = H.h(r[:, 0], r[:, 1], -Ps["top_below_ground_m"], mode, g)
                hb = H.h(r[:, 0], r[:, 1], -Ps["depth_m"], mode, g)
                top.append(frame.to_enu(r[:, 0], r[:, 1], ht))
                bot.append(frame.to_enu(r[:, 0], r[:, 1], hb))
            if top:
                m.tub(top, bot, i)
        return m

    extras_common = {"city": args.city or "", "params": "heattwin3d/params/heat3d_params.json (ASSUMPTION)",
                     "geoid_offset_m": L["offset"]}
    info = {}
    if zones:
        info["subsurface"] = _write_variant_tilesets(out / "subsurface", "subsurface", zone_mesh, "DrillingRestrictionZone",
                                                     zrec, H, x0, y0, {**extras_common, "dataset": "drilling_restrictions",
                                                                       "attribution": zone_attr}, alpha=0.5)
        to_wgs = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)
        feats = [{"type": "Feature", "properties": {k: v for k, v in r.items() if k in
                                                    ("zone_id", "zone_raw", "restriction_class", "restriction_label")},
                  "geometry": mapping(_reproject(z["geometry"].simplify(2.0), to_wgs))}
                 for r, z in zip(zrec, zones)]
        (out / "drilling_zones.json").write_text(json.dumps(
            {"type": "FeatureCollection", "name": "drilling_zones", "attribution": zone_attr, "features": feats},
            ensure_ascii=False), encoding="utf-8")
    log(f"  subsurface: {len(zones)} zone polygons in coverage")

    # ---- 2) heat-network segments
    Pn = P["network"]
    base_areas = [a for a in areas if a.get("category_key") in Pn["area_category_keys"]]
    opt_areas = [a for a in areas if a.get("category_key") in Pn["option_category_keys"]]
    segs = []
    for kind, arr in (("base", base_areas), ("option", opt_areas)):
        for a in arr:
            ag = a["geometry"]
            for ln in lines:
                if ln.get("heat_line_flag") != "ok" or ln["geometry"] is None or not ln["geometry"].intersects(ag):
                    continue
                dens = float(ln.get("line_density_mwh_m_a") or 0.0)
                if kind == "option" and dens < Pn["option_min_line_density_mwh_m_a"]:
                    continue
                parts = [p for p in _lines(ln["geometry"].intersection(ag)) if p.length > 5]
                if parts:
                    segs.append({"kind": kind, "area": a, "line": ln, "dens": dens, "parts": parts,
                                 "length": sum(p.length for p in parts)})
    base = sorted([s for s in segs if s["kind"] == "base"], key=lambda s: -s["dens"])
    tot = sum(s["length"] for s in base) or 1.0
    cum = 0.0
    for s in base:
        cum += s["length"]
        s["year"], s["optional"] = _stage_year(cum / tot - s["length"] / tot * 0.5, Pn["stages"]), False
    for s in segs:
        if s["kind"] == "option":
            s["year"], s["optional"] = int(Pn["option_year"]), True
    for i, s in enumerate(sorted(segs, key=lambda s: (s["year"], -s["dens"]))):
        s["id"] = f"N{i + 1:04d}"
        s["conn"], s["heat"] = 0, 0.0
    log(f"  network: {len(base)} base segments ({tot / 1000:.1f} km), "
        f"{len(segs) - len(base)} optional segments")

    # ---- 3) per building: area, drilling class, path, connection, probes
    Pp = P["probes"]
    seg_geoms = [unary_union(s["parts"]) for s in segs]
    seg_tree = STRtree(seg_geoms) if segs else None
    area_tree = STRtree([a["geometry"] for a in areas]) if areas else None
    for b in blds:
        pt = Point(b["x"], b["y"])
        a = None
        if area_tree is not None:
            hits = [areas[int(j)] for j in area_tree.query(pt, predicate="intersects")]
            a = hits[0] if hits else None
        b["area_id"] = a["area_id"] if a else ""
        z = drill_at(pt)
        b["drill"] = z["restriction_class"] if z else "frei"
        b["zone_raw"] = z["zone_raw"] if z else ""
        b["zone_label"] = z["restriction_label"] if z else ""
        b["path"], b["year"], b["probes"], b["fit"] = "kein_bedarf", 0, 0, "nicht_relevant"
        if b["heat"] < Pp["min_heat_demand_kwh_a"]:
            continue
        if seg_tree is not None and a is not None:
            cand = [int(j) for j in seg_tree.query(pt.buffer(Pn["connect_max_distance_m"]), predicate="intersects")]
            cand = [j for j in cand if segs[j]["area"]["area_id"] == a["area_id"]]
            if cand:
                j = min(cand, key=lambda j: seg_geoms[j].distance(pt))
                s = segs[j]
                b["path"] = "netz_option" if s["optional"] else "netz"
                b["year"], b["seg"] = s["year"], j
                s["conn"] += 1
                s["heat"] += b["heat"] / 1000.0
                continue
        # decentral: provisional path from the protection zone; the parcel placement (below) decides
        b["path"] = {"frei": "ews", "pruefen": "ews_pruefen"}.get(b["drill"], "luft_wp")
        b["ground_kwh"] = b["heat"] * (1.0 - 1.0 / Pp["seasonal_performance_factor"])

    # ---- 3b) feeders from reported heat sources (Step07 routes) and the sources themselves
    sources = _load_sources(args, segs, seg_geoms, Pn)
    for f in sources["feeders"]:
        segs.append(f)

    srec = [{"segment_id": s["id"], "street_name": s["line"].get("street_name") or "", "area_id": s["area"]["area_id"],
             "area_name": s["area"].get("name") or "", "line_density_mwh_m_a": round(s["dens"], 3),
             "length_m": round(s["length"], 1), "build_year": s["year"], "optional": s["optional"],
             "connected_buildings": s["conn"], "connected_heat_mwh_a": round(s["heat"], 2),
             "segment_kind": s.get("kind_label", "verteilung"),
             "source": s.get("src") or f"{line_attr} | heat-network areas: municipal heat-planning model (Wärme-Kälte-Atlas)",
             "confidence": "low",
             "data_gap": s.get("gap") or " | ".join([
                 "route = street centre line of the heat atlas, not a planned route",
                 "build year = ASSUMPTION (ranking by Wärmeliniendichte, params network.stages)",
                 *(["optional extension in a Prüfgebiet (economics open)"] if s["optional"] else []),
                 "pipe drawn at ASSUMPTION depth with exaggerated radius", *data_gaps_common])}
            for s in segs]

    def net_mesh(frame, mode):
        m = Mesh()
        for i, s in enumerate(segs):
            for p in s["parts"]:
                c = _densify(np.asarray(p.coords)[:, :2], 10.0)
                h = H.h(c[:, 0], c[:, 1], -Pn["pipe_depth_m"], mode)
                m.tube(frame.to_enu(c[:, 0], c[:, 1], h), Pn["pipe_radius_vis_m"], i)
        return m

    if segs:
        info["network"] = _write_variant_tilesets(out / "network", "network", net_mesh, "HeatNetworkSegment", srec, H,
                                                  x0, y0, {**extras_common, "dataset": "heat_network_scenario",
                                                           "attribution": line_attr})

    fields = _probe_fields(args, blds, P, ground, zone_attr, data_gaps_common, log) if args.parcels else []

    def probe_mesh_for(sub):
        def build(frame, mode):
            m = Mesh()
            r = Pp["radius_vis_m"]
            for i, f in enumerate(sub):
                pts = f["positions"]
                gx = ground(pts[:, 0], pts[:, 1]) if f["probes_on_parcel"] else np.array([f["ground"]] * len(pts))
                ht = H.h(pts[:, 0], pts[:, 1], -0.3, mode, gx)
                hb = H.h(pts[:, 0], pts[:, 1], -f["draw_depth"], mode, gx)
                for tp, bt in zip(frame.to_enu(pts[:, 0], pts[:, 1], ht), frame.to_enu(pts[:, 0], pts[:, 1], hb)):
                    m.vcyl(tp, bt, r, i)
            return m
        return build

    if fields:
        by_key = defaultdict(list)
        for f in fields:
            c = f["positions"].mean(0)
            by_key[(int(c[0] // 1000), int(c[1] // 1000))].append(f)
        ptiles = [{"key": f"{k[0]}_{k[1]}", "x": k[0] * 1000.0 + 500, "y": k[1] * 1000.0 + 500,
                   "records": [f["rec"] for f in sub], "build_mesh": probe_mesh_for(sub)}
                  for k, sub in sorted(by_key.items())]
        info["probes"] = _write_tiled_tilesets(out / "probes", "probes", ptiles, "GeoProbeField", H,
                                               {**extras_common, "dataset": "geo_probe_fields",
                                                "attribution": "ALKIS Flurstücke (LGL, dl-de/by-2-0) | " + zone_attr})
    log(f"  probes: {len(fields)} parcel probe fields, {sum(len(f['positions']) for f in fields if f['probes_on_parcel'])} "
        f"probes placed; fit: {dict(Counter(f['rec']['probe_fit'] for f in fields))}")

    # ---- 3c) heat sources (reported waste heat, wastewater plant)
    if sources["sites"]:
        def src_mesh(frame, mode):
            m = Mesh()
            for i, sct in enumerate(sources["sites"]):
                hgt = sct["marker_h"]
                g = ground([sct["x"]], [sct["y"]])
                top = frame.to_enu([sct["x"]], [sct["y"]], H.h([sct["x"]], [sct["y"]], hgt, mode, g))[0]
                bot = frame.to_enu([sct["x"]], [sct["y"]], H.h([sct["x"]], [sct["y"]], -2.0, mode, g))[0]
                m.vcyl(top, bot, sct["marker_r"], i, sides=12)
            return m
        info["sources"] = _write_variant_tilesets(out / "sources", "sources", src_mesh, "HeatSource",
                                                  [sct["rec"] for sct in sources["sites"]], H, x0, y0,
                                                  {**extras_common, "dataset": "heat_sources"})
        log(f"  sources: {len(sources['sites'])} sites, {len(sources['feeders'])} feeder routes")

    # ---- 4) enrich LoD2 property tables (geometry untouched)
    by_leaf = defaultdict(dict)
    for b in blds:
        by_leaf[b["leaf"]][b["row"]] = b
    for lf in L["leaves"]:
        path = lod2_dir / lf["uri"]
        rows = by_leaf.get(lf["uri"], {})
        n = lf["n"]
        get = lambda i, k, d: rows[i][k] if i in rows else d  # noqa: E731
        vals = {"heat_path": [get(i, "path", "kein_bedarf") for i in range(n)],
                "connect_year": [get(i, "year", 0) for i in range(n)],
                "heat_area_id": [get(i, "area_id", "") for i in range(n)],
                "drill_class": [get(i, "drill", "frei") for i in range(n)],
                "probes_needed": [get(i, "probes", 0) for i in range(n)],
                "probe_fit": [get(i, "fit", "nicht_relevant") for i in range(n)]}
        path.write_bytes(add_properties(path.read_bytes(), 0, LOD2_PROPS, vals,
                                        {k: ENUMS[k] for k in ("HeatPath", "DrillClass", "ProbeFit")}))
    log(f"  LoD2 enriched: {len(L['leaves'])} GLBs (+{len(LOD2_PROPS)} properties)")

    # ---- 5) B-Plan: terrain placement + Erdwärme rule vs LUBW
    plan_checks = []
    if args.bplan_dir and Path(args.bplan_dir, "summary.json").exists():
        zones_all = [{"restriction_class": z.get("restriction_class") or "pruefen", "geometry": z["geometry"]}
                     for z in zones_raw if z["geometry"] is not None]   # not clipped: plans may lie outside LoD2
        plan_checks = _bplan_terrain(Path(args.bplan_dir), args.bplan_geojson, ground, L["offset"], zones_all, log)

    # ---- 6) summary
    heat_total = sum(b["heat"] for b in blds) / 1000.0
    years = []
    for y in YEARS:
        built = [s for s in segs if s["year"] <= y and not s["optional"]]
        opt = [s for s in segs if s["year"] <= y and s["optional"]]
        conn = [b for b in blds if b["path"] == "netz" and 0 < b["year"] <= y]
        conn_o = [b for b in blds if b["path"] == "netz_option" and 0 < b["year"] <= y]
        years.append({"year": y, "trench_km": round(sum(s["length"] for s in built) / 1000, 2),
                      "trench_km_optional": round(sum(s["length"] for s in opt) / 1000, 2),
                      "buildings_connected": len(conn), "buildings_connected_optional": len(conn_o),
                      "heat_connected_mwh_a": round(sum(b["heat"] for b in conn) / 1000, 1),
                      "heat_connected_optional_mwh_a": round(sum(b["heat"] for b in conn_o) / 1000, 1),
                      "heat_connected_share": round(sum(b["heat"] for b in conn) / 1000 / heat_total, 4) if heat_total else 0})
    paths = Counter(b["path"] for b in blds)
    path_heat = defaultdict(float)
    for b in blds:
        path_heat[b["path"]] += b["heat"] / 1000.0
    drill = Counter(b["drill"] for b in blds if b["heat"] >= Pp["min_heat_demand_kwh_a"])
    scen = None
    if args.scenario_summary and Path(args.scenario_summary).exists():
        sc = json.loads(Path(args.scenario_summary).read_text(encoding="utf-8"))
        scen = {"legal_basis": sc.get("legal_basis"), "demand_basis": sc.get("demand_basis"), "gaps_de": sc.get("gaps_de"),
                "presets": {k: {"params": v.get("params"),
                                "trajectory": [{kk: t.get(kk) for kk in ("year", "co2_t", "final_gwh", "useful_gwh",
                                                                         "reduction_vs_base_pct", "renovated_share",
                                                                         "fossil_replaced_share")}
                                               for t in v.get("trajectory", [])]}
                            for k, v in sc.get("presets", {}).items()},
                "source": Path(args.scenario_summary).name,
                "note": "City-wide CO2 path of the heat-planning model (Wärme-Kälte-Atlas, WPG § 17); the 3D layers "
                        "show the spatial side (where the network grows, where probes are possible)."}
    summary = {
        "generator": f"HeatTwin3D {__version__}", "dataset": "heat3d", "city": args.city or "",
        "notice": "ILLUSTRATIVE scenario - not a decision of the municipality. Build years, probe sizing and pipe "
                  "geometry are ASSUMPTIONS (see parameters); zones and heat data are official/derived inputs.",
        "years": YEARS, "per_year": years,
        "paths": {k: {"buildings": paths.get(k, 0), "heat_mwh_a": round(path_heat.get(k, 0.0), 1)}
                  for k in [v["name"] for v in ENUMS["HeatPath"]["values"]]},
        "drill_classes_heated_buildings": {k: drill.get(k, 0) for k in DRILL_ORDER},
        "heat_total_mwh_a": round(heat_total, 1),
        "network": {"segments": len(segs), "base_km": round(tot / 1000, 2) if base else 0.0,
                    "areas": sorted({s["area"]["area_id"] for s in segs}),
                    "supply": {a["area_id"]: a.get("supply") for a in base_areas},
                    "areas_detail": [{"area_id": a["area_id"], "name": a.get("name"), "category": a.get("category"),
                                      "category_key": a.get("category_key"), "verdict": a.get("verdict"),
                                      "status": a.get("status"), "supply": a.get("supply"),
                                      "lcoh_net_eur_mwh": a.get("lcoh_net_eur_mwh"),
                                      "lcoh_dez_eur_mwh": a.get("lcoh_dez_eur_mwh")} for a in areas]},
        "probes": {"fields": len(fields), "focus_lonlat": True,
                   "kind": "potential: ground-source heat pump assumed for every heated building outside the network scenario",
                   "probes_placed": int(sum(f["rec"]["probes_placed"] for f in fields)),
                   "by_fit": {k: {"fields": sum(1 for f in fields if f["rec"]["probe_fit"] == k),
                                  "buildings": sum(len(f["buildings"]) for f in fields if f["rec"]["probe_fit"] == k),
                                  "heat_mwh_a": round(sum(f["rec"]["heat_demand_cal_kwh_a"] for f in fields
                                                          if f["rec"]["probe_fit"] == k) / 1000, 1)}
                              for k in [v["name"] for v in ENUMS["ProbeFit"]["values"]][:5]}},
        "heat_sources": [sct["rec"] for sct in sources["sites"]],
        "subsurface": {"zones": len(zones), "by_class": dict(Counter(z["restriction_class"] for z in zones))},
        "plan_checks": plan_checks,
        "scenario_model": scen,
        "parameters": P,
        "layers": info,
        "sources": {"drilling": zone_attr, "line_density": line_attr, "lod2": L["summary"].get("attribution"),
                    "heat_areas": "municipal heat-planning model (Wärme-Kälte-Atlas, WPG)"},
        "default_view": L["summary"].get("default_view"),
        "build_seconds": round(time.time() - t0, 1),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    from .lod2_build import write_flat_variant
    fl = write_flat_variant(lod2_dir)      # after the enrichment, so the flat copies carry the new attributes
    log(f"  LoD2 flat variant: {fl['leaves']} leaves, building bases on the map plane (max |base| {fl['max_base_m']} m)")
    log(f"  heat3d done in {summary['build_seconds']} s -> {out}")
    for y in years:
        log(f"    {y['year']}: {y['trench_km']} km (+{y['trench_km_optional']} opt.), "
            f"{y['buildings_connected']} buildings, {y['heat_connected_mwh_a']} MWh/a connected")
    return 0


# ---------------------------------------------------------------- probe fields on cadastral parcels

def _grid_points(free, spacing: float) -> np.ndarray:
    """Probe positions on a square grid (spacing = minimum distance) inside ``free``; best of four offsets."""
    if free is None or free.is_empty or free.area <= 0:
        return np.zeros((0, 2))
    x0, y0, x1, y1 = free.bounds
    best = np.zeros((0, 2))
    for ox in (0.0, spacing / 2):
        for oy in (0.0, spacing / 2):
            xs = np.arange(x0 + ox, x1 + 1e-9, spacing)
            ys = np.arange(y0 + oy, y1 + 1e-9, spacing)
            if not len(xs) or not len(ys):
                continue
            gx, gy = np.meshgrid(xs, ys)
            pts = np.column_stack([gx.ravel(), gy.ravel()])
            pts = pts[shapely.contains_xy(free, pts[:, 0], pts[:, 1])]
            if len(pts) > len(best):
                best = pts
    return best


def _probe_fields(args, blds, P, ground, zone_attr, gaps_common, log) -> list:
    """Erdwärmesonden fields per ALKIS parcel: needed borehole length vs. probe positions on the free parcel area."""
    Pp = P["probes"]
    parcels, _ = read_gpkg(args.parcels, ["nationalcadastralreference", "label", "areavalue"])
    parcels = [q for q in parcels if q["geometry"] is not None and not q["geometry"].is_empty]
    ptree = STRtree([q["geometry"] for q in parcels])
    hulls = [b["hull"] for b in blds if b.get("hull") is not None]
    htree = STRtree(hulls)
    groups, alone = defaultdict(list), []
    for b in blds:
        if b["path"] not in ("ews", "ews_pruefen", "luft_wp"):
            continue
        hit = ptree.query(Point(b["x"], b["y"]), predicate="within")
        if len(hit):
            groups[int(hit[0])].append(b)
        else:
            alone.append(b)
    per_m = Pp["specific_extraction_w_m"] * Pp["full_load_hours_h_a"] / 1000.0   # kWh/a per metre of borehole
    spacing, edge, clear = Pp["spacing_m"], Pp["parcel_boundary_m"], Pp["building_clearance_m"]
    dmax, ddeep, dmin = Pp["max_depth_m"], Pp["max_depth_deep_m"], Pp["min_depth_m"]
    fields = []
    to_wgs = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)

    def one(bs, parcel):
        heat = sum(b["heat"] for b in bs)
        gk = sum(b["ground_kwh"] for b in bs)
        drill = max((b["drill"] for b in bs), key=DRILL_ORDER.index)
        zb = next(b for b in bs if b["drill"] == drill)
        main = max(bs, key=lambda b: b["heat"])
        need_len = gk / per_m
        n_need = max(1, math.ceil(need_len / dmax))
        free_area, cand = 0.0, np.zeros((0, 2))
        if parcel is not None:
            pg = parcel["geometry"]
            inner = pg.buffer(-edge)
            obst = [hulls[int(j)] for j in htree.query(pg, predicate="intersects")]
            free = inner.difference(unary_union(obst).buffer(clear)) if obst else inner
            free_area = float(free.area)
            if drill not in ("verboten", "eingeschraenkt"):
                cand = _grid_points(free, spacing)
        nfit = len(cand)
        if drill in ("verboten", "eingeschraenkt"):
            fit = "wsg_ausschluss"
        elif parcel is None:
            fit = "kein_flurstueck"
        elif nfit >= n_need:
            fit = "passt"
        elif nfit >= 1 and need_len / nfit <= ddeep:
            fit = "passt_tiefer"
        else:
            fit = "passt_nicht"
        if fit == "passt":
            n, depth = n_need, max(need_len / n_need, dmin)
        elif fit == "passt_tiefer":
            n, depth = nfit, need_len / nfit
        elif fit == "passt_nicht" and nfit:
            n, depth = nfit, dmax
        else:
            n, depth = 0, 0.0
        if n:
            c = np.array([main["x"], main["y"]])
            pos = cand[np.argsort(((cand - c) ** 2).sum(1))[:n]]
        else:
            pos = np.array([[main["x"], main["y"]]])
        ok = fit in ("passt", "passt_tiefer")
        for b in bs:
            b["fit"] = fit
            b["probes"] = int(min(65535, n)) if ok else 0
            if not ok:
                b["path"] = "luft_wp"
        gaps = [f"extraction {Pp['specific_extraction_w_m']:g} W/m at {Pp['full_load_hours_h_a']:g} h/a = VDI 4640-2 "
                "standard value for average ground; geology / LGRB ISONG depth limits not checked (not openly licensed)",
                f"spacing {spacing:g} m between probes (VDI 4640), {edge:g} m to the parcel boundary (recommendation; a "
                f"district office may require 5 m), {clear:g} m to buildings; footprints = convex hull of the LoD2 building",
                f"heat pump SPF {Pp['seasonal_performance_factor']:g} (ASSUMPTION)",
                "pipes, trees, sheds and existing installations in the garden are unknown"]
        if fit == "passt_tiefer":
            gaps.insert(0, f"needs probes deeper than {dmax:g} m: notification under mining law (BBergG § 127)")
        if fit == "passt_nicht":
            gaps.insert(0, f"only {nfit} probe position(s) on the free parcel area - drawn probes cover "
                           f"{round(100 * min(1.0, n * depth / need_len)) if need_len else 0} % of the borehole length")
        if fit == "wsg_ausschluss":
            gaps.insert(0, "Erdwärmesonde excluded by the Wasserschutzgebietszone: stub = conflict marker")
        if fit == "kein_flurstueck":
            gaps.insert(0, "building centre not inside an ALKIS parcel of the data set")
        rec = {"parcel_id": (parcel or {}).get("nationalcadastralreference") or "",
               "parcel_label": (parcel or {}).get("label") or "",
               "building_ids": ";".join(b["building_id"] for b in bs), "address": main["address"],
               "drill_class": drill, "probe_fit": fit, "restriction_label": zb["zone_label"], "zone_raw": zb["zone_raw"],
               "heat_demand_cal_kwh_a": round(heat, 1), "ground_heat_kwh_a": round(gk, 1),
               "borehole_length_m": round(need_len, 1), "probes_needed": int(min(65535, n_need)),
               "probes_placed": int(min(65535, n)), "probe_depth_m": round(depth, 1),
               "probes_fit_max": int(min(65535, nfit)),
               "coverage_share": round(min(1.0, n * depth / need_len), 3) if need_len else 1.0,
               "parcel_area_m2": round(float(parcel["geometry"].area), 1) if parcel is not None else 0.0,
               "free_area_m2": round(free_area, 1),
               "lon": round(float(to_wgs.transform(*pos.mean(0))[0]), 7),
               "lat": round(float(to_wgs.transform(*pos.mean(0))[1]), 7),
               "source": f"ALKIS Flurstücke + LoD2 (LGL, dl-de/by-2-0) | heat demand: Wärmeatlas BW (calibrated) | "
                         f"{zone_attr} | sizing rules: VDI 4640 Blatt 2",
               "confidence": "medium", "data_gap": " | ".join([*gaps, *gaps_common])}
        fields.append({"rec": rec, "positions": pos, "probes_on_parcel": bool(n), "buildings": bs,
                       "draw_depth": depth if n else Pp["blocked_stub_m"], "ground": main["ground"]})

    for j, bs in groups.items():
        one(bs, parcels[j])
    for b in alone:
        one([b], None)
    return fields


# ---------------------------------------------------------------- heat sources + feeder routes

def _load_sources(args, segs, seg_geoms, Pn) -> dict:
    out = {"sites": [], "feeders": []}

    def nearest(pt):
        if not seg_geoms:
            return None, float("inf")
        d = [g.distance(pt) for g in seg_geoms]
        j = int(np.argmin(d))
        return j, float(d[j])

    if getattr(args, "waste_heat", None) and Path(args.waste_heat).exists():
        rows, _ = read_gpkg(args.waste_heat)
        sites = {}
        for r in rows:
            g = r["geometry"]
            sites.setdefault((r.get("name") or "", round(g.x, 1), round(g.y, 1)), []).append(r)
        for (name, _, _), rs in sites.items():
            pt = rs[0]["geometry"]
            mwh = sum(float(r.get("menge_mwh_a") or 0) for r in rs)
            kw = sum(float(r.get("leistung_kw") or 0) for r in rs)
            temps = ", ".join(f"{float(r['temp_c']):g} °C" for r in sorted(rs, key=lambda r: -float(r.get("temp_c") or 0))
                              if r.get("temp_c") is not None)
            _, d = nearest(pt)
            out["sites"].append({"x": pt.x, "y": pt.y, "marker_h": 15.0 + 10.0 * math.log10(max(mwh, 10.0)),
                                 "marker_r": 4.0 + 2.0 * math.log10(max(mwh, 10.0)), "rec": {
                "source_id": f"Q{len(out['sites']) + 1:02d}", "name": name, "kind": "abwaerme", "heat_mwh_a": round(mwh, 1),
                "power_kw": round(kw, 1), "temps_c": temps, "entries": len(rs), "distance_network_m": round(d, 1),
                "source": (rs[0].get("source_attribution") or "BfEE Plattform für Abwärme") + " (reported under EnEfG § 17)",
                "confidence": "medium",
                "data_gap": "location = geocoded company address (Nominatim), not the outlet | quantities and temperatures "
                            "as reported by the company, not verified | marker height ~ log(quantity), display only"}})
    if getattr(args, "wastewater_plants", None) and Path(args.wastewater_plants).exists():
        rows, _ = read_gpkg(args.wastewater_plants)
        named = {}
        for r in rows:
            dmin = min(float(r.get("dist_waermenetz_m") or 1e9), float(r.get("dist_pruefgebiet_m") or 1e9))
            if not r.get("in_gemeinde") or dmin > 1000 or nearest(r["geometry"].centroid)[1] > 2000:
                continue
            key = r.get("name") or r.get("osm_id")
            named.setdefault(key, []).append(r)
        for key, rs in named.items():
            g = unary_union([r["geometry"] for r in rs]).centroid
            _, d = nearest(g)
            out["sites"].append({"x": g.x, "y": g.y, "marker_h": 25.0, "marker_r": 6.0, "rec": {
                "source_id": f"Q{len(out['sites']) + 1:02d}",
                "name": rs[0].get("name") or "Kläranlage (OSM, ohne Name)", "kind": "klaeranlage",
                "heat_mwh_a": -1.0, "power_kw": -1.0, "temps_c": "", "entries": len(rs), "distance_network_m": round(d, 1),
                "source": "© OpenStreetMap contributors (ODbL 1.0), man_made=wastewater_plant" +
                          (f"; operator: {rs[0].get('operator')}" if rs[0].get("operator") else ""),
                "confidence": "low",
                "data_gap": "heat potential unknown: needs the dry-weather flow V_TW from the operator (W = c·ρ·V_TW·ΔT) | "
                            "location from OSM"}})
    if getattr(args, "waste_heat_routes", None) and Path(args.waste_heat_routes).exists():
        rows, _ = read_gpkg(args.waste_heat_routes)
        for r in rows:
            ln = r["geometry"]
            if ln is None or ln.is_empty:
                continue
            end = Point(ln.coords[-1])
            # the route ends in a heat-network area -> built with the first segments of that area
            in_area = [q for q in segs if q["area"]["geometry"].distance(end) <= 50.0]
            if in_area:
                first = min(in_area, key=lambda q: (q["optional"], q["year"]))
                seg = {"area": first["area"], "year": first["year"], "optional": first["optional"]}
            else:
                j, d = nearest(end)
                seg = segs[j] if j is not None and d <= 150 else None
            out["feeders"].append({
                "kind": "feeder", "kind_label": "zubringer", "id": f"Z{len(out['feeders']) + 1:02d}",
                "area": seg["area"] if seg else {"area_id": "", "name": ""},
                "line": {"street_name": f"Zubringer {r.get('source_name') or ''}".strip()},
                "dens": float(r.get("mwh_per_m_a") or 0.0), "parts": [ln],
                "length": float((r.get("route_m") or 0) + (r.get("connector_m") or 0)) or ln.length,
                "year": seg["year"] if seg else int(Pn["option_year"]), "optional": seg["optional"] if seg else True,
                "conn": 0, "heat": float(r.get("deliverable_mwh_a") or 0.0),
                "src": f"{r.get('source_attribution') or ''} | network: {r.get('network_source') or ''}",
                "gap": " | ".join([f"route = {r.get('method') or 'heuristic shortest path over the street network'}",
                                   f"use: {r.get('use_class') or ''}; deliverable {r.get('deliverable_mwh_a')} MWh/a "
                                   f"({r.get('coverage_pct')} % of the cluster demand) - model result of the Atlas (Step07)",
                                   "build year = year of the connected network segment (ASSUMPTION)"])})
    return out

# ---------------------------------------------------------------- B-Plan on terrain (D3c)

def _rule_check(rule: str, shares: dict) -> str:
    r = (rule or "").lower()
    strict = any(k in r for k in ("unzulässig", "unzulaessig", "ausgeschlossen", "verboten", "nicht zulässig"))
    permits = any(k in r for k in ("zulässig", "zulaessig", "erlaubt")) and not strict
    names_zone = "wasserschutz" in r or "wsg" in r
    worst = max((k for k, v in shares.items() if v > 0.01), key=DRILL_ORDER.index, default="frei")
    if worst == "frei":
        if names_zone:
            return "plan_names_zone_not_in_lubw"
        return "no_zone" if not strict else "plan_stricter"
    if strict:
        return "consistent" if worst in ("verboten", "eingeschraenkt") else "plan_stricter"
    if permits:
        return "plan_permits_but_lubw_restricts"
    return "zone_named" if names_zone else "plan_silent"


def _shift_glb(glb: bytes, transform: list[float], dh_of_vertex) -> tuple[bytes, np.ndarray]:
    """Add an ellipsoidal height dh(x_utm, y_utm, feature_id) to every vertex (exact, via geodetic coords)."""
    js, binary = read_glb(glb)
    prim = js["meshes"][0]["primitives"][0]
    ai = prim["attributes"]["POSITION"]
    pos = accessor_array(js, binary, ai).astype(np.float64)
    fid = accessor_array(js, binary, prim["attributes"]["_FEATURE_ID_0"]).astype(np.int64)
    m = np.array(transform).reshape(4, 4).T
    enu = gltf_to_enu(pos)
    ecef = enu @ m[:3, :3].T + m[:3, 3]
    to_geo = Transformer.from_crs("EPSG:4978", "EPSG:4979", always_xy=True)
    to_ecef = Transformer.from_crs("EPSG:4979", "EPSG:4978", always_xy=True)
    to_utm = Transformer.from_crs("EPSG:4979", "EPSG:25832", always_xy=True)
    lon, lat, h = to_geo.transform(ecef[:, 0], ecef[:, 1], ecef[:, 2])
    x, y = to_utm.transform(lon, lat)
    h2 = h + dh_of_vertex(np.asarray(x), np.asarray(y), fid)
    ex, ey, ez = to_ecef.transform(lon, lat, h2)
    enu2 = (np.column_stack([ex, ey, ez]) - m[:3, 3]) @ m[:3, :3]
    p2 = np.ascontiguousarray(enu_to_gltf(enu2), np.float32)
    acc = js["accessors"][ai]
    bv = js["bufferViews"][acc["bufferView"]]
    if acc["componentType"] != FLOAT or bv.get("byteStride", 12) != 12:
        raise ValueError("unexpected POSITION layout")
    b = bytearray(binary)
    o = bv["byteOffset"] + acc.get("byteOffset", 0)
    b[o:o + p2.nbytes] = p2.tobytes()
    acc["min"], acc["max"] = [float(v) for v in p2.min(0)], [float(v) for v in p2.max(0)]
    return write_glb(js, bytes(b)), enu2


def _bplan_terrain(bdir: Path, outlines_geojson: str | None, ground: Ground, off: float, zones: list[dict], log) -> list:
    summ = json.loads((bdir / "summary.json").read_text(encoding="utf-8"))
    plans = summ.get("plans", [])
    to_utm = Transformer.from_crs("EPSG:4326", "EPSG:25832", always_xy=True)
    outl = {}
    if outlines_geojson and Path(outlines_geojson).exists():
        gj = json.loads(Path(outlines_geojson).read_text(encoding="utf-8"))
        for f in gj.get("features", []):
            g = shape(f["geometry"])
            if abs(g.representative_point().x) <= 180:
                g = _reproject(g, to_utm)
            outl[f["properties"].get("idx")] = g
    gx, gy = ground.xy[:, 0], ground.xy[:, 1]
    checks, plan_ground = [], []
    for p in plans:
        g = outl.get(p.get("plan_idx"))
        if g is not None:
            inside = shapely_contains_xy(g, gx, gy)
            gnd = float(np.median(ground.z[inside])) if inside.sum() >= 3 else float(ground([g.centroid.x], [g.centroid.y])[0])
            tot = g.area
            shares = {k: 0.0 for k in DRILL_ORDER}
            for z in zones:
                if z["geometry"].intersects(g):
                    shares[z["restriction_class"]] = max(shares[z["restriction_class"]],
                                                         z["geometry"].intersection(g).area / tot)
            shares["frei"] = max(0.0, 1.0 - sum(v for k, v in shares.items() if k != "frei"))
        else:
            gnd, shares = -9999.0, {}
        chk = _rule_check(p.get("geothermal_rule", ""), shares) if shares else "no_outline"
        plan_ground.append(gnd)
        checks.append({"plan_idx": p.get("plan_idx"), "plan_name": p.get("plan_name"), "ground_nhn_m": round(gnd, 2),
                       "lubw_shares": {k: round(v, 3) for k, v in shares.items() if v > 0.0005},
                       "plan_rule": p.get("geothermal_rule", ""), "geothermal_check": chk})
    # envelopes: every vertex on the local ground (height limits are read as heights above ground)
    for name, per_vertex in (("envelopes", True), ("buildings", False)):
        ts_path = bdir / name / "tileset.json"
        if not ts_path.exists():
            continue
        ts = json.loads(ts_path.read_text(encoding="utf-8"))
        glb_path = bdir / name / ts["root"]["content"]["uri"]
        raw = glb_path.read_bytes()
        js, binary = read_glb(raw)
        if name == "envelopes":
            # align rows by plan_idx (not by order)
            idx_col = read_property_table(js, binary, 0, ["plan_idx"])["plan_idx"]
            byidx = {c["plan_idx"]: c for c in checks}
            vals = {"ground_nhn_m": [byidx.get(int(v), {}).get("ground_nhn_m", -9999.0) for v in idx_col],
                    "lubw_drill_classes": ["; ".join(f"{k} {round(100 * s)} %" for k, s in
                                                     byidx.get(int(v), {}).get("lubw_shares", {}).items())
                                           for v in idx_col],
                    "geothermal_check": [byidx.get(int(v), {}).get("geothermal_check", "no_outline") for v in idx_col]}
            raw = add_properties(raw, 0, PLAN_PROPS, vals)
            glb_path.write_bytes(raw)

        if per_vertex:
            def dh(x, y, fid):
                return ground(x, y) + off
        else:
            js2, b2 = read_glb(raw)
            prim = js2["meshes"][0]["primitives"][0]
            pos = gltf_to_enu(accessor_array(js2, b2, prim["attributes"]["POSITION"]).astype(np.float64))
            f = accessor_array(js2, b2, prim["attributes"]["_FEATURE_ID_0"]).astype(np.int64)
            nf = int(f.max()) + 1
            m = np.array(ts["root"]["transform"]).reshape(4, 4).T
            cnt = np.bincount(f, minlength=nf).astype(float)
            mean = np.column_stack([np.bincount(f, pos[:, k], minlength=nf) for k in range(3)]) / np.maximum(cnt, 1)[:, None]
            ecef = mean @ m[:3, :3].T + m[:3, 3]
            cx, cy, _ = Transformer.from_crs("EPSG:4978", "EPSG:25832", always_xy=True).transform(ecef[:, 0], ecef[:, 1], ecef[:, 2])
            gf = ground(cx, cy) + off

            def dh(x, y, fid, gf=gf):
                return gf[fid]
        glb2, enu2 = _shift_glb(raw, ts["root"]["transform"], dh)
        uri = f"{name}_terrain.glb"
        (bdir / name / uri).write_bytes(glb2)
        lo, hi = enu2.min(0) - 0.5, enu2.max(0) + 0.5
        c, hh = (lo + hi) / 2, (hi - lo) / 2
        ts2 = json.loads(json.dumps(ts))
        ts2["root"]["content"]["uri"] = uri
        ts2["root"]["boundingVolume"]["box"] = [*map(float, c), float(hh[0]), 0, 0, 0, float(hh[1]), 0, 0, 0, float(hh[2])]
        ts2["asset"].setdefault("extras", {}).update({
            "height_mode": "terrain", "base_height_m_ellipsoidal": None,
            "terrain_note": ("vertices on the local ground: NHN from LoD2 ground heights (IDW) + geoid offset "
                             f"{off} m" if per_vertex else
                             f"each block on the ground at its centroid (LoD2 ground heights, IDW) + geoid offset {off} m")})
        (bdir / name / "tileset_terrain.json").write_text(json.dumps(ts2, indent=2, ensure_ascii=False), encoding="utf-8")
    # summary.json: per-plan ground + check (tabular twin of the tile metadata)
    byidx = {c["plan_idx"]: c for c in checks}
    for p in plans:
        c = byidx.get(p.get("plan_idx"))
        if c:
            p["ground_nhn_m"] = c["ground_nhn_m"]
            p["geothermal_check"] = c["geothermal_check"]
            p["lubw_drill_classes"] = "; ".join(f"{k} {round(100 * v)} %" for k, v in c["lubw_shares"].items())
    summ.setdefault("georeference", {})["terrain_variant"] = ("envelopes/tileset_terrain.json, buildings/tileset_terrain.json:"
                                                              " placed on the local ground (heattwin3d heat3d)")
    (bdir / "summary.json").write_text(json.dumps(summ, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"  B-Plan: {len(checks)} plans placed on the ground; checks: {dict(Counter(c['geothermal_check'] for c in checks))}")
    return checks


def shapely_contains_xy(geom, x, y) -> np.ndarray:
    return np.asarray(shapely.contains_xy(geom, x, y), bool)


def check_heat3d_output(out: Path) -> dict:
    """Every content's vertices lie inside its root box (both variants)."""
    res = {"ok": True, "tilesets": 0, "contents": 0}

    def inside(box, pts):
        b = np.asarray(box, float)
        t = np.linalg.solve(b[3:].reshape(3, 3).T, (pts - b[:3]).T).T
        return bool(np.all(np.abs(t) <= 1.0 + 1e-6))

    for ts_path in sorted(out.glob("*/tileset*.json")):
        ts = json.loads(ts_path.read_text(encoding="utf-8"))
        root = ts["root"]
        for node in _walk_leaves(root):
            js, binary = read_glb((ts_path.parent / node["content"]["uri"]).read_bytes())
            enu = gltf_to_enu(accessor_array(js, binary, js["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
                              .astype(float))
            res["ok"] &= inside(node["boundingVolume"]["box"], enu)
            if node is not root:          # children: content must also lie inside the root box (ECEF)
                m = np.array(node["transform"]).reshape(4, 4).T
                res["ok"] &= inside(root["boundingVolume"]["box"], enu[::25] @ m[:3, :3].T + m[:3, 3])
            res["contents"] += 1
        res["tilesets"] += 1
    return res


if __name__ == "__main__":  # pragma: no cover
    sys.exit("use: python3 -m heattwin3d heat3d ...")
