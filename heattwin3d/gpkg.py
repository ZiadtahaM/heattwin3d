"""Minimal read-only GeoPackage reader (sqlite3 + shapely), no GDAL/geopandas needed."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from shapely import wkb

# GeoPackage binary header: envelope size by envelope-contents indicator (flags bits 1-3)
_ENV_SIZE = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


def gpkg_geometry(blob: bytes):
    """Decode a GeoPackage geometry blob ("GP" header + WKB) into a shapely geometry."""
    if blob is None:
        return None
    if blob[:2] != b"GP":
        raise ValueError("not a GeoPackage geometry blob")
    flags = blob[3]
    if flags & 0b10000:  # empty geometry flag
        return None
    env = _ENV_SIZE[(flags >> 1) & 0b111]
    return wkb.loads(bytes(blob[8 + env:]))


def read_gpkg(path: str | Path, columns: list[str] | None = None, table: str | None = None):
    """Read one feature table -> (rows as dicts incl. 'fid' and 'geometry', srs_id).

    Opens the file read-only. ``columns`` limits the attribute columns read.
    """
    con = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
    try:
        if table is None:
            table = con.execute(
                "SELECT table_name FROM gpkg_contents WHERE data_type='features' LIMIT 1").fetchone()[0]
        gcol, srs = con.execute(
            "SELECT column_name, srs_id FROM gpkg_geometry_columns WHERE table_name=?", (table,)).fetchone()
        avail = [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]
        pk = next((r[1] for r in con.execute(f'PRAGMA table_info("{table}")') if r[5]), "fid")
        cols = [c for c in (columns or avail) if c in avail and c not in (gcol, pk)]
        sel = ", ".join(f'"{c}"' for c in [pk, gcol, *cols])
        rows = []
        for r in con.execute(f'SELECT {sel} FROM "{table}" ORDER BY "{pk}"'):
            d = dict(zip(cols, r[2:]))
            d["fid"] = r[0]
            d["geometry"] = gpkg_geometry(r[1])
            rows.append(d)
        return rows, srs
    finally:
        con.close()

