# Changelog

## Unreleased

## v0.3.3 – 2026-12-06

- **Cesium Sandcastle example:** new `examples/sandcastle/` with a self-contained Sandcastle that streams the
  public Ehingen (Donau) LoD2 tileset and styles it by `EXT_structural_metadata` (specific heat demand,
  construction age, match confidence, PV per roof face), switches between the `building` and `roof_surface`
  feature-ID sets, restyles the heat-supply scenario with a year slider (2025–2045), lists the metadata of a
  picked feature and reports terrain or tileset errors in its panel.

## v0.3.2 – 2026-12-06

- Same code as v0.3.1 with the correct version number: the v0.3.1 tag was set on the commit before the
  version bump, so its packages and the Zenodo v0.3.1 archive report 0.3.0 inside and v0.3.1 was not
  published to PyPI. Use v0.3.2.
- **DOI:** archived on Zenodo, concept DOI for all versions
  [10.5281/zenodo.24880310](https://doi.org/10.5281/zenodo.24880310) (README badge, `CITATION.cff`).

## v0.3.1 – 2026-12-06

- **Open project infrastructure:** documentation site (MkDocs, GitHub Pages) with a tutorial "a 3D city model
  for your municipality" (tested on real LoD2 data), `CITATION.cff` and `.zenodo.json` for a DOI per release,
  code of conduct, issue templates (bug, idea, data from another municipality) and a pull-request checklist.
- **Interoperability:** the Ehingen LoD2 tileset was opened in Cesium ion (uploaded unchanged, on Cesium
  World Terrain), three.js (3DTilesRendererJS) and QGIS 3.34 (2D and 3D). New `examples/threejs-heat/`
  (colours and feature card from `EXT_structural_metadata`), `examples/cesium-ion/` (ion asset styled by
  heat demand in CesiumJS), `examples/qgis/` (tiled scene layer, headless render script) and
  `tools/ion_package.py` (zip for the ion "3D Tiles" upload with a tight bounding region). Results and
  limits (QGIS and Cesium Stories do not style by the metadata): `docs/interoperability.md`.
- **Buildings stand on their footprints:** the viewer starts with the basemap.de terrain (BKG, CC BY 4.0) and
  falls back to the flat model if the service does not answer. The flat model (`tileset_ellipsoid.json`, new
  `tiles_flat/`) now sets every building with its own ground onto the map plane, instead of lowering each 1 km
  tile by its median ground, which let buildings on slopes float or sink and look shifted from the side. The
  heat layers (network, probes, protection zones, sources) follow the same rule.
- **Feature card:** values are left-aligned.
- **Borehole layer is labelled as a potential:** the probes are computed for every heated building outside the
  network scenario, not existing boreholes. They are drawn thinner (0.25 m instead of 0.6 m) and, by default, only
  within 150 m of the selection or the view centre (switch in the layer list). Probe fields carry `lon` / `lat`.
- **Viewer tools:** address search, measure (distance, area, height difference), height profile, share this view
  (link restores camera, colour mode, year, layers, underground view, terrain), image export (PNG with title,
  legend and data credits) and print / PDF.
- **Sun & shadows:** any day of the year with local time (CET/CEST), sunrise and sunset.
- **New commands:** `heattwin3d search-index` (address index for the viewer) and `heattwin3d footprints`
  (building footprints with heat attributes as GeoJSON, read back from the LoD2 tiles).
- **Example:** heat data draped onto Google Photorealistic 3D Tiles (`examples/photorealistic-heat/`).

## v0.3.0 – 2026-12

- **Renamed from XPlan3D to HeatTwin3D.** The project started as an XPlanung → 3D Tiles converter and grew into a
  full 3D heat-planning twin; the new name says what it is. Python package, command and viewer are now
  `heattwin3d` (`pip install heattwin3d`, `heattwin3d --help`, `viewer/heattwin3d-viewer.js`,
  `mountHeatTwin3D()`); metadata class names and environment variables use the `heattwin3d` / `HEATTWIN3D` prefix.
  The old `xplan3d` package on PyPI stays at v0.2.0 and is no longer updated.
- **Viewer:** English translations of the remaining data texts (supply verdict, levelised cost of heat).

## v0.2.0 – 2026-12

First public release (published on PyPI as `xplan3d`).

- **LoD2 → 3D Tiles 1.1:** AdV LoD2 CityGML to OGC 3D Tiles 1.1 with `EXT_mesh_features` and
  `EXT_structural_metadata`; two feature-ID sets (building, roof face); heat demand joined by cadastral ID;
  PV screening per roof face.
- **Auditable 3D Tiles profile (draft):** every feature carries `source`, `confidence` and `data_gap`;
  assumptions live in parameter files and are labelled in the viewer.
- **3D heat planning (`heattwin3d heat3d`):** water protection zones as underground volumes, borehole fields per
  cadastral parcel (VDI 4640 spacing), heat-network scenario 2025–2045 with a CO₂ path, reported waste heat as
  sources, development-plan envelopes on terrain with a check of the geothermal rule against the official zones.
- **Attribute enrichment:** add properties to existing 3D Tiles content without re-tiling.
- **CesiumJS viewer v2:** bilingual interface (German / English), layers grouped by topic with legends, info
  cards with key figures and provenance, timeline with playback, underground view, guided tour, mobile layout.
- **Quality:** 0 errors / 0 warnings in the Khronos glTF-Validator and the 3d-tiles-validator; 34 tests; CI.
