"""Build tilesets + summary.json from a B-Plan pilot JSON (``--source pilot``)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np
from pyproj import Transformer

from . import DEFAULT_STOREY_HEIGHT_M, __version__
from .geo import LocalFrame
from .mesh import MeshBuilder
from .pilot import HEIGHT_CHECK, SLAB_HEIGHT_M, load_pilot, select_buildings
from .tiles import write_tileset

ENVELOPE_COLOR = (1.0, 1.0, 1.0, 0.6)  # colour comes from the viewer style (multiplied)
BUILDING_COLOR = (0.9, 0.9, 0.88, 1.0)
PLACEHOLDER_HEIGHT_M = 3.0  # buildings without height (flagged in data_gap)


def build_pilot(args) -> int:
    from .cli import copy_viewer, self_check

    plan_path = Path(args.plan)
    plans, meta = load_pilot(plan_path, args.storey_height)
    if not plans:
        print("error: no plans with an outline ring found", flush=True)
        return 2

    buildings, bstats = [], {"attr_join": "none", "selected": 0}
    bpath = Path(args.buildings) if args.buildings else None
    if bpath:
        from .gpkg import read_gpkg

        rows, srs = read_gpkg(bpath, ["height_m", "heat_demand_cal_kwh_a"])
        if srs != 25832:
            print(f"error: {bpath.name} has srs_id {srs}, expected 25832")
            return 2
        attrs = None
        if args.buildings_attrs:
            attrs, _ = read_gpkg(args.buildings_attrs, ["GEBID", "GEBTYP_GEM", "STN", "HNR", "OTL"])
        buildings, bstats = select_buildings(plans, rows, attrs, args.buffer)

    label = meta["label"]
    plan_records = [p.record(plan_path.name, label) for p in plans]
    b_records = [b.record(bpath.name) for b in buildings] if bpath else []

    # local frame at the centre of the plan outlines
    b = np.array([p.outline.bounds for p in plans])
    cx, cy = (b[:, 0].min() + b[:, 2].max()) / 2, (b[:, 1].min() + b[:, 3].max()) / 2
    frame = LocalFrame(cx, cy, args.base_height)
    out = Path(args.out)
    notice = f"REAL pilot data, {label}: plan outlines only (no zone polygons); values from Planzeichnung/OCR"
    extras = {"source_crs": "EPSG:25832 (outlines converted from EPSG:4326)", "plan": plan_path.name,
              "dataset": "bplan_pilot", "data_notice": notice, "base_height_m_ellipsoidal": args.base_height}

    env = MeshBuilder()
    for i, p in enumerate(plans):
        h = p.h_max if p.h_max is not None else SLAB_HEIGHT_M
        env.add_prism(p.outline, args.base_height, args.base_height + h, frame, i)
    write_tileset(out / "envelopes", frame, env, "PilotPlanEnvelope", plan_records, ENVELOPE_COLOR,
                  "envelopes", extras)

    if buildings:
        bm = MeshBuilder()
        for i, bl in enumerate(buildings):
            h = bl.height_m if bl.height_m is not None else PLACEHOLDER_HEIGHT_M
            bm.add_prism(bl.geometry, args.base_height, args.base_height + h, frame, i)
        write_tileset(out / "buildings", frame, bm, "PilotBuilding", b_records, BUILDING_COLOR,
                      "buildings", dict(extras, source=bpath.name))

    heat = [r["heat_demand_cal_kwh_a"] for r in b_records if r["heat_demand_cal_kwh_a"] >= 0]
    # plan locations for the viewer's "zoom to plan" list (summary only, not tile metadata)
    to_geo = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)
    plan_summary = []
    for p, r in zip(plans, plan_records):
        c = p.outline.centroid
        lon, lat = to_geo.transform(c.x, c.y)
        minx, miny, maxx, maxy = p.outline.bounds
        plan_summary.append(dict(r, centroid_lon=round(lon, 6), centroid_lat=round(lat, 6),
                                 radius_m=round(0.5 * float(np.hypot(maxx - minx, maxy - miny)), 1)))

    summary = {
        "generator": f"HeatTwin3D {__version__}",
        "dataset": "bplan_pilot",
        "data_notice": "",  # not synthetic
        "legal_status": label,
        "pilot_notice": notice,
        "city": meta["city"],
        "plan_source": meta["source"],
        "plan_source_note": meta["note"],
        "open_items": meta["open"],
        "parameters": {"storey_height_m": args.storey_height, "base_height_m": args.base_height,
                       "buffer_m": args.buffer, "height_rule": "per roof variant first of gh/fh/th "
                       "(ranges: upper bound), zone limit = max over variants, else vg x storey height; "
                       "plan envelope = max zone limit"},
        "georeference": {"origin_lon": frame.lon, "origin_lat": frame.lat, "origin_h": frame.h0,
                         "origin_epsg25832": [cx, cy]},
        "plans": plan_summary,
        "buildings": {
            "source": bpath.name if bpath else None,
            "attributes": Path(args.buildings_attrs).name if args.buildings_attrs else None,
            "attr_join": bstats["attr_join"],
            "count": len(b_records),
            "height_check_counts": dict(Counter(r["height_check"] for r in b_records)),
            "heat_demand_breaks_kwh_a": [float(v) for v in np.quantile(heat, [0.2, 0.4, 0.6, 0.8])] if heat else [],
            "height_check_values": HEIGHT_CHECK,
        },
        "heat_scenario": None,  # no illustrative scenario for real pilot data
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    copy_viewer(out, args.no_viewer)
    if not self_check(out):
        return 3
    print(f"plans: {len(plans)}, buildings: {len(b_records)} ({bstats['attr_join']}) -> {out}")
    for r in plan_records:
        print(f"  {r['plan_name'][:42]:<42} H {r['height_limit_min_m']:>5}..{r['height_limit_max_m']:>5} m  "
              f"bldg {r['n_buildings']:>4} (exceeds {r['n_exceeds']}, depends {r['n_depends_on_zone']})  "
              f"[{r['confidence']}]")
    print("  height_check:", summary["buildings"]["height_check_counts"])
    return 0


__all__ = ["build_pilot", "DEFAULT_STOREY_HEIGHT_M"]
