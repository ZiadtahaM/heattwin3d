"""Building footprints with heat-planning attributes as GeoJSON, read back from the LoD2 3D Tiles.

Use: drape heat data onto any other 3D model of the same town - e.g. Google Photorealistic 3D Tiles or a
photogrammetry mesh in CesiumJS (classification, ``ClassificationType.CESIUM_3D_TILE``).

The footprint of a building is the union of its triangles projected to the ground plane (walls project to
lines, roofs to the outline), so L- and U-shaped buildings keep their shape. Coordinates are WGS84 degrees.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import shapely
import shapely.ops
from pyproj import Transformer

from .geo import gltf_to_enu
from .glb import accessor_array, read_glb, read_property_table
from .heat3d import _walk_leaves

FIELDS = ["building_id", "address", "function_group", "heat_demand_cal_kwh_a", "specific_heat_kwh_m2a", "confidence"]


def build_footprints(lod2_dir: Path | str, out: Path | str, bbox: tuple[float, float, float, float] | None = None,
                     simplify_m: float = 0.3) -> int:
    """Write footprints of all LoD2 buildings (optionally only inside bbox = lon_min, lat_min, lon_max, lat_max)."""
    lod2_dir = Path(lod2_dir)
    ts = json.loads((lod2_dir / "tileset.json").read_text(encoding="utf-8"))
    to_utm = Transformer.from_crs("EPSG:4978", "EPSG:25832", always_xy=True)
    to_wgs = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)
    feats = []
    for leaf in _walk_leaves(ts["root"]):
        js, binary = read_glb((lod2_dir / leaf["content"]["uri"]).read_bytes())
        prim = js["meshes"][0]["primitives"][0]
        enu = gltf_to_enu(accessor_array(js, binary, prim["attributes"]["POSITION"]).astype(np.float64))
        fid = accessor_array(js, binary, prim["attributes"]["_FEATURE_ID_0"]).astype(np.int64)
        idx = accessor_array(js, binary, prim["indices"]).astype(np.int64).reshape(-1, 3)
        tab = read_property_table(js, binary, 0, [f for f in FIELDS if f != "confidence"] + ["confidence"])
        m = np.array(leaf["transform"]).reshape(4, 4).T
        ve = enu @ m[:3, :3].T + m[:3, 3]
        x, y, _ = to_utm.transform(ve[:, 0], ve[:, 1], ve[:, 2])
        xy = np.column_stack([x, y])
        tri_f = fid[idx[:, 0]]
        tris = shapely.polygons(xy[idx])
        area_ok = shapely.area(tris) > 1e-4          # walls project to (near) zero-area triangles
        for f in np.unique(tri_f):
            sel = (tri_f == f) & area_ok
            if not sel.any():
                continue
            geom = shapely.union_all(tris[sel]).buffer(0.05).buffer(-0.05).simplify(simplify_m)
            if geom.is_empty:
                continue
            c = geom.centroid
            lon, lat = to_wgs.transform(c.x, c.y)
            if bbox and not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
                continue
            g = shapely.ops.transform(lambda a, b, z=None: to_wgs.transform(a, b), geom)
            props = {k: _py(tab[k][int(f)]) for k in FIELDS if k in tab}
            feats.append({"type": "Feature", "properties": props,
                          "geometry": json.loads(shapely.to_geojson(shapely.set_precision(g, 1e-7)))})
    Path(out).write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False,
                                    separators=(",", ":")), encoding="utf-8")
    return len(feats)


def _py(v):
    if isinstance(v, (np.floating, float)):
        return round(float(v), 1)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v
