"""3D Tiles 1.1 tileset writer (single-tile tilesets with glTF/GLB content)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import __version__
from .geo import LocalFrame, enu_to_gltf, gltf_to_enu
from .glb import accessor_array, build_glb, read_glb
from .mesh import MeshBuilder
from .schema import SCHEMA


def bounding_box(enu: np.ndarray, pad: float = 0.01) -> list[float]:
    """Axis-aligned box in the tile frame (ENU, Z-up): center + 3 half-axis vectors."""
    lo, hi = enu.min(axis=0) - pad, enu.max(axis=0) + pad
    c, h = (lo + hi) / 2, (hi - lo) / 2
    return [float(v) for v in (*c, h[0], 0, 0, 0, h[1], 0, 0, 0, h[2])]


def write_tileset(out_dir: Path, frame: LocalFrame, builder: MeshBuilder, class_name: str,
                  records: list[dict], base_color, content_name: str, extras: dict) -> dict:
    """Write ``<out_dir>/tileset.json`` + ``<out_dir>/<content_name>.glb``. Returns tileset dict."""
    out_dir.mkdir(parents=True, exist_ok=True)
    enu, nrm, fid, idx = builder.arrays()
    glb = build_glb(enu_to_gltf(enu), enu_to_gltf(nrm), fid, idx, SCHEMA, class_name, records,
                    base_color=base_color, name=content_name)
    (out_dir / f"{content_name}.glb").write_bytes(glb)
    box = bounding_box(enu)
    diag = float(np.linalg.norm(enu.max(axis=0) - enu.min(axis=0)))
    tileset = {
        "asset": {"version": "1.1", "generator": f"HeatTwin3D {__version__}", "extras": extras},
        # Tileset error: large enough that the root is always selected when in view.
        "geometricError": round(max(diag, 1.0), 2),
        "root": {
            "transform": frame.transform_matrix(),
            "boundingVolume": {"box": box},
            "geometricError": 0.0,  # single leaf tile with full-detail content
            "refine": "ADD",
            "content": {"uri": f"{content_name}.glb"},
        },
    }
    (out_dir / "tileset.json").write_text(json.dumps(tileset, indent=2, ensure_ascii=False), encoding="utf-8")
    return tileset


def check_tileset_contains_content(tileset_path: Path, tol: float = 1e-3) -> dict:
    """Verify that all glTF vertices (after Y-up->Z-up) lie inside the root bounding box.

    Returns a dict with 'ok', 'max_excess_m' and the ECEF box centre for sanity checks.
    """
    ts = json.loads(Path(tileset_path).read_text(encoding="utf-8"))
    root = ts["root"]
    js, binary = read_glb((Path(tileset_path).parent / root["content"]["uri"]).read_bytes())
    pos = accessor_array(js, binary, js["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    enu = gltf_to_enu(pos.astype(np.float64))
    b = np.array(root["boundingVolume"]["box"])
    c, axes = b[:3], b[3:].reshape(3, 3)
    # local coordinates in the box frame: solve axes^T * t = p - c (axes are rows)
    t = np.linalg.solve(axes.T, (enu - c).T).T
    excess = float(np.max(np.abs(t)) - 1.0) * float(np.max(np.linalg.norm(axes, axis=1)))
    m = np.array(root["transform"]).reshape(4, 4).T
    centre_ecef = (m @ np.append(c, 1.0))[:3]
    return {"ok": bool(np.all(np.abs(t) <= 1.0 + tol)), "max_excess_m": max(0.0, excess),
            "centre_ecef": centre_ecef.tolist(), "vertices": int(len(enu))}
