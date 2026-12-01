"""Triangulation of planar 3D polygons (with holes) for LoD2 boundary surfaces.

Each polygon is projected onto its best-fit plane (Newell normal of the
exterior ring through the ring centroid) and triangulated with earcut in that
2D plane. Triangles are wound counter-clockwise around the polygon normal, so
the glTF front face matches the CityGML ring orientation (outward normals in
conformant data). The polygon keeps its own vertices (flat shading).
"""

from __future__ import annotations

from dataclasses import dataclass

import mapbox_earcut as earcut
import numpy as np


@dataclass
class TriPolygon:
    vertices: np.ndarray      # (m, 3) float64
    triangles: np.ndarray     # (t, 3) uint32, CCW around ``normal``
    normal: np.ndarray        # (3,) unit normal (Newell, ring orientation)
    area: float               # m², holes subtracted
    planarity: float          # max distance of a vertex from the fitted plane, m


def clean_ring(ring: np.ndarray, tol: float = 1e-4) -> np.ndarray:
    """Drop the closing point and consecutive duplicates (also across the wrap-around)."""
    r = np.asarray(ring, np.float64)
    if len(r) == 0:
        return r
    d = np.linalg.norm(np.diff(r, axis=0), axis=1)
    keep = np.concatenate([[True], d > tol])
    r = r[keep]
    while len(r) > 1 and np.linalg.norm(r[-1] - r[0]) <= tol:
        r = r[:-1]
    return r


def newell(ring: np.ndarray) -> np.ndarray:
    """Newell's normal of a (non-closed) ring; its length is twice the (vector) area."""
    r = np.asarray(ring, np.float64)
    r = r - r.mean(axis=0)  # numerically safer
    nx_ = np.roll(r, -1, axis=0)
    return np.array([np.sum((r[:, 1] - nx_[:, 1]) * (r[:, 2] + nx_[:, 2])),
                     np.sum((r[:, 2] - nx_[:, 2]) * (r[:, 0] + nx_[:, 0])),
                     np.sum((r[:, 0] - nx_[:, 0]) * (r[:, 1] + nx_[:, 1]))])


def plane_basis(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Orthonormal (u, v) with u x v = n."""
    a = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(n, a)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    return u, v


def triangulate_polygon(rings: list[np.ndarray], min_area: float = 1e-4) -> TriPolygon | None:
    """Triangulate one planar polygon given as [exterior, *holes] (3D, closing point optional)."""
    rings = [clean_ring(r) for r in rings]
    if len(rings[0]) < 3:
        return None
    rings = [rings[0]] + [r for r in rings[1:] if len(r) >= 3]
    nv = newell(rings[0])
    ln = np.linalg.norm(nv)
    if ln / 2.0 < min_area:
        return None
    n = nv / ln
    verts = np.vstack(rings)
    c = rings[0].mean(axis=0)
    u, v = plane_basis(n)
    rel = verts - c
    xy = np.column_stack([rel @ u, rel @ v])
    ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
    tri = earcut.triangulate_float64(xy, ends).reshape(-1, 3).astype(np.int64)
    if len(tri) == 0:
        return None
    a, b, cc = xy[tri[:, 0]], xy[tri[:, 1]], xy[tri[:, 2]]
    cross = (b[:, 0] - a[:, 0]) * (cc[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (cc[:, 0] - a[:, 0])
    ok = np.abs(cross) > 1e-10
    tri, cross = tri[ok], cross[ok]
    if len(tri) == 0:
        return None
    flip = cross < 0
    tri[flip] = tri[flip][:, [0, 2, 1]]
    area = float(np.abs(cross).sum() / 2.0)
    if area < min_area:
        return None
    planarity = float(np.max(np.abs(rel @ n)))
    return TriPolygon(verts, tri.astype(np.uint32), n, area, planarity)
