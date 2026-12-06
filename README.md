# HeatTwin3D – an open 3D heat-planning twin on OGC 3D Tiles

[![tests](https://github.com/reza-geospatial/heattwin3d/actions/workflows/tests.yml/badge.svg)](https://github.com/reza-geospatial/heattwin3d/actions/workflows/tests.yml)
[![docs](https://github.com/reza-geospatial/heattwin3d/actions/workflows/pages.yml/badge.svg)](https://reza-geospatial.github.io/heattwin3d/)
[![PyPI](https://img.shields.io/pypi/v/heattwin3d)](https://pypi.org/project/heattwin3d/)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24880310.svg)](https://doi.org/10.5281/zenodo.24880310)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**Open-source toolkit that turns official German planning and cadastral data – XPlanung development plans, AdV LoD2
CityGML buildings, ALKIS parcels, water protection zones and the municipal heat-planning model – into auditable
OGC 3D Tiles 1.1 for CesiumJS. Every feature says where its numbers come from, how certain they are and which
assumptions were made.**

Status: **prototype v0.3.0** · Licence: **Apache-2.0** · Pilot: **Ehingen (Donau), Baden-Württemberg, real open data** ·
Output: 3D Tiles 1.1 (glTF 2.0 + `EXT_mesh_features` + `EXT_structural_metadata`), 0 errors / 0 warnings in the
Khronos glTF-Validator and the 3d-tiles-validator · Viewer: one CesiumJS ES module, no ion token needed ·
Also tested in Cesium ion, three.js and QGIS ([interoperability](docs/interoperability.md))

*Formerly published as `xplan3d` (v0.2.0). Renamed in v0.3.0 because the project grew from XPlanung development plans into full 3D heat planning; XPlanung remains one of its inputs.*

**▶ Live demo:** [waerme-kaelte-atlas.de/3d?city=ehingen&lang=en](https://waerme-kaelte-atlas.de/3d?city=ehingen&lang=en) ·
**Docs & tutorial:** [reza-geospatial.github.io/heattwin3d](https://reza-geospatial.github.io/heattwin3d/) ·
**Video (91 s):** [YouTube link] · **Changelog:** [CHANGELOG.md](CHANGELOG.md)

| | |
|---|---|
| ![Underground view](docs/img/underground.png) | ![Heat transition 2040](docs/img/heat_transition_2040.png) |
| **Below the city:** Erdwärmesonden placed per cadastral parcel (real position and depth), heat-network trenches, water protection zone volume | **Heat transition 2025–2045:** network build-out by year, buildings coloured by supply path, KPIs next to the city's CO₂ path |
| ![Probe fields on parcels](docs/img/probe_fields_parcels.png) | ![Heat sources](docs/img/heat_sources_2030.png) |
| **Info card:** borehole length, probes that fit on the parcel (VDI 4640 spacing), protection zone, provenance | **Heat sources:** reported industrial waste heat (BfEE) and the feeder into the first network area |
| ![LoD2 PV](docs/img/lod2_pv_roofs.png) | ![B-Plan envelopes](docs/img/lod2_bplan_envelopes.png) |
| **LoD2 city model:** per-roof-face PV screening, sun and shadow | **Planning law in 3D:** B-Plan height envelopes over the LoD2 buildings |

*Screenshots of viewer v2 (English interface) from the automated test runs – offline, so without basemap and terrain; the live demo and the video show the OpenStreetMap basemap.*

### Deliverables in this repository

| | What | Command | Docs |
|---|---|---|---|
| **D0** | XPlanGML (XPlanung 5.x) → regulatory envelopes with headroom and provenance | `heattwin3d build` | sections 3–8 |
| **D1** | AdV LoD2 CityGML → 3D Tiles 1.1 with heat demand, PV per roof face, two feature-ID sets | `heattwin3d lod2` | section 10 |
| **D2** | "Auditable 3D Tiles" metadata profile: `source` / `confidence` / `data_gap` on every feature, published schemas | `heattwin3d schema` | section 5, [`schema/`](schema/) |
| **D3** | 3D heat planning: subsurface (protection zones, borehole fields per parcel), network scenario 2025–2045, heat sources, attribute enrichment of existing tilesets, B-Plan on terrain | `heattwin3d heat3d` | section 10b |
| **Viewer** | CesiumJS module: layers, colour modes, year slider, underground view, "Why?" panels (DE/EN) | [`viewer/`](viewer/) | section 7 |
| **Interop** | The same tileset in Cesium ion, three.js and QGIS; heat metadata read in three.js and CesiumJS; a Cesium Sandcastle | `tools/ion_package.py`, [`examples/`](examples/) | [docs/interoperability.md](docs/interoperability.md) |

```bash
pip install heattwin3d                       # from PyPI
pip install -e .[test] && pytest -q          # 35 tests, synthetic data
python3 -m heattwin3d --help
```

**Your municipality:** [step-by-step tutorial](docs/tutorial-your-municipality.md) from official LoD2 CityGML to a
3D view in about 15 minutes. **Contributing:** [CONTRIBUTING.md](CONTRIBUTING.md), issues labelled
[good first issue](https://github.com/reza-geospatial/heattwin3d/issues?q=is%3Aopen+label%3A%22good+first+issue%22).
**Citing:** [CITATION.cff](CITATION.cff), DOI [10.5281/zenodo.24880310](https://doi.org/10.5281/zenodo.24880310) (all versions).

> **Data notice.** The sample data in `sample/` is **synthetic** test data placed near Ehingen (Donau) for software
> testing only. The Ehingen pilot figures in sections 9–10b were produced from real open data (LGL, LUBW, BfEE,
> Wärmeatlas BW); those data sets are not redistributed here – the commands show how to rebuild them.

---

## 1. Problem

German municipalities have to produce a municipal heat plan (Wärmeplanung) under the Wärmeplanungsgesetz (WPG).
One of the questions behind it is where new floor area, and so new heat demand, can still be added under existing
planning law. The answer sits in the Bebauungspläne: GRZ, GFZ, number of storeys, height limits and building lines.
These plans are increasingly available as XPlanGML, because the IT-Planungsrat has made XPlanung the binding
exchange standard for land-use plans in German public administration. Today, though, they are almost always viewed
as 2D drawings or PDFs. As a result:

- the **3D meaning** of the regulations (the volume a plan permits) is invisible to planners, citizens and councils;
- comparing what is **permitted with what exists** ("headroom") is done by hand in spreadsheets, if at all;
- derived numbers lose their **provenance**. Nobody can see which values came from the plan, which were defaulted,
  and under which legal basis.

## 2. What is novel

1. **Regulatory envelopes as 3D Tiles.** Each `BP_BaugebietsTeilFlaeche` is extruded to its maximum permitted height
   `min(Hmax, Z × storey height)`, clipped to the Baugrenze / überbaubare Grundstücksfläche if present, and streamed
   as standard OGC 3D Tiles 1.1, so it works in CesiumJS and other 3D Tiles clients.
2. **"Auditable 3D Tiles" metadata profile.** Every feature carries `source` (file + `gml:id`), `legal_ref`,
   `confidence` (enum high/medium/low) and `data_gap` (which attributes were missing or defaulted), as well as the
   numbers. The profile is a documented, versioned `EXT_structural_metadata` schema
   ([`schema/xplan_zone.schema.json`](schema/xplan_zone.schema.json)). A viewer can always answer
   **"Why this classification?"**
3. **Permitted vs. existing.** Envelope volume and permitted floor area (GFZ × area) are compared with existing
   buildings (LoD1/LoD2-like footprints with heights) to give `headroom_m3` and `headroom_gfa_m2` per zone.
4. **Bridge to heat planning.** A transparent, explicitly labelled *illustrative* scenario turns floor-area headroom
   into additional heat demand for 2030 / 2035 / 2045, with all assumptions exposed as parameters.
5. **Lightweight and embeddable.** Pure Python (numpy, shapely, pyproj, lxml, mapbox-earcut) writes the GLB
   directly. The viewer is a single ES module with no Cesium ion token, OSM basemap and ellipsoid terrain.
   It is built to drop into existing Flask/Leaflet planning portals.

## 3. Quick start

```bash
pip install numpy shapely pyproj lxml mapbox-earcut        # or: pip install -e .
python3 -m heattwin3d build \
    --plan sample/ehingen_synthetic_bplan.gml \
    --buildings sample/ehingen_synthetic_buildings.geojson \
    --out out
# view (any static web server works):
cd out && python3 -m http.server 8000
# open http://localhost:8000/viewer/          (append ?lang=en for English)
```

Output layout (a self-contained, framework-agnostic static folder):

```
out/
  envelopes/tileset.json + envelopes.glb    # class XPlanZone
  buildings/tileset.json + buildings.glb    # class ExistingBuilding
  summary.json                              # per-zone table, totals, heat scenario
  viewer/index.html + heattwin3d-viewer.js     # copied unless --no-viewer
```

Useful options: `--storey-height 3.0`, `--base-height 0` (ellipsoidal ground height; 0 matches Cesium's ellipsoid
terrain), `--ground-nhn <m>` (to use absolute Höhenangaben), `--specific-demand 40`,
`--buildout 2030:0.2,2035:0.5,2045:1.0`, `--default-building-height 9`.
`python3 -m heattwin3d schema` regenerates the schema file.

## 4. Rules implemented

| Quantity | Rule | Basis |
|---|---|---|
| `area_m2` | area of the BaugebietsTeilFläche (proxy for the Grundstücksfläche) | BauNVO §19 Abs.3 (simplified) |
| footprint | zone polygon ∩ (BP_UeberbaubareGrundstuecksFlaeche ∪ closed BP_BauGrenze), if present | BauNVO §23 |
| `buildable_area_m2` | min(GRZ × area, footprint area) | BauNVO §19 |
| `height_max_m` | min(Hmax from `hoehenangabe`, Z × storey height), using whichever is given; Z = Zmax, else Z, else Zzwingend | BauNVO §16, §18, §20 |
| `gfa_allowed_m2` | GFZ × area | BauNVO §20 |
| `envelope_volume_m3` | footprint area × height_max_m | – |
| `existing_volume_m3` | Σ (building footprint ∩ zone) × height | – |
| existing floor area | Σ (footprint ∩ zone) × max(1, round(height / storey height)) | estimate |
| `headroom_m3` | max(0, envelope − existing volume) | – |
| `headroom_gfa_m2` | max(0, GFZ × area − existing floor area) | – |

**Defaults are never silent.** A missing GRZ/GFZ falls back to the BauNVO §17 *Orientierungswerte* for the
Baugebiet type (e.g. WA 0.4/1.2, MI 0.6/1.2, GE 0.8/2.4). A missing Z *and* height gives Z = ⌈GFZ/GRZ⌉. Absolute
Höhenangaben (NHN) are ignored unless `--ground-nhn` is given. Each such step is written to `data_gap` and sets
`confidence`:

- **high**: GRZ, GFZ and a height limit (Z or H) are all in the plan
- **medium**: exactly one of them was defaulted
- **low**: two or more were defaulted, or the Gebietsart is unknown

## 5. The "Auditable 3D Tiles" metadata profile

Schema id `heattwin3d_auditable`, file [`schema/xplan_zone.schema.json`](schema/xplan_zone.schema.json), embedded
verbatim in every GLB (`EXT_structural_metadata.schema`). Features are addressed by the `_FEATURE_ID_0` vertex
attribute (`EXT_mesh_features`) → one property table per GLB.

- **Class `XPlanZone`**: `plan_id`, `zone_id`, `gebiet_art`, `grz`, `gfz`, `z_max` (noData −1), `height_max_m`,
  `area_m2`, `footprint_area_m2`, `buildable_area_m2`, `gfa_allowed_m2`, `envelope_volume_m3`,
  `existing_volume_m3`, `existing_floor_area_m2`, `headroom_m3`, `headroom_gfa_m2`, plus the audit properties
  `source`, `legal_ref`, `confidence`, `data_gap`.
- **Class `ExistingBuilding`**: `building_id`, `height_m`, `footprint_area_m2`, `source`, `confidence`, `data_gap`.
- **Classes `PilotPlanEnvelope` / `PilotBuilding`** (B-Plan pilot, section 9), plus the enum `HeightCheck`.
- **Enum `Confidence`** (UINT8): high = 0, medium = 1, low = 2.
- **Profile rule:** every class carries `source`, `confidence` and `data_gap`. Zone classes also carry `legal_ref`.
  `data_gap` has `noData`/`default` `""`, so that an all-empty column can be left out of a property table (glTF
  forbids zero-length buffer views) and still reads back as an empty string.

`summary.json` repeats the same records in tabular form for reports and 2D maps.

### Georeferencing

Each vertex is transformed exactly, EPSG:25832 → EPSG:4979 → ECEF (pyproj), and then into a local ENU frame at
the centre of the data. The ENU→ECEF matrix is the root tile `transform`. glTF vertices are stored Y-up as
(e, u, −n); 3D Tiles 1.1 clients apply the standard Y-up→Z-up rotation. `boundingVolume.box` is computed in the
ENU tile frame. Each tileset is a single leaf tile (`geometricError` 0 at the root tile; the tileset error is the
data diagonal).

## 6. Illustrative heat scenario (ASSUMPTION)

```
additional_heat_MWh_a(year) = headroom_gfa_m2 × buildout_fraction(year) × specific_demand_kWh_m2a / 1000
```

Defaults: 40 kWh/(m²·a); cumulative build-out 20 % (2030), 50 % (2035), 100 % (2045). Both are marked
`"ASSUMPTION": true` in `summary.json`, can be changed on the CLI, and are shown with an *ANNAHME/ASSUMPTION* badge
in the viewer. This is a what-if illustration. It is **not** a forecast and **not** a WPG heat-planning result.

## 7. Viewer

`viewer/heattwin3d-viewer.js` exports
`mountHeatTwin3D(container, {envelopesUrl, buildingsUrl, summaryUrl, lang, cesiumBaseUrl?, imageryUrl?})` and returns
`{viewer, envelopes, buildings, setLang, setYear, destroy}`.

**Interface (v2).** A top bar with a DE | EN switch, a sidebar with one accordion group per topic (city model,
heat planning in 3D, development plan, view & terrain), colour modes as chips with the legend directly below,
an info card with the key figures first and *Provenance & assumptions* folded below, a timeline dock for the
heat transition 2025–2045 (slider, year ticks, ▶ play), map buttons (home, underground view, fly below the city,
full screen), a loading screen and a five-step guided tour on the first visit. Below 760 px the sidebar becomes a
drawer and the card a bottom sheet. Only the interface is dark; the 3D scene and basemap are not filtered.

- **Language:** `lang: 'de' | 'en'`. The bundled `index.html` uses `?lang=` if given, otherwise the browser
  language (German browsers → `de`, all others → `en`), and writes the current language back into the address
  (`syncUrl`), so a shared link opens in the same language. `setLang('en')` switches at runtime.
- **Tour:** `tour: false` (or `?tour=0` on `index.html`) skips the guided tour; it is shown once per browser
  (`localStorage` key `x3d-tour-v2`) and can be reopened with the **?** button.

**Tools** (buttons below the map controls, one tool at a time, `Esc` closes):

- **Find address:** searches `<lod2>/search_index.json` (written by `heattwin3d search-index --lod2 <dir>`, one
  row per address with a house number), flies to the building and opens its card.
- **Measure:** distance (3D length, horizontal length, height difference) and area (horizontal area, perimeter);
  click points on buildings or ground, double-click to finish.
- **Height profile:** draw a line; the profile shows the surface (buildings) and, with the basemap.de terrain
  switched on, the terrain in m NHN with ascent and descent.
- **Share this view:** a link with camera, colour mode, year, visible layers, underground view and terrain
  (`?cam=lon,lat,height,heading,pitch&colorBy=…&yr=…&h3=…&und=1&ter=basemapde`); opening it restores the view.
- **Image & print:** PNG of the current view with title, colour mode, year, legend and the data credits, or the
  browser's print dialog (A4 landscape, save as PDF).
- **Sun & shadows** (View & terrain): any day of the year and time of day (CET/CEST) with sunrise and sunset.

**Heat data on photorealistic 3D Tiles (prototype).** `heattwin3d footprints --lod2 <dir> --out footprints.geojson
[--bbox lon_min,lat_min,lon_max,lat_max]` writes the building footprints with heat demand, specific heat demand
and confidence, read back from the LoD2 tiles. [`examples/photorealistic-heat/`](examples/photorealistic-heat/)
drapes them onto Google Photorealistic 3D Tiles with CesiumJS classification (`ClassificationType.CESIUM_3D_TILE`);
it needs a Cesium ion token or a Google Map Tiles API key.

![Specific heat demand of the old town of Ehingen (Donau) draped onto Google Photorealistic 3D Tiles](docs/img/photorealistic_heat_ehingen.jpg)

*Specific heat demand from official open data (LoD2: LGL Baden-Württemberg, heat demand: Wärmeatlas BW,
dl-de/by-2-0) on Google Photorealistic 3D Tiles (imagery © Google). Prototype.*


- CesiumJS **1.147.0** from jsDelivr (pinned). Pass `cesiumBaseUrl` to use a self-hosted copy (offline use or a
  strict CSP). No ion token: OSM tiles via `UrlTemplateImageryProvider`, `EllipsoidTerrainProvider`.
- Envelopes are semi-transparent and coloured by `headroom_m3` (quantile classes) or by `confidence`, using
  `Cesium3DTileStyle` on the structural metadata. Existing buildings are opaque.
- Clicking a feature opens a provenance panel ("Warum diese Einstufung? / Why this classification?") with source,
  legal basis, confidence, data gaps and all figures.
- A year slider (2030/2035/2045) shows the illustrative heat scenario, plus the selected zone's share.
- German/English labels (GRZ = Grundflächenzahl / site coverage ratio, GFZ = Geschossflächenzahl / floor area
  ratio, Z = Zahl der Vollgeschosse / number of full storeys). The dark theme applies to the UI panels only. The
  basemap is not filtered.
- For production, replace the public OSM tile server (see its tile usage policy) with your own or a licensed
  tile service via `imageryUrl`.

## 8. Integration into a Flask + Leaflet app (e.g. Wärme-Kälte-Atlas)

The build output is a plain static folder in the same CRS (EPSG:25832 input), so it needs no Flask-specific code.

**a) Serve the folder under `/3d`:**

```python
import mimetypes
from pathlib import Path
from flask import redirect, send_from_directory

mimetypes.add_type("model/gltf-binary", ".glb")
HEATTWIN3D_OUT = Path("/srv/waerme-kaelte-atlas/heattwin3d/ehingen")   # output of `heattwin3d build`

@app.route("/3d")
def heattwin3d_index():
    return redirect("/3d/viewer/?lang=de")

@app.route("/3d/<path:p>")
def heattwin3d_static(p):
    return send_from_directory(HEATTWIN3D_OUT, p)   # safe-joins the path
```

**b) As a tab next to the Leaflet map:** `<iframe src="/3d/viewer/?lang=de" style="width:100%;height:70vh;border:0"></iframe>`

**c) Embedded in a Jinja template (no iframe):**

```html
<div id="map3d" style="height:70vh"></div>
<script type="module">
  import { mountHeatTwin3D } from "/3d/viewer/heattwin3d-viewer.js";
  mountHeatTwin3D(document.getElementById("map3d"), {
    envelopesUrl: "/3d/envelopes/tileset.json",
    buildingsUrl: "/3d/buildings/tileset.json",
    summaryUrl: "/3d/summary.json",
    lang: "de",
  });
</script>
```

`summary.json` can also feed the existing 2D Leaflet layers, for example a choropleth of `headroom_gfa_m2` joined
on `zone_id`. Run one build per Bebauungsplan or pilot area (e.g. Ehingen (Donau), Lippstadt).

## 9. Real-data pilot: Ehingen (Donau)

The Wärme-Kälte-Atlas has **no XPlanGML** for Ehingen. What exists is a *B-Plan pilot* extract
(`bplan_pilot_ehingen.json`, 8 plans from the city's INSPIRE PLU service): per plan **one simplified
outline** (lon/lat, ~4 m) and a list of zones whose values (GRZ, GFZ, Vollgeschosse, GH/FH/TH)
were read from the Planzeichnung by image analysis/OCR, plus PV, heat-pump and geothermal provisions
from the Textteil. The source labels it **"nicht rechtsverbindlich – Hinweis"**. A second input
adapter handles it:

```bash
python3 -m heattwin3d build --source pilot --plan data/processed/bplan_pilot_ehingen.json \
    --buildings data/processed/ehingen_heat_demand_cal.gpkg \
    --buildings-attrs data/processed/ehingen_buildings.gpkg --out data/web3d/ehingen
```

- **Height rule.** For each zone and roof variant (plain, `_fd` flat roof, `_sd` pitched roof), take
  the first available of `gh_m` (Gebäudehöhe), `fh_m` (Firsthöhe; ranges such as "9,5-12,5" use the
  upper bound) and `th_m` (Traufhöhe). The zone limit is the maximum over the variants. If no height
  is given, use `vg` (Roman numeral storeys) × 3.0 m. Otherwise there is no limit; free-text hints
  are **not** parsed into numbers. The plan envelope is the outline extruded to the **highest** zone
  limit, and `height_limit_min_m` and `height_limit_max_m` are kept. A plan without any derivable
  height has no envelope height (noData). It is drawn as a 0.5 m slab and `data_gap` says so.
- **Buildings** (LoD2-derived `height_m`, calibrated heat demand, GEBID/type/address joined by row
  order after verifying geometry equality): those within 120 m of the outlines are included as
  context. Each is checked against its plan's min/max limits: `within_all_zone_limits` (h ≤ min),
  `exceeds_all_zone_limits` (h above the highest *total-height* cap of all zones), `depends_on_zone`,
  `no_limit_known` or `outside_plans`. Because a Traufhöhe does not limit the ridge, an eaves-only
  or missing zone limit never produces "exceeds" (→ `no_limit_known`).
- **Confidence.** Plans are at most `medium`, because the data is outline-only and OCR-derived.
  They are `low` if any zone lacks a numeric total-height cap. Every plan's `data_gap` contains
  "zone polygons unavailable; plan outline only" and "not legally binding - Hinweis".
- **Result (real data, built in this environment):** 8 plans and 487 buildings. Height checks:
  449 outside the plans, 33 `no_limit_known` (all in the two Traufhöhe-only plans), 3
  `depends_on_zone`, 2 within, 0 exceeds. Envelopes are 52 KiB and buildings 998 KiB, about 1.1 MB in
  total with `summary.json`.
- **Limitations.** The zone of a building is unknown, so checks use plan-wide min/max. Bezugspunkt
  and roof form are not checked. LoD2 height is compared with GH/FH, and existing buildings may
  predate the plan. Values come from OCR and must be checked against the original plan before any
  use. Five of the eight plans (Rosengarten, IG Berg, Borenbrunnen-Nord, Liebherr 5 and 6)
  contain no building of the building dataset, so their check counts are 0. There is no terrain: everything sits on the ellipsoid. There is no heat scenario for
  this dataset.
- **Viewer** (pilot mode, detected via `summary.json` → `dataset: "bplan_pilot"`):
  - colour modes for the plan height limit, the building height check and calibrated heat demand;
  - a "go to plan" list;
  - a plan panel with the *nicht rechtsverbindlich – Hinweis* banner, the zone table, the PV,
    heat-pump and geothermal rules, and the data gaps.

  The year slider is hidden because this dataset has no scenario.
- **Atlas integration:**
  - the package is vendored as `heattwin3d/` in the Atlas repo;
  - `pipeline/Step17_build_3d.py` writes `data/web3d/<city>/`;
  - `demo_app/heattwin3d_bp.py` serves `/3d` and `/3d/data/<city>/…` behind the existing login;
  - a "3D-Baurecht" link in the v2 header appears only for cities that have 3D data.

## 10. D1: German LoD2 CityGML → OGC 3D Tiles 1.1 with heat-planning metadata

Every German state publishes LoD2 building models in the same **AdV CityGML profile** (BW: LGL, open data,
`dl-de/by-2-0`). `heattwin3d lod2` turns them into a streamable 3D Tiles 1.1 city model whose buildings keep
their **real roof shapes** and carry the heat-planning attributes a municipality needs under the WPG (heat
demand, building age, function) plus a per-roof-face PV screening, all with `source`, `confidence` and
`data_gap`.

```bash
python3 -m heattwin3d lod2 --gml-dir <dir with LoD2 *.gml (recursive)> --out out/lod2 \
    [--heat-gpkg <city>_heat_demand_cal.gpkg] [--buildings-gpkg <city>_buildings.gpkg] \
    [--geoid-offset 48.0] [--view lon,lat,heading,pitch,range] [--keep-closure] [--keep-ground] \
    [--min-footprint 0] [--pv-params my_pv_params.json]
# view it alone with the bundled viewer: copy viewer/ next to out/ and open
#   viewer/?data=../out&layers=lod2
```

Output (`out/lod2/`): `tileset.json` (true heights, for terrain), `tileset_ellipsoid.json` (for the bare
ellipsoid), `tiles/<gml name>.glb` (one per source file), `summary.json` (counts, join and PV statistics,
colour breaks, parameters, sample ground points, default camera).

### Pipeline

| Step | What happens |
|---|---|
| Parse | `citygml.py`: streaming `lxml.iterparse` per `bldg:Building` (+ nested `BuildingPart`), CityGML 1.0 (AdV) and 2.0 namespaces. Geometry is read from the thematic `boundedBy` surfaces (Roof/Wall/Ground/ClosureSurface); AdV's `lod2Solid` only xlinks those polygons, so it is ignored (no double counting). Inline `lod2Solid`/`lod2MultiSurface` is a fallback for buildings without thematic surfaces. No DTD, no entities, no network, `huge_tree` off. |
| Georeference | every vertex: UTM32 + (NHN + geoid offset) → ECEF (pyproj, exact) → local ENU frame of its 1 km tile. Areas, tilt and azimuth are computed in ENU, i.e. true metric areas and geodetic azimuths (the UTM meridian convergence of ~0.5° near Ehingen and the grid scale factor are handled implicitly). |
| Triangulate | `lod2_geom.py`: each polygon is projected onto its best-fit plane (Newell normal), triangulated with earcut incl. holes, wound CCW around the normal; flat shading (one normal per polygon). Roof normals pointing down are flipped (1 of 28 181 in Ehingen). Planarity is recorded (3 polygons > 5 cm, none > 0.5 m). |
| Render set | roofs and walls (ClosureSurface = virtual surfaces, GroundSurface = invisible from above: off by default, `--keep-closure`, `--keep-ground`). Materials are `doubleSided` so data with inconsistent ring orientation from other producers still renders. |
| Join | `lod2_join.py`: **ID join** `core:externalReference/externalObject/name` == `ALKIS_ID` of the heat data, then **spatial** fallback (max overlap ≥ 50 % of the heat footprint, else representative point in footprint). Each heat record is used once; several records in one LoD2 building are summed. |
| PV | `pv.py` + `params/pv_params.json` per roof face (see below). |
| Write | `glb.py build_glb_multi`: POSITION, NORMAL, `_FEATURE_ID_0` (building), `_FEATURE_ID_1` (roof face), uint16 indices where possible, two property tables. |

### Metadata (schema [`schema/lod2_building.schema.json`](schema/lod2_building.schema.json), id `heattwin3d_lod2`)

- **`LoD2Building`** (property table 0, feature-ID set 0, label `building`): `building_id` (gml:id),
  `function_code`, `function_label` (AdV code list), `function_group` (enum), `roof_type`, `roof_type_label`,
  `measured_height_m`, `ground_nhn_m`, `roof_area_m2`, `footprint_area_m2`, `alkis_match` (BOOLEAN),
  `match_iou`, `gebid`, `address`, `gebtyp`, `baualter`, `heat_demand_cal_kwh_a`, `heat_demand_kwh_a`,
  `specific_heat_kwh_m2a` (= calibrated demand / Wärmeatlas `ENERGIEF_M`, else Atlas floor-area estimate),
  `heated_area_m2`, `pv_suitable_roof_m2`, `pv_potential_kwh_a`, `source`, `confidence`, `data_gap`.
- **`LoD2Surface`** (property table 1, feature-ID set 1, label `roof_surface`): one row per **roof polygon**
  (`tilt_deg`, `azimuth_deg`, `area_m2`, `pv_class` enum good/medium/poor/unsuitable, `pv_kwh_a`,
  `surface_id`) plus one `wall_group` row per building that addresses all its other polygons;
  `building_index` links to table 0.
- **Why two feature-ID sets.** `Cesium3DTileStyle` and picking use one feature-ID set at a time. CesiumJS
  1.147 exposes `Cesium3DTileset.featureIdLabel` (checked in the 1.147 source: `Model3DTileContent` copies
  it to each tile model every frame, so it can be switched at runtime). The viewer uses `building` for
  per-building modes and `roof_surface` for the PV mode; walls then fall into the `wall_group` row and are
  styled neutral. Clients that only read set 0 still get a fully styleable building model.
- AdV code labels (`params/adv_codes.json`, 301 function codes, 15 roof types incl. 2200 *Versetztes
  Pultdach*) come from the official code lists `BuildingFunctionTypeAdV.xml` / `RoofTypeTypeAdV.xml`
  (repository.gdi-de.org), retrieved 2026-11-28 through a web tool that relays text via a summarising
  model. They match the GeoInfoDok values known to us, but diff them against the original XML before
  publication. Roof type 9999 *Sonstiges* marks roofs derived from LoD1 (flagged in `data_gap`).

### Tiling and heights

- Explicit hierarchy: root → one tile per **delivery tile** (BW: 2 km zip `LoD2_32_<E>_<N>_2_bw`, no
  content, `geometricError` 160) → **leaves** = one GLB per 1 km GML (`geometricError` 0, own `transform`).
  Root error 1000, tileset error 2000; all bounding volumes are boxes (they follow tile transforms and
  `modelMatrix`, unlike `region`). Implicit tiling was not used: the coverage is irregular (10 of 16 2 km
  cells) and the leaves map 1:1 to source files, which keeps provenance simple.
- Heights in the data are **NHN (DHHN2016)**. `--geoid-offset` adds a constant to get ellipsoidal heights
  (default **48.0 m**, an ASSUMPTION: the GCG2016 quasigeoid near Ehingen is roughly +48 m; no geoid grid was
  available offline, expect 1–2 m error). `tileset.json` uses these heights (terrain mode).
- `tileset_ellipsoid.json` references the **same GLBs**; each leaf transform is lowered by its median
  ground height so buildings stand on Cesium's bare ellipsoid. Relative heights within a leaf are kept, so on
  slopes buildings float or sink: in Ehingen |ground − leaf median| is 5.1 m median, 16 m p90, 61 m max.
- **Viewer terrain mode** loads `tileset.json`, samples the terrain at 3 building ground points per leaf
  (`summary.json → sample_ground_points`), shifts the tileset by the median of
  `terrain − (ground_nhn + offset)` along the local vertical and shows the applied offset. B-Plan envelopes
  (built at h = 0) are lifted to the median terrain height of the plan centroids (approximate).
- Terrain source: **basemap.de 3D Gelände (BKG, DGM5)**, quantized mesh
  `https://sgx.geodatenzentrum.de/gdz_basemapde_3d_gelaende/dgm5_4326_mesh` (URL from the BKG document
  "basemap.de 3D"). Its licence and CORS were **not confirmed**: the basemap.de web products are CC BY 4.0
  ("© GeoBasis-DE / BKG (year) CC BY 4.0"), but the DGM5 product terms are restrictive. The preset is off by
  default and labelled "Lizenz prüfen"; any other quantized-mesh terrain can be passed as `terrainUrl` /
  `?terrain=`. No Cesium ion.

### PV screening model v1 (ASSUMPTION, no shading)

Per roof face: **unsuitable** if area < 10 m², tilt > 60°, or (tilt > 15° and azimuth within ±67.5° of
north). Otherwise `pv_kwh_a = area × 0.6 (module coverage) × 0.2 kWp/m² × specific yield`, with the yield
from a lookup (kWh/kWp·a): flat (≤ 15°) 950; 15–35°: S 1050, SE/SW 1010, E/W 900; 35–60°: S 1030,
SE/SW 970, E/W 830. Classes: good ≥ 1000, medium ≥ 920, else poor. All values sit in
[`heattwin3d/params/pv_params.json`](heattwin3d/params/pv_params.json) with a status (assumption/convention) and
are copied into `summary.json`. The yields are an order of magnitude for southern Germany and were **not**
computed with PVGIS or a radiation model (no access from the build machine). No shading, no dormers or
chimneys, no statics or heritage checks: a screening indicator, not a solar cadastre. (BW's LUBW
Solardachkataster is WMS-only, so the Atlas has no vector PV layer for Ehingen; this fills the gap until one
is available.)

### Viewer additions

`mountHeatTwin3D(el, { …, lod2BaseUrl: '<out>/lod2', terrainUrl?, terrainCredit?, basemapTerrain: true })`;
`index.html?layers=bplan,lod2&colorBy=lod2_pv&terrain=<https url>`. New dataset **Stadtmodell (LoD2)** in the
same scene as the B-Plan envelopes (each layer toggleable; the LoD1 pilot blocks are hidden while LoD2 is
shown). Colour modes: calibrated heat demand (kWh/a, quantiles), specific heat demand (kWh/m²a, fixed
classes 50/100/150/200/250), construction-age class, **PV per roof face** (walls neutral) and function group.
Click → building metadata + provenance (source, confidence, data gaps); in PV mode additionally the face
tilt, azimuth, area, class and yield (the building row of the same GLB is read from the content's second
property table). Terrain select with the applied height offset, a **sun/shadow panel** (date 21.3./21.6./
21.9./21.12., time slider in CET/CEST, `viewer.shadows`; labelled *visual only*), DE/EN, dark UI panels,
`maximumScreenSpaceError` 16. While LoD2 is visible the credit **"Datenquelle: LGL, www.lgl-bw.de,
dl-de/by-2-0"** is shown in the Cesium credits and in the layer list. New API: `setColorBy`, `setTerrain`
(also accepts a `TerrainProvider` object), `setSun`, `lod2`, `lod2Summary`.

### Result for Ehingen (Donau), real data (built in this environment)

- Input: 10 LGL zips (2 km), 40 GML files (1 km, 241 MB), 36 with buildings; CRS
  `urn:adv:crs:ETRS89_UTM32*DE_DHHN2016_NH`.
- **11 937 buildings** (5 286 building parts), 28 181 roof / 123 519 wall polygons, 10 holes; rendered
  151 698 polygons → 338 972 triangles, 642 701 vertices; 56 buildings < 5 m² footprint (kept, counted).
- **Output 31.7 MB** (36 GLBs + 2 tilesets + summary), build time ~42 s.
- **Join** with the Atlas heat data (Wärmeatlas BW, `ehingen_heat_demand_cal.gpkg` + `ehingen_buildings.gpkg`,
  row order verified): 5 340 records by ALKIS id + 2 spatially. The ID and the spatial join agree for
  5 339 of 5 340 ID matches (one ID match has no spatial counterpart). **99.93 %** of the 5 346 heat
  records inside the LoD2 coverage are assigned, covering **99.95 %** of their calibrated heat demand
  (220.5 of 220.6 GWh/a). Per LoD2 building the match rate is 44.7 % (most unmatched buildings are
  garages, sheds, barns and structures without a Wärmeatlas record); for residential/mixed-use LoD2 buildings
  it is 95.4 %. Median IoU of matched footprints 1.0. Confidence: 5 327 high, 13 medium, 6 597 low (no heat
  record).
- PV v1: 4 772 good / 8 821 medium / 3 017 poor / 11 571 unsuitable roof faces; 1.75 km² suitable roof,
  ~200 GWh/a (ASSUMPTION model, upper-bound screening value without shading).

### Data licence

LoD2: © LGL BW, Datenlizenz Deutschland – Namensnennung – 2.0 (`dl-de/by-2-0`); required credit
"Datenquelle: LGL, www.lgl-bw.de, dl-de/by-2-0" (shown by the viewer, also in every building's `source`).
Heat data: Wärmeatlas BW (KEA, LUBW, geomer, LGL, ifeu, GEF), `dl-de/by-2-0`. Optional terrain: see above.

## 10b. D3: 3D heat planning on the city model (subsurface, boreholes, network scenario 2025–2045)

```bash
python3 -m heattwin3d heat3d --lod2 out/lod2 --out out/heat3d \
    --drilling drilling_restrictions.gpkg --heat-areas heat_areas.gpkg --line-density heat_line_density.gpkg \
    [--scenario-summary scenario_summary.json] [--bplan-dir out --bplan-geojson plan_outlines.geojson]
```

The command turns 2D heat-planning results (German *kommunale Wärmeplanung*, WPG) into 3D Tiles 1.1 on top
of the LoD2 model and answers three questions in one 3D scene: **where can the heat network grow, by when;
where can a building drill an Erdwärmesonde, and where does a water protection zone forbid it; does a
development plan's rule on geothermal energy match the official zone map?** Runs in about 5 s for Ehingen.

| Output | Content (feature class, schema [`schema/heat3d.schema.json`](schema/heat3d.schema.json)) |
|---|---|
| `subsurface/` | `DrillingRestrictionZone`: Wasserschutzgebietszonen (LUBW) as underground volumes from 2 m to 100 m below ground, class `frei / pruefen / eingeschraenkt / verboten` |
| `probes/` | `GeoProbeField`: one Erdwärmesonden field per **ALKIS parcel** – borehole length needed for its heated decentral buildings, probes placed on the free parcel area (parcel − 3 m boundary strip − LoD2 footprints + 1 m) on a 6 m grid (VDI 4640 spacing), each drawn at its real position and computed depth; result `passt` / `passt_tiefer` (> 100 m, BBergG § 127) / `passt_nicht` / `wsg_ausschluss`. Tiled per 1 km |
| `sources/` | `HeatSource`: waste heat reported to the BfEE *Plattform für Abwärme* (EnEfG § 17: quantity, power, temperature levels) and wastewater plants near the network (OSM; potential unknown until the operator supplies the dry-weather flow) |
| `network/` | `HeatNetworkSegment`: trench segments along the streets of the heat-network areas, ranked by Wärmeliniendichte, build year 2030 / 2035 / 2040 (+ optional 2045 in Prüfgebiete), connected buildings and heat; plus feeder routes (`segment_kind = zubringer`) from the waste-heat sites to the area they supply |
| LoD2 enrichment | `heat_path`, `connect_year`, `drill_class`, `probes_needed`, `heat_area_id` written into the existing `LoD2Building` property tables – geometry untouched, no re-tiling (`glb.add_properties`) |
| B-Plan on terrain | `envelopes/tileset_terrain.json`, `buildings/tileset_terrain.json`: envelopes follow the local ground (height limits read above ground), LoD1 blocks sit on their ground; plan envelopes get `ground_nhn_m`, `lubw_drill_classes`, `geothermal_check` |
| `drilling_zones.json` | the zones as GeoJSON (EPSG:4326) for draping on the ground |
| `summary.json` | per year: trench km, connected buildings and heat; supply paths; the city-wide CO₂ path of the heat-planning model (presets trend / target path) for the viewer's KPI panel; all parameters; plan checks |

**Assumptions are parameters, not code** ([`heattwin3d/params/heat3d_params.json`](heattwin3d/params/heat3d_params.json)):
build stages by cumulative trench share, connection distance, probe rules (50 W/m at 1800 h/a = VDI 4640
standard value, SPF 4, 6 m spacing, 3 m to the boundary, ≤ 100 m / ≤ 200 m depth), drawn pipe and probe radii
(exaggerated). They are copied into `summary.json`, every derived
feature lists them in `data_gap`, and the viewer marks them ANNAHME. Ground heights come from the LoD2
building ground heights (inverse distance weighting) – no DGM needed; both height modes are written
(`tileset.json` NHN + geoid offset for terrain, `tileset_ellipsoid.json` per 1 km leaf like the LoD2 model).

**Viewer:** layer group "Wärmeplanung 3D", an *underground view* (globe translucency, camera collision
off, button "look below the city"), colour mode *heat transition scenario*, a year slider 2025–2045 with
KPI tiles (trench km, buildings and heat on the network, CO₂ of the heat-planning model) and "Why?" panels
for pipes (area verdict, levelised cost network vs. decentral), probe fields and zones. Overlapping
translucent layers are resolved by drill-picking with a priority (probe > pipe > building > zone).

**Ehingen (Donau), real data:** 13 zone polygons in the LoD2 coverage; 114 trench segments (8.6 km) in the
Eignungsgebiet G01 plus 47 optional segments (4.0 km) in Prüfgebiete; 587 buildings / 26.8 GWh/a on the
network by 2040, 735 / 32.7 GWh/a including the 2045 option; feeder from the Sappi site (184 GWh/a reported
waste heat, 29–200 °C) into G01 in 2030. 4,194 parcel probe fields (11,364 parcels fetched from the LGL INSPIRE
WFS) with 16,288 placed probes: the probes fit on 3,508 parcels, 265 need probes deeper than 100 m, on 420
the free area is too small (→ air-source heat pump or network), 1 is excluded by a zone I/II. Of the 8 pilot plans, 2 are stricter than the LUBW
zone (they exclude probes in zone IIIA), 2 name the zone consistently, 2 lie in a zone without any rule in
the plan, 2 lie outside any zone. All outputs: 0 errors / 0 warnings in the Khronos glTF validator and
the 3d-tiles-validator (also the enriched LoD2 GLBs).

## 11. Verification: what was and was not checked

Verified in the build environment (Python 3.13, Node 22):

- **Unit/integration tests:** `python3 -m pytest -q tests` gives **34 passed** (incl. D3) with
  `HEATTWIN3D_ATLAS_DATA=<atlas>/data/processed HEATTWIN3D_LOD2_DIR=<LoD2 gml dir>` (two tests on real Ehingen data;
  29 passed and 2 skipped without them). `tests/test_lod2.py` (D1) covers the CityGML parser (1.0 and 2.0
  namespaces, BuildingPart, roof polygon with hole, xlinked Solid not double-counted, xAL address,
  externalReference, entities not resolved), plane triangulation (area with hole, CCW winding, no triangle in
  the hole), tilt/azimuth, every PV rule, the ID-then-spatial join (records used once, aggregation, IoU),
  function groups, and an end-to-end build checked against pyproj (true areas = grid area / k² at the
  object height, azimuth = grid azimuth + meridian convergence, ground at u = 0 in the terrain frame,
  BOOLEAN/ENUM/STRING tables, both feature-ID sets). `tests/test_pilot.py` covers the pilot height rule, ranges,
  Roman numerals, the Traufhöhe handling, the height-check categories and the mandatory data-gap
  phrases. They cover XPlanGML parsing (namespaces
  5.0/5.4, holes, Höhenangabe, XXE blocked), GRZ/GFZ/Z/H rules, defaults and confidence, Baugrenze clipping,
  headroom clipping and clamping, the scenario, Y-up handedness, georeferencing, closed and outward-wound meshes
  (incl. holes), volume and GLB structure (header, alignment, accessor min/max, feature IDs, round trip of the
  property table).
- **Khronos glTF-Validator 2.0.0-dev.3.10** on all GLBs (synthetic sample and real Ehingen output):
  **0 errors, 0 warnings**. Infos only: it does not
  validate `EXT_mesh_features`/`EXT_structural_metadata`, so it reports their buffer views as "possibly unused".
- **3d-tiles-validator 0.6.1** (tileset JSON + content incl. metadata extensions) on all four
  tilesets (synthetic and Ehingen): **0 errors, 0 warnings**. A deliberately corrupted property table was detected, which confirms that the metadata is actually
  checked.
- **Bounding volumes:** the CLI checks after each build that all vertices lie inside the root `box`; for LoD2
  that every GLB vertex lies inside its leaf box and (transformed to ECEF) inside the parent and root boxes, in
  both tilesets.
- **D1 on real Ehingen LoD2:** glTF-Validator: all 36 LoD2 GLBs (and the 2 pilot GLBs) **0 errors,
  0 warnings**. 3d-tiles-validator 0.6.1: `lod2/tileset.json` and `lod2/tileset_ellipsoid.json` **0 errors,
  0 warnings** (incl. content and metadata); a deliberately invalid `pv_class` enum value in one GLB was
  reported as a content error. Note: version 0.1.0 omitted all-noData *scalar* columns, which made the
  validator stop with an internal error on a tile without any matched building; now only empty optional
  *string* columns are omitted (a zero-length buffer view would be invalid glTF).
- **D1 in the browser** (headless Chrome, SwiftShader, CesiumJS 1.147.0 from the local npm copy via
  request interception, through the Atlas app `/3d`): the 10 visible leaves load in ~10 s; 249 / 306
  features picked on a screen grid in building / roof-face mode; the clicked panels show the building row
  and, in PV mode, the roof face plus the building row from the second table; all five LoD2 modes switch the
  feature-ID set as intended; terrain: the basemap.de preset fails without internet and falls back to the
  ellipsoid with a message; a synthetic constant-height terrain exercises the alignment path (offset shown,
  `tileset.json` loaded, B-Plan layers lifted); sun/shadow panel, language switch and LGL credit work; no page
  errors, no failed app requests. **Position check:** world positions picked on LoD2 buildings were compared
  with the footprints from the GML: 90 % lie inside or within 0.5 m (p95 1.5 m, eaves); the 15 outliers all
  have h ≈ −0.5 m, i.e. `pickPosition` returned the globe behind a building that sinks below the ellipsoid in
  ellipsoid mode, not misplaced geometry.
- **Headless browser smoke test:** Chrome 153 (SwiftShader WebGL) with CesiumJS 1.147.0 **from a local npm copy**
  (`cesiumBaseUrl`). Both tilesets load at the right place. Picking returns the metadata from the tile itself
  (incl. enum names and the omitted `data_gap` default). Both colour modes, the provenance panel, the language
  switch and the year slider render.

- **Atlas integration:**
  - Flask test client and a real server (Flask dev server and gunicorn gthread): `/3d`, the viewer
    page, the module and the tiles return 200 with auth off.
  - With `ADMIN_PASSWORD` set they return a 302 to `/login` until logged in, and 200 afterwards.
  - Path-traversal and non-whitelisted extensions return 404.
  - Headless Chrome: v2 page → "3D-Baurecht" link → `/3d` viewer with both Ehingen tilesets
    loaded. The pinned jsDelivr/unpkg URLs were answered from identical local npm copies by
    request interception.

**Not verified:**

- D1: the basemap.de terrain URL, its licence and CORS (no internet in the build browser); the real NHN →
  ellipsoid offset at Ehingen (constant 48 m assumed); PV yields against PVGIS or the LUBW cadastre; the AdV
  code labels against the original XML (relayed by a web tool); other states' LoD2 (only BW data was used;
  CityGML 2.0 is covered by a synthetic test only); performance on real GPUs and mobile devices.
- Loading CesiumJS from the real jsDelivr CDN, and the OSM basemap. The build environment has no
  internet access, so the screenshots show the bare globe.
- Real XPlanGML plans and real building data: only synthetic data was used. Real plans use more constructs
  (`gml:Curve`/arcs, `BP_Bereich` references, Nutzungsschablonen, textual Festsetzungen, `GRZmin`/`GFmax`, XPlanung
  6.x) that are not handled yet.
- Other 3D Tiles clients (Unreal/Unity/deck.gl); interactive performance with large plans.

## 12. Known limitations

- **D1:** ellipsoid mode keeps relative heights within a 1 km leaf (buildings on slopes float/sink, p90
  16 m in Ehingen); terrain mode uses one constant offset per tileset (no geoid grid). No LOD: leaves are
  full-detail (fine for a town of 12 k buildings, a large city needs simplified parent contents or implicit
  tiling). No textures. PV v1 has no shading and fixed yields. Heat demand exists only for buildings with a
  Wärmeatlas record; specific demand uses the Wärmeatlas energy reference area, which is not a GEG
  Energiebezugsfläche calculation. Coplanar faces are not merged; no Draco/meshopt compression (31.7 MB was
  well below the 80 MB target).
- **D3:** network build years and routes are an illustrative scenario, not a network plan; routes are street
  centre lines of the heat atlas, feeders a shortest-path heuristic. Borehole sizing uses the VDI 4640 standard
  extraction value (no geology: LGRB ISONG is not openly licensed in BW) and an assumed SPF; the 3 m boundary
  distance is a recommendation (districts may require 5 m); footprints are convex hulls of the LoD2 buildings;
  gardens' pipes, trees and sheds are unknown. Ground heights are interpolated from LoD2 building grounds (no
  DGM). The plan-rule check is keyword based on OCR text.
- Single-tile tilesets (fine for one plan; city scale needs implicit tiling and LOD, see the roadmap).
- Ground at a constant ellipsoidal height (`--base-height`); no DEM draping yet. Absolute heights need `--ground-nhn`.
- The zone area stands in for the Grundstücksfläche. GR/GF (absolute values), BMZ, Dachform, Bauweise and
  Abstandsflächen (Landesbauordnung) are not considered. The envelope is an upper bound, not a design.
- Existing floor area uses `round(height / storey height)`, which is not the BauNVO §20 Vollgeschoss definition.
- Buildings without a CRS member are treated as EPSG:25832 if the coordinates are projected, otherwise as WGS84.

## 13. Roadmap (proposed grant deliverables)

Six months, one checkable release per month:

| Milestone | Month | Deliverable |
|---|---|---|
| **M1 Release v1.0** | 1 | v1.0 on PyPI, documentation site, one command rebuilds the public Ehingen demo from the open source data |
| **M2 Auditable 3D Tiles profile v1.0** | 2 | specification, JSON schemas, `heattwin3d check` for any tileset, feedback round in the Cesium community forum |
| **M3 Scale** | 3 | 3D Tiles 1.1 implicit tiling and level of detail for a whole district (Alb-Donau-Kreis), local ground clipping to look at boreholes and protection zones below the surface, published load-time benchmark |
| **M4 Second state** | 4 | Lippstadt (North Rhine-Westphalia) with the same commands and a documented data adapter |
| **M5 XPlanung 6 + enrichment** | 5 | XPlanung 6 ingest of real open plans; `heattwin3d enrich` joins attributes by building ID into existing 3D Tiles 1.1, shown on the national basemap.de tiles |
| **M6 Learn and share** | 6 | three tutorials (LoD2 → 3D Tiles; enriching tiles; heat planning on photorealistic 3D Tiles via Cesium ion), viewer as npm package, blog post, final report |

## 14. Repository layout

```
heattwin3d/        Python package (xplan.py parser, envelope.py rules, mesh.py extrusion,
                glb.py GLB writer, tiles.py 3D Tiles, scenario.py, schema.py, cli.py,
                pilot.py + pilot_build.py B-Plan pilot adapter, gpkg.py GeoPackage reader,
                D1: citygml.py, lod2_geom.py, lod2_join.py, pv.py, lod2_build.py,
                params/adv_codes.json + params/pv_params.json,
                D3: heat3d.py + params/heat3d_params.json,
                viewer files: search_index.py (address search), footprints.py (GeoJSON footprints))
schema/         xplan_zone.schema.json (Auditable 3D Tiles profile), lod2_building.schema.json (D1),
                heat3d.schema.json (D3)
viewer/         index.html, heattwin3d-viewer.js (ES module)
examples/       photorealistic-heat/ (heat data draped onto Google Photorealistic 3D Tiles),
                threejs-heat/ (3DTilesRendererJS, colours from EXT_structural_metadata),
                cesium-ion/ (ion asset styled in CesiumJS), qgis/ (tiled scene layer, headless render),
                sandcastle/ (self-contained Cesium Sandcastle: metadata styling, year slider, picking)
sample/         SYNTHETIC test data (+ generator script)
tests/          pytest tests
tools/          validate.mjs (Khronos glTF-Validator runner), ion_package.py (zip for Cesium ion upload)
docs/           documentation site (MkDocs, published to GitHub Pages): index.md,
                tutorial-your-municipality.md, interoperability.md, img/
```

## Licence

Apache License 2.0, see [LICENSE](LICENSE). CesiumJS is Apache-2.0. Map data © OpenStreetMap contributors (ODbL).
LoD2 data (not part of this repository): © LGL BW, dl-de/by-2-0.
