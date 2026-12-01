"""Tests for HeatTwin3D: parsing, GRZ/GFZ/Z logic, headroom, GLB/tileset validity.

Run:  python3 -m pytest -q tests     (or: python3 tests/test_heattwin3d.py)
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from shapely.geometry import box

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from heattwin3d.cli import main as cli_main  # noqa: E402
from heattwin3d.envelope import Building, compute_plan, storeys_from_height  # noqa: E402
from heattwin3d.geo import LocalFrame, enu_to_gltf, gltf_to_enu  # noqa: E402
from heattwin3d.glb import accessor_array, read_glb  # noqa: E402
from heattwin3d.mesh import MeshBuilder  # noqa: E402
from heattwin3d.scenario import heat_scenario, parse_buildout  # noqa: E402
from heattwin3d.tiles import check_tileset_contains_content  # noqa: E402
from heattwin3d.xplan import parse_xplan  # noqa: E402

X0, Y0 = 553800.0, 5347900.0  # synthetic location near Ehingen (Donau), EPSG:25832


def _ring(x, y, w, h):
    return f"{x} {y} {x + w} {y} {x + w} {y + h} {x} {y + h} {x} {y}"


def _zone(gid, ring, inner="", extra=""):
    interior = f"<gml:interior><gml:LinearRing><gml:posList>{inner}</gml:posList></gml:LinearRing></gml:interior>" if inner else ""
    return f"""<gml:featureMember><xplan:BP_BaugebietsTeilFlaeche gml:id="{gid}">
<xplan:position><gml:Polygon srsName="EPSG:25832"><gml:exterior><gml:LinearRing><gml:posList srsDimension="2">{ring}</gml:posList>
</gml:LinearRing></gml:exterior>{interior}</gml:Polygon></xplan:position>{extra}
</xplan:BP_BaugebietsTeilFlaeche></gml:featureMember>"""


def make_gml(tmp: Path, zones: str, ns="5/4", extra_objects="") -> Path:
    p = tmp / "synthetic_test_plan.gml"
    p.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- SYNTHETIC unit-test data -->
<xplan:XPlanAuszug xmlns:xplan="http://www.xplanung.de/xplangml/{ns}" xmlns:gml="http://www.opengis.net/gml/3.2" gml:id="A">
<gml:featureMember><xplan:BP_Plan gml:id="PLAN_T"><xplan:name>SYNTHETIC test</xplan:name></xplan:BP_Plan></gml:featureMember>
{zones}{extra_objects}
</xplan:XPlanAuszug>""", encoding="utf-8")
    return p


# ----------------------------------------------------------------------------- parsing

def test_parse_attributes_hole_and_namespace(tmp_path):
    zones = _zone("Z1", _ring(X0, Y0, 100, 50), inner=_ring(X0 + 10, Y0 + 10, 10, 10),
                  extra="<xplan:besondereArtDerBaulNutzung>1200</xplan:besondereArtDerBaulNutzung>"
                        "<xplan:GRZ>0.4</xplan:GRZ><xplan:GFZ>0,8</xplan:GFZ><xplan:Zmax>3</xplan:Zmax>"
                        "<xplan:hoehenangabe><xplan:XP_Hoehenangabe><xplan:hoehenbezug>2000</xplan:hoehenbezug>"
                        "<xplan:hMax>8.5</xplan:hMax></xplan:XP_Hoehenangabe></xplan:hoehenangabe>")
    for ns in ("5/0", "5/4"):
        plan = parse_xplan(make_gml(tmp_path, zones, ns))
        assert plan.gml_id == "PLAN_T"
        z = plan.zones[0]
        assert z.gml_id == "Z1" and z.grz == 0.4 and z.gfz == 0.8 and z.z_upper == 3
        assert z.gebiet_art.startswith("WA")
        assert math.isclose(z.geometry.area, 100 * 50 - 100)  # hole subtracted
        assert z.hoehenangaben[0].upper == 8.5 and not z.hoehenangaben[0].is_absolute


def test_parse_sample_file():
    plan = parse_xplan(ROOT / "sample" / "ehingen_synthetic_bplan.gml")
    assert len(plan.zones) >= 1
    assert all(z.geometry.area > 0 for z in plan.zones)


