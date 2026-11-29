"""Georeferencing helpers: EPSG:25832 -> ECEF -> local ENU (east-north-up).

Strategy
--------
Every vertex is transformed *exactly* (pyproj) from ETRS89/UTM32N plus an
ellipsoidal height into ECEF (EPSG:4978) and then into a local ENU frame
anchored at the dataset centre. The ENU->ECEF matrix becomes the root
tile ``transform`` of the tileset, so glTF vertices stay small (metres
around the origin) and float32-safe.

glTF is Y-up; 3D Tiles 1.1 clients rotate glTF content from Y-up to Z-up
(+90 deg about X) before applying the tile transform. We therefore store
ENU (e, n, u) as glTF (x, y, z) = (e, u, -n). The client's rotation maps it
back to (e, n, u), which the root transform then places on the globe.
"""

from __future__ import annotations

import numpy as np
from pyproj import CRS, Transformer

SRC_CRS = "EPSG:25832"


class LocalFrame:
    """A local ENU frame anchored at a point given in a projected CRS."""

    def __init__(self, x0: float, y0: float, h0: float = 0.0, src_crs: str = SRC_CRS):
        self.src_crs = src_crs
        # 2D projected -> geographic 3D (lon, lat, ellipsoidal h). Heights pass through.
        self._to_geo = Transformer.from_crs(CRS(src_crs), CRS("EPSG:4979"), always_xy=True)
        self._geo_to_ecef = Transformer.from_crs(CRS("EPSG:4979"), CRS("EPSG:4978"), always_xy=True)
        lon, lat, _ = self._to_geo.transform(x0, y0, h0)
        self.lon, self.lat, self.h0 = float(lon), float(lat), float(h0)
        ox, oy, oz = self._geo_to_ecef.transform(lon, lat, h0)
        self.origin = np.array([ox, oy, oz], dtype=np.float64)
        lam, phi = np.radians(self.lon), np.radians(self.lat)
        # Columns: east, north, up unit vectors expressed in ECEF.
        east = np.array([-np.sin(lam), np.cos(lam), 0.0])
        north = np.array([-np.sin(phi) * np.cos(lam), -np.sin(phi) * np.sin(lam), np.cos(phi)])
        up = np.array([np.cos(phi) * np.cos(lam), np.cos(phi) * np.sin(lam), np.sin(phi)])
        self.R = np.column_stack([east, north, up])  # ENU -> ECEF rotation

    def to_ecef(self, x, y, h) -> np.ndarray:
        """Projected (x, y) + ellipsoidal height h -> ECEF, shape (n, 3)."""
        lon, lat, hh = self._to_geo.transform(np.asarray(x, float), np.asarray(y, float), np.asarray(h, float))
        ex, ey, ez = self._geo_to_ecef.transform(lon, lat, hh)
        return np.column_stack([np.atleast_1d(ex), np.atleast_1d(ey), np.atleast_1d(ez)])

    def to_enu(self, x, y, h) -> np.ndarray:
        """Projected (x, y) + ellipsoidal height h -> local ENU, shape (n, 3)."""
        return (self.to_ecef(x, y, h) - self.origin) @ self.R

    def enu_to_ecef(self, enu: np.ndarray) -> np.ndarray:
        return np.asarray(enu) @ self.R.T + self.origin

    def transform_matrix(self) -> list[float]:
        """4x4 ENU->ECEF matrix, column-major (3D Tiles ``transform``)."""
        m = np.eye(4)
        m[:3, :3] = self.R
        m[:3, 3] = self.origin
        return [float(v) for v in m.T.reshape(-1)]  # column-major


def enu_to_gltf(enu: np.ndarray) -> np.ndarray:
    """ENU (e, n, u) -> glTF Y-up (e, u, -n). A proper rotation (det=+1)."""
    enu = np.asarray(enu, dtype=np.float64)
    return np.column_stack([enu[:, 0], enu[:, 2], -enu[:, 1]])


def gltf_to_enu(p: np.ndarray) -> np.ndarray:
    """Inverse of :func:`enu_to_gltf` (what a 3D Tiles client does: Y-up -> Z-up)."""
    p = np.asarray(p, dtype=np.float64)
    return np.column_stack([p[:, 0], -p[:, 2], p[:, 1]])
