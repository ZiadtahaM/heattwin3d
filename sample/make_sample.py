import json, random
from pyproj import Transformer
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from lxml import etree

OUT = str(__import__("pathlib").Path(__file__).resolve().parent) + "/"
cx, cy = Transformer.from_crs("EPSG:4326", "EPSG:25832", always_xy=True).transform(9.727, 48.283)
cx, cy = round(cx), round(cy)

def P(pts, holes=()):
    f = lambda r: [(cx + x, cy + y) for x, y in r]
    return Polygon(f(pts), [f(h) for h in holes])

zones = [
 dict(id="GML_ZONE_1", poly=P([(-200,-150),(-20,-150),(-20,20),(-200,20)], [[(-130,-80),(-90,-80),(-90,-40),(-130,-40)]]),
      art="1000", bes="1200", name="WA 1", GRZ=0.4, GFZ=1.2, Z=3),
 dict(id="GML_ZONE_2", poly=P([(-20,-150),(200,-150),(200,-30),(100,-30),(100,20),(-20,20)]),
      art="2000", bes="1500", name="MI 1", GRZ=0.6, GFZ=1.8, Zmax=4, h=14),
 dict(id="GML_ZONE_3", poly=P([(-200,20),(60,20),(60,150),(-200,150)]),
      art="1000", bes="1200", name="WA 2 (GFZ fehlt)", GRZ=0.4, Z=2),
 dict(id="GML_ZONE_4", poly=P([(60,20),(100,20),(100,-30),(200,-30),(200,150),(60,150)]),
      art="1000", bes="1100", name="WR 1", GRZ=0.3, GFZ=0.6, Z=2),
]

# ---------- buildings ----------
rng = random.Random(42)
bld = []  # (poly, zone-for-fill)
def ok(p, zone_poly=None):
    if zone_poly is not None and not zone_poly.buffer(0.01).contains(p): return False
    return all(not p.buffer(3).intersects(q) for q in bld)
stra = box(cx-28, cy-100, cx-12, cy-88); bld.append(stra)   # straddles Z1/Z2 border x=-20
fill = {"GML_ZONE_1": 11, "GML_ZONE_2": 8, "GML_ZONE_3": 3, "GML_ZONE_4": 9}
for z in zones:
    minx, miny, maxx, maxy = z["poly"].bounds; n = 0; tries = 0
    while n < fill[z["id"]] and tries < 5000:
        tries += 1
        w, d = rng.uniform(9, 18), rng.uniform(8, 14)
        x, y = rng.uniform(minx, maxx-w), rng.uniform(miny, maxy-d)
        p = box(x, y, x+w, y+d)
        if ok(p, z["poly"].buffer(-2)): bld.append(p); n += 1
roofs = ["Satteldach", "Flachdach", "Walmdach", "Pultdach"]
feats = []
for i, p in enumerate(bld, 1):
    p = Polygon([(round(x,2), round(y,2)) for x, y in p.exterior.coords])
    feats.append({"type": "Feature", "properties": {"building_id": f"SYN_{i:03d}",
        "height_m": round(rng.uniform(6, 16), 1), "roof_type": rng.choice(roofs), "source": "SYNTHETIC"},
        "geometry": {"type": "Polygon", "coordinates": [[list(c) for c in p.exterior.coords]]}})
    bld[i-1] = p
fc = {"type": "FeatureCollection", "name": "ehingen_synthetic_buildings",
      "description": "SYNTHETIC invented test data, not real buildings. Fictional footprints near Ehingen (Donau), EPSG:25832.",
      "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25832"}}, "features": feats}
json.dump(fc, open(OUT+"ehingen_synthetic_buildings.geojson", "w"), indent=1, ensure_ascii=False)

# ---------- GML ----------
def pos(ring): return " ".join(f"{x:.2f} {y:.2f}" for x, y in ring.coords)
def poly_xml(p, gid):
    s = f'<gml:Polygon gml:id="{gid}" srsName="EPSG:25832" srsDimension="2"><gml:exterior><gml:LinearRing><gml:posList srsDimension="2">{pos(p.exterior)}</gml:posList></gml:LinearRing></gml:exterior>'
    for r in p.interiors:
        s += f'<gml:interior><gml:LinearRing><gml:posList srsDimension="2">{pos(r)}</gml:posList></gml:LinearRing></gml:interior>'
    return s + "</gml:Polygon>"
def ms(p, gid):
    return f'<gml:MultiSurface gml:id="{gid}" srsName="EPSG:25832" srsDimension="2"><gml:surfaceMember>{poly_xml(p, gid+"_P")}</gml:surfaceMember></gml:MultiSurface>'