def test_external_entities_not_resolved(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET")
    p = tmp_path / "evil.gml"
    p.write_text(f"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file://{secret}">]>
<xplan:X xmlns:xplan="http://www.xplanung.de/xplangml/5/4" xmlns:gml="http://www.opengis.net/gml/3.2">
<xplan:BP_Plan gml:id="P"><xplan:name>&e;</xplan:name></xplan:BP_Plan></xplan:X>""")
    plan = parse_xplan(p)
    assert "TOPSECRET" not in plan.name


# ----------------------------------------------------------------------------- GRZ / GFZ / Z logic

def _compute(tmp_path, extra, ground_nhn=None, limits=""):
    plan = parse_xplan(make_gml(tmp_path, _zone("Z", _ring(X0, Y0, 100, 100), extra=extra), extra_objects=limits))
    return compute_plan(plan, [], ground_nhn=ground_nhn)[0]


def test_height_is_min_of_hmax_and_storeys(tmp_path):
    h = ("<xplan:hoehenangabe><xplan:XP_Hoehenangabe><xplan:hoehenbezug>2000</xplan:hoehenbezug>"
         "<xplan:hMax>{}</xplan:hMax></xplan:XP_Hoehenangabe></xplan:hoehenangabe>")
    base = "<xplan:besondereArtDerBaulNutzung>1200</xplan:besondereArtDerBaulNutzung><xplan:GRZ>0.4</xplan:GRZ><xplan:GFZ>1.2</xplan:GFZ><xplan:Z>3</xplan:Z>"
    assert _compute(tmp_path, base + h.format(7.5)).height_max_m == 7.5      # H limits
    assert _compute(tmp_path, base + h.format(15)).height_max_m == 9.0       # Z*3 limits
    r = _compute(tmp_path, base)
    assert r.height_max_m == 9.0 and r.confidence == "high" and r.data_gap == ""
    assert math.isclose(r.gfa_allowed_m2, 1.2 * 10000)
    assert math.isclose(r.buildable_area_m2, 0.4 * 10000)
    assert math.isclose(r.envelope_volume_m3, 10000 * 9.0)


def test_zmax_preferred_over_z(tmp_path):
    r = _compute(tmp_path, "<xplan:GRZ>0.4</xplan:GRZ><xplan:GFZ>1.2</xplan:GFZ><xplan:Z>2</xplan:Z>"
                           "<xplan:Zmax>4</xplan:Zmax><xplan:besondereArtDerBaulNutzung>1500</xplan:besondereArtDerBaulNutzung>")
    assert r.z_max == 4 and r.height_max_m == 12.0


def test_defaults_and_confidence(tmp_path):
    # GFZ missing -> BauNVO §17 value for MI (1.2), medium confidence
    r = _compute(tmp_path, "<xplan:besondereArtDerBaulNutzung>1500</xplan:besondereArtDerBaulNutzung>"
                           "<xplan:GRZ>0.6</xplan:GRZ><xplan:Z>2</xplan:Z>")
    assert r.gfz == 1.2 and r.confidence == "medium" and "GFZ" in r.data_gap
    # GFZ and Z missing -> Z = ceil(GFZ/GRZ) = ceil(1.2/0.4) = 3, low confidence
    r = _compute(tmp_path, "<xplan:besondereArtDerBaulNutzung>1200</xplan:besondereArtDerBaulNutzung><xplan:GRZ>0.4</xplan:GRZ>")
    assert r.z_max == 3 and r.height_max_m == 9.0 and r.confidence == "low"
    # nothing known at all -> low, gebiet unknown noted
    r = _compute(tmp_path, "<xplan:Z>2</xplan:Z>")
    assert r.confidence == "low" and "missing" in r.data_gap


def test_absolute_height_needs_ground(tmp_path):
    h = ("<xplan:GRZ>0.4</xplan:GRZ><xplan:GFZ>1.2</xplan:GFZ><xplan:besondereArtDerBaulNutzung>1200</xplan:besondereArtDerBaulNutzung>"
         "<xplan:hoehenangabe><xplan:XP_Hoehenangabe><xplan:hoehenbezug>1000</xplan:hoehenbezug>"
         "<xplan:h>520</xplan:h></xplan:XP_Hoehenangabe></xplan:hoehenangabe>")
    r = _compute(tmp_path, h)  # ignored -> Z derived (ceil(1.2/0.4)=3) -> 9 m
    assert r.height_max_m == 9.0 and "absolute" in r.data_gap
    r = _compute(tmp_path, h, ground_nhn=512.0)
    assert r.height_max_m == 8.0


def test_baugrenze_clips_footprint(tmp_path):
    limit = (f'<gml:featureMember><xplan:BP_UeberbaubareGrundstuecksFlaeche gml:id="U1"><xplan:position>'
             f'<gml:Polygon><gml:exterior><gml:LinearRing><gml:posList>{_ring(X0 + 10, Y0 + 10, 50, 40)}'
             f'</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></xplan:position>'
             f'</xplan:BP_UeberbaubareGrundstuecksFlaeche></gml:featureMember>')
    r = _compute(tmp_path, "<xplan:GRZ>0.4</xplan:GRZ><xplan:GFZ>1.2</xplan:GFZ><xplan:Z>2</xplan:Z>", limits=limit)
    assert math.isclose(r.area_m2, 10000) and math.isclose(r.footprint_area_m2, 2000)
    assert math.isclose(r.buildable_area_m2, 2000)  # min(0.4*10000, 2000)
    assert math.isclose(r.envelope_volume_m3, 2000 * 6.0)


# ----------------------------------------------------------------------------- headroom

def test_headroom_clipped_and_clamped(tmp_path):
    plan = parse_xplan(make_gml(tmp_path, _zone("Z", _ring(X0, Y0, 100, 100),
                                                extra="<xplan:GRZ>0.4</xplan:GRZ><xplan:GFZ>1.0</xplan:GFZ><xplan:Z>2</xplan:Z>")))
    # building 20x10, half inside the zone, 7.4 m high -> round(7.4/3)=2 storeys
    b = Building("B1", box(X0 - 10, Y0, X0 + 10, Y0 + 10), 7.4, "t#B1")
    r = compute_plan(plan, [b])[0]
    assert math.isclose(r.existing_volume_m3, 100 * 7.4)
    assert math.isclose(r.existing_floor_area_m2, 100 * 2)
    assert math.isclose(r.headroom_m3, 10000 * 6.0 - 740)
    assert math.isclose(r.headroom_gfa_m2, 10000 * 1.0 - 200)
    # over-built zone -> headroom clamps at 0
    big = Building("B2", box(X0, Y0, X0 + 100, Y0 + 100), 30.0, "t#B2")
    r = compute_plan(plan, [big])[0]
    assert r.headroom_m3 == 0.0 and r.headroom_gfa_m2 == 0.0
    assert storeys_from_height(1.0) == 1 and storeys_from_height(10.6) == 4


def test_heat_scenario():
    recs = [{"zone_id": "a", "headroom_gfa_m2": 1000.0}, {"zone_id": "b", "headroom_gfa_m2": 500.0}]
    s = heat_scenario(recs, 40.0, parse_buildout("2030:0.2,2045:1.0"))
    assert s["parameters"]["specific_heat_demand_kwh_m2a"]["ASSUMPTION"] is True
    y = {v["year"]: v for v in s["years"]}
    assert math.isclose(y[2030]["additional_heat_mwh_a"], 1500 * 0.2 * 40 / 1000)
    assert math.isclose(y[2045]["per_zone_mwh_a"]["a"], 40.0)


# ----------------------------------------------------------------------------- geometry / GLB

def test_yup_conversion_roundtrip_and_handedness():
    p = np.array([[1.0, 2.0, 3.0]])
    assert np.allclose(enu_to_gltf(p), [[1.0, 3.0, -2.0]])
    assert np.allclose(gltf_to_enu(enu_to_gltf(p)), p)
    m = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])
    assert math.isclose(np.linalg.det(m), 1.0)  # proper rotation -> winding preserved


def test_frame_transform_places_origin():
    f = LocalFrame(X0, Y0, 0.0)
    assert 48.0 < f.lat < 48.6 and 9.5 < f.lon < 10.0  # near Ehingen (Donau)
    assert np.allclose(f.to_enu([X0], [Y0], [0.0]), 0.0, atol=1e-6)
    m = np.array(f.transform_matrix()).reshape(4, 4).T
    assert np.allclose(m[:3, 3], f.origin) and np.allclose(m[:3, :3] @ m[:3, :3].T, np.eye(3))
    # 100 m east in UTM is ~100 m east in ENU (scale factor ~0.9996 + convergence)
    e = f.to_enu([X0 + 100], [Y0], [0.0])[0]
    assert 99.5 < e[0] < 100.5 and abs(e[2]) < 0.01


def _closed_and_outward(pos_enu, nrm, idx):
    tri = idx.reshape(-1, 3)
    a, b, c = pos_enu[tri[:, 0]], pos_enu[tri[:, 1]], pos_enu[tri[:, 2]]
    face = np.cross(b - a, c - a)
    # winding agrees with stored normals
    assert np.all(np.einsum("ij,ij->i", face, nrm[tri[:, 0]]) > 0)
    # closed 2-manifold: every directed edge has its reverse (positions rounded to mm)
    key = [tuple(np.round(p, 3)) for p in pos_enu]
    edges = Counter()
    for t in tri:
        for i in range(3):
            edges[(key[t[i]], key[t[(i + 1) % 3]])] += 1
    for (u, v), n in edges.items():
        assert edges[(v, u)] == n, "open or inconsistently wound mesh"


def test_prism_with_hole_is_closed_and_outward():
    from shapely.geometry import Polygon
    f = LocalFrame(X0, Y0, 0.0)
    poly = Polygon([(X0, Y0), (X0 + 50, Y0), (X0 + 50, Y0 + 30), (X0, Y0 + 30)],
                   [[(X0 + 10, Y0 + 10), (X0 + 10, Y0 + 20), (X0 + 20, Y0 + 20), (X0 + 20, Y0 + 10)]])
    mb = MeshBuilder()
    mb.add_prism(poly, 0.0, 10.0, f, 0)
    pos, nrm, fid, idx = mb.arrays()
    _closed_and_outward(pos, nrm, idx)
    # volume via divergence theorem equals area * height
    tri = idx.reshape(-1, 3)
    vol = np.einsum("ij,ij->i", pos[tri[:, 0]], np.cross(pos[tri[:, 1]], pos[tri[:, 2]])).sum() / 6
    assert math.isclose(vol, poly.area * 10.0, rel_tol=2e-3)  # UTM scale factor ~0.9996


def test_cli_end_to_end_and_glb_validity(tmp_path):
    out = tmp_path / "out"
    rc = cli_main(["build", "--plan", str(ROOT / "sample" / "ehingen_synthetic_bplan.gml"),
                   "--buildings", str(ROOT / "sample" / "ehingen_synthetic_buildings.geojson"),
                   "--out", str(out), "--no-viewer"])
    assert rc == 0
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert "SYNTHETIC" in summary["data_notice"]
    assert {y["year"] for y in summary["heat_scenario"]["years"]} == {2030, 2035, 2045}

    for sub, cls in (("envelopes", "XPlanZone"), ("buildings", "ExistingBuilding")):
        ts_path = out / sub / "tileset.json"
        ts = json.loads(ts_path.read_text(encoding="utf-8"))
        assert ts["asset"]["version"] == "1.1" and len(ts["root"]["transform"]) == 16
        assert check_tileset_contains_content(ts_path)["ok"]

        data = (out / sub / ts["root"]["content"]["uri"]).read_bytes()
        assert len(data) % 4 == 0
        js, binary = read_glb(data)
        assert len(binary) == js["buffers"][0]["byteLength"]
        assert all(v["byteOffset"] % 8 == 0 for v in js["bufferViews"])
        prim = js["meshes"][0]["primitives"][0]
        attrs = prim["attributes"]
        pos = accessor_array(js, binary, attrs["POSITION"])
        acc = js["accessors"][attrs["POSITION"]]
        assert np.allclose(pos.min(axis=0), acc["min"]) and np.allclose(pos.max(axis=0), acc["max"])
        nrm = accessor_array(js, binary, attrs["NORMAL"])
        assert np.allclose(np.linalg.norm(nrm, axis=1), 1.0, atol=1e-5)
        idx = accessor_array(js, binary, prim["indices"])
        assert idx.max() < len(pos)
        _closed_and_outward(gltf_to_enu(pos.astype(float)), gltf_to_enu(nrm.astype(float)), idx)

        fid = accessor_array(js, binary, attrs["_FEATURE_ID_0"])
        meta = js["extensions"]["EXT_structural_metadata"]
        table = meta["propertyTables"][0]
        n = prim["extensions"]["EXT_mesh_features"]["featureIds"][0]["featureCount"]
        assert table["class"] == cls and table["count"] == n and fid.max() == n - 1
        # decode one string column back and compare with summary / ids
        key = "zone_id" if cls == "XPlanZone" else "building_id"
        p = table["properties"][key]
        offs = np.frombuffer(binary, np.uint32, n + 1, js["bufferViews"][p["stringOffsets"]]["byteOffset"])
        vals = binary[js["bufferViews"][p["values"]]["byteOffset"]:]
        decoded = [vals[offs[i]:offs[i + 1]].decode() for i in range(n)]
        if cls == "XPlanZone":
            assert decoded == [z["zone_id"] for z in summary["zones"]]
        # audit properties present in the schema class
        props = meta["schema"]["classes"][cls]["properties"]
        assert {"source", "confidence", "data_gap"} <= props.keys()


if __name__ == "__main__":  # plain-python fallback without pytest
    import inspect
    import tempfile

    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            with tempfile.TemporaryDirectory() as d:
                fn(*([Path(d)] if inspect.signature(fn).parameters else []))
            print("ok", name)
