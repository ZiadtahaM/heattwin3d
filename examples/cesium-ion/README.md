# HeatTwin3D tiles on Cesium ion

1. Package the terrain variant of a LoD2 tileset (heights NHN + geoid offset, fits Cesium World Terrain):

   ```bash
   python tools/ion_package.py <lod2>/tileset.json ehingen_lod2.zip
   ```

   Optional `--lon --lat --radius-m` keep only the tiles near a point. The tile content is not changed.

2. In [Cesium ion](https://ion.cesium.com): *Add data* → choose the zip → *What kind of data is this?* =
   **3D Tiles** → *Upload*. Add the data attribution (LGL BW and Wärmeatlas BW, dl-de/by-2-0) to the asset.

3. Create an access token in ion (*Access Tokens*) that can read this asset, then open

   ```
   index.html?token=<token>&asset=<asset ID>
   ```

   CesiumJS 1.147 loads the asset with `Cesium3DTileset.fromIonAssetId`, puts it on Cesium World Terrain,
   colours the buildings by specific heat demand (`Cesium3DTileStyle` on `${specific_heat_kwh_m2a}`) and
   shows the metadata of a clicked building. `index.html?url=<tileset.json>` loads a tileset without ion.

Cesium Stories show the uploaded buildings, but its styling editor did not appear for this tileset, so
Stories show them grey. See [docs/interoperability.md](../../docs/interoperability.md).
