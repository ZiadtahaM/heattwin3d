"""Address search index for the viewer: one row per address of a LoD2 building.

Reads the LoD2 3D Tiles written by ``heattwin3d lod2`` (no extra input) and writes ``<lod2_dir>/search_index.json``::

    {"version": 1, "fields": ["address", "lon", "lat", "building_id"], "rows": [[...], ...]}

Only addresses with a house number are indexed. Buildings with several addresses ("Hauptstr. 1; Hauptstr. 3") get one row per address. Positions are the
building centroids in WGS84 (degrees, 6 decimals ~ 0.1 m).
"""
from __future__ import annotations

import json
from pathlib import Path

from pyproj import Transformer

from .heat3d import load_lod2


def build_search_index(lod2_dir: Path | str) -> Path:
    lod2_dir = Path(lod2_dir)
    data = load_lod2(lod2_dir)
    to_wgs = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)
    rows, seen = [], set()
    for b in data["buildings"]:
        addr = str(b.get("address") or "").strip()
        if not addr:
            continue
        lon, lat = to_wgs.transform(b["x"], b["y"])
        for a in (p.strip() for p in addr.split(";")):
            key = (a, b["building_id"])
            # an address without a house number (only street or Ortsteil) does not identify a building
            if a and any(ch.isdigit() for ch in a) and key not in seen:
                seen.add(key)
                rows.append([a, round(lon, 6), round(lat, 6), b["building_id"]])
    rows.sort(key=lambda r: r[0].casefold())
    out = lod2_dir / "search_index.json"
    out.write_text(json.dumps({"version": 1, "fields": ["address", "lon", "lat", "building_id"], "rows": rows},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return out
