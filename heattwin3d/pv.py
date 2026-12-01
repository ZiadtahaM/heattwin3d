"""Roof-face PV screening model v1 (ASSUMPTION-flagged, no shading). Parameters: params/pv_params.json."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

PARAMS_FILE = Path(__file__).resolve().parent / "params" / "pv_params.json"
PV_CLASSES = ["good", "medium", "poor", "unsuitable"]


def load_params(path: str | Path | None = None) -> dict:
    return json.loads(Path(path or PARAMS_FILE).read_text(encoding="utf-8"))


def _v(p, key):
    x = p[key]
    return float(x["value"]) if isinstance(x, dict) else float(x)


def _in(az, rng) -> bool:
    lo, hi = rng
    return lo <= az < hi


def specific_yield(tilt: float, azimuth: float, p: dict) -> float:
    """kWh/kWp*a from the lookup; 0 for unsupported combinations (north-facing tilted faces)."""
    sy = p["specific_yield_kwh_per_kwp"]
    if tilt <= _v(p, "flat_tilt_deg"):
        return float(sy["flat"])
    ti = next((i for i, (lo, hi) in enumerate(sy["tilt_classes_deg"]) if lo < tilt <= hi), None)
    if ti is None:
        return 0.0
    for sec in sy["sectors"].values():
        rngs = sec["azimuth_deg"]
        rngs = [rngs] if not isinstance(rngs[0], (list, tuple)) else rngs
        if any(_in(azimuth % 360.0, r) for r in rngs):
            return float(sec["yield"][ti])
    return 0.0


def assess_face(area_m2: float, tilt_deg: float, azimuth_deg: float, p: dict) -> tuple[str, float, str]:
    """-> (pv_class, pv_kwh_a, reason). azimuth: compass degrees of the face normal (0=N, 90=E, 180=S);
    ignored (may be -1) for flat faces."""
    if area_m2 < _v(p, "min_face_area_m2"):
        return "unsuitable", 0.0, "area"
    if tilt_deg > _v(p, "max_tilt_deg"):
        return "unsuitable", 0.0, "tilt"
    flat = tilt_deg <= _v(p, "flat_tilt_deg")
    if not flat:
        hw = _v(p, "north_exclusion_half_width_deg")
        d = abs(((azimuth_deg % 360.0) + 180.0) % 360.0 - 180.0)  # angular distance to north
        if d < hw:
            return "unsuitable", 0.0, "north"
    y = specific_yield(tilt_deg, azimuth_deg, p)
    if y <= 0:
        return "unsuitable", 0.0, "orientation"
    kwh = area_m2 * _v(p, "module_coverage") * _v(p, "kwp_per_m2") * y
    th = p["pv_class_thresholds_kwh_per_kwp"]
    cls = "good" if y >= th["good"] else ("medium" if y >= th["medium"] else "poor")
    return cls, float(kwh), "ok"


def tilt_azimuth(normal_enu: np.ndarray) -> tuple[float, float]:
    """Unit normal in ENU -> (tilt deg from horizontal, compass azimuth deg of the downslope/facing
    direction; -1 if the face is (almost) horizontal)."""
    n = np.asarray(normal_enu, float)
    n = n / max(np.linalg.norm(n), 1e-12)
    if n[2] < 0:  # roof normals point up
        n = -n
    tilt = float(np.degrees(np.arccos(np.clip(n[2], -1.0, 1.0))))
    if np.hypot(n[0], n[1]) < 1e-3:  # < ~0.06 deg
        return tilt, -1.0
    az = float(np.degrees(np.arctan2(n[0], n[1])) % 360.0)
    return tilt, az
