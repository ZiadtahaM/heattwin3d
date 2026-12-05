# HeatTwin3D tiles in three.js

[`index.html`](index.html) loads a HeatTwin3D LoD2 tileset with
[3DTilesRendererJS](https://github.com/NASA-AMMOS/3DTilesRendererJS) 0.5.4 and three.js 0.187 (both from
jsDelivr, no build step), colours every building by `specific_heat_kwh_m2a` from `EXT_structural_metadata`
and shows the property table row of a clicked building.

```
index.html                                         # public Ehingen model (tileset_ellipsoid.json)
index.html?tileset=<url>&lon=<deg>&lat=<deg>       # another HeatTwin3D LoD2 tileset, view centre
```

Serve the folder with any static server (`python3 -m http.server`). The tileset must come from the same
origin or from a server that sends `Access-Control-Allow-Origin`. Use the `tileset_ellipsoid.json`
variant: every building stands on the plane h = 0, so no terrain is needed.

How the colours are made: `GLTFExtensionsPlugin({ metadata: true })` attaches `meshFeatures` and
`structuralMetadata` to each tile mesh. The vertex attribute `_feature_id_0` holds the building index;
`structuralMetadata.getPropertyTableData(0, id)` returns that building's row (class `LoD2Building`).

![three.js view of Ehingen](../../docs/img/interop_threejs.jpg)
