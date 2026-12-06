# HeatTwin3D

**An open 3D heat-planning twin on OGC 3D Tiles.** HeatTwin3D turns official German planning and cadastral
data (XPlanung development plans, AdV LoD2 CityGML buildings, ALKIS parcels, water protection zones and the
municipal heat-planning model) into OGC 3D Tiles 1.1 for CesiumJS. Every feature says where its numbers come
from, how certain they are and which assumptions were made.

- **Live demo:** [Ehingen (Donau), Baden-Württemberg](https://waerme-kaelte-atlas.de/3d?city=ehingen&lang=en)
- **Code:** [github.com/reza-geospatial/heattwin3d](https://github.com/reza-geospatial/heattwin3d) (Apache-2.0)
- **Package:** `pip install heattwin3d`

![Underground view of Ehingen: borehole fields per parcel, heat-network trenches, water protection zone](img/underground.png)

## Start here

| | |
|---|---|
| [Tutorial: your municipality](tutorial-your-municipality.md) | From official LoD2 CityGML to a 3D view in about 15 minutes, without an API key |
| [Interoperability](interoperability.md) | The same tileset in CesiumJS, Cesium ion, three.js and QGIS |
| [README](https://github.com/reza-geospatial/heattwin3d#readme) | All commands, the metadata profile, the Ehingen pilot, verification and limits |
| [three.js demo](demo/threejs/) | Ehingen in three.js, coloured from the 3D Tiles metadata |

## What is in a building

Each LoD2 building carries `EXT_structural_metadata` with its official ID, function, height, address, heat
demand (when available), specific heat demand, construction age, PV potential per roof face, and the audit
fields `source`, `confidence` and `data_gap`. The schemas are in
[`schema/`](https://github.com/reza-geospatial/heattwin3d/tree/main/schema).

## Get involved

Data from another municipality or federal state, corrections of German regulatory rules and viewer
improvements are welcome. Issues labelled
[good first issue](https://github.com/reza-geospatial/heattwin3d/issues?q=is%3Aopen+label%3A%22good+first+issue%22)
are a good place to start; see the
[contributing guide](https://github.com/reza-geospatial/heattwin3d/blob/main/CONTRIBUTING.md).
