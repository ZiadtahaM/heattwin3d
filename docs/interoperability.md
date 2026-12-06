# One tileset, four clients

HeatTwin3D writes plain OGC 3D Tiles 1.1 (glTF 2.0 content, `EXT_mesh_features`, `EXT_structural_metadata`).
Nothing in the output depends on the HeatTwin3D viewer. This page shows the **same Ehingen (Donau) LoD2
tileset** in four clients and says what each of them does with the heat-planning metadata.

Tested on 2026-12-06 with the Ehingen build (36 tiles, 11,937 buildings). Both tileset variants pass the
3d-tiles-validator 0.6.1 with 0 errors and 0 warnings.

| Client | Geometry and position | Heat metadata | How |
|---|---|---|---|
| **CesiumJS** (HeatTwin3D viewer) | yes, on basemap.de terrain or flat | styled and readable (all properties) | `viewer/` |
| **Cesium ion** + CesiumJS | yes, on Cesium World Terrain | styled and readable in CesiumJS (see note) | [`examples/cesium-ion/`](https://github.com/reza-geospatial/heattwin3d/tree/main/examples/cesium-ion/), [`tools/ion_package.py`](https://github.com/reza-geospatial/heattwin3d/blob/main/tools/ion_package.py) |
| **Cesium ion Stories** | yes, on Cesium World Terrain | not used: the Stories styling editor did not offer styling for this tileset | ion web app |
| **three.js** (3DTilesRendererJS 0.5.4) | yes | styled and readable | [`examples/threejs-heat/`](https://github.com/reza-geospatial/heattwin3d/tree/main/examples/threejs-heat/) |
| **QGIS 3.34** (tiled scene layer) | yes, 2D map and 3D view | not used (QGIS draws the mesh only) | [`examples/qgis/`](https://github.com/reza-geospatial/heattwin3d/tree/main/examples/qgis/) |

"Styled and readable" means the client colours each building from `specific_heat_kwh_m2a` and shows the
property table row (address, heat demand, construction age, source, match confidence, …) of a clicked building.

## Which tileset to use

| File | Heights | Use with |
|---|---|---|
| `lod2/tileset.json` | NHN + geoid offset, i.e. ellipsoidal heights | a terrain: basemap.de, Cesium World Terrain (ion) |
| `lod2/tileset_ellipsoid.json` | every building's lowest point at h = 0 | no terrain: QGIS without DEM, three.js, flat CesiumJS |

The public Ehingen model is served at
`https://waerme-kaelte-atlas.de/3d/data/ehingen/lod2/tileset.json` and `…/tileset_ellipsoid.json`.
Desktop clients (QGIS) can open these URLs directly. Browser clients on another domain need the
server to send `Access-Control-Allow-Origin` (enabled for public cities in the Wärme-Kälte-Atlas).

## CesiumJS

The HeatTwin3D viewer (`viewer/heattwin3d-viewer.js`) is the reference client: colour modes, feature card,
search, measuring, scenario years, subsurface. Live: https://waerme-kaelte-atlas.de/3d?city=ehingen

## Cesium ion

`tools/ion_package.py` zips the terrain variant for the ion "3D Tiles" upload. The tile content is copied
unchanged; the script adds a tight root bounding region and a min/max summary of the numeric building
properties:

```bash
python tools/ion_package.py data/web3d/ehingen/lod2/tileset.json ehingen_lod2.zip            # whole town, 8.6 MB
python tools/ion_package.py data/web3d/ehingen/lod2/tileset.json centre.zip \
       --lon 9.7235 --lat 48.283 --radius-m 900                                               # part of the town
```

Upload in ion: *Add data* → the zip → *What kind of data is this?* = **3D Tiles**. ion hosts the tiles as
they are. The buildings sit on Cesium World Terrain without any height correction.

[`examples/cesium-ion/index.html`](https://github.com/reza-geospatial/heattwin3d/blob/main/examples/cesium-ion/index.html) loads the asset with
`Cesium3DTileset.fromIonAssetId`, colours it by specific heat demand with a `Cesium3DTileStyle` and shows
the metadata of a clicked building:

```
examples/cesium-ion/index.html?token=<ion access token with read access to the asset>&asset=<asset ID>
```

Note: the styling and picking code of this example was tested by loading the same zip content by URL
(`index.html?url=…`). Loading through `fromIonAssetId` needs an ion access token and was not run in that test.

**Cesium Stories:** the uploaded asset shows in a Story as grey buildings on Cesium World Terrain. The
Stories styling editor (shown only for tilesets with per-feature metadata it recognises) did not appear
for this tileset, also not after adding a 3D Tiles 1.0-style `properties` summary to `tileset.json`.
Heat colours in ion therefore need CesiumJS (the example above), not Stories.

![The Ehingen LoD2 tileset uploaded to Cesium ion and shown in a Cesium Story](img/interop_cesium_ion_story.jpg)

## three.js

[`examples/threejs-heat/index.html`](https://github.com/reza-geospatial/heattwin3d/blob/main/examples/threejs-heat/index.html) uses NASA-AMMOS
3DTilesRendererJS with `GLTFExtensionsPlugin({ metadata: true })`. For every vertex it reads the building
feature ID (`_feature_id_0`), looks up the row in property table 0 (`LoD2Building`) and sets a vertex colour.
A click reads the feature ID of the hit triangle and prints the row. Open it from any static web server:

```
examples/threejs-heat/index.html                                  # public Ehingen model
examples/threejs-heat/index.html?tileset=<url to tileset_ellipsoid.json>&lon=..&lat=..
```

![Ehingen in three.js, coloured from EXT_structural_metadata, with the metadata of a clicked building](img/interop_threejs.jpg)

## QGIS

QGIS 3.34 and later open 3D Tiles as a *tiled scene* layer (Data Source Manager → *Scene* → *Cesium 3D Tiles*,
paste the `tileset.json` URL or pick the local file). The layer has CRS EPSG:4979 and draws in the 2D map
and in a 3D map view. QGIS does not use `EXT_structural_metadata` for styling or identify; the buildings
are drawn with the neutral glTF material.

[`examples/qgis/render_qgis.py`](https://github.com/reza-geospatial/heattwin3d/blob/main/examples/qgis/render_qgis.py) renders both views without a GUI
(used for the pictures below, QGIS 3.34.4 on Ubuntu 24.04):

```bash
QT_QPA_PLATFORM=offscreen python3 examples/qgis/render_qgis.py 2d lod2/tileset_ellipsoid.json qgis_2d.png
xvfb-run -a python3 examples/qgis/render_qgis.py 3d lod2/tileset_ellipsoid.json qgis_3d.png
```

![QGIS 3.34, 2D map view of the tileset](img/interop_qgis_2d.jpg)
![QGIS 3.34, 3D map view of the tileset](img/interop_qgis_3d.jpg)

QGIS also opened the heat-planning layers (`heat3d/network`, `probes`, `sources`, `subsurface`) as valid
tiled scene layers.

## Limits found in this test

- QGIS 3.34: no metadata styling for tiled scenes; implicit tiling is not supported (relevant for milestone
  M3: an explicit tileset will be kept as a fallback).
- Cesium Stories: no metadata styling for this tileset (see above).
- 3DTilesRendererJS logs that 3D Tiles 1.1 support is limited; the extensions used here worked.