geltung = unary_union([z["poly"] for z in zones]).convex_hull
x = ['<?xml version="1.0" encoding="UTF-8"?>',
 '<xplan:XPlanAuszug xmlns:xplan="http://www.xplanung.de/xplangml/5/4" xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:xlink="http://www.w3.org/1999/xlink" gml:id="GML_AUSZUG_1">',
 '<!-- SYNTHETIC TEST DATA: invented, not a real plan. Code values (art/besondere Art der baulichen Nutzung, hoehenBezug, bezugspunkt) are illustrative. -->',
 f'<gml:boundedBy><gml:Envelope srsName="EPSG:25832"><gml:lowerCorner>{cx-200} {cy-150}</gml:lowerCorner><gml:upperCorner>{cx+200} {cy+150}</gml:upperCorner></gml:Envelope></gml:boundedBy>',
 '<gml:featureMember><xplan:BP_Plan gml:id="GML_PLAN_1">',
 '<xplan:name>SYNTHETIC – Beispielplan Ehingen</xplan:name>',
 '<xplan:beschreibung>SYNTHETIC: invented test data for software testing. Not a real Bebauungsplan; location is fictional near Ehingen (Donau).</xplan:beschreibung>',
 f'<xplan:raeumlicherGeltungsbereich>{ms(geltung, "GML_GELTUNG_1")}</xplan:raeumlicherGeltungsbereich>',
 '<xplan:bereich xlink:href="#GML_BEREICH_1"/>',
 '</xplan:BP_Plan></gml:featureMember>',
 '<gml:featureMember><xplan:BP_Bereich gml:id="GML_BEREICH_1"><xplan:nummer>0</xplan:nummer><xplan:name>SYNTHETIC Bereich</xplan:name><xplan:gehoertZuPlan xlink:href="#GML_PLAN_1"/></xplan:BP_Bereich></gml:featureMember>']
for z in zones:
    s = f'<gml:featureMember><xplan:BP_BaugebietsTeilFlaeche gml:id="{z["id"]}">'
    s += f'<xplan:gehoertZuBereich xlink:href="#GML_BEREICH_1"/><xplan:position>{ms(z["poly"], z["id"]+"_G")}</xplan:position>'
    s += f'<xplan:allgemeineArtDerBaulNutzung>{z["art"]}</xplan:allgemeineArtDerBaulNutzung><xplan:besondereArtDerBaulNutzung>{z["bes"]}</xplan:besondereArtDerBaulNutzung>'
    s += f'<xplan:GRZ>{z["GRZ"]}</xplan:GRZ>'
    if "GFZ" in z: s += f'<xplan:GFZ>{z["GFZ"]}</xplan:GFZ>'
    if "Z" in z: s += f'<xplan:Z>{z["Z"]}</xplan:Z>'
    if "Zmax" in z: s += f'<xplan:Zmax>{z["Zmax"]}</xplan:Zmax>'
    if "h" in z: s += f'<xplan:hoehenangabe><xplan:XP_Hoehenangabe><xplan:hoehenBezug>1000</xplan:hoehenBezug><xplan:bezugspunkt>2000</xplan:bezugspunkt><xplan:h uom="urn:adv:uom:m">{z["h"]}</xplan:h></xplan:XP_Hoehenangabe></xplan:hoehenangabe>'
    x.append(s + '</xplan:BP_BaugebietsTeilFlaeche></gml:featureMember>')
x.append('</xplan:XPlanAuszug>')
open(OUT+"ehingen_synthetic_bplan.gml", "w", encoding="utf-8").write("\n".join(x))

# ---------- verify ----------
ns = {"xplan": "http://www.xplanung.de/xplangml/5/4", "gml": "http://www.opengis.net/gml/3.2"}
t = etree.parse(OUT+"ehingen_synthetic_bplan.gml")
def ring(e): return [tuple(map(float, v)) for v in zip(*[iter(e.text.split())]*2)]
zs = []
for f in t.iterfind(".//xplan:BP_BaugebietsTeilFlaeche", ns):
    pg = f.find(".//gml:Polygon", ns)
    ext = ring(pg.find("gml:exterior//gml:posList", ns))
    ints = [ring(e) for e in pg.iterfind("gml:interior//gml:posList", ns)]
    g = lambda n: (f.findtext(f"xplan:{n}", namespaces=ns) or "-")
    zs.append((f.get("{http://www.opengis.net/gml/3.2}id"), Polygon(ext, ints), g("GRZ"), g("GFZ"), g("Z")))
fb = json.load(open(OUT+"ehingen_synthetic_buildings.geojson"))
bs = [Polygon(f["geometry"]["coordinates"][0]) for f in fb["features"]]
assert all(z[1].is_valid for z in zs) and all(b.is_valid for b in bs)
for i, a in enumerate(zs):
    for b in zs[i+1:]: assert a[1].intersection(b[1]).area < 1e-6, (a[0], b[0])
for i, a in enumerate(bs):
    for b in bs[i+1:]: assert a.intersection(b).area < 1e-6
print(f"origin EPSG:25832 {cx} {cy}; buildings: {len(bs)}")
print("zone id      area_m2  GRZ  GFZ  Z  n_bld")
for i, p, grz, gfz, z in zs:
    print(f"{i:11s} {p.area:8.0f}  {grz:4s} {gfz:4s} {z:2s}  {sum(b.intersects(p) for b in bs)}")
