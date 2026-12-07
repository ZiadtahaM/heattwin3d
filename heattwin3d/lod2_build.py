"""Deliverable D1: German AdV LoD2 CityGML -> OGC 3D Tiles 1.1 with heat-planning metadata.

    python3 -m heattwin3d lod2 --gml-dir <dir with *.gml> --out <dir> \
        [--buildings-gpkg <attrs.gpkg>] [--heat-gpkg <heat_demand_cal.gpkg>] [--geoid-offset 48.0]

Output (``<out>/``):
  tileset.json              heights = NHN + geoid offset (ellipsoidal) - use with a terrain provider
  tileset_ellipsoid.json    same GLBs; every 1 km leaf shifted down by its median ground height, so
                            buildings sit on Cesium's bare WGS84 ellipsoid (no terrain)
  tiles/<gml name>.glb      one glTF 2.0 content per CityGML file (1 km tile in BW)
  summary.json              counts, join and PV statistics, colour breaks, parameters, provenance

Tiling: explicit quadtree-like hierarchy root -> one tile per delivery tile (2 km zip in BW; no content)
-> leaves (1 km GML, content). Explicit rather than implicit tiling because the coverage is irregular
(10 of 16 2 km cells for Ehingen) and leaf contents come 1:1 from the source files.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely.geometry import Point, Polygon, box as sbox
from shapely.ops import unary_union

from . import __version__
from .citygml import LoD2Building, iter_buildings, read_srs
from .geo import LocalFrame, enu_to_gltf
from .glb import build_glb_multi
from .lod2_geom import triangulate_polygon
from .lod2_join import heat_coverage, join
from .pv import PV_CLASSES, assess_face, load_params, tilt_azimuth
from .schema import LOD2_SCHEMA

CODES_FILE = Path(__file__).resolve().parent / "params" / "adv_codes.json"
DEFAULT_GEOID_OFFSET_M = 48.0
LOD2_COLOR = (0.92, 0.92, 0.9, 1.0)  # near-white: the viewer style decides the colour (multiplied)
GE_GROUP, GE_ROOT, GE_TILESET = 160.0, 1000.0, 2000.0
DEFAULT_LOD2_SOURCE = "LGL BW LoD2 2026, dl-de/by-2-0"
DEFAULT_HEAT_SOURCE = "Wärmeatlas BW (KEA/LUBW/LGL et al., dl-de/by-2-0) via Wärme-Kälte-Atlas"
ATTRIBUTION_BW = "Datenquelle: LGL, www.lgl-bw.de, dl-de/by-2-0"


# ------------------------------------------------------------------ codes
def load_codes() -> dict:
    return json.loads(CODES_FILE.read_text(encoding="utf-8"))


def function_group(code: str | None) -> str:
    if not code:
        return "unknown"
    pre, _, num = code.partition("_")
    if pre != "31001":
        return "structure" if pre[:1] == "5" else "unknown"
    try:
        n = int(num)
    except ValueError:
        return "unknown"
    if 1000 <= n < 1100 or n == 1210:
        return "residential"
    if 1100 <= n < 1300 or n in (2310, 2320, 3100):
        return "mixed_use"
    if 1300 <= n < 1400 or 2460 <= n <= 2465:
        return "ancillary"
    if 2500 <= n < 2700:
        return "supply_disposal"
    if 2700 <= n < 2800:
        return "agriculture"
    if 2000 <= n < 2500:
        return "commercial_industrial"
    if 3000 <= n < 3300:
        return "public"
    return "unknown"


def roof_label(codes: dict, rt: str | None) -> str:
    if not rt:
        return ""
    return "; ".join(codes["roofType"].get(c, {}).get("de", f"Code {c}") for c in rt.split(";"))


# ------------------------------------------------------------------ helpers
_TILE_RE = re.compile(r"LoD2_(\d+)_(\d+)_(\d+)_(\d+)_", re.I)


def _group_key(path: Path) -> str:
    """Delivery tile (BW: the 2 km zip directory LoD2_32_<E>_<N>_2_bw), else a 2 km grid cell."""
    for parent in path.parents:
        m = _TILE_RE.match(parent.name + "_")
        if m and m.group(4) != "1":
            return parent.name
    m = _TILE_RE.match(path.stem + "_")
    if m:
        e, n = int(m.group(2)), int(m.group(3))
        return f"grid2km_{e - e % 2}_{n - n % 2}"
    return "all"


def _footprint_2d(rings_list: list[list[np.ndarray]]):
    polys = []
    for rings in rings_list:
        try:
            p = Polygon(rings[0][:, :2], [r[:, :2] for r in rings[1:]])
        except (ValueError, TypeError):
            continue
        if not p.is_valid:
            p = p.buffer(0)
        if not p.is_empty and p.area > 0:
            polys.append(p)
    if not polys:
        return None
    u = unary_union(polys)
    return u if not u.is_empty else None


def _num(v):
    try:
        f = float(v)
        return f if np.isfinite(f) else None
    except (TypeError, ValueError):
        return None


@dataclass
class _Bld:
    b: LoD2Building
    ground_nhn: float
    footprint: object
    footprint_from_roof: bool
    n_polygons: int
    heat: dict = field(default_factory=dict)


def _box_from_points(points_ecef: np.ndarray, frame: LocalFrame, pad: float = 0.5) -> list[float]:
    """Oriented box (ECEF centre + ECEF half-axes) aligned with ``frame``'s ENU axes."""
    enu = (points_ecef - frame.origin) @ frame.R
    lo, hi = enu.min(axis=0) - pad, enu.max(axis=0) + pad
    c = (lo + hi) / 2
    h = (hi - lo) / 2
    centre = frame.enu_to_ecef(c[None, :])[0]
    axes = [frame.R[:, k] * h[k] for k in range(3)]
    return [float(v) for v in (*centre, *axes[0], *axes[1], *axes[2])]


