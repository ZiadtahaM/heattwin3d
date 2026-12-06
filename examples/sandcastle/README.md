# HeatTwin3D in Cesium Sandcastle

[`heattwin3d_ehingen.js`](heattwin3d_ehingen.js) is a self-contained Sandcastle example. Paste it into
<https://sandcastle.cesium.com> (Javascript tab) and press **Run**. It needs no ion asset and no API key:
it streams the public Ehingen (Donau) LoD2 tileset from waerme-kaelte-atlas.de onto Cesium World Terrain
(Sandcastle's default token).

What it shows:

- **Metadata styling** with `Cesium3DTileStyle` on `EXT_structural_metadata`: specific heat demand,
  construction age, heat-data match confidence, and PV potential per roof face.
- **Two feature-ID sets** in one tileset: `tileset.featureIdLabel` switches styling and picking between
  whole buildings (`building`) and single roof faces (`roof_surface`).
- **Time:** a year slider (2025–2045) restyles the illustrative heat-supply scenario (`heat_path`,
  `connect_year`).
- **Picking:** a click highlights the feature and lists its metadata, including the audit fields
  `confidence`, `data_gap` and `source`.
- **Error handling:** terrain and tileset failures are reported in the panel instead of breaking the scene.

Tested in a Sandcastle-like page with CesiumJS 1.147 and the local Ehingen tiles (all five colour modes
and picking). The live tiles need `Access-Control-Allow-Origin` on the data server to load in Sandcastle.
