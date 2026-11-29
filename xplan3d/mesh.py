"""Extrusion of 2D polygons (with holes) into closed prisms in local ENU.

* caps are triangulated with mapbox_earcut (holes supported)
* walls are one quad (2 triangles) per ring edge with flat outward normals
* triangles are counter-clockwise seen from outside (glTF front faces)
* vertex coordinates are exact per-vertex projections (UTM -> ECEF -> ENU),
  so the prism follows the ellipsoid; cap normals are the local "up" vector
"""

from __future__ import annotations

from dataclasses import dataclass, field

import mapbox_earcut as earcut
import numpy as np
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient

from .geo import LocalFrame


@dataclass
class MeshBuilder:
    """Accumulates triangles in ENU (Z-up) with a per-vertex feature id."""

    positions: list[np.ndarray] = field(default_factory=list)
    normals: list[np.ndarray] = field(default_factory=list)
    feature_ids: list[np.ndarray] = field(default_factory=list)
    indices: list[np.ndarray] = field(default_factory=list)
    _count: int = 0

    def _add(self, pos, nrm, tris, fid):
        self.positions.append(np.asarray(pos, np.float64))
        self.normals.append(np.asarray(nrm, np.float64))
        self.feature_ids.append(np.full(len(pos), fid, np.float32))
        self.indices.append(np.asarray(tris, np.uint32).reshape(-1) + self._count)
        self._count += len(pos)

    def add_prism(self, geom: Polygon | MultiPolygon, base_h: float, top_h: float,
                  frame: LocalFrame, feature_id: int) -> None:
        polys = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
        for p in polys:
            if p.is_empty or p.area <= 0:
                continue
            self._add_polygon(orient(p, 1.0), base_h, top_h, frame, feature_id)

    def _add_polygon(self, poly: Polygon, base_h, top_h, frame: LocalFrame, fid: int):
        # Exterior CCW, holes CW (shapely orient). UTM -> ENU is conformal (no reflection),
        # so orientation is preserved in the local frame.
        rings = [np.asarray(poly.exterior.coords)[:-1, :2]]
        rings += [np.asarray(r.coords)[:-1, :2] for r in poly.interiors]
        rings = [_dedupe(r) for r in rings]
        rings = [r for r in rings if len(r) >= 3]
        if not rings:
            return
        xy = np.vstack(rings)
        base = frame.to_enu(xy[:, 0], xy[:, 1], np.full(len(xy), base_h))
        top = frame.to_enu(xy[:, 0], xy[:, 1], np.full(len(xy), top_h))
        up = top - base
        up /= np.linalg.norm(up, axis=1, keepdims=True)

        # --- caps (earcut in local e/n plane)
        ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
        tri = earcut.triangulate_float64(base[:, :2].copy(), ends).reshape(-1, 3)
        if len(tri):
            # enforce CCW (seen from above) for the top cap
            a, b, c = base[tri[:, 0], :2], base[tri[:, 1], :2], base[tri[:, 2], :2]
            cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
            tri = tri[np.abs(cross) > 1e-12]
            cross = cross[np.abs(cross) > 1e-12]
            flip = cross < 0
            tri[flip] = tri[flip][:, [0, 2, 1]]
            self._add(top, up, tri, fid)                      # top: normal +up
            self._add(base, -up, tri[:, [0, 2, 1]], fid)      # bottom: reversed, normal -up

        # --- walls: one quad per edge. For CCW exterior / CW holes, edge a->b has the
        # solid on its left, so (b-a) x up points outward.
        offset = 0
        wall_pos, wall_nrm, wall_tri = [], [], []
        n_w = 0
        for r in rings:
            n = len(r)
            for i in range(n):
                ia, ib = offset + i, offset + (i + 1) % n
                a0, b0, a1, b1 = base[ia], base[ib], top[ia], top[ib]
                nrm = np.cross(b0 - a0, a1 - a0)
                ln = np.linalg.norm(nrm)
                if ln < 1e-9:
                    continue
                nrm /= ln
                wall_pos.extend([a0, b0, b1, a1])
                wall_nrm.extend([nrm] * 4)
                wall_tri.extend([n_w, n_w + 1, n_w + 2, n_w, n_w + 2, n_w + 3])
                n_w += 4
            offset += n
        if n_w:
            self._add(np.array(wall_pos), np.array(wall_nrm), np.array(wall_tri), fid)

    def arrays(self):
        """(positions ENU float64 (n,3), normals (n,3), feature ids float32 (n,), indices uint32)."""
        if not self.positions:
            raise ValueError("empty mesh")
        return (np.vstack(self.positions), np.vstack(self.normals),
                np.concatenate(self.feature_ids), np.concatenate(self.indices))


def _dedupe(ring: np.ndarray, tol: float = 1e-6) -> np.ndarray:
    """Remove consecutive duplicate vertices (incl. wrap-around)."""
    keep = [0]
    for i in range(1, len(ring)):
        if np.linalg.norm(ring[i] - ring[keep[-1]]) > tol:
            keep.append(i)
    if len(keep) > 1 and np.linalg.norm(ring[keep[-1]] - ring[keep[0]]) <= tol:
        keep.pop()
    return ring[keep]
