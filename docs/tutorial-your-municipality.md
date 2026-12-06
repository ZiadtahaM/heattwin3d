# Tutorial: a 3D city model for your municipality

This tutorial takes the official LoD2 buildings of a German municipality and turns them into OGC 3D Tiles 1.1
with heat-planning metadata, then opens them in the HeatTwin3D viewer. You need about 15 minutes, Python 3.10
or newer and a web browser. No Cesium ion account and no API key are needed.

What you get without your own heat data: every building with its official ID, function, height, address,
roof faces with a PV screening, and an empty but ready slot for heat demand. Step 6 adds heat demand when your
municipality has it.

Tested on 2026-12-06 with one LoD2 tile of Ehingen (Donau): 1,437 buildings, 4.8 s, 757 addresses in the
search index.

## 1. Install

```bash
git clone https://github.com/reza-geospatial/heattwin3d.git
cd heattwin3d
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
heattwin3d --version
```

The clone is needed for the viewer files (`viewer/`); the Python package alone (`pip install heattwin3d`)
contains the converter only.

## 2. Download the LoD2 buildings

All German states publish the AdV LoD2 building model as CityGML (`*.gml`), mostly as open data. Download the
tiles that cover your municipality and put them into one folder, for example `data/gml/`. Sub-folders are fine.

| State | Where | Licence (check the portal) |
|---|---|---|
| Baden-Württemberg | [LGL, 3D-Gebäudemodelle LoD2](https://www.lgl-bw.de/Produkte/3D-Produkte/3D-Gebaeudemodelle/LoD2/index.html), Open-Data-Portal opengeodata.lgl-bw.de | dl-de/by-2-0 |
| Nordrhein-Westfalen | [opengeodata.nrw.de/produkte/geobasis/3dg/](https://www.opengeodata.nrw.de/produkte/geobasis/3dg/) | dl-de/zero-2-0 |
| Bayern | [geodaten.bayern.de, Open Data LoD2](https://geodaten.bayern.de/opengeodata/OpenDataDetail.html?pn=lod2) | CC BY 4.0 |
| Niedersachsen | [opengeodata.lgln.niedersachsen.de](https://opengeodata.lgln.niedersachsen.de) | see portal |
| other states | the state survey office (Landesvermessung) or the federal product LoD2-DE from the BKG | see portal |

Only the Baden-Württemberg data has been tested so far. If you try another state, please report the result
with the issue template *Data from another municipality or federal state*; it helps a lot.

## 3. Find the height offset for your area

LoD2 heights are normal heights (NHN, DHHN2016). 3D globes such as CesiumJS use ellipsoidal heights. The
difference is the quasigeoid height of your area, about 36 to 50 m in Germany. Look it up for a point in your
municipality with the BKG web application
[Computation of quasigeoid heights with GCG2016](http://gibs.bkg.bund.de/geoid/gscomp.php?p=g) and round it
to one decimal. For Ehingen (Donau) it is about 48 m.

The value only matters for the `tileset.json` variant that is placed on a terrain. The flat variant
`tileset_ellipsoid.json` sets every building on the map plane and does not use it.

## 4. Convert

```bash
heattwin3d lod2 --gml-dir data/gml --out out/lod2 \
    --city "Musterstadt" \
    --geoid-offset 48.0 \
    --attribution "Datenquelle: <Landesamt>, <Lizenz>" \
    --lod2-source "<Landesamt> LoD2 <Jahr>, <Lizenz>"
heattwin3d search-index --lod2 out/lod2
```

`--attribution` and `--lod2-source` default to the Baden-Württemberg credit (LGL, dl-de/by-2-0). For data
from another state, set them to the credit and licence your portal asks for.

The command prints the number of buildings and tiles and checks that every vertex lies inside its tile's
bounding volume. The output folder:

```
out/lod2/
  tileset.json            heights NHN + geoid offset, for use with a terrain
  tileset_ellipsoid.json  flat variant: every building on the plane h = 0, for use without terrain
  tiles/  tiles_flat/     one GLB per LoD2 tile (EXT_mesh_features + EXT_structural_metadata)
  summary.json            counts, parameters, assumptions, PV totals
  search_index.json       addresses for the viewer search
```

## 5. Look at it

```bash
mkdir -p out/viewer && cp viewer/* out/viewer/
cd out && python3 -m http.server 8000
```

Open <http://localhost:8000/viewer/index.html?layers=lod2,noheat3d&colorBy=lod2_pv>. Without heat data the
heat colour modes show every building grey (*no heat data*); *PV per roof face* and *Function* work right away
(*Construction age* needs the building register, `--buildings-gpkg`). Click a building for its card with source and
confidence.

![Result of this tutorial: one LoD2 tile in the viewer, coloured by PV suitability per roof face](img/tutorial_pv.jpg)

Check the tiles with the official validator (Node.js needed):

```bash
npx 3d-tiles-validator --tilesetFile out/lod2/tileset.json
```

The same tiles also open in QGIS, three.js and Cesium ion: see [Interoperability](interoperability.md).

## 6. Add heat demand (optional)

If your municipality has building-level heat demand (for example from the heat-planning model or the
Wärmeatlas Baden-Württemberg), pass it as a GeoPackage in EPSG:25832 with one polygon per building and the
columns `heat_demand_cal_kwh_a`, `heat_demand_kwh_a` and `floor_area_m2`:

```bash
heattwin3d lod2 --gml-dir data/gml --out out/lod2 --city "Musterstadt" --geoid-offset 48.0 \
    --heat-gpkg data/heat_demand.gpkg --heat-source "<Quelle>, <Lizenz>"
```

Each heat record is joined to a LoD2 building first by the ALKIS ID and otherwise by footprint overlap. The
match quality is stored per building (`confidence`, `match_iou`, `data_gap`) and summarised in
`summary.json → join`. Building-level heat data is often not open; keep it out of public folders unless its
licence allows publishing.

## 7. Go further

- `heattwin3d heat3d` adds the subsurface (water protection zones, borehole fields per parcel), a heat-network
  scenario 2025–2045 and heat sources. See section 10b of the README for its inputs.
- `heattwin3d footprints` writes the footprints with heat attributes as GeoJSON, for draping onto Google
  Photorealistic 3D Tiles (`examples/photorealistic-heat/`).
- `python tools/ion_package.py out/lod2/tileset.json town.zip` packages the model for Cesium ion.

Questions and results: [GitHub issues](https://github.com/reza-geospatial/heattwin3d/issues).
