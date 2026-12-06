// HeatTwin3D in Sandcastle: Ehingen (Donau), Germany – official LoD2 buildings as OGC 3D Tiles 1.1 with
// heat-planning metadata (EXT_structural_metadata). Paste into https://sandcastle.cesium.com and press Run.
// Data: LGL Baden-Württemberg (LoD2, dl-de/by-2-0), Wärmeatlas BW (heat demand, dl-de/by-2-0).
// Code: https://github.com/reza-geospatial/heattwin3d (Apache-2.0)
import * as Cesium from "cesium";

// Terrain variant: heights are NHN + 48 m geoid offset, so the buildings sit on Cesium World Terrain.
const TILESET_URL = "https://waerme-kaelte-atlas.de/3d/data/ehingen/lod2/tileset.json";

const viewer = new Cesium.Viewer("cesiumContainer", {
  timeline: false,
  animation: false,
  baseLayerPicker: false,
  infoBox: false,
  selectionIndicator: false,
  navigationHelpButton: false,
});
viewer.scene.globe.depthTestAgainstTerrain = true;

// ---------------------------------------------------------------- small UI (no external dependencies)
const panel = document.createElement("div");
panel.style.cssText =
  "position:absolute;top:8px;left:8px;z-index:10;width:300px;padding:10px 12px;border-radius:6px;" +
  "background:rgba(30,32,38,.88);color:#eee;font:13px/1.4 sans-serif";
panel.innerHTML = `
  <b>HeatTwin3D – Ehingen (Donau)</b>
  <div style="margin:6px 0 4px">Colour by
    <select id="ht-mode" style="width:100%;margin-top:2px">
      <option value="spec">Specific heat demand (kWh/m²·a)</option>
      <option value="scenario">Heat supply scenario (year below)</option>
      <option value="age">Construction age</option>
      <option value="pv">PV potential per roof face</option>
      <option value="confidence">Heat-data match confidence</option>
    </select>
  </div>
  <div id="ht-year-row" style="display:none">Year <b id="ht-year-label">2035</b>
    <input id="ht-year" type="range" min="2025" max="2045" step="5" value="2035" style="width:100%"></div>
  <div id="ht-legend" style="margin-top:6px"></div>
  <div id="ht-info" style="margin-top:8px;border-top:1px solid #555;padding-top:6px">Click a building.</div>
  <div id="ht-msg" style="color:#f99"></div>`;
viewer.container.appendChild(panel);
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- styles on the 3D Tiles metadata
const SPEC = { breaks: [50, 100, 150, 200, 250], colors: ["#1a9850", "#91cf60", "#d9ef8b", "#fee08b", "#fc8d59", "#d73027"] };
const AGE = {
  classes: ["vor1860", "1860_1918", "1919_1948", "1949_1957", "1958_1968", "1969_1978", "1979_1983", "1984_1994", "1995_2001", "2002_2009", "2010_nach"],
  colors: ["#543005", "#8c510a", "#bf812d", "#dfc27d", "#f6e8c3", "#f5f5f5", "#c7eae5", "#80cdc1", "#35978f", "#01665e", "#003c30"],
};
const PATH = {
  netz: ["#d7301f", "heat network (connected)"], netz_later: ["#fcbba1", "heat network (later)"],
  netz_option: ["#8856a7", "network option (connected)"], netz_option_later: ["#d4b9da", "network option (later)"],
  ews: ["#1a9850", "borehole heat pump"], ews_pruefen: ["#fee08b", "borehole heat pump, check"],
  luft_wp: ["#4575b4", "air-source heat pump"], kein_bedarf: ["#bdbdbd", "no heat demand"],
};
const PV = { good: "#e31a1c", medium: "#feb24c", poor: "#ffffb2", unsuitable: "#4b5563" };
const CONF = { high: "#1a9850", medium: "#fee08b", low: "#d73027" };
const GREY = "#9ca3af";
const col = (hex) => `color("${hex}")`;

function styleFor(mode, year) {
  let conditions;
  if (mode === "spec") {
    conditions = [["${specific_heat_kwh_m2a} === undefined || ${specific_heat_kwh_m2a} < 0", col(GREY)]];
    SPEC.breaks.forEach((b, i) => conditions.push([`\${specific_heat_kwh_m2a} <= ${b}`, col(SPEC.colors[i])]));
    conditions.push(["true", col(SPEC.colors.at(-1))]);
  } else if (mode === "scenario") {
    conditions = [
      [`\${heat_path} === "netz" && \${connect_year} <= ${year}`, col(PATH.netz[0])],
      ['${heat_path} === "netz"', col(PATH.netz_later[0])],
      [`\${heat_path} === "netz_option" && \${connect_year} <= ${year}`, col(PATH.netz_option[0])],
      ['${heat_path} === "netz_option"', col(PATH.netz_option_later[0])],
      ['${heat_path} === "ews"', col(PATH.ews[0])],
      ['${heat_path} === "ews_pruefen"', col(PATH.ews_pruefen[0])],
      ['${heat_path} === "luft_wp"', col(PATH.luft_wp[0])],
      ["true", col(PATH.kein_bedarf[0])],
    ];
  } else if (mode === "age") {
    conditions = AGE.classes.map((a, i) => [`\${baualter} === "${a}"`, col(AGE.colors[i])]);
    conditions.push(["true", col(GREY)]);
  } else if (mode === "pv") {
    // feature ID set "roof_surface": walls neutral, roof faces by PV class
    conditions = [['${surface_type} === "wall_group"', col("#d9d9d9")],
      ...Object.entries(PV).map(([k, v]) => [`\${pv_class} === "${k}"`, col(v)]), ["true", col(GREY)]];
  } else {
    conditions = [...Object.entries(CONF).map(([k, v]) => [`\${confidence} === "${k}"`, col(v)]), ["true", col(GREY)]];
  }
  return new Cesium.Cesium3DTileStyle({ color: { conditions } });
}

