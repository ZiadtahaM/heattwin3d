# Heat data on photorealistic 3D Tiles (prototype)

Drapes building footprints with heat attributes onto Google Photorealistic 3D Tiles with CesiumJS classification.

```bash
heattwin3d footprints --lod2 out/ehingen/lod2 --out examples/photorealistic-heat/footprints.geojson \
    --bbox 9.7180,48.2790,9.7300,48.2860          # old town of Ehingen (Donau)
cd examples/photorealistic-heat && python -m http.server 8000
# open http://localhost:8000/?ionToken=<your Cesium ion token>   (or ?googleKey=<Google Map Tiles API key>)
```

- `?field=heat_demand_cal_kwh_a` colours by absolute heat demand instead of specific heat demand.
- Buildings without heat data (`-1`) are left uncoloured.
- Footprint = union of the building's triangles projected to the ground, so L- and U-shaped buildings keep their shape.
- The photorealistic tiles need a Cesium ion account (free tier) or a Google Map Tiles API key; check the
  Google terms before publishing screenshots or a public page (attribution must stay visible).
- Data: LoD2 LGL Baden-Württemberg, heat demand Wärmeatlas BW, both dl-de/by-2-0.
