"""Tests for Deliverable D1 (AdV LoD2 CityGML -> 3D Tiles 1.1 with heat-planning metadata).

Synthetic inline CityGML only (SYNTHETIC test data near Ehingen); the last test runs on real LoD2
tiles only if HEATTWIN3D_LOD2_DIR points to a directory with AdV LoD2 *.gml files.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import box

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from heattwin3d.citygml import iter_buildings, read_srs  # noqa: E402
from heattwin3d.cli import main as cli_main  # noqa: E402
from heattwin3d.geo import gltf_to_enu  # noqa: E402
from heattwin3d.glb import accessor_array, read_glb  # noqa: E402
from heattwin3d.lod2_build import ATTRIBUTION_BW, DEFAULT_LOD2_SOURCE, function_group  # noqa: E402
from heattwin3d.lod2_geom import clean_ring, newell, triangulate_polygon  # noqa: E402
from heattwin3d.lod2_join import join  # noqa: E402
from heattwin3d.pv import assess_face, load_params, specific_yield, tilt_azimuth  # noqa: E402

X0, Y0, Z0 = 553500.0, 5348500.0, 510.0


def _pl(pts):
    pts = list(pts) + [pts[0]]
    return " ".join(f"{X0 + x:.3f} {Y0 + y:.3f} {Z0 + z:.3f}" for x, y, z in pts)


def _poly(ext, holes=(), gid="p"):
    inner = "".join(f"<gml:interior><gml:LinearRing><gml:posList srsDimension=\"3\">{_pl(h)}</gml:posList>"
                    f"</gml:LinearRing></gml:interior>" for h in holes)
    return (f"<gml:surfaceMember><gml:Polygon gml:id=\"{gid}\"><gml:exterior><gml:LinearRing>"
            f"<gml:posList srsDimension=\"3\">{_pl(ext)}</gml:posList></gml:LinearRing></gml:exterior>{inner}"
            f"</gml:Polygon></gml:surfaceMember>")


def _surf(kind, gid, polys):
    return (f"<bldg:boundedBy><bldg:{kind} gml:id=\"{gid}\"><bldg:lod2MultiSurface><gml:MultiSurface>"
            f"{''.join(polys)}</gml:MultiSurface></bldg:lod2MultiSurface></bldg:{kind}></bldg:boundedBy>")


# gable-roof house 10 x 8 m, eaves 6 m, ridge 9 m (ridge E-W); south roof with a 2 x 1 m opening
SOUTH_ROOF = [(0, 0, 6), (10, 0, 6), (10, 4, 9), (0, 4, 9)]
SOUTH_HOLE = [(4, 1, 6.75), (4, 2, 7.5), (6, 2, 7.5), (6, 1, 6.75)]   # reversed orientation
NORTH_ROOF = [(10, 8, 6), (0, 8, 6), (0, 4, 9), (10, 4, 9)]
GROUND = [(0, 0, 0), (0, 8, 0), (10, 8, 0), (10, 0, 0)]               # normal down (outward)
WALL_S = [(0, 0, 0), (10, 0, 0), (10, 0, 6), (0, 0, 6)]
WALL_E = [(10, 0, 0), (10, 8, 0), (10, 8, 6), (10, 4, 9), (10, 0, 6)]


def citygml(version="1.0", extra=""):
    core = f"http://www.opengis.net/citygml/{version}"
    bldg = f"http://www.opengis.net/citygml/building/{version}"
    gen = f"http://www.opengis.net/citygml/generics/{version}"
    house = (
        "<bldg:Building gml:id=\"DEBW_B0000TEST1\">"
        "<core:externalReference><core:informationSystem>http://example</core:informationSystem>"
        "<core:externalObject><core:name>DEBWL0000ALKIS1</core:name></core:externalObject></core:externalReference>"
        "<gen:stringAttribute name=\"DatenquelleDachhoehe\"><gen:value>1000</gen:value></gen:stringAttribute>"
        "<bldg:function>31001_1010</bldg:function><bldg:roofType>3100</bldg:roofType>"
        "<bldg:measuredHeight uom=\"urn:adv:uom:m\">9.0</bldg:measuredHeight>"
        "<bldg:lod2Solid><gml:Solid><gml:exterior><gml:CompositeSurface>"
        "<gml:surfaceMember xlink:href=\"#r1\"/></gml:CompositeSurface></gml:exterior></gml:Solid></bldg:lod2Solid>"
        + _surf("RoofSurface", "RS1", [_poly(SOUTH_ROOF, [SOUTH_HOLE], "r1")])
        + _surf("RoofSurface", "RS2", [_poly(NORTH_ROOF, gid="r2")])
        + _surf("WallSurface", "WS1", [_poly(WALL_S, gid="w1"), _poly(WALL_E, gid="w2")])
        + _surf("GroundSurface", "GS1", [_poly(GROUND, gid="g1")])
        + "<bldg:address><core:Address><core:xalAddress><xal:AddressDetails><xal:Country><xal:CountryName>Deutschland"
          "</xal:CountryName><xal:Locality><xal:LocalityName>Ehingen (Donau)</xal:LocalityName><xal:Thoroughfare>"
          "<xal:ThoroughfareNumber>7</xal:ThoroughfareNumber><xal:ThoroughfareName>Teststraße</xal:ThoroughfareName>"
          "</xal:Thoroughfare></xal:Locality></xal:Country></xal:AddressDetails></core:xalAddress></core:Address>"
          "</bldg:address>"
        + "</bldg:Building>")
    # garage with a building part (flat roof), closure surface and no heat record
    gx = 30.0
    g_roof = [(gx, 0, 3), (gx + 6, 0, 3), (gx + 6, 6, 3), (gx, 6, 3)]
    g_ground = [(gx, 0, 0), (gx, 6, 0), (gx + 6, 6, 0), (gx + 6, 0, 0)]
    g_wall = [(gx, 0, 0), (gx + 6, 0, 0), (gx + 6, 0, 3), (gx, 0, 3)]
    g_clos = [(gx, 6, 0), (gx, 6, 3), (gx + 6, 6, 3), (gx + 6, 6, 0)]
    garage = (
        "<bldg:Building gml:id=\"DEBW_B0000TEST2\"><bldg:function>31001_2463</bldg:function>"
        "<bldg:consistsOfBuildingPart><bldg:BuildingPart gml:id=\"DEBW_B0000TEST2_P1\">"
        "<bldg:roofType>1000</bldg:roofType><bldg:measuredHeight>3.0</bldg:measuredHeight>"
        + _surf("RoofSurface", "GR", [_poly(g_roof, gid="gr")])
        + _surf("WallSurface", "GW", [_poly(g_wall, gid="gw")])
        + _surf("ClosureSurface", "GC", [_poly(g_clos, gid="gc")])
        + _surf("GroundSurface", "GG", [_poly(g_ground, gid="gg")])
        + "</bldg:BuildingPart></bldg:consistsOfBuildingPart></bldg:Building>")
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        f"{extra}<core:CityModel xmlns:core=\"{core}\" xmlns:bldg=\"{bldg}\" xmlns:gen=\"{gen}\" "
        "xmlns:gml=\"http://www.opengis.net/gml\" xmlns:xlink=\"http://www.w3.org/1999/xlink\" "
        "xmlns:xal=\"urn:oasis:names:tc:ciq:xsdschema:xAL:2.0\"><gml:name>SYNTHETIC test tile</gml:name>"
        "<gml:boundedBy><gml:Envelope srsName=\"urn:adv:crs:ETRS89_UTM32*DE_DHHN2016_NH\">"
        "<gml:lowerCorner>553000 5348000 500</gml:lowerCorner><gml:upperCorner>554000 5349000 530</gml:upperCorner>"
        "</gml:Envelope></gml:boundedBy>"
        f"<core:cityObjectMember>{house}</core:cityObjectMember>"
        f"<core:cityObjectMember>{garage}</core:cityObjectMember></core:CityModel>")


@pytest.fixture
def gml_dir(tmp_path):
    d = tmp_path / "LoD2_32_553_5348_2_bw"
    d.mkdir()
    (d / "LoD2_32_553_5348_1_BW.gml").write_text(citygml(), encoding="utf-8")
    return tmp_path


# ------------------------------------------------------------------ parser
@pytest.mark.parametrize("version", ["1.0", "2.0"])
def test_parser_adv_profile(tmp_path, version):
    f = tmp_path / "t.gml"
    f.write_text(citygml(version), encoding="utf-8")
    assert read_srs(f) == "urn:adv:crs:ETRS89_UTM32*DE_DHHN2016_NH"
    blds = list(iter_buildings(f))
    assert [b.gml_id for b in blds] == ["DEBW_B0000TEST1", "DEBW_B0000TEST2"]
    h = blds[0]
    assert (h.function, h.roof_type, h.measured_height) == ("31001_1010", "3100", 9.0)
    assert h.external_ref == "DEBWL0000ALKIS1" and h.generic["DatenquelleDachhoehe"] == "1000"
    assert h.address == "Teststraße 7, Ehingen (Donau)"
    kinds = [s.kind for s in h.all_surfaces()]
    assert kinds.count("roof") == 2 and kinds.count("wall") == 1 and kinds.count("ground") == 1
    roof = h.all_surfaces()[0]
    assert len(roof.polygons[0]) == 2  # exterior + hole
    assert roof.polygons[0][0].shape == (5, 3)  # closed ring as delivered
    # surfaces are read from boundedBy only; the xlink'ed Solid is not counted twice
    assert sum(len(s.polygons) for s in h.all_surfaces()) == 5
    g = blds[1]
    assert len(g.parts) == 2 and g.parts[1].gml_id == "DEBW_B0000TEST2_P1"
    assert g.roof_type == "1000" and g.measured_height == 3.0  # taken from the single part
    assert {s.kind for s in g.all_surfaces()} == {"roof", "wall", "closure", "ground"}


def test_parser_blocks_entities(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET", encoding="utf-8")
    dtd = f"<!DOCTYPE core:CityModel [<!ENTITY xxe SYSTEM \"file://{secret}\">]>\n"
    txt = citygml(extra=dtd).replace("<bldg:function>31001_1010", "<bldg:function>&xxe;31001_1010")
    f = tmp_path / "x.gml"
    f.write_text(txt, encoding="utf-8")
    blds = list(iter_buildings(f))
    assert all("TOPSECRET" not in (b.function or "") for b in blds)


# ------------------------------------------------------------------ geometry
def test_triangulate_polygon_with_hole_and_orientation():
    ext = np.array(SOUTH_ROOF + [SOUTH_ROOF[0]], float)
    hole = np.array(SOUTH_HOLE, float)
    tp = triangulate_polygon([ext, hole])
    assert tp is not None
    assert tp.area == pytest.approx(50.0 - 2.5, abs=1e-9)        # slope length 5 m; hole 2 x 1.25 m
    assert tp.normal == pytest.approx(np.array([0, -0.6, 0.8]), abs=1e-12)  # outward: south and up
    assert tp.planarity < 1e-9
    v, t = tp.vertices, tp.triangles
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    assert np.all(n @ tp.normal > 0)                                # all triangles CCW around the normal
    assert np.sum(np.linalg.norm(n, axis=1)) / 2 == pytest.approx(tp.area)
    # no triangle centroid inside the hole
    c = v[t].mean(axis=1)
    assert not np.any((c[:, 0] > 4) & (c[:, 0] < 6) & (c[:, 1] > 1) & (c[:, 1] < 2))


def test_triangulate_degenerate_and_cleaning():
    assert triangulate_polygon([np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0], [0, 0, 0]], float)]) is None
    assert len(clean_ring(np.array([[0, 0, 0], [0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 0, 0]], float))) == 3
    assert newell(np.array([[0, 0, 0], [2, 0, 0], [2, 3, 0], [0, 3, 0]], float))[2] == pytest.approx(12.0)


def test_tilt_azimuth():
    t, a = tilt_azimuth(np.array([0, -0.6, 0.8]))       # south-facing, 36.87 deg
    assert t == pytest.approx(36.8699, abs=1e-3) and a == pytest.approx(180.0)
    assert tilt_azimuth(np.array([1.0, 0, 1.0]))[1] == pytest.approx(90.0)   # east
    assert tilt_azimuth(np.array([-1.0, 0, 1.0]))[1] == pytest.approx(270.0)  # west
    assert tilt_azimuth(np.array([0, 0, 1.0])) == (0.0, -1.0)                 # flat: no azimuth
    assert tilt_azimuth(np.array([0, 0.6, -0.8]))[1] == pytest.approx(180.0)  # downward normal flipped


# ------------------------------------------------------------------ PV model
def test_pv_model():
    p = load_params()
    assert p["ASSUMPTION"] is True
    assert assess_face(9.9, 30, 180, p)[0] == "unsuitable"                 # too small
    assert assess_face(50, 65, 180, p)[0] == "unsuitable"                  # too steep
    assert assess_face(50, 30, 10, p)[0:3:2] == ("unsuitable", "north")    # north-facing
    assert assess_face(50, 30, 300, p)[0] == "unsuitable"                  # NW within +/-67.5 of north
    cls, kwh, _ = assess_face(50, 5, 0, p)                                 # flat: any orientation
    assert cls == "medium" and kwh == pytest.approx(50 * 0.6 * 0.2 * 950)
    cls, kwh, _ = assess_face(47.5, 36.87, 180, p)
    assert cls == "good" and kwh == pytest.approx(47.5 * 0.6 * 0.2 * 1030)
    assert specific_yield(30, 90, p) == 900 and assess_face(50, 30, 90, p)[0] == "poor"
    assert specific_yield(30, 135, p) == 1010


# ------------------------------------------------------------------ join
def test_join_id_first_then_spatial():
    lod2 = [box(0, 0, 10, 10), box(20, 0, 30, 10), box(40, 0, 50, 10), box(60, 0, 70, 10)]
    heat = [box(0, 0, 10, 10),          # 0: same footprint, but its ID points to LoD2 #1 -> ID wins
            box(20.5, 0, 30, 10),       # 1: spatial to #1
            box(41, 1, 45, 5), box(45, 5, 49, 9),   # 2,3: two records inside #2 -> aggregated
            box(58, 0, 61, 10),         # 4: overlap 1/3 < 50 %, centre (59.5) outside -> unmatched
            box(100, 0, 110, 10)]       # 5: far away
    m, st = join(lod2, heat, lod2_ids=[None, "A", None, None], heat_ids=["A", None, None, None, None, None])
    assert m[1].rows == [0, 1] and m[1].by_id
    assert m[0].rows == [] and m[3].rows == []
    assert m[2].rows == [2, 3] and m[2].iou == pytest.approx(32 / 100)
    assert st["assigned_id"] == 1 and st["assigned_overlap"] == 3 and st["id_and_spatial_differ"] == 1
    used = [j for x in m for j in x.rows]
    assert len(used) == len(set(used))       # every record used at most once


def test_function_groups():
    assert function_group("31001_1010") == "residential"
    assert function_group("31001_1123") == "mixed_use"
    assert function_group("31001_2463") == "ancillary"
    assert function_group("31001_2112") == "commercial_industrial"
    assert function_group("31001_2723") == "agriculture"
    assert function_group("31001_3021") == "public"
    assert function_group("53001_1800") == "structure"
    assert function_group(None) == "unknown"


# ------------------------------------------------------------------ end to end
def _table(js, binary, ti, name):
    tab = js["extensions"]["EXT_structural_metadata"]["propertyTables"][ti]
    sch = js["extensions"]["EXT_structural_metadata"]["schema"]
    cls = sch["classes"][tab["class"]]["properties"][name]
    prop = tab["properties"].get(name)
    if prop is None:
        return None
    bv = js["bufferViews"][prop["values"]]
    raw = binary[bv["byteOffset"]: bv["byteOffset"] + bv["byteLength"]]
    n = tab["count"]
    if cls["type"] == "BOOLEAN":
        return np.unpackbits(np.frombuffer(raw, np.uint8), bitorder="little")[:n].astype(bool).tolist()
    if cls["type"] == "STRING":
        ob = js["bufferViews"][prop["stringOffsets"]]
        off = np.frombuffer(binary, np.uint32, n + 1, ob["byteOffset"])
        return [raw[off[i]:off[i + 1]].decode() for i in range(n)]
    if cls["type"] == "ENUM":
        vals = sch["enums"][cls["enumType"]]["values"]
        lut = {v["value"]: v["name"] for v in vals}
        return [lut[int(v)] for v in np.frombuffer(raw, np.uint8, n)]
    dt = {"FLOAT32": np.float32, "FLOAT64": np.float64, "UINT32": np.uint32}[cls["componentType"]]
    return np.frombuffer(raw, dt, n).tolist()


def _heat_gpkg(tmp_path):
    """Tiny GeoPackage pair (heat + attributes, same row order) via geopandas, if available."""
    gpd = pytest.importorskip("geopandas")
    geom = [box(X0, Y0, X0 + 10, Y0 + 8)]
    heat = gpd.GeoDataFrame({"height_m": [9.0], "storeys": [3.0], "floor_area_m2": [240.0],
                             "heat_demand_kwh_a": [30000.0], "heat_demand_cal_kwh_a": [24000.0]},
                            geometry=geom, crs="EPSG:25832")
    attrs = gpd.GeoDataFrame({"GEBID": ["123"], "ALKIS_ID": ["DEBWL0000ALKIS1"], "GEBTYP_GEM": ["EFH"],
                              "GEBALTER_T": ["1969_1978"], "OTL": ["Kernstadt"], "STN": ["Teststraße"],
                              "HNR": ["7"], "QH_KWH_A": [23000.0], "ENERGIEF_M": [200.0]},
                             geometry=geom, crs="EPSG:25832")
    hp, ap = tmp_path / "heat.gpkg", tmp_path / "attrs.gpkg"
    heat.to_file(hp, driver="GPKG")
    attrs.to_file(ap, driver="GPKG")
    return hp, ap


def test_lod2_end_to_end(tmp_path, gml_dir):
    hp, ap = _heat_gpkg(tmp_path)
    out = tmp_path / "out"
    rc = cli_main(["lod2", "--gml-dir", str(gml_dir), "--out", str(out), "--heat-gpkg", str(hp),
                   "--buildings-gpkg", str(ap), "--geoid-offset", "48", "--quiet"])
    assert rc == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["counts"]["buildings"] == 2 and s["counts"]["interior_rings"] == 1
    assert s["join"]["assigned_id"] == 1 and s["join"]["id_and_spatial_agree"] == 1
    ts = json.loads((out / "tileset.json").read_text(encoding="utf-8"))
    te = json.loads((out / "tileset_ellipsoid.json").read_text(encoding="utf-8"))
    assert ts["asset"]["version"] == "1.1"
    grp = ts["root"]["children"][0]
    assert grp["extras"]["delivery_tile"] == "LoD2_32_553_5348_2_bw"
    leaf, leaf_e = grp["children"][0], te["root"]["children"][0]["children"][0]
    assert leaf["content"]["uri"] == "tiles/LoD2_32_553_5348_1_BW.glb"
    assert leaf_e["content"]["uri"] == "tiles_flat/LoD2_32_553_5348_1_BW.glb"
    # terrain variant: origin at median ground NHN + offset; flat variant: origin at h = 0
    shift = np.linalg.norm(np.array(leaf["transform"][12:15]) - np.array(leaf_e["transform"][12:15]))
    assert shift == pytest.approx(Z0 + 48.0, abs=1e-3)       # both buildings' ground at 510 m NHN
    # flat variant: every building's lowest point lies on the ellipsoid (= the 2D basemap)
    from pyproj import Transformer
    jf, bf = read_glb((out / leaf_e["content"]["uri"]).read_bytes())
    pf = jf["meshes"][0]["primitives"][0]
    enu = gltf_to_enu(accessor_array(jf, bf, pf["attributes"]["POSITION"]).astype(np.float64))
    fid = accessor_array(jf, bf, pf["attributes"]["_FEATURE_ID_0"]).astype(np.int64)
    m = np.array(leaf_e["transform"]).reshape(4, 4).T
    ecef = enu @ m[:3, :3].T + m[:3, 3]
    h = Transformer.from_crs("EPSG:4978", "EPSG:4979", always_xy=True).transform(*ecef.T)[2]
    assert [float(h[fid == k].min()) for k in (0, 1)] == pytest.approx([0.0, 0.0], abs=0.01)

    js, binary = read_glb((out / leaf["content"]["uri"]).read_bytes())
    prim = js["meshes"][0]["primitives"][0]
    fids = prim["extensions"]["EXT_mesh_features"]["featureIds"]
    assert [(f["label"], f["propertyTable"], f["attribute"]) for f in fids] == [("building", 0, 0), ("roof_surface", 1, 1)]
    assert js["materials"][0]["doubleSided"] is True
    assert js["accessors"][prim["indices"]]["componentType"] == 5123      # uint16 indices
    f0 = accessor_array(js, binary, prim["attributes"]["_FEATURE_ID_0"])
    f1 = accessor_array(js, binary, prim["attributes"]["_FEATURE_ID_1"])
    assert set(np.unique(f0)) == {0.0, 1.0}
    assert _table(js, binary, 0, "building_id") == ["DEBW_B0000TEST1", "DEBW_B0000TEST2"]
    assert _table(js, binary, 0, "alkis_match") == [True, False]
    assert _table(js, binary, 0, "confidence") == ["high", "low"]
    assert _table(js, binary, 0, "heat_demand_cal_kwh_a") == [24000.0, -1.0]
    assert _table(js, binary, 0, "specific_heat_kwh_m2a")[0] == pytest.approx(120.0)   # 24000 / ENERGIEF_M 200
    assert _table(js, binary, 0, "function_group") == ["residential", "ancillary"]
    assert _table(js, binary, 0, "address")[0] == "Teststraße 7, Kernstadt"
    # areas are true metric areas in the local ENU frame: UTM grid areas / k^2 (k = point scale factor)
    from pyproj import Proj, Transformer
    lon, lat = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True).transform(X0 + 5, Y0 + 4)
    fac = Proj("EPSG:25832").get_factors(lon, lat)
    k, conv = fac.meridional_scale, fac.meridian_convergence     # ~0.99964, ~+0.54 deg near Ehingen
    # ... at the object's ellipsoidal height h (~558 m): horizontal lengths scale with s = (1/k)(R + h)/R,
    # vertical extents do not (so sloped roofs do not scale uniformly)
    sc = (1 / k) * (1 + 558.0 / 6.381e6)
    roof = 10 * sc * np.hypot(4 * sc, 3) * 2 - 2 * sc * np.hypot(1 * sc, 0.75)
    assert _table(js, binary, 0, "roof_area_m2")[0] == pytest.approx(roof, abs=6e-3)
    assert _table(js, binary, 0, "footprint_area_m2")[0] == pytest.approx(80.0 * sc**2, abs=6e-3)
    gaps = _table(js, binary, 0, "data_gap")
    assert "no heat-data building joined" in gaps[1] and "PV: screening model v1" in gaps[0]
    st = _table(js, binary, 1, "surface_type")
    bi = _table(js, binary, 1, "building_index")
    pv = _table(js, binary, 1, "pv_class")
    tilt = _table(js, binary, 1, "tilt_deg")
    az = _table(js, binary, 1, "azimuth_deg")
    # house: 2 roof faces + wall group; garage: 1 roof face + wall group
    assert st == ["roof", "roof", "wall_group", "roof", "wall_group"] and bi == [0, 0, 0, 1, 1]
    # azimuths are true (geodetic) azimuths: a grid-south face points to 180 deg + meridian convergence
    assert pv[:2] == ["good", "unsuitable"] and az[0] == pytest.approx(180.0 + conv, abs=0.02)
    assert tilt[0] == pytest.approx(36.87, abs=0.02) and az[1] == pytest.approx(conv, abs=0.02)
    # every vertex of a roof face carries that face's row; walls point to the wall group
    enu = gltf_to_enu(accessor_array(js, binary, prim["attributes"]["POSITION"]).astype(float))
    nrm = gltf_to_enu(accessor_array(js, binary, prim["attributes"]["NORMAL"]).astype(float))
    roof_v = np.isin(f1, [0, 1, 3])
    assert np.all(nrm[roof_v][:, 2] > 0.7)
    # closure and ground surfaces are not rendered by default: house 2 roofs + 2 walls, garage roof + wall
    assert s["counts"]["polygons_rendered"] == 6
    # height: ground at 510 NHN -> in the terrain frame (origin at 510 + 48) the ground is at u = 0
    assert enu[:, 2].min() == pytest.approx(0.0, abs=0.02) and enu[:, 2].max() == pytest.approx(9.0, abs=0.02)


def test_lod2_without_heat_data(tmp_path, gml_dir):
    out = tmp_path / "o2"
    assert cli_main(["lod2", "--gml-dir", str(gml_dir), "--out", str(out), "--keep-closure", "--quiet"]) == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["counts"]["polygons_rendered"] == 7 and s["heat_source"] is None


def test_lod2_warns_when_the_bw_credit_is_used_for_another_state(tmp_path, capsys):
    d = tmp_path / "LoD2_32_553_5348_2_by"
    d.mkdir()
    (d / "LoD2_32_553_5348_1_BY.gml").write_text(citygml(), encoding="utf-8")
    out = tmp_path / "o3"
    assert cli_main(["lod2", "--gml-dir", str(tmp_path), "--out", str(out), "--quiet"]) == 0
    assert "do not look like Baden-Württemberg data" in capsys.readouterr().err
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["attribution"] == ATTRIBUTION_BW and s["lod2_source"] == DEFAULT_LOD2_SOURCE

    # Naming the state's own credit and source silences the warning.
    out2 = tmp_path / "o4"
    assert cli_main(["lod2", "--gml-dir", str(tmp_path), "--out", str(out2), "--quiet",
                     "--attribution", "Datenquelle: Bayerische Vermessungsverwaltung",
                     "--lod2-source", "LDBV LoD2 2026"]) == 0
    assert "do not look like Baden-Württemberg data" not in capsys.readouterr().err
    s2 = json.loads((out2 / "summary.json").read_text(encoding="utf-8"))
    assert s2["lod2_source"] == "LDBV LoD2 2026"


def test_lod2_does_not_warn_for_bw_tiles(tmp_path, capsys, gml_dir):
    assert cli_main(["lod2", "--gml-dir", str(gml_dir), "--out", str(tmp_path / "o5"), "--quiet"]) == 0
    assert "do not look like Baden-Württemberg data" not in capsys.readouterr().err


@pytest.mark.skipif(not os.environ.get("HEATTWIN3D_LOD2_DIR"), reason="set HEATTWIN3D_LOD2_DIR to real AdV LoD2 GML")
def test_real_lod2_file_parses():
    f = sorted(Path(os.environ["HEATTWIN3D_LOD2_DIR"]).rglob("*.gml"))[0]
    blds = list(iter_buildings(f))
    assert blds and all(b.gml_id.startswith("DEBW") for b in blds)
    surfaces = [s for b in blds for s in b.all_surfaces()]
    assert any(s.kind == "roof" for s in surfaces) and any(s.kind == "ground" for s in surfaces)
    tri = [triangulate_polygon(p) for s in surfaces[:500] for p in s.polygons]
    assert sum(t is not None for t in tri) / len(tri) > 0.99