def _box_corners(box: list[float]) -> np.ndarray:
    b = np.asarray(box, float)
    c, ax = b[:3], b[3:].reshape(3, 3)
    s = np.array([[i, j, k] for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)], float)
    return c + s @ ax


# ------------------------------------------------------------------ heat data
def _load_heat(args, log) -> tuple[list[dict], dict]:
    from .gpkg import read_gpkg

    info = {"heat_gpkg": None, "buildings_gpkg": None, "attr_join": "none"}
    rows, attrs = None, None
    if args.heat_gpkg:
        rows, srs = read_gpkg(args.heat_gpkg, ["height_m", "storeys", "floor_area_m2", "heat_demand_kwh_a",
                                               "heat_demand_cal_kwh_a"])
        if srs != 25832:
            raise SystemExit(f"error: {Path(args.heat_gpkg).name} has srs_id {srs}, expected 25832")
        info["heat_gpkg"] = Path(args.heat_gpkg).name
    if args.buildings_gpkg:
        attrs, srs = read_gpkg(args.buildings_gpkg, ["GEBID", "ALKIS_ID", "GEBTYP_GEM", "GEBALTER_T", "OTL", "STN",
                                                     "HNR", "QH_KWH_A", "ENERGIEF_M"])
        if srs != 25832:
            raise SystemExit(f"error: {Path(args.buildings_gpkg).name} has srs_id {srs}, expected 25832")
        info["buildings_gpkg"] = Path(args.buildings_gpkg).name
    if rows is None and attrs is None:
        return [], info
    if rows is not None and attrs is not None:
        same = len(rows) == len(attrs) and all(
            a["geometry"] is not None and b["geometry"] is not None
            and a["geometry"].equals_exact(b["geometry"], 1e-6) for a, b in zip(rows, attrs))
        info["attr_join"] = "row order verified by geometry equality" if same else "skipped: geometries differ"
        if same:
            rows = [dict(a, **r) for r, a in zip(rows, attrs)]
        else:
            log(f"warning: {info['buildings_gpkg']} rows do not match {info['heat_gpkg']} - attributes skipped")
    elif rows is None:
        rows = attrs
    return rows, info


def _heat_for(rows: list[dict], idx: list[int]) -> dict:
    """Aggregate joined heat records (sums for energies, record with the largest footprint for classes)."""
    rs = [rows[j] for j in idx]
    main = max(rs, key=lambda r: r["geometry"].area if r["geometry"] is not None else 0)

    def total(key):
        v = [_num(r.get(key)) for r in rs]
        v = [x for x in v if x is not None]
        return float(sum(v)) if v else None

    ids = [str(r.get("GEBID")) for r in rs if r.get("GEBID") not in (None, "")]
    addr = []
    for r in rs:
        a = " ".join(str(x) for x in (r.get("STN"), r.get("HNR")) if x not in (None, ""))
        if r.get("OTL"):
            a = f"{a}, {r['OTL']}" if a else str(r["OTL"])
        if a and a not in addr:
            addr.append(a)
    ebf = total("ENERGIEF_M")
    fa = total("floor_area_m2")
    return {"gebid": ";".join(dict.fromkeys(ids)), "address": "; ".join(addr),
            "gebtyp": "; ".join(dict.fromkeys(str(r.get("GEBTYP_GEM")) for r in rs if r.get("GEBTYP_GEM"))),
            "baualter": str(main.get("GEBALTER_T") or ""),
            "heat_cal": total("heat_demand_cal_kwh_a"), "heat": total("heat_demand_kwh_a"),
            "ebf": ebf, "floor_area": fa, "fids": [r["fid"] for r in rs], "n": len(rs)}


def state_code(path: Path) -> str:
    """The federal-state code at the end of an AdV LoD2 tile name, e.g. 'BW' for LoD2_32_553_5347_1_BW.gml."""
    stem = path.stem
    return stem.rsplit("_", 1)[-1].upper() if "_" in stem else ""


def looks_like_bw(files: list[Path]) -> bool:
    """True when at least one input tile carries the Baden-Württemberg state code."""
    return any(state_code(f) == "BW" for f in files)


