# HeatTwin3D tiles in QGIS

QGIS 3.34 and later load OGC 3D Tiles as a *tiled scene* layer.

**In the QGIS window:** Layer → Data Source Manager → *Scene* → provider *Cesium 3D Tiles* → paste
`https://waerme-kaelte-atlas.de/3d/data/ehingen/lod2/tileset_ellipsoid.json` (or choose a local
`tileset.json`) → *Add*. Open *View → 3D Map Views → New 3D Map View* for the 3D view.

**From the Python console:**

```python
lyr = QgsTiledSceneLayer("url=https://waerme-kaelte-atlas.de/3d/data/ehingen/lod2/tileset_ellipsoid.json",
                         "Ehingen LoD2", "cesiumtiles")
QgsProject.instance().addMapLayer(lyr)
```

**Without a GUI:** [`render_qgis.py`](render_qgis.py) writes a 2D map and a 3D view to PNG (see the
docstring). Use `tileset_ellipsoid.json` (all buildings at h = 0) when no terrain layer is loaded.

QGIS draws the geometry only. The heat-planning metadata (`EXT_structural_metadata`) is used by CesiumJS
and by the three.js example, not by QGIS. See [docs/interoperability.md](../../docs/interoperability.md).
