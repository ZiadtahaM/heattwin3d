"""Tests for Deliverable D3 (3D heat-planning layers on the LoD2 model).

Synthetic data only: the two-building CityGML tile of test_lod2, one Wasserschutzgebietszone,
one heat-network area and one street with a Wärmeliniendichte.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import LineString, box

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_lod2 import X0, Y0, _heat_gpkg, citygml  # noqa: E402
from heattwin3d.cli import main as cli_main  # noqa: E402
from heattwin3d.glb import add_properties, build_glb, read_glb, read_property_table  # noqa: E402
from heattwin3d.heat3d import Ground, HEAT3D_SCHEMA, _rule_check, _stage_year  # noqa: E402


def test_add_properties_roundtrip_and_rerun():
    pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
    glb = build_glb(pos, np.tile([0, 0, 1.0], (3, 1)), np.zeros(3), np.array([0, 1, 2]), HEAT3D_SCHEMA,
                    "DrillingRestrictionZone", [{"zone_id": "Z1", "zone_raw": "Zone III", "restriction_class": "pruefen",
                                                 "restriction_label": "x", "area_km2": 1.0, "depth_m": 100.0,
                                                 "source": "s", "confidence": "high", "data_gap": ""}])
    prop = {"extra": {"type": "SCALAR", "componentType": "UINT16", "required": True}}
    g1 = add_properties(glb, 0, prop, {"extra": [7]})
    g2 = add_properties(g1, 0, prop, {"extra": [9]})       # re-run replaces, no orphaned buffer views
    js, b = read_glb(g2)
    t = read_property_table(js, b, 0)
    assert int(t["extra"][0]) == 9 and t["zone_id"] == ["Z1"] and t["restriction_class"] == ["pruefen"]
    assert len(g2) == len(g1)
    used = {a["bufferView"] for a in js["accessors"]}
    for col in js["extensions"]["EXT_structural_metadata"]["propertyTables"][0]["properties"].values():
        used |= {col[k] for k in ("values", "stringOffsets") if k in col}
    assert used == set(range(len(js["bufferViews"])))
    with pytest.raises(ValueError):
        add_properties(glb, 0, prop, {"extra": [1, 2]})


def test_ground_idw_and_stage_and_rule():
    g = Ground([0, 100, 0, 100], [0, 0, 100, 100], [500, 510, 500, 510], k=4, max_d=400)
    assert g([0.0], [0.0])[0] == pytest.approx(500, abs=0.01)
    assert 500 < g([50.0], [50.0])[0] < 510
    assert g([1e5], [1e5])[0] == pytest.approx(505)                 # far away: city median
    st = [[2030, 0.4], [2035, 0.75], [2040, 1.0]]
    assert [_stage_year(x, st) for x in (0.1, 0.4, 0.5, 0.99)] == [2030, 2030, 2035, 2040]
    assert _rule_check("WSG IIIA: Erdwärmesonden unzulässig", {"pruefen": 1.0}) == "plan_stricter"
    assert _rule_check("Erdwärmesonden unzulässig", {"verboten": 0.6, "frei": 0.4}) == "consistent"
    assert _rule_check("", {"pruefen": 1.0}) == "plan_silent"
    assert _rule_check("Erdwärmesonden zulässig", {"verboten": 1.0}) == "plan_permits_but_lubw_restricts"
    assert _rule_check("Wasserschutzgebiet Zone III", {"frei": 1.0}) == "plan_names_zone_not_in_lubw"
    assert _rule_check("", {"frei": 1.0}) == "no_zone"


def _layers(tmp_path, with_area=True):
    gpd = pytest.importorskip("geopandas")
    big = box(X0 - 500, Y0 - 500, X0 + 500, Y0 + 500)
    z = gpd.GeoDataFrame({"zone_raw": ["Zone III und IIIA"], "restriction_class": ["pruefen"],
                          "restriction_label": ["Zone III — Erdwärmesonde genehmigungspflichtig"],
                          "source_attribution": ["SYNTHETIC LUBW-like zone"]}, geometry=[big], crs="EPSG:25832")
    a = gpd.GeoDataFrame({"area_id": ["G01"], "name": ["Test"], "category_key": ["eignung" if with_area else "dezentral"],
                          "category": ["Wärmenetz-Eignungsgebiet"], "verdict": ["netz_tendenz"], "status": ["x"],
                          "supply": ["Abwärme"]}, geometry=[big], crs="EPSG:25832")
    street = LineString([(X0 - 100, Y0 + 20), (X0 + 100, Y0 + 20)])   # 16 m north of the house centre
    ln = gpd.GeoDataFrame({"street_name": ["Teststraße"], "n_buildings": [1.0], "qoutg_kwh_a": [1.0],
                           "line_density_mwh_m_a": [2.5], "heat_line_flag": ["ok"],
                           "source_attribution": ["SYNTHETIC"]}, geometry=[street], crs="EPSG:25832")
    # parcel around the house (house footprint 10 x 8 m at X0..X0+10, Y0..Y0+8): 40 x 30 m
    par = gpd.GeoDataFrame({"nationalcadastralreference": ["08836000009999000100"], "label": ["99/1"],
                            "areavalue": [1200.0]}, geometry=[box(X0 - 15, Y0 - 11, X0 + 25, Y0 + 19)], crs="EPSG:25832")
    paths = {k: tmp_path / f"{k}.gpkg" for k in ("drill", "areas", "lines", "parcels")}
    par.to_file(paths["parcels"], driver="GPKG")
    z.to_file(paths["drill"], driver="GPKG")
    a.to_file(paths["areas"], driver="GPKG")
    ln.to_file(paths["lines"], driver="GPKG")
    return paths


@pytest.mark.parametrize("with_area", [True, False])
def test_heat3d_end_to_end(tmp_path, with_area):
    d = tmp_path / "gml" / "LoD2_32_553_5348_2_bw"
    d.mkdir(parents=True)
    (d / "LoD2_32_553_5348_1_BW.gml").write_text(citygml(), encoding="utf-8")
    hp, ap = _heat_gpkg(tmp_path)
    lod2 = tmp_path / "lod2"
    assert cli_main(["lod2", "--gml-dir", str(tmp_path / "gml"), "--out", str(lod2), "--heat-gpkg", str(hp),
                     "--buildings-gpkg", str(ap), "--quiet"]) == 0
    p = _layers(tmp_path, with_area)
    out = tmp_path / "heat3d"
    assert cli_main(["heat3d", "--lod2", str(lod2), "--out", str(out), "--drilling", str(p["drill"]),
                     "--heat-areas", str(p["areas"]), "--line-density", str(p["lines"]),
                     "--parcels", str(p["parcels"]), "--quiet"]) == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    js, b = read_glb((lod2 / "tiles" / "LoD2_32_553_5348_1_BW.glb").read_bytes())
    t = read_property_table(js, b, 0)
    assert t["building_id"] == ["DEBW_B0000TEST1", "DEBW_B0000TEST2"]      # LoD2 rows untouched
    assert t["drill_class"] == ["pruefen", "pruefen"] and t["heat_path"][1] == "kein_bedarf"
    for name in ("tileset.json", "tileset_ellipsoid.json"):
        assert (out / "subsurface" / name).exists()
    if with_area:
        # one segment = 100 % of the trench; ranked at its midpoint (50 %) -> stage 2035
        assert t["heat_path"][0] == "netz" and int(t["connect_year"][0]) == 2035
        assert [r["buildings_connected"] for r in s["per_year"]] == [0, 0, 1, 1, 1]
        nt = json.loads((out / "network" / "tileset.json").read_text(encoding="utf-8"))
        njs, nb = read_glb((out / "network" / nt["root"]["content"]["uri"]).read_bytes())
        seg = read_property_table(njs, nb, 0)
        assert seg["street_name"] == ["Teststraße"] and int(seg["build_year"][0]) == 2035
        assert int(seg["connected_buildings"][0]) == 1
        assert not (out / "probes").exists()                               # the only heated building is on the network
    else:
        # decentral in WSG zone III: 24000 kWh/a * 0.75 / (50 W/m * 1800 h/a) = 200 m -> 2 probes x 100 m,
        # placed on the parcel (40 x 30 m minus 3 m edge minus house + 1 m) on the 6 m grid
        assert t["heat_path"][0] == "ews_pruefen" and int(t["probes_needed"][0]) == 2 and t["probe_fit"][0] == "passt"
        assert int(t["connect_year"][0]) == 0
        pt = json.loads((out / "probes" / "tileset.json").read_text(encoding="utf-8"))
        assert "content" not in pt["root"] and len(pt["root"]["children"]) == 1      # one 1 km tile
        pjs, pb = read_glb((out / "probes" / pt["root"]["children"][0]["content"]["uri"]).read_bytes())
        pr = read_property_table(pjs, pb, 0)
        assert pr["parcel_id"] == ["08836000009999000100"] and pr["probe_fit"] == ["passt"]
        assert float(pr["borehole_length_m"][0]) == pytest.approx(200.0, abs=0.1)
        assert int(pr["probes_placed"][0]) == 2 and float(pr["probe_depth_m"][0]) == pytest.approx(100.0, abs=0.1)
        assert int(pr["probes_fit_max"][0]) > 2 and "VDI 4640" in pr["data_gap"][0]
    # terrain variant: origin height = ground NHN (510 m) + geoid offset 48 m - top/bottom offsets
    ts = json.loads((out / "subsurface" / "tileset.json").read_text(encoding="utf-8"))
    te = json.loads((out / "subsurface" / "tileset_ellipsoid.json").read_text(encoding="utf-8"))
    d_h = np.linalg.norm(np.array(ts["root"]["transform"][12:15])) - np.linalg.norm(np.array(te["root"]["transform"][12:15]))
    assert d_h == pytest.approx(510.0 + 48.0, abs=0.5)


def test_grid_points_spacing_and_small_parcel():
    from shapely.geometry import box as b
    from heattwin3d.heat3d import _grid_points
    pts = _grid_points(b(0, 0, 30, 18), 6.0)
    assert len(pts) >= 12
    d = np.sqrt(((pts[:, None, :] - pts[None, :, :]) ** 2).sum(-1)) + np.eye(len(pts)) * 1e9
    assert d.min() >= 6.0 - 1e-9                                   # VDI 4640 minimum spacing
    assert len(_grid_points(b(0, 0, 4, 4).buffer(-3.0), 6.0)) == 0   # nothing left after the boundary strip


def test_search_index_and_footprints(tmp_path):
    """Viewer side files read back from the LoD2 tiles: address index and footprints with heat attributes."""
    from shapely.geometry import shape
    d = tmp_path / "gml" / "LoD2_32_553_5348_2_bw"
    d.mkdir(parents=True)
    (d / "LoD2_32_553_5348_1_BW.gml").write_text(citygml(), encoding="utf-8")
    hp, ap = _heat_gpkg(tmp_path)
    lod2 = tmp_path / "lod2"
    assert cli_main(["lod2", "--gml-dir", str(tmp_path / "gml"), "--out", str(lod2), "--heat-gpkg", str(hp),
                     "--buildings-gpkg", str(ap), "--quiet"]) == 0
    assert cli_main(["search-index", "--lod2", str(lod2)]) == 0
    idx = json.loads((lod2 / "search_index.json").read_text(encoding="utf-8"))
    assert idx["fields"] == ["address", "lon", "lat", "building_id"]
    for a, lon, lat, bid in idx["rows"]:
        assert any(ch.isdigit() for ch in a) and bid.startswith("DEBW_") and 5 < lon < 16 and 47 < lat < 56
    fp = tmp_path / "fp.geojson"
    assert cli_main(["footprints", "--lod2", str(lod2), "--out", str(fp)]) == 0
    gj = json.loads(fp.read_text(encoding="utf-8"))
    ids = sorted(f["properties"]["building_id"] for f in gj["features"])
    assert ids == ["DEBW_B0000TEST1", "DEBW_B0000TEST2"]
    for f in gj["features"]:
        g = shape(f["geometry"])
        assert g.is_valid and g.area > 0 and "specific_heat_kwh_m2a" in f["properties"]
    # bbox filter: a box far away keeps nothing
    assert cli_main(["footprints", "--lod2", str(lod2), "--out", str(fp), "--bbox", "0,0,1,1"]) == 0
    assert json.loads(fp.read_text(encoding="utf-8"))["features"] == []
