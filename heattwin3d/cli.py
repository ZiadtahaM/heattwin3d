"""Command line interface.

    python3 -m heattwin3d build --plan plan.gml --buildings buildings.geojson --out out/
    python3 -m heattwin3d lod2 --gml-dir <LoD2 CityGML dir> --out out/lod2 [--heat-gpkg ..] [--buildings-gpkg ..]
    python3 -m heattwin3d heat3d --lod2 out/lod2 --out out/heat3d --drilling .. --heat-areas .. --line-density ..
    python3 -m heattwin3d schema            # rewrite schema/xplan_zone.schema.json + schema/lod2_building.schema.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely.geometry import mapping, shape
import shapely

from . import DEFAULT_STOREY_HEIGHT_M, LEGAL_REF, __version__
from .envelope import compute_plan, load_buildings
from .geo import LocalFrame
from .mesh import MeshBuilder
from .scenario import DEFAULT_SPECIFIC_DEMAND, heat_scenario, parse_buildout
from .schema import SCHEMA
from .tiles import check_tileset_contains_content, write_tileset

PKG_DIR = Path(__file__).resolve().parent
REPO_ROOT = PKG_DIR.parent


def _resource_dir(name: str) -> Path:
    """viewer/ or schema/: next to the package (vendored layout) or in the project root."""
    for base in (PKG_DIR, REPO_ROOT):
        if (base / name).is_dir():
            return base / name
    return REPO_ROOT / name
# Cesium multiplies Cesium3DTileStyle colours with the material base colour, so materials are
# (near-)white: the viewer style decides the colour. Envelopes stay translucent in clients without styling.
ENVELOPE_COLOR = (1.0, 1.0, 1.0, 0.6)
BUILDING_COLOR = (0.9, 0.9, 0.88, 1.0)


def _buildings_geojson_25832(data: dict) -> dict:
    """Return the FeatureCollection in EPSG:25832.

    Accepts an explicit legacy ``crs`` member naming EPSG:25832, otherwise
    assumes RFC 7946 WGS84 lon/lat if coordinates look geographic.
    """
    crs_name = str(((data.get("crs") or {}).get("properties") or {}).get("name", ""))
    if "25832" in crs_name:
        return data
    feats = [f for f in data.get("features", []) if f.get("geometry")]
    if not feats:
        return data
    x0 = shape(feats[0]["geometry"]).representative_point().x
    if abs(x0) > 180:  # already projected, assume EPSG:25832
        return data
    tr = Transformer.from_crs("EPSG:4326", "EPSG:25832", always_xy=True)
    out = dict(data, features=[])
    for f in data["features"]:
        g = f.get("geometry")
        if g:
            f = dict(f, geometry=mapping(shapely.transform(
                shape(g), lambda c: np.column_stack(tr.transform(c[:, 0], c[:, 1])))))
        out["features"].append(f)
    return out


def _is_synthetic(*paths: Path) -> bool:
    """Input files that self-declare as synthetic test data (keyword 'SYNTHETIC')."""
    return any("SYNTHETIC" in p.read_text(encoding="utf-8", errors="ignore").upper() for p in paths if p)


def build(args) -> int:
    if args.source == "pilot":
        from .pilot_build import build_pilot
        return build_pilot(args)
    from .xplan import parse_xplan  # lxml only needed for XPlanGML

    plan_path = Path(args.plan)
    plan = parse_xplan(plan_path)
    if not plan.zones:
        print("error: no BP_BaugebietsTeilFlaeche with polygon geometry found", file=sys.stderr)
        return 2
    if plan.srs_name and "25832" not in plan.srs_name:
        print(f"warning: srsName '{plan.srs_name}' is not EPSG:25832; coordinates are treated as EPSG:25832",
              file=sys.stderr)

    buildings = []
    bpath = Path(args.buildings) if args.buildings else None
    if bpath:
        data = _buildings_geojson_25832(json.loads(bpath.read_text(encoding="utf-8")))
        buildings = load_buildings(data, bpath.name, default_height=args.default_building_height)

    results = compute_plan(plan, buildings, storey_height=args.storey_height, ground_nhn=args.ground_nhn)
    records = [r.record() for r in results]

    # --- local frame at the centre of all geometry, at the base height
    bounds = np.array([r.zone.geometry.bounds for r in results] + [b.footprint.bounds for b in buildings])
    cx = (bounds[:, 0].min() + bounds[:, 2].max()) / 2
    cy = (bounds[:, 1].min() + bounds[:, 3].max()) / 2
    frame = LocalFrame(cx, cy, args.base_height)

    out = Path(args.out)
    synthetic = _is_synthetic(plan_path, bpath)
    notice = ("SYNTHETIC test data (input files self-declare as synthetic) - not real planning data"
              if synthetic else "")
    extras = {"source_crs": "EPSG:25832", "plan": plan.source_file, "plan_id": plan.gml_id,
              "base_height_m_ellipsoidal": args.base_height, "data_notice": notice}

    env = MeshBuilder()
    for i, r in enumerate(results):
        env.add_prism(r.footprint, args.base_height, args.base_height + r.height_max_m, frame, i)
    ts_env = write_tileset(out / "envelopes", frame, env, "XPlanZone", records, ENVELOPE_COLOR,
                           "envelopes", extras)

    b_records = [b.record() for b in buildings]
    if buildings:
        bm = MeshBuilder()
        for i, b in enumerate(buildings):
            bm.add_prism(b.footprint, args.base_height, args.base_height + b.height_m, frame, i)
        write_tileset(out / "buildings", frame, bm, "ExistingBuilding", b_records, BUILDING_COLOR,
                      "buildings", dict(extras, source=bpath.name))

    scenario = heat_scenario(records, args.specific_demand, parse_buildout(args.buildout))
    totals = {k: round(sum(r[k] for r in records), 2) for k in
              ("area_m2", "envelope_volume_m3", "existing_volume_m3", "headroom_m3",
               "gfa_allowed_m2", "headroom_gfa_m2")}
    summary = {
        "generator": f"HeatTwin3D {__version__}",
        "data_notice": notice,
        "plan": {"plan_id": plan.gml_id, "name": plan.name, "source": plan.source_file},
        "buildings_source": bpath.name if bpath else None,
        "parameters": {"storey_height_m": args.storey_height, "base_height_m": args.base_height,
                       "ground_nhn_m": args.ground_nhn, "legal_ref": LEGAL_REF},
        "georeference": {"origin_lon": frame.lon, "origin_lat": frame.lat, "origin_h": frame.h0,
                         "origin_epsg25832": [cx, cy]},
        "totals": totals,
        "zones": records,
        "buildings_count": len(buildings),
        "heat_scenario": scenario,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    copy_viewer(out, args.no_viewer)
    if not self_check(out):
        return 3
    print(f"zones: {len(records)}, buildings: {len(buildings)} -> {out}")
    for r in records:
        print(f"  {r['zone_id']:<12} {r['gebiet_art'][:28]:<28} H={r['height_max_m']:>5} m  "
              f"headroom={r['headroom_m3']:>10.0f} m³  GFA reserve={r['headroom_gfa_m2']:>8.0f} m²  "
              f"[{r['confidence']}]")
    return 0


def copy_viewer(out: Path, skip: bool) -> None:
    if not skip and _resource_dir("viewer").is_dir():
        shutil.copytree(_resource_dir("viewer"), out / "viewer", dirs_exist_ok=True)


def self_check(out: Path) -> bool:
    """All vertices of each tileset must lie inside its root bounding volume."""
    ok = True
    for sub in ("envelopes", "buildings"):
        p = out / sub / "tileset.json"
        if p.exists():
            chk = check_tileset_contains_content(p)
            size = sum(f.stat().st_size for f in (out / sub).iterdir())
            print(f"{sub}: {chk['vertices']} vertices, {size / 1024:.0f} KiB, "
                  f"bounding volume contains geometry: {chk['ok']}")
            ok &= chk["ok"]
    return ok


def write_schema(args) -> int:
    from .schema import LOD2_SCHEMA

    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = {"$comment": "HeatTwin3D 'Auditable 3D Tiles' profile: an EXT_structural_metadata schema. "
                       "Generated by `python3 -m heattwin3d schema`; embedded verbatim in every GLB.",
           **SCHEMA}
    p.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {p}")
    p2 = p.parent / "lod2_building.schema.json"
    doc2 = {"$comment": "HeatTwin3D LoD2 heat-planning city model (Deliverable D1): EXT_structural_metadata schema "
                        "embedded in every LoD2 GLB. Table 0 = LoD2Building (feature ID set 0, label 'building'), "
                        "table 1 = LoD2Surface (feature ID set 1, label 'roof_surface'). "
                        "Generated by `python3 -m heattwin3d schema`.",
            **LOD2_SCHEMA}
    p2.write_text(json.dumps(doc2, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {p2}")
    from .heat3d import HEAT3D_SCHEMA, LOD2_PROPS, PLAN_PROPS

    p3 = p.parent / "heat3d.schema.json"
    doc3 = {"$comment": "HeatTwin3D 3D heat-planning layers (Deliverable D3): EXT_structural_metadata schema embedded in "
                        "the subsurface / probes / network GLBs. 'x-lod2Enrichment' and 'x-planEnrichment' list the "
                        "properties `heattwin3d heat3d` adds to LoD2Building and PilotPlanEnvelope. "
                        "Generated by `python3 -m heattwin3d schema`.",
            **HEAT3D_SCHEMA, "x-lod2Enrichment": LOD2_PROPS, "x-planEnrichment": PLAN_PROPS}
    p3.write_text(json.dumps(doc3, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {p3}")
    return 0


def lod2(args) -> int:
    from .lod2_build import build_lod2, check_lod2_output

    rc = build_lod2(args)
    if rc == 0:
        chk = check_lod2_output(Path(args.out))
        print(f"lod2 check: {chk['leaves']} leaf contents (both tilesets), all vertices inside leaf/parent/root "
              f"boxes: {chk['ok']}")
        rc = 0 if chk["ok"] else 3
    return rc


def heat3d(args) -> int:
    from .heat3d import build_heat3d, check_heat3d_output

    rc = build_heat3d(args)
    if rc == 0:
        chk = check_heat3d_output(Path(args.out))
        print(f"heat3d check: {chk['tilesets']} tilesets, {chk['contents']} contents, "
              f"all vertices inside their boxes: {chk['ok']}")
        rc = 0 if chk["ok"] else 3
    return rc


def search_index(args) -> int:
    from .search_index import build_search_index
    out = build_search_index(args.lod2)
    n = len(json.loads(out.read_text(encoding="utf-8"))["rows"])
    print(f"search index: {n} addresses -> {out}")
    return 0


def footprints(args) -> int:
    from .footprints import build_footprints
    bbox = tuple(float(v) for v in args.bbox.split(",")) if args.bbox else None
    n = build_footprints(args.lod2, args.out, bbox)
    print(f"footprints: {n} buildings -> {args.out}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="heattwin3d", description="Official German planning data -> auditable 3D Tiles 1.1 for heat planning")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="build envelope + building tilesets and summary.json")
    b.add_argument("--source", choices=["xplan", "pilot"], default="xplan",
                   help="xplan: XPlanGML 5.x (default); pilot: Atlas B-Plan pilot JSON (outline + zone list)")
    b.add_argument("--plan", required=True, help="XPlanGML 5.x file (EPSG:25832) or pilot JSON (--source pilot)")
    b.add_argument("--buildings", help="buildings: GeoJSON with 'height_m' (xplan) or GeoPackage with "
                                       "height_m / heat_demand_cal_kwh_a (pilot)")
    b.add_argument("--buildings-attrs", help="pilot: GeoPackage with GEBID/GEBTYP_GEM/STN/HNR/OTL in the same "
                                             "row order (verified by geometry equality)")
    b.add_argument("--buffer", type=float, default=120.0,
                   help="pilot: context buffer around plan outlines for building selection, m (default 120)")
    b.add_argument("--out", required=True, help="output directory")
    b.add_argument("--storey-height", type=float, default=DEFAULT_STOREY_HEIGHT_M,
                   help="storey height in m for Z <-> height (default 3.0)")
    b.add_argument("--base-height", type=float, default=0.0,
                   help="ellipsoidal height of the ground in m (default 0 = Cesium ellipsoid terrain)")
    b.add_argument("--ground-nhn", type=float, default=None,
                   help="ground height in m NHN, used to convert absolute Hoehenangaben (optional)")
    b.add_argument("--default-building-height", type=float, default=9.0,
                   help="height for buildings without height_m (flagged low confidence)")
    b.add_argument("--specific-demand", type=float, default=DEFAULT_SPECIFIC_DEMAND,
                   help="ASSUMPTION: specific heat demand of new floor area in kWh/(m²a) (default 40)")
    b.add_argument("--buildout", default=None,
                   help="ASSUMPTION: cumulative build-out fraction per year, e.g. '2030:0.2,2035:0.5,2045:1.0'")
    b.add_argument("--no-viewer", action="store_true", help="do not copy the viewer into <out>/viewer")
    b.set_defaults(func=build)

    from .lod2_build import DEFAULT_GEOID_OFFSET_M

    l2 = sub.add_parser("lod2", help="AdV LoD2 CityGML -> 3D Tiles 1.1 with heat-planning metadata (D1)")
    l2.add_argument("--gml-dir", required=True, help="directory searched recursively for *.gml (AdV LoD2 tiles)")
    l2.add_argument("--out", required=True, help="output directory (tileset.json, tileset_ellipsoid.json, tiles/)")
    l2.add_argument("--heat-gpkg", help="GeoPackage (EPSG:25832) with heat_demand_cal_kwh_a, heat_demand_kwh_a, "
                                        "floor_area_m2 per building footprint (Atlas *_heat_demand_cal.gpkg)")
    l2.add_argument("--buildings-gpkg", help="GeoPackage with GEBID, GEBTYP_GEM, GEBALTER_T, STN, HNR, OTL, "
                                             "ENERGIEF_M in the same row order as --heat-gpkg (verified)")
    l2.add_argument("--geoid-offset", type=float, default=DEFAULT_GEOID_OFFSET_M,
                    help=f"metres added to NHN heights to get ellipsoidal heights (default {DEFAULT_GEOID_OFFSET_M}, "
                         "approximate for Ehingen; ASSUMPTION)")
    l2.add_argument("--keep-closure", action="store_true", help="also render ClosureSurface polygons")
    l2.add_argument("--keep-ground", action="store_true", help="also render GroundSurface polygons")
    l2.add_argument("--min-footprint", type=float, default=0.0,
                    help="drop buildings with a footprint below this area in m² (default 0 = keep all)")
    l2.add_argument("--pv-params", help="PV model parameter JSON (default: heattwin3d/params/pv_params.json)")
    l2.add_argument("--city", default="", help="city label for summary.json")
    l2.add_argument("--view", help="default camera 'lon,lat[,heading,pitch,range]' (degrees, metres)")
    l2.add_argument("--attribution", help="credit text shown by the viewer (default: LGL BW dl-de/by-2-0)")
    l2.add_argument("--lod2-source", help="LoD2 source/licence label used in 'source'")
    l2.add_argument("--heat-source", help="heat-data source label used in 'source'")
    l2.add_argument("--quiet", action="store_true")
    l2.set_defaults(func=lod2)

    h3 = sub.add_parser("heat3d", help="3D heat-planning layers on the LoD2 model: subsurface, probes, network "
                                       "scenario, LoD2 enrichment, B-Plan on terrain (D3)")
    h3.add_argument("--lod2", required=True, help="output directory of 'heattwin3d lod2' (enriched in place)")
    h3.add_argument("--out", required=True, help="output directory (subsurface/, probes/, network/, summary.json)")
    h3.add_argument("--drilling", required=True, help="GeoPackage (EPSG:25832): Wasserschutzgebietszonen with "
                                                      "zone_raw, restriction_class, restriction_label")
    h3.add_argument("--heat-areas", required=True, help="GeoPackage: heat-network areas with area_id, name, "
                                                        "category_key (eignung / pruef ...)")
    h3.add_argument("--line-density", required=True, help="GeoPackage: streets with line_density_mwh_m_a, "
                                                          "heat_line_flag, street_name")
    h3.add_argument("--scenario-summary", help="JSON of the heat-planning model (CO2 path per preset), optional")
    h3.add_argument("--bplan-dir", help="output directory of 'heattwin3d build --source pilot' (placed on terrain)")
    h3.add_argument("--bplan-geojson", help="plan outlines (property 'idx' = plan_idx) for the LUBW check")
    h3.add_argument("--parcels", help="GeoPackage: ALKIS / INSPIRE cadastral parcels (probe placement per parcel)")
    h3.add_argument("--waste-heat", help="GeoPackage: reported waste heat (BfEE Plattform für Abwärme) points with "
                                         "name, menge_mwh_a, leistung_kw, temp_c")
    h3.add_argument("--waste-heat-routes", help="GeoPackage: feeder routes from waste-heat sites to the network")
    h3.add_argument("--wastewater-plants", help="GeoPackage: wastewater treatment plants (in_gemeinde, distances)")
    h3.add_argument("--params", help="ASSUMPTION parameters (default heattwin3d/params/heat3d_params.json)")
    h3.add_argument("--city", default="", help="city label")
    h3.add_argument("--quiet", action="store_true")
    h3.set_defaults(func=heat3d)

    si = sub.add_parser("search-index", help="address search index for the viewer (<lod2>/search_index.json)")
    si.add_argument("--lod2", required=True, help="output directory of 'heattwin3d lod2'")
    si.set_defaults(func=search_index)

    fp = sub.add_parser("footprints", help="building footprints with heat attributes as GeoJSON (for draping onto "
                                           "other 3D models, e.g. photorealistic 3D Tiles)")
    fp.add_argument("--lod2", required=True, help="output directory of 'heattwin3d lod2'")
    fp.add_argument("--out", required=True, help="GeoJSON file to write")
    fp.add_argument("--bbox", help="lon_min,lat_min,lon_max,lat_max (WGS84) - only buildings inside")
    fp.set_defaults(func=footprints)

    s = sub.add_parser("schema", help="write the metadata schema JSON")
    s.add_argument("--out", default=str(_resource_dir("schema") / "xplan_zone.schema.json"))
    s.set_defaults(func=write_schema)

    args = ap.parse_args(argv)
    return args.func(args)
