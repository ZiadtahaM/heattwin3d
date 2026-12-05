"""Package a HeatTwin3D LoD2 tileset as a zip for upload to Cesium ion ("3D Tiles" data type).

    python tools/ion_package.py <lod2_dir>/tileset.json out.zip [--lon 9.7235 --lat 48.283 --radius-m 1200]

* Takes the terrain variant (tileset.json: heights NHN + geoid offset), which sits on Cesium World
  Terrain. tileset_ellipsoid.json (h = 0) would end up below the terrain in ion.
* Optional --lon/--lat/--radius-m keep only leaf tiles whose centre lies within the radius
  (browser uploads through some tools are size-limited; ion itself accepts large zips).
* Writes a tight root bounding region and a 3D Tiles 1.0-style "properties" summary
  (minimum/maximum of numeric building properties) into tileset.json; the tile content is
  copied unchanged (EXT_mesh_features + EXT_structural_metadata stay in the GLBs).
Requires numpy and pyproj (both are dependencies of heattwin3d).
"""
import argparse
import copy
import itertools
import json
import pathlib
import struct
import zipfile

import numpy as np
from pyproj import Transformer

DT = {"FLOAT64": "<f8", "FLOAT32": "<f4", "INT64": "<i8", "UINT64": "<u8", "INT32": "<i4", "UINT32": "<u4",
      "INT16": "<i2", "UINT16": "<u2", "INT8": "i1", "UINT8": "u1"}
SUMMARY = ["specific_heat_kwh_m2a", "heat_demand_cal_kwh_a", "heat_demand_kwh_a", "measured_height_m",
           "pv_potential_kwh_a", "roof_area_m2", "heated_area_m2", "connect_year"]
Y_UP_TO_Z_UP = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)


def leaves(node, acc):
    if "content" in node:
        acc.append(node)
    for c in node.get("children", []):
        leaves(c, acc)
    return acc


def read_glb(path):
    d = path.read_bytes()
    n = struct.unpack("<I", d[12:16])[0]
    return json.loads(d[20:20 + n]), d[20 + n + 8:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tileset")
    ap.add_argument("out")
    ap.add_argument("--lon", type=float)
    ap.add_argument("--lat", type=float)
    ap.add_argument("--radius-m", type=float)
    a = ap.parse_args()
    src = pathlib.Path(a.tileset)
    base = src.parent
    ts = json.loads(src.read_text("utf-8"))
    to_geo = Transformer.from_crs(4978, 4979, always_xy=True)

    picked, corners, ranges = [], [], {}
    for leaf in leaves(ts["root"], []):
        gl, binc = read_glb(base / leaf["content"]["uri"])
        prim = gl["meshes"][0]["primitives"][0]
        acc = gl["accessors"][prim["attributes"]["POSITION"]]
        node = gl["nodes"][gl["scenes"][0]["nodes"][0]]
        m = np.array(node["matrix"]).reshape(4, 4).T if "matrix" in node else np.eye(4)
        if "translation" in node:
            m[:3, 3] = node["translation"]
        t = np.array(leaf.get("transform", np.eye(4).flatten().tolist())).reshape(4, 4).T
        pts = [to_geo.transform(*(t @ Y_UP_TO_Z_UP @ m @ np.array([*c, 1.0]))[:3])
               for c in itertools.product(*zip(acc["min"], acc["max"]))]
        if a.radius_m:
            lon = np.mean([p[0] for p in pts])
            lat = np.mean([p[1] for p in pts])
            d = np.hypot((lon - a.lon) * 111320 * np.cos(np.radians(a.lat)), (lat - a.lat) * 110540)
            if d > a.radius_m:
                continue
        picked.append(copy.deepcopy(leaf))
        corners += pts
        sm = gl["extensions"]["EXT_structural_metadata"]
        props = sm["schema"]["classes"]["LoD2Building"]["properties"]
        tab = next(tb for tb in sm["propertyTables"] if tb["class"] == "LoD2Building")
        for k in SUMMARY:
            p = props.get(k)
            if not p or p["type"] != "SCALAR" or k not in tab["properties"]:
                continue
            bv = gl["bufferViews"][tab["properties"][k]["values"]]
            o = bv.get("byteOffset", 0)
            v = np.frombuffer(binc[o:o + bv["byteLength"]], dtype=DT[p["componentType"]])[:tab["count"]].astype(float)
            if "noData" in p:
                v = v[v != p["noData"]]
            if v.size:
                lo, hi = ranges.get(k, (np.inf, -np.inf))
                ranges[k] = (min(lo, v.min()), max(hi, v.max()))
    if not picked:
        raise SystemExit("no tile selected")
    lons, lats, hs = zip(*corners)
    out = copy.deepcopy(ts)
    out["root"] = {"boundingVolume": {"region": [float(np.radians(min(lons))), float(np.radians(min(lats))),
                                                 float(np.radians(max(lons))), float(np.radians(max(lats))),
                                                 float(min(hs) - 5), float(max(hs) + 5)]},
                   "geometricError": ts["root"]["geometricError"], "refine": "ADD", "children": picked}
    out["properties"] = {k: {"minimum": float(lo), "maximum": float(hi)} for k, (lo, hi) in ranges.items()}
    out.setdefault("asset", {}).setdefault("extras", {})["ion_package"] = (
        f"{len(picked)} of {len(leaves(ts['root'], []))} leaf tiles")
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("tileset.json", json.dumps(out))
        for leaf in picked:
            z.write(base / leaf["content"]["uri"], leaf["content"]["uri"])
    size = pathlib.Path(a.out).stat().st_size / 1e6
    print(f"{a.out}: {len(picked)} tiles, {size:.2f} MB")


if __name__ == "__main__":
    main()
