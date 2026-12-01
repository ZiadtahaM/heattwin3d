"""Tests for the B-Plan pilot adapter (--source pilot). Uses tiny inline fixtures;
the last test runs on the real Ehingen pilot data only if HEATTWIN3D_ATLAS_DATA points to it."""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import pytest
from pyproj import Transformer
from shapely.geometry import box

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from heattwin3d.cli import main as cli_main  # noqa: E402
from heattwin3d.pilot import (NOT_BINDING, OUTLINE_ONLY, load_pilot, roman_upper,  # noqa: E402
                           select_buildings, upper_number, zone_height_limit)

X0, Y0 = 553800.0, 5347900.0
_TO_GEO = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)


def _ring(x, y, w, h):
    return [list(_TO_GEO.transform(px, py)) for px, py in
            [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]]


def _pilot(tmp_path, plans):
    p = tmp_path / "bplan_pilot_test.json"
    p.write_text(json.dumps({"city": "Test (SYNTHETIC)", "label": "nicht rechtsverbindlich - Hinweis",
                             "crs": "EPSG:4326", "plans": plans, "open": []}), encoding="utf-8")
    return p


def test_number_and_roman_parsing():
    assert upper_number("9,5-12,5") == (12.5, True)
    assert upper_number(7) == (7.0, False)
    assert upper_number("n/a") == (None, False)
    assert roman_upper("II") == 2 and roman_upper("III-IV") == 4 and roman_upper(None) is None


def test_zone_height_rule():
    # roof variants: gh_fd 7 and fh_sd 9 -> max 9, total-height cap 9
    v, basis, notes, cap = zone_height_limit({"z": "WA1", "gh_fd_m": 7.0, "fh_sd_m": 9.0})
    assert v == 9.0 and cap == 9.0 and "gh_fd_m=7" in basis
    # gh precedes fh precedes th within a variant
    assert zone_height_limit({"z": "A", "th_m": 6.5, "fh_m": 9.0})[0] == 9.0
    # range -> upper bound, noted
    v, _, notes, _ = zone_height_limit({"z": "WA4", "fh_m": "9,5-12,5"})
    assert v == 12.5 and any("range" in n for n in notes)
    # Traufhöhe only: value kept, but no comparable total-height cap
    v, _, notes, cap = zone_height_limit({"z": "WA", "th_fd_m": 7.0, "th_sd_m": 6.5})
    assert v == 7.0 and math.isinf(cap) and any("Traufhöhe" in n for n in notes)
    # storeys only
    assert zone_height_limit({"z": "B", "vg": "II"})[0] == 6.0
    # nothing -> None, never invented (hinweis text is not parsed)
    v, _, notes, cap = zone_height_limit({"z": "SO1", "hinweis": "GH bis 12 m laut Legende"})
    assert v is None and math.isinf(cap) and "no numeric height" in notes[0]


def test_plan_record_and_height_checks(tmp_path):
    path = _pilot(tmp_path, [
        {"idx": 1, "name": "P capped", "validFrom": "2024-01-01", "ring": _ring(X0, Y0, 100, 100),
         "zonen": [{"z": "WA1", "grz": 0.4, "gh_m": 7.0}, {"z": "WA2", "grz": 0.6, "gh_m": 12.0}],
         "pv": "PFLICHT", "wp": "nur eingehaust", "geothermie": "WSG III"},
        {"idx": 2, "name": "P eaves", "ring": _ring(X0 + 300, Y0, 100, 100),
         "zonen": [{"z": "WA", "th_m": 6.5}]},
        {"idx": 3, "name": "P none", "ring": _ring(X0 + 600, Y0, 100, 100), "zonen": [{"z": "GI"}]},
    ])
    plans, meta = load_pilot(path)
    rec = [p.record(path.name, meta["label"]) for p in plans]
    assert rec[0]["height_limit_min_m"] == 7.0 and rec[0]["height_limit_max_m"] == 12.0
    assert rec[0]["confidence"] == "medium" and rec[0]["pv_rule"] == "PFLICHT"
    assert json.loads(rec[0]["zones_json"])[1]["z"] == "WA2"
    for r in rec:
        assert OUTLINE_ONLY in r["data_gap"] and NOT_BINDING in r["data_gap"]
    assert rec[1]["confidence"] == "low"  # Traufhöhe only
    assert rec[2]["envelope_height_m"] == -1.0 and "no envelope height" in rec[2]["data_gap"]

    def b(x, y, h):
        return {"fid": int(x), "geometry": box(x, y, x + 10, y + 10), "height_m": h,
                "heat_demand_cal_kwh_a": 1000.0}
    rows = [b(X0 + 40, Y0 + 40, 6.0), b(X0 + 40, Y0 + 60, 9.0), b(X0 + 20, Y0 + 20, 15.0),
            b(X0 + 340, Y0 + 40, 11.0), b(X0 + 640, Y0 + 40, 11.0), b(X0 + 200, Y0 + 40, 5.0),
            b(X0 + 2000, Y0, 5.0)]
    blds, stats = select_buildings(plans, rows, None, buffer_m=120)
    checks = [x.height_check for x in blds]
    assert checks == ["within_all_zone_limits", "depends_on_zone", "exceeds_all_zone_limits",
                      "no_limit_known",  # above a Traufhöhe: never reported as "exceeds"
                      "no_limit_known", "outside_plans"]  # the far building is not selected
    assert plans[0].n_buildings == 3 and plans[0].n_exceeds == 1


def test_cli_pilot_build_without_buildings(tmp_path):
    path = _pilot(tmp_path, [{"idx": 1, "name": "P", "ring": _ring(X0, Y0, 80, 60),
                              "zonen": [{"z": "WA", "gh_m": 9.0}]}])
    out = tmp_path / "out"
    assert cli_main(["build", "--source", "pilot", "--plan", str(path), "--out", str(out), "--no-viewer"]) == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["dataset"] == "bplan_pilot" and s["heat_scenario"] is None
    assert (out / "envelopes" / "envelopes.glb").stat().st_size > 0


ATLAS = os.environ.get("HEATTWIN3D_ATLAS_DATA")


@pytest.mark.skipif(not ATLAS, reason="set HEATTWIN3D_ATLAS_DATA=<atlas>/data/processed to run on real data")
def test_real_ehingen(tmp_path):
    d = Path(ATLAS)
    out = tmp_path / "ehingen"
    rc = cli_main(["build", "--source", "pilot", "--plan", str(d / "bplan_pilot_ehingen.json"),
                   "--buildings", str(d / "ehingen_heat_demand_cal.gpkg"),
                   "--buildings-attrs", str(d / "ehingen_buildings.gpkg"), "--out", str(out), "--no-viewer"])
    assert rc == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert len(s["plans"]) == 8 and s["buildings"]["attr_join"].startswith("row order verified")
    assert all(OUTLINE_ONLY in p["data_gap"] for p in s["plans"])
