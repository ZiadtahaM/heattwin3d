# Changelog

## v0.2.0 – 2026-12

First public release.

- **LoD2 → 3D Tiles 1.1:** AdV LoD2 CityGML to OGC 3D Tiles 1.1 with `EXT_mesh_features` and
  `EXT_structural_metadata`; two feature-ID sets (building, roof face); heat demand joined by cadastral ID;
  PV screening per roof face.
- **Auditable 3D Tiles profile (draft):** every feature carries `source`, `confidence` and `data_gap`;
  assumptions live in parameter files and are labelled in the viewer.
- **3D heat planning (`xplan3d heat3d`):** water protection zones as underground volumes, borehole fields per
  cadastral parcel (VDI 4640 spacing), heat-network scenario 2025–2045 with a CO₂ path, reported waste heat as
  sources, development-plan envelopes on terrain with a check of the geothermal rule against the official zones.
- **Attribute enrichment:** add properties to existing 3D Tiles content without re-tiling.
- **CesiumJS viewer v2:** bilingual interface (German / English), layers grouped by topic with legends, info
  cards with key figures and provenance, timeline with playback, underground view, guided tour, mobile layout.
- **Quality:** 0 errors / 0 warnings in the Khronos glTF-Validator and the 3d-tiles-validator; 34 tests; CI.