function legend(mode, year) {
  const row = (c, t) => `<div><span style="display:inline-block;width:12px;height:12px;background:${c};margin-right:6px;vertical-align:-1px"></span>${t}</div>`;
  if (mode === "spec") {
    let lo = 0;
    return SPEC.colors.map((c, i) => { const hi = SPEC.breaks[i]; const r = row(c, hi ? `${lo} – ${hi}` : `> ${lo}`); lo = hi; return r; }).join("") + row(GREY, "no heat data");
  }
  if (mode === "scenario") return `<div>Supply path in ${year} (illustrative scenario)</div>` + Object.values(PATH).map(([c, t]) => row(c, t)).join("");
  if (mode === "age") return row(AGE.colors[0], "before 1860") + row(AGE.colors[5], "1969–1978") + row(AGE.colors.at(-1), "2010 and later") + row(GREY, "unknown");
  if (mode === "pv") return Object.entries(PV).map(([k, v]) => row(v, k)).join("") + row("#d9d9d9", "walls") + "<div style='color:#bbb'>Screening model, no shading.</div>";
  return Object.entries(CONF).map(([k, v]) => row(v, k)).join("") + row(GREY, "no heat data");
}

// ---------------------------------------------------------------- load terrain and tiles, with error handling
const msg = (t) => { $("ht-msg").textContent = t; };
const terrain = Cesium.Terrain.fromWorldTerrain();
terrain.errorEvent.addEventListener((e) => {
  msg(`Cesium World Terrain not available (${e?.message ?? e}); buildings float above the ellipsoid.`);
});
viewer.scene.setTerrain(terrain);

let tileset;
try {
  tileset = await Cesium.Cesium3DTileset.fromUrl(TILESET_URL, { featureIdLabel: "building" });
  viewer.scene.primitives.add(tileset);
  tileset.tileFailed.addEventListener((e) => msg(`A tile failed to load: ${e.url}`));
} catch (e) {
  msg(`Could not load the HeatTwin3D tileset: ${e.message}`);
  throw e;
}

function apply() {
  const mode = $("ht-mode").value;
  const year = Number($("ht-year").value);
  $("ht-year-row").style.display = mode === "scenario" ? "block" : "none";
  $("ht-year-label").textContent = year;
  // the feature ID set decides what is styled and picked: whole buildings or single roof faces
  tileset.featureIdLabel = mode === "pv" ? "roof_surface" : "building";
  tileset.style = styleFor(mode, year);
  $("ht-legend").innerHTML = legend(mode, year);
}
$("ht-mode").addEventListener("change", apply);
$("ht-year").addEventListener("input", apply);
apply();

// ---------------------------------------------------------------- picking: metadata of the clicked feature
const fmt = (v, unit) => (typeof v === "number" && v >= 0 ? `${Math.round(v).toLocaleString("en")} ${unit}` : "–");
const esc = (s) => String(s === undefined || s === "" ? "–" : s).replace(/[<&]/g, (c) => (c === "<" ? "&lt;" : "&amp;"));
let selected;
new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas).setInputAction((click) => {
  if (selected) { selected.feature.color = selected.color; selected = undefined; }
  const f = viewer.scene.pick(click.position);
  if (!(f instanceof Cesium.Cesium3DTileFeature)) { $("ht-info").textContent = "Click a building."; return; }
  selected = { feature: f, color: Cesium.Color.clone(f.color) };
  f.color = Cesium.Color.CYAN;
  const g = (k) => (f.hasProperty(k) ? f.getProperty(k) : undefined);
  const rows = tileset.featureIdLabel === "roof_surface"
    ? [["Roof face", g("surface_id")], ["Tilt / azimuth", `${fmt(g("tilt_deg"), "°")} / ${fmt(g("azimuth_deg"), "°")}`],
      ["Area", fmt(g("area_m2"), "m²")], ["PV class", g("pv_class")], ["PV yield", fmt(g("pv_kwh_a"), "kWh/a")]]
    : [["Address", g("address")], ["Use", g("function_label")], ["Construction age", g("baualter")],
      ["Heat demand", fmt(g("heat_demand_cal_kwh_a"), "kWh/a")], ["Specific", fmt(g("specific_heat_kwh_m2a"), "kWh/m²·a")],
      ["Supply path", `${g("heat_path") ?? "–"}${g("connect_year") ? ` (${g("connect_year")})` : ""}`],
      ["Confidence", g("confidence")], ["Data gap", g("data_gap")], ["Source", g("source")]];
  $("ht-info").innerHTML = rows.map(([k, v]) => `<div><span style="color:#aaa">${k}:</span> ${esc(v)}</div>`).join("");
}, Cesium.ScreenSpaceEventType.LEFT_CLICK);

// ---------------------------------------------------------------- camera: old town, looking north-east
viewer.camera.flyTo({
  destination: Cesium.Cartesian3.fromDegrees(9.716, 48.272, 1150),
  orientation: { heading: Cesium.Math.toRadians(35), pitch: Cesium.Math.toRadians(-32), roll: 0 },
  duration: 2,
});