# ------------------------------------------------------------------ main
def build_lod2(args) -> int:
    t0 = time.time()
    log = (lambda *a: None) if getattr(args, "quiet", False) else (lambda *a: print(*a, flush=True))
    gml_dir = Path(args.gml_dir)
    files = sorted(p for p in gml_dir.rglob("*") if p.suffix.lower() in (".gml", ".xml") and p.is_file())
    if not files:
        print(f"error: no .gml files below {gml_dir}", file=sys.stderr)
        return 2
    if (not args.attribution or not args.lod2_source) and not looks_like_bw(files):
        print("warning: the LoD2 files do not look like Baden-Württemberg data (no file name ends in _BW), "
              f"but --attribution/--lod2-source were not given, so the Baden-Württemberg credit "
              f"'{ATTRIBUTION_BW}' and source '{DEFAULT_LOD2_SOURCE}' are written into the output. "
              "Pass --attribution and --lod2-source for the state your data comes from.", file=sys.stderr)
    out = Path(args.out)
    (out / "tiles").mkdir(parents=True, exist_ok=True)
    codes = load_codes()
    pv_params = load_params(args.pv_params)
    off = float(args.geoid_offset)
    lod2_src = args.lod2_source or DEFAULT_LOD2_SOURCE
    heat_src = args.heat_source or DEFAULT_HEAT_SOURCE
    render_kinds = {"roof", "wall", "other"} | ({"closure"} if args.keep_closure else set()) \
        | ({"ground"} if args.keep_ground else set())

    # ---------------- pass 1: parse
    tiles: list[dict] = []
    stats = Counter()
    srs_seen = Counter()
    for f in files:
        srs = read_srs(f) or ""
        srs_seen[srs] += 1
        blds = []
        for b in iter_buildings(f):
            surfs = b.all_surfaces()
            if not surfs:
                stats["buildings_without_geometry"] += 1
                continue
            ground = [p for s in surfs if s.kind == "ground" for p in s.polygons]
            zs = np.concatenate([r[:, 2] for s in surfs for p in s.polygons for r in p])
            gz = np.concatenate([r[:, 2] for p in ground for r in p]) if ground else zs
            fp = _footprint_2d(ground) if ground else None
            from_roof = False
            if fp is None:
                fp = _footprint_2d([p for s in surfs if s.kind in ("roof", "other") for p in s.polygons])
                from_roof = True
                stats["buildings_footprint_from_roof"] += 1
            if args.min_footprint and fp is not None and fp.area < args.min_footprint:
                stats["buildings_dropped_small"] += 1
                continue
            if fp is not None and fp.area < 5.0:
                stats["buildings_footprint_lt_5m2"] += 1
            stats["buildings"] += 1
            stats["building_parts"] += len(b.parts) - 1
            for s in surfs:
                stats[f"polygons_{s.kind}"] += len(s.polygons)
                stats["interior_rings"] += sum(len(p) - 1 for p in s.polygons)
            blds.append(_Bld(b, float(gz.min()), fp, from_roof, sum(len(s.polygons) for s in surfs)))
        if not blds:
            log(f"  {f.name}: no buildings - skipped")
            continue
        tiles.append({"file": f, "name": f.stem, "group": _group_key(f), "buildings": blds})
        log(f"  parsed {f.name}: {len(blds)} buildings")
    if not tiles:
        print("error: no buildings found", file=sys.stderr)
        return 2
    all_b = [b for t in tiles for b in t["buildings"]]

    # ---------------- join with heat data
    rows, heat_info = _load_heat(args, log)
    join_stats = {"method": "1) ID: CityGML core:externalReference name == ALKIS_ID; 2) else spatial: max "
                            "footprint overlap (>= 50 % of the heat-data footprint), fallback representative "
                            "point in LoD2 footprint; every heat record used at most once",
                  **heat_info}
    if rows:
        heat_geoms = [r["geometry"] for r in rows]
        matches, js = join([b.footprint for b in all_b], heat_geoms,
                           lod2_ids=[b.b.external_ref for b in all_b],
                           heat_ids=[r.get("ALKIS_ID") for r in rows] if any("ALKIS_ID" in r for r in rows[:1])
                           else None)
        join_stats.update(js)
        cov = unary_union([sbox(*[float(v) for v in _tile_bounds(t)]) for t in tiles])
        in_cov = heat_coverage(heat_geoms, cov)
        assigned = {j for m in matches for j in m.rows}
        heat_tot = sum((_num(rows[j].get("heat_demand_cal_kwh_a")) or 0.0) for j in np.flatnonzero(in_cov))
        heat_asg = sum((_num(rows[j].get("heat_demand_cal_kwh_a")) or 0.0) for j in assigned)
        n_match = sum(1 for m in matches if m.rows)
        res = [b for b, m in zip(all_b, matches) if function_group(b.b.function) in ("residential", "mixed_use")]
        res_m = sum(1 for b, m in zip(all_b, matches) if m.rows and function_group(b.b.function) in
                    ("residential", "mixed_use"))
        join_stats.update({
            "lod2_buildings": len(all_b), "lod2_matched": n_match,
            "lod2_match_rate": round(n_match / len(all_b), 4),
            "lod2_residential_or_mixed": len(res), "lod2_residential_or_mixed_matched": res_m,
            "lod2_residential_or_mixed_match_rate": round(res_m / max(len(res), 1), 4),
            "heat_records_in_lod2_coverage": int(in_cov.sum()),
            "heat_records_assigned": len(assigned),
            "heat_records_in_coverage_assigned_rate": round(len(assigned & set(np.flatnonzero(in_cov).tolist()))
                                                            / max(int(in_cov.sum()), 1), 4),
            "heat_cal_kwh_a_in_coverage": round(heat_tot, 1),
            "heat_cal_kwh_a_assigned": round(heat_asg, 1),
            "heat_cal_assigned_share": round(heat_asg / heat_tot, 4) if heat_tot else None,
            "lod2_with_several_records": sum(1 for m in matches if len(m.rows) > 1),
            "lod2_point_only": sum(1 for m in matches if m.point_only),
            "iou_median_matched": round(float(np.median([m.iou for m in matches if m.rows])), 3) if n_match else None,
        })
        for b, m in zip(all_b, matches):
            if m.rows:
                b.heat = _heat_for(rows, m.rows) | {"iou": m.iou, "point_only": m.point_only, "by_id": m.by_id}
        log(f"  join: {n_match}/{len(all_b)} LoD2 buildings matched ({100 * n_match / len(all_b):.1f} %), "
            f"{len(assigned)}/{int(in_cov.sum())} heat records in coverage assigned, "
            f"heat share {join_stats['heat_cal_assigned_share']}")

    # ---------------- pass 2: geometry + metadata per tile
    pv_counts = Counter()
    pv_area = Counter()
    pv_kwh = 0.0
    planarity = Counter()
    tile_infos = []
    all_records = []
    deviations = []
    sample_points = []
    to_geo = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)
    for t in tiles:
        blds = t["buildings"]
        x0, y0, x1, y1 = _tile_bounds(t)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        grounds = np.array([b.ground_nhn for b in blds])
        med = float(np.median(grounds))
        deviations.append(grounds - med)
        frame = LocalFrame(cx, cy, med + off)
        # transform all ring vertices of the tile at once
        ring_list = []
        for b in blds:
            for s in b.b.all_surfaces():
                for p in s.polygons:
                    ring_list.extend(p)
        allv = np.vstack(ring_list)
        enu_all = frame.to_enu(allv[:, 0], allv[:, 1], allv[:, 2] + off)
        cursor = 0

        pos, nrm, f0, f1, idx = [], [], [], [], []
        nvert = 0
        b_records, s_records = [], []
        for bi, b in enumerate(blds):
            roof_area = foot_area = 0.0
            pv_area_b = pv_kwh_b = 0.0
            wall_row = None
            gaps = []
            n_roof_faces = 0
            for s in b.b.all_surfaces():
                for p in s.polygons:
                    rings = []
                    for r in p:
                        rings.append(enu_all[cursor:cursor + len(r)])
                        cursor += len(r)
                    tp = triangulate_polygon(rings)
                    if tp is None:
                        stats["polygons_degenerate_skipped"] += 1
                        continue
                    if tp.planarity > 0.5:
                        planarity["gt_0.5m"] += 1
                    elif tp.planarity > 0.05:
                        planarity["gt_0.05m"] += 1
                    n, tri = tp.normal, tp.triangles
                    if s.kind == "ground":
                        foot_area += tp.area
                    if s.kind == "roof":
                        if n[2] < 0:
                            n, tri = -n, tri[:, [0, 2, 1]]
                            stats["roof_polygons_flipped"] += 1
                        roof_area += tp.area
                        tilt, az = tilt_azimuth(n)
                        cls, kwh, _ = assess_face(tp.area, tilt, az, pv_params)
                        pv_counts[cls] += 1
                        if cls != "unsuitable":
                            pv_area_b += tp.area
                            pv_kwh_b += kwh
                            pv_area[cls] += tp.area
                        row = len(s_records)
                        s_records.append({"building_index": bi, "building_id": b.b.gml_id, "surface_id": s.gml_id,
                                          "surface_type": "roof", "tilt_deg": round(tilt, 2),
                                          "azimuth_deg": round(az, 2), "area_m2": round(tp.area, 3),
                                          "pv_class": cls, "pv_kwh_a": round(kwh, 1)})
                        n_roof_faces += 1
                    elif s.kind in render_kinds:
                        if wall_row is None:
                            wall_row = len(s_records)
                            s_records.append({"building_index": bi, "building_id": b.b.gml_id, "surface_id": "",
                                              "surface_type": "wall_group", "tilt_deg": -1.0, "azimuth_deg": -1.0,
                                              "area_m2": 0.0, "pv_class": "unsuitable", "pv_kwh_a": 0.0})
                        row = wall_row
                        s_records[row]["area_m2"] = round(s_records[row]["area_m2"] + tp.area, 3)
                    else:
                        continue
                    if s.kind not in render_kinds:
                        continue
                    m = len(tp.vertices)
                    pos.append(tp.vertices)
                    nrm.append(np.repeat(n[None, :], m, axis=0))
                    f0.append(np.full(m, bi, np.float32))
                    f1.append(np.full(m, row, np.float32))
                    idx.append(tri.reshape(-1) + nvert)
                    nvert += m
                    stats["polygons_rendered"] += 1
            if b.footprint_from_roof:
                foot_area = float(b.footprint.area) if b.footprint is not None else 0.0
                gaps.append("no GroundSurface: footprint and ground height from roof/other polygons")
            if any(s.kind == "other" for s in b.b.all_surfaces()):
                gaps.append("no thematic boundary surfaces: roof faces unknown, no PV assessment")
            fn = b.b.function
            flabel = codes["function"].get(fn or "", "")
            if fn and not flabel:
                gaps.append(f"function code {fn} not in AdV code list")
            rt = b.b.roof_type
            if rt and "9999" in rt.split(";"):
                gaps.append("roofType 9999 (Sonstiges): roof possibly derived from LoD1, not measured")
            mh = b.b.measured_height
            if mh is None:
                gaps.append("measuredHeight missing")
            h = b.heat
            if h:
                ebf = h["ebf"] if h["ebf"] and h["ebf"] > 0 else None
                ref_area = ebf or (h["floor_area"] if h["floor_area"] and h["floor_area"] > 0 else None)
                if ebf is None and ref_area:
                    gaps.append("specific heat demand per Atlas floor-area estimate (Wärmeatlas ENERGIEF_M missing)")
                spec = h["heat_cal"] / ref_area if (h["heat_cal"] is not None and ref_area) else None
                if h["n"] > 1:
                    gaps.append(f"{h['n']} heat-data records aggregated (sum)")
                if not h["by_id"]:
                    gaps.append("heat data joined spatially (no ALKIS-ID match)")
                if h["point_only"]:
                    gaps.append("heat-data join by point-in-footprint only (overlap < 50 %)")
                if h["iou"] < 0.8:
                    gaps.append(f"footprint IoU with heat data {h['iou']:.2f}")
                if not h["baualter"]:
                    gaps.append("Baualter missing in heat data")
                if h["heat_cal"] is None:
                    gaps.append("calibrated heat demand missing in heat data")
                conf = "high" if (h["n"] == 1 and h["iou"] >= 0.8 and h["by_id"]) else \
                    ("medium" if (h["iou"] >= 0.5 or h["by_id"]) else "low")
                src = (f"LoD2: {b.b.source_file}#{b.b.gml_id} ({lod2_src}); heat: {heat_src}, "
                       f"{heat_info.get('heat_gpkg') or heat_info.get('buildings_gpkg')} fid "
                       f"{','.join(str(x) for x in h['fids'])}")
            else:
                ref_area = spec = None
                conf = "low"
                gaps.append("no heat-data building joined: heat demand, GEBID, type and age unknown"
                            if rows else "no heat data supplied")
                src = f"LoD2: {b.b.source_file}#{b.b.gml_id} ({lod2_src})"
            if n_roof_faces and pv_kwh_b > 0:
                gaps.append("PV: screening model v1 without shading (ASSUMPTION)")
            rec = {
                "building_id": b.b.gml_id, "function_code": fn or "", "function_label": flabel,
                "function_group": function_group(fn), "roof_type": rt or "",
                "roof_type_label": roof_label(codes, rt), "measured_height_m": round(mh, 3) if mh is not None else -1.0,
                "ground_nhn_m": round(b.ground_nhn, 3), "roof_area_m2": round(roof_area, 2),
                "footprint_area_m2": round(foot_area, 2), "alkis_match": bool(h),
                "match_iou": round(h["iou"], 3) if h else -1.0, "gebid": h.get("gebid", "") if h else "",
                "address": (h.get("address") if h and h.get("address") else b.b.address),
                "gebtyp": h.get("gebtyp", "") if h else "", "baualter": h.get("baualter", "") if h else "",
                "heat_demand_cal_kwh_a": round(h["heat_cal"], 1) if h and h["heat_cal"] is not None else -1.0,
                "heat_demand_kwh_a": round(h["heat"], 1) if h and h["heat"] is not None else -1.0,
                "specific_heat_kwh_m2a": round(spec, 2) if spec is not None else -1.0,
                "heated_area_m2": round(ref_area, 1) if ref_area else -1.0,
                "pv_suitable_roof_m2": round(pv_area_b, 2), "pv_potential_kwh_a": round(pv_kwh_b, 1),
                "source": src, "confidence": conf, "data_gap": " | ".join(gaps),
            }
            b_records.append(rec)
            pv_kwh += pv_kwh_b
        assert cursor == len(enu_all)
        if not pos:
            log(f"  {t['name']}: nothing to render - skipped")
            continue
        P = np.vstack(pos)
        N = np.vstack(nrm)
        I = np.concatenate(idx)
        glb = build_glb_multi(enu_to_gltf(P), enu_to_gltf(N),
                              [(np.concatenate(f0), 0, "building", len(b_records)),
                               (np.concatenate(f1), 1, "roof_surface", len(s_records))],
                              I, LOD2_SCHEMA, [("LoD2Building", b_records), ("LoD2Surface", s_records)],
                              base_color=LOD2_COLOR, name=t["name"], compact=True, double_sided=True)
        uri = f"tiles/{t['name']}.glb"
        (out / uri).write_bytes(glb)
        lo, hi = P.min(axis=0) - 0.05, P.max(axis=0) + 0.05
        c, hh = (lo + hi) / 2, (hi - lo) / 2
        leaf_box = [float(v) for v in (*c, hh[0], 0, 0, 0, hh[1], 0, 0, 0, hh[2])]
        lon, lat = to_geo.transform(cx, cy)
        # sample ground points for terrain alignment in the viewer: buildings nearest the tile centre
        centre = Point(cx, cy)
        cand = sorted(range(len(blds)), key=lambda i: (blds[i].footprint.distance(centre)
                                                        if blds[i].footprint is not None else 1e9))
        for i in cand[:3]:
            g = blds[i].footprint.representative_point() if blds[i].footprint is not None else None
            if g is not None:
                plon, plat = to_geo.transform(g.x, g.y)
                sample_points.append({"lon": round(plon, 7), "lat": round(plat, 7),
                                      "ground_nhn_m": round(blds[i].ground_nhn, 3), "tile": t["name"]})
        tile_infos.append({
            "name": t["name"], "group": t["group"], "uri": uri, "bytes": len(glb), "frame": frame,
            "x": cx, "y": cy, "median_ground_nhn_m": med, "leaf_box": leaf_box,
            "buildings": len(b_records), "surfaces": len(s_records), "vertices": int(len(P)),
            "triangles": int(len(I) // 3), "lon": lon, "lat": lat,
            "ground_p10_p90_nhn_m": [round(float(np.percentile(grounds, 10)), 2),
                                     round(float(np.percentile(grounds, 90)), 2)],
        })
        all_records.extend(b_records)
        stats["vertices"] += len(P)
        stats["triangles"] += len(I) // 3
        log(f"  {t['name']}: {len(b_records)} buildings, {len(s_records)} surface rows, {len(P)} vertices, "
            f"{len(glb) / 1e6:.2f} MB")

    # ---------------- tilesets
    ok = True
    for mode, fname in (("terrain", "tileset.json"), ("ellipsoid", "tileset_ellipsoid.json")):
        ts = _write_tileset(out / fname, tile_infos, mode, off,
                            extras={"dataset": "lod2_citymodel", "height_mode": mode,
                                    "geoid_offset_m": off, "attribution": args.attribution or ATTRIBUTION_BW,
                                    "source": lod2_src})
        ok &= ts
    write_flat_variant(out)
    total_bytes = sum(p.stat().st_size for p in out.rglob("*") if p.is_file() and p.name != "summary.json")

    # ---------------- summary
    matched = [r for r in all_records if r["heat_demand_cal_kwh_a"] >= 0]
    heat_vals = [r["heat_demand_cal_kwh_a"] for r in matched]
    spec_vals = [r["specific_heat_kwh_m2a"] for r in matched if r["specific_heat_kwh_m2a"] >= 0]
    view = _default_view(args, tile_infos, to_geo)
    dev = np.abs(np.concatenate(deviations)) if deviations else np.zeros(1)
    summary = {
        "generator": f"HeatTwin3D {__version__}",
        "dataset": "lod2_citymodel",
        "city": args.city or "",
        "attribution": args.attribution or ATTRIBUTION_BW,
        "lod2_source": lod2_src,
        "heat_source": heat_src if rows else None,
        "source_files": [t["file"].name for t in tiles],
        "source_srs": dict(srs_seen),
        "heights": {
            "source_vertical_datum": "NHN (DHHN2016), as delivered",
            "geoid_offset_m": off,
            "geoid_offset_note": ("ASSUMPTION: constant offset NHN -> ellipsoidal height (GRS80/WGS84). The local "
                                  "quasigeoid height (GCG2016) near Ehingen is roughly +48 m; no geoid grid was "
                                  "available offline, so the value is approximate (expect 1-2 m). The viewer can "
                                  "re-align to an active terrain provider and shows the applied offset."),
            "tileset.json": "ellipsoidal heights = NHN + geoid_offset_m (for use with terrain)",
            "tileset_ellipsoid.json": "flat variant (tiles_flat/): every building moved vertically so its ground "
                                      "(lowest point) lies on the bare ellipsoid, i.e. on the 2D basemap; building "
                                      "heights are kept, terrain differences between buildings are dropped",
            "ellipsoid_mode_abs_ground_offset_m": {"median": round(float(np.median(dev)), 2),
                                                   "p90": round(float(np.percentile(dev, 90)), 2),
                                                   "max": round(float(dev.max()), 2)},
        },
        "parameters": {"keep_closure": bool(args.keep_closure), "keep_ground": bool(args.keep_ground),
                       "min_footprint_m2": args.min_footprint or 0.0, "render_kinds": sorted(render_kinds)},
        "counts": dict(stats) | {"planarity_gt_0.05m": planarity["gt_0.05m"] + planarity["gt_0.5m"],
                                  "planarity_gt_0.5m": planarity["gt_0.5m"]},
        "join": join_stats,
        "pv": {"model": pv_params.get("model"), "ASSUMPTION": True,
               "faces_by_class": {k: pv_counts[k] for k in PV_CLASSES},
               "suitable_area_m2_by_class": {k: round(pv_area[k], 1) for k in PV_CLASSES[:3]},
               "potential_kwh_a": round(pv_kwh, 1), "params": pv_params},
        "breaks": {
            "heat_demand_cal_kwh_a": [round(float(v), 1) for v in np.quantile(heat_vals, [0.2, 0.4, 0.6, 0.8])]
            if heat_vals else [],
            "specific_heat_kwh_m2a": [50, 100, 150, 200, 250],
        },
        "function_groups": dict(Counter(r["function_group"] for r in all_records)),
        "baualter_classes": sorted({r["baualter"] for r in all_records if r["baualter"]}),
        "confidence": dict(Counter(r["confidence"] for r in all_records)),
        "heat_demand_cal_kwh_a_total_joined": round(float(sum(heat_vals)), 1),
        "specific_heat_median": round(float(np.median(spec_vals)), 1) if spec_vals else None,
        "tiles": [{k: v for k, v in ti.items() if k not in ("frame", "leaf_box")} for ti in tile_infos],
        "sample_ground_points": sample_points,
        "default_view": view,
        "output_bytes": total_bytes,
        "build_seconds": round(time.time() - t0, 1),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"lod2: {len(all_records)} buildings in {len(tile_infos)} tiles, {total_bytes / 1e6:.1f} MB -> {out} "
        f"({summary['build_seconds']} s); bounding volumes contain geometry: {ok}")
    return 0 if ok else 3


def _tile_bounds(t: dict) -> tuple[float, float, float, float]:
    """1 km tile extent from the file name (LoD2_32_<E>_<N>_1_..), else from the data."""
    m = _TILE_RE.match(t["file"].stem + "_")
    if m and m.group(4) == "1":
        e, n = int(m.group(2)) * 1000.0, int(m.group(3)) * 1000.0
        return e, n, e + 1000.0, n + 1000.0
    fps = [b.footprint for b in t["buildings"] if b.footprint is not None]
    return unary_union(fps).bounds


def _default_view(args, tiles, to_geo) -> dict:
    if args.view:
        lon, lat, *rest = [float(v) for v in args.view.split(",")]
        heading, pitch, rng = (rest + [20.0, -35.0, 1500.0][len(rest):])[:3]
    else:
        tmax = max(tiles, key=lambda ti: ti["buildings"])
        lon, lat = tmax["lon"], tmax["lat"]
        heading, pitch, rng = 20.0, -35.0, 1500.0
    return {"lon": lon, "lat": lat, "heading_deg": heading, "pitch_deg": pitch, "range_m": rng}


def _write_tileset(path: Path, tile_infos: list[dict], mode: str, off: float, extras: dict) -> bool:
    groups: dict[str, list[dict]] = {}
    for ti in tile_infos:
        groups.setdefault(ti["group"], []).append(ti)
    all_corners = []
    children = []
    ok = True
    for g, leaves in sorted(groups.items()):
        g_corners, kids = [], []
        for ti in leaves:
            fr: LocalFrame = ti["frame"]
            h0 = fr.h0 if mode == "terrain" else 0.0
            leaf_frame = fr if mode == "terrain" else LocalFrame(ti["x"], ti["y"], h0)
            m = np.array(leaf_frame.transform_matrix()).reshape(4, 4).T
            b = np.asarray(ti["leaf_box"])
            corners = _box_corners(list(b))  # in leaf ENU
            ecef = (m @ np.column_stack([corners, np.ones(8)]).T).T[:, :3]
            g_corners.append(ecef)
            kids.append({"transform": leaf_frame.transform_matrix(), "boundingVolume": {"box": ti["leaf_box"]},
                         "geometricError": 0.0, "refine": "ADD", "content": {"uri": ti["uri"]}})
        gc = np.vstack(g_corners)
        all_corners.append(gc)
        lon_x = float(np.mean([ti["x"] for ti in leaves]))
        lat_y = float(np.mean([ti["y"] for ti in leaves]))
        gframe = LocalFrame(lon_x, lat_y, 0.0)
        gbox = _box_from_points(gc, gframe)
        ok &= _box_contains(gbox, gc)
        children.append({"boundingVolume": {"box": gbox}, "geometricError": GE_GROUP, "refine": "ADD",
                         "children": kids, "extras": {"delivery_tile": g}})
    ac = np.vstack(all_corners)
    rx = float(np.mean([ti["x"] for ti in tile_infos]))
    ry = float(np.mean([ti["y"] for ti in tile_infos]))
    rbox = _box_from_points(ac, LocalFrame(rx, ry, 0.0))
    ok &= _box_contains(rbox, ac)
    ts = {
        "asset": {"version": "1.1", "generator": f"HeatTwin3D {__version__}", "extras": extras},
        "geometricError": GE_TILESET,
        "root": {"boundingVolume": {"box": rbox}, "geometricError": GE_ROOT, "refine": "ADD",
                 "children": children},
    }
    path.write_text(json.dumps(ts, indent=1, ensure_ascii=False), encoding="utf-8")
    return ok


def write_flat_variant(out: Path) -> dict:
    """Rewrite ``tileset_ellipsoid.json`` to flat copies of the leaf GLBs in ``tiles_flat/``.

    Without a terrain provider the basemap lies on the bare ellipsoid. A building whose ground is above or
    below that plane floats or sinks and, seen from the side, no longer stands on its footprint in the map.
    Each building is therefore moved vertically so its lowest point (= LoD2 ground) is at height 0; roof
    heights above the ground are unchanged. Reads the GLBs of ``tileset.json`` (also after the heat3d
    enrichment), so it can be re-run at any time.
    """
    from .geo import gltf_to_enu
    from .glb import accessor_array, read_glb, write_glb

    to_geo = Transformer.from_crs("EPSG:4978", "EPSG:4979", always_xy=True)
    to_ecef = Transformer.from_crs("EPSG:4979", "EPSG:4978", always_xy=True)
    to_utm = Transformer.from_crs("EPSG:4978", "EPSG:25832", always_xy=True)
    ts = json.loads((out / "tileset_ellipsoid.json").read_text(encoding="utf-8"))
    (out / "tiles_flat").mkdir(exist_ok=True)
    all_corners, origins, n_leaves, max_base = [], [], 0, 0.0
    for grp in ts["root"]["children"]:
        g_corners, g_orig = [], []
        for leaf in grp["children"]:
            name = Path(leaf["content"]["uri"]).name
            raw = (out / "tiles" / name).read_bytes()
            js, binary = read_glb(raw)
            prim = js["meshes"][0]["primitives"][0]
            ai = prim["attributes"]["POSITION"]
            enu = gltf_to_enu(accessor_array(js, binary, ai).astype(np.float64))
            fid = accessor_array(js, binary, prim["attributes"]["_FEATURE_ID_0"]).astype(np.int64)
            m = np.array(leaf["transform"]).reshape(4, 4).T
            ecef = enu @ m[:3, :3].T + m[:3, 3]
            lon, lat, h = to_geo.transform(ecef[:, 0], ecef[:, 1], ecef[:, 2])
            base = np.full(int(fid.max()) + 1, np.inf)
            np.minimum.at(base, fid, h)
            base[~np.isfinite(base)] = 0.0
            h2 = h - base[fid]
            ex, ey, ez = to_ecef.transform(lon, lat, h2)
            enu2 = (np.column_stack([ex, ey, ez]) - m[:3, 3]) @ m[:3, :3]
            p2 = np.ascontiguousarray(enu_to_gltf(enu2), np.float32)
            acc = js["accessors"][ai]
            bv = js["bufferViews"][acc["bufferView"]]
            if acc["componentType"] != 5126 or bv.get("byteStride", 12) != 12:
                raise ValueError(f"{name}: unexpected POSITION layout")
            b = bytearray(binary)
            o = bv["byteOffset"] + acc.get("byteOffset", 0)
            b[o:o + p2.nbytes] = p2.tobytes()
            acc["min"], acc["max"] = [float(v) for v in p2.min(0)], [float(v) for v in p2.max(0)]
            (out / "tiles_flat" / name).write_bytes(write_glb(js, bytes(b)))
            lo, hi = enu2.min(0) - 0.5, enu2.max(0) + 0.5
            c, hh = (lo + hi) / 2, (hi - lo) / 2
            leaf["boundingVolume"] = {"box": [*map(float, c), float(hh[0]), 0.0, 0.0, 0.0, float(hh[1]), 0.0,
                                              0.0, 0.0, float(hh[2])]}
            leaf["content"]["uri"] = f"tiles_flat/{name}"
            corners = _box_corners(leaf["boundingVolume"]["box"])
            g_corners.append((m @ np.column_stack([corners, np.ones(8)]).T).T[:, :3])
            ox, oy, _ = to_utm.transform(m[0, 3], m[1, 3], m[2, 3])
            g_orig.append((ox, oy))
            b2 = np.full(len(base), np.inf)
            np.minimum.at(b2, fid, h2)
            max_base = max(max_base, float(np.abs(b2[np.isfinite(b2)]).max(initial=0.0)))
            n_leaves += 1
        gc = np.vstack(g_corners)
        go = np.mean(g_orig, axis=0)
        grp["boundingVolume"] = {"box": _box_from_points(gc, LocalFrame(float(go[0]), float(go[1]), 0.0))}
        all_corners.append(gc)
        origins.extend(g_orig)
    ac = np.vstack(all_corners)
    ro = np.mean(origins, axis=0)
    ts["root"]["boundingVolume"] = {"box": _box_from_points(ac, LocalFrame(float(ro[0]), float(ro[1]), 0.0))}
    ts["asset"].setdefault("extras", {})["height_mode"] = "flat"
    ts["asset"]["extras"]["flat_note"] = ("tiles_flat/: every building moved so its ground lies on the bare "
                                          "ellipsoid (= 2D basemap); heights above ground unchanged")
    (out / "tileset_ellipsoid.json").write_text(json.dumps(ts, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"leaves": n_leaves, "max_base_m": round(max_base, 3)}


def _box_contains(box: list[float], pts: np.ndarray, tol: float = 1e-6) -> bool:
    b = np.asarray(box, float)
    c, ax = b[:3], b[3:].reshape(3, 3)
    t = np.linalg.solve(ax.T, (pts - c).T).T
    return bool(np.all(np.abs(t) <= 1.0 + tol))


def check_lod2_output(out: Path) -> dict:
    """Independent check: every GLB's vertices lie inside its leaf box; parents contain the leaf boxes."""
    from .geo import gltf_to_enu
    from .glb import accessor_array, read_glb

    res = {"leaves": 0, "ok": True, "max_excess_m": 0.0}
    for fname in ("tileset.json", "tileset_ellipsoid.json"):
        ts = json.loads((out / fname).read_text(encoding="utf-8"))
        for grp in ts["root"]["children"]:
            gbox = grp["boundingVolume"]["box"]
            for leaf in grp["children"]:
                js, binary = read_glb((out / leaf["content"]["uri"]).read_bytes())
                prim = js["meshes"][0]["primitives"][0]
                enu = gltf_to_enu(accessor_array(js, binary, prim["attributes"]["POSITION"]).astype(np.float64))
                b = np.asarray(leaf["boundingVolume"]["box"])
                c, ax = b[:3], b[3:].reshape(3, 3)
                t = np.linalg.solve(ax.T, (enu - c).T).T
                exc = float(np.max(np.abs(t)) - 1.0) * float(np.max(np.linalg.norm(ax, axis=1)))
                res["max_excess_m"] = max(res["max_excess_m"], exc)
                m = np.array(leaf["transform"]).reshape(4, 4).T
                ecef = (m @ np.column_stack([enu[::50], np.ones(len(enu[::50]))]).T).T[:, :3]
                inside = bool(np.all(np.abs(t) <= 1.0 + 1e-6)) and _box_contains(gbox, ecef, 1e-6) \
                    and _box_contains(ts["root"]["boundingVolume"]["box"], ecef, 1e-6)
                res["ok"] &= inside
                res["leaves"] += 1
    return res
