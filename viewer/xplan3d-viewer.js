/**
 * XPlan3D viewer - ES module.
 *
 *   import { mountXPlan3D } from './xplan3d-viewer.js';
 *   const app = await mountXPlan3D(document.getElementById('map3d'), {
 *     envelopesUrl: '/static/xplan3d/envelopes/tileset.json',
 *     buildingsUrl: '/static/xplan3d/buildings/tileset.json',
 *     summaryUrl:   '/static/xplan3d/summary.json',
 *     lang: 'de',            // 'de' | 'en'
 *   });
 *   // app.setLang('en'); app.setYear(2035); app.destroy();
 *
 * LoD2 city model (Deliverable D1, output of `xplan3d lod2`):
 *   lod2BaseUrl: '/static/xplan3d/lod2'   // loads summary.json + tileset_ellipsoid.json | tileset.json
 *   terrainUrl:  'https://…/layer.json-dir' // optional quantized-mesh terrain (CesiumTerrainProvider)
 *   // app.setColorBy('lod2_pv'); app.setTerrain('ellipsoid'); app.setSun({on: true, hour: 15});
 * Set envelopesUrl / buildingsUrl / summaryUrl to null to show the LoD2 model alone.
 *
 * 3D heat-planning layers (Deliverable D3, output of `xplan3d heat3d`):
 *   heat3dBaseUrl: '/static/xplan3d/heat3d' // network/, probes/, subsurface/, drilling_zones.json, summary.json
 *   // app.setHeatYear(2035); app.setUnderground(true); app.setColorBy('lod2_scenario');
 *
 * CesiumJS is taken from window.Cesium if already present, otherwise loaded
 * from a pinned CDN build (override with `cesiumBaseUrl`). No Cesium ion
 * token is needed: OSM raster tiles + ellipsoid terrain (terrain optional).
 */

export const CESIUM_VERSION = '1.147.0';
const DEFAULT_CESIUM_BASE = `https://cdn.jsdelivr.net/npm/cesium@${CESIUM_VERSION}/Build/Cesium/`;
const OSM_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const OSM_CREDIT = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>';

// Sequential palette (viridis-like) for volume headroom; grey = no headroom.
const HEADROOM_COLORS = ['#6b7280', '#3b528b', '#21918c', '#5ec962', '#fde725'];
const CONFIDENCE_COLORS = { high: '#1a9850', medium: '#fdae61', low: '#d73027' };
// Pilot dataset (real B-Plan pilot: plan outlines only)
const HEIGHT_LIMIT_CLASSES = [[7, '#c6dbef'], [10, '#6baed6'], [15, '#2171b5'], [Infinity, '#08306b']];
const NO_LIMIT_COLOR = '#9ca3af';
const HEIGHT_CHECK_COLORS = {
  within_all_zone_limits: '#1a9850', exceeds_all_zone_limits: '#d73027', depends_on_zone: '#fdae61',
  no_limit_known: '#a78bfa', outside_plans: '#d6d3d1',
};
const HEAT_COLORS = ['#ffffb2', '#fecc5c', '#fd8d3c', '#f03b20', '#bd0026'];
const ENVELOPE_ALPHA = 0.9; // multiplied with the GLB material alpha (0.6) -> ~0.54 on screen
// LoD2 city model
const SPEC_HEAT_COLORS = ['#1a9850', '#91cf60', '#d9ef8b', '#fee08b', '#fc8d59', '#d73027'];
const AGE_CLASSES = ['vor1860', '1860_1918', '1919_1948', '1949_1957', '1958_1968', '1969_1978', '1979_1983',
  '1984_1994', '1995_2001', '2002_2009', '2010_nach'];
const AGE_COLORS = ['#543005', '#8c510a', '#bf812d', '#dfc27d', '#f6e8c3', '#f5f5f5', '#c7eae5', '#80cdc1',
  '#35978f', '#01665e', '#003c30'];
const PV_COLORS = { good: '#e31a1c', medium: '#feb24c', poor: '#ffffb2', unsuitable: '#4b5563' };
const WALL_COLOR = '#d9d9d9';
const FUNCTION_COLORS = { residential: '#e6ab02', mixed_use: '#d95f02', commercial_industrial: '#7570b3',
  supply_disposal: '#1b9e77', agriculture: '#66a61e', public: '#e7298a', ancillary: '#a6761d',
  structure: '#666666', unknown: '#bdbdbd' };
const LOD2_MODES_BASE = ['lod2_heat', 'lod2_spec', 'lod2_age', 'lod2_pv', 'lod2_function'];
// D3 heat-planning layers
const PATH_COLORS = { netz: '#d7301f', netz_later: '#fcbba1', netz_option: '#8856a7', netz_option_later: '#d4b9da',
  ews: '#1a9850', ews_pruefen: '#fee08b', luft_wp: '#4575b4', kein_bedarf: '#bdbdbd' };
const DRILL_COLORS = { frei: '#1a9850', pruefen: '#fdae61', eingeschraenkt: '#f46d43', verboten: '#d73027' };
const STAGE_COLORS = { 2030: '#99000d', 2035: '#ef3b2c', 2040: '#fc9272', option: '#9e9ac8' };
const H3_LAYERS = ['network', 'probes', 'subsurface', 'sources'];
const FIT_COLORS = { passt: '#1a9850', passt_tiefer: '#fee08b', passt_nicht: '#9e4ac8', wsg_ausschluss: '#d73027',
  kein_flurstueck: '#9ca3af' };
const SOURCE_COLORS = { abwaerme: '#ff7f00', klaeranlage: '#1f78b4' };
const FEEDER_COLOR = '#ffd400';
const GC_COLORS = { consistent: '#1a9850', zone_named: '#1a9850', plan_stricter: '#91cf60', no_zone: '#d9d9d9',
  plan_silent: '#fdae61', plan_names_zone_not_in_lubw: '#fdae61', plan_permits_but_lubw_restricts: '#d73027', no_outline: '#9ca3af' };
const LGL_CREDIT_HTML = 'Datenquelle: <a href="https://www.lgl-bw.de" target="_blank" rel="noopener">LGL, www.lgl-bw.de</a>, '
  + '<a href="https://www.govdata.de/dl-de/by-2-0" target="_blank" rel="noopener">dl-de/by-2-0</a>';
// Optional terrain (quantized mesh, CesiumTerrainProvider). basemap.de 3D terrain (BKG, DGM5): URL from the BKG
// documentation "basemap.de 3D" (sg.geodatenzentrum.de/web_public/gdz/dokumentation/deu/basemap.de_3d.pdf).
// Licence of the 3D terrain service and CORS were NOT confirmed: off by default, check before public use.
const BASEMAP_TERRAIN = { id: 'basemapde', url: 'https://sgx.geodatenzentrum.de/gdz_basemapde_3d_gelaende/dgm5_4326_mesh',
  credit: '© GeoBasis-DE / <a href="https://www.bkg.bund.de" target="_blank" rel="noopener">BKG</a> (2026), basemap.de 3D Gelände (DGM5) – Lizenz prüfen' };
const SUN_DATES = [['03-21', 1], ['06-21', 2], ['09-21', 2], ['12-21', 1]]; // [MM-DD, UTC offset of Europe/Berlin]

// ------------------------------------------------------------------ i18n
const I18N = {
  de: {
    title: 'Planungsrecht in 3D',
    subtitle: 'Baurechtliche Hüllvolumen aus XPlanGML-Bebauungsplänen',
    layers: 'Ebenen',
    envelopes: 'Hüllvolumen (Bebauungsplan)',
    buildings: 'Gebäudebestand',
    colorBy: 'Einfärbung nach',
    byHeadroom: 'Volumenreserve',
    byConfidence: 'Konfidenz',
    legendHeadroom: 'Volumenreserve (m³)',
    legendConfidence: 'Konfidenz der Ableitung',
    noHeadroom: 'keine Reserve',
    why: 'Warum diese Einstufung?',
    clickHint: 'Baugebietsfläche oder Gebäude anklicken, um Herkunft und Kennzahlen zu sehen.',
    zone: 'Baugebietsteilfläche',
    building: 'Bestandsgebäude',
    source: 'Quelle',
    legal_ref: 'Rechtsgrundlage',
    confidence: 'Konfidenz',
    data_gap: 'Datenlücken / Annahmen',
    noGap: 'keine – alle Werte aus dem Plan übernommen',
    conf_high: 'hoch', conf_medium: 'mittel', conf_low: 'niedrig',
    plan_id: 'Plan-ID',
    zone_id: 'Objekt-ID (gml:id)',
    gebiet_art: 'Art der baulichen Nutzung',
    grz: 'Grundflächenzahl (GRZ)',
    gfz: 'Geschossflächenzahl (GFZ)',
    z_max: 'Zahl der Vollgeschosse (max.)',
    height_max_m: 'Höhe des Hüllvolumens',
    area_m2: 'Fläche der Baugebietsteilfläche',
    buildable_area_m2: 'Zulässige Grundfläche',
    gfa_allowed_m2: 'Zulässige Geschossfläche',
    envelope_volume_m3: 'Hüllvolumen',
    existing_volume_m3: 'Bestandsvolumen',
    headroom_m3: 'Volumenreserve',
    headroom_gfa_m2: 'Geschossflächenreserve',
    building_id: 'Gebäude-ID',
    height_m: 'Gebäudehöhe',
    footprint_area_m2: 'Grundfläche',
    figures: 'Kennzahlen',
    audit: 'Herkunft',
    scenario: 'Illustratives Wärmeszenario',
    assumption: 'ANNAHME',
    scenarioNote: 'Was-wäre-wenn-Rechnung – keine Prognose und kein Ergebnis der kommunalen Wärmeplanung nach WPG.',
    year: 'Jahr',
    buildout: 'Ausschöpfung der Geschossflächenreserve',
    addGfa: 'Zusätzliche Geschossfläche',
    addHeat: 'Zusätzlicher Wärmebedarf',
    specDemand: 'Spezifischer Wärmebedarf',
    selectedZone: 'davon ausgewählte Fläche',
    loadError: 'Fehler beim Laden',
    langSwitch: 'EN',
    none: '–',
    // pilot dataset
    pilotNotice: 'Echte Pilotdaten: nur Planumringe, keine Zonenpolygone; Werte aus der Planzeichnung (Bildauswertung/OCR).',
    notBinding: 'nicht rechtsverbindlich – Hinweis',
    byHeightLimit: 'Höhenbegrenzung (Plan)',
    byHeightCheck: 'Gebäudehöhe vs. Planwerte',
    byHeat: 'Wärmebedarf (kalibriert)',
    legendHeightLimit: 'Höchste Zonen-Höhenbegrenzung je Plan (m)',
    noLimit: 'keine Höhe ableitbar (flach dargestellt)',
    legendHeat: 'Wärmebedarf kalibriert (MWh/a)',
    missing: 'fehlt',
    plan: 'Bebauungsplan (Pilot)',
    valid_from: 'Rechtskraft (validFrom)',
    art: 'Art der Nutzung',
    zones: 'Zonen laut Planzeichnung',
    zoneCol: 'Zone', heightCol: 'Höhe', basisCol: 'Grundlage',
    rules: 'Energierelevante Festsetzungen',
    pv_rule: 'PV / Solar', heat_pump_rule: 'Wärmepumpe', geothermal_rule: 'Geothermie / Wasserschutz',
    height_limit_min_m: 'Niedrigste Zonen-Höhe', height_limit_max_m: 'Höchste Zonen-Höhe (Hülle)',
    n_buildings: 'Bestandsgebäude im Umring', n_within: 'davon unter allen Zonenwerten',
    n_depends_on_zone: 'davon zonenabhängig', n_exceeds: 'davon über allen Zonenwerten',
    heat_demand_cal_mwh_a: 'Wärmebedarf kalibriert',
    building_type: 'Gebäudetyp', address: 'Adresse', heat_demand_cal_kwh_a: 'Wärmebedarf kalibriert',
    plan_name: 'Bebauungsplan', height_check: 'Höhenvergleich',
    hc_within_all_zone_limits: 'unter allen Zonen-Höchstwerten',
    hc_exceeds_all_zone_limits: 'über allen Zonen-Höchstwerten',
    hc_depends_on_zone: 'abhängig von der (unbekannten) Zone',
    hc_no_limit_known: 'keine vergleichbare Grenze bekannt',
    hc_outside_plans: 'außerhalb der Pilotpläne',
    hcNote: 'Vergleich LoD2-Höhe mit Min/Max der Zonenwerte des Plans; Bezugspunkt und Dachform nicht geprüft. Bestandsgebäude können vor dem Plan entstanden sein.',
    back: '← Wärmeplanung',
    subtitlePilot: 'Höhenhüllen aus B-Plan-Pilotdaten (INSPIRE PLU, Planzeichnung)',
    zoomTo: 'Zu Plan springen', outline_area_m2: 'Fläche des Planumrings',
    // LoD2 city model
    titleLod2: 'Stadtmodell & Planungsrecht in 3D', titleLod2Only: 'Stadtmodell in 3D', subtitleLod2: 'LoD2-Gebäude mit Wärmebedarf und PV-Screening',
    lod2: 'Stadtmodell (LoD2)', pilotBuildings: 'Gebäudebestand (Pilot, LoD1-Blöcke)',
    grpPlan: 'Bebauungsplan (Pilot)', grpLod2: 'Stadtmodell (LoD2)',
    lod2_heat: 'Wärmebedarf kalibriert (kWh/a)', lod2_spec: 'Spez. Wärmebedarf (kWh/m²a)',
    lod2_age: 'Baualtersklasse', lod2_pv: 'PV-Potenzial je Dachfläche', lod2_function: 'Gebäudefunktion',
    legendSpec: 'Wärmebedarf kalibriert je Bezugsfläche (kWh/(m²·a))', legendAge: 'Baualter (Wärmeatlas)',
    legendPv: 'PV-Eignung je Dachfläche (Modell v1, ohne Verschattung)', legendFunction: 'Funktion (AdV-Code-Gruppe)',
    legendHeatKwh: 'Wärmebedarf kalibriert (MWh/a)',
    pv_good: 'gut', pv_medium: 'mittel', pv_poor: 'gering', pv_unsuitable: 'ungeeignet', walls: 'Wände (neutral)',
    fg_residential: 'Wohnen', fg_mixed_use: 'Wohnen gemischt', fg_commercial_industrial: 'Gewerbe/Industrie',
    fg_supply_disposal: 'Ver-/Entsorgung', fg_agriculture: 'Land-/Forstwirtschaft', fg_public: 'Öffentlich',
    fg_ancillary: 'Garage/Nebengebäude', fg_structure: 'Bauwerk', fg_unknown: 'unbekannt',
    lod2Building: 'Gebäude (LoD2)', roofFace: 'Dachfläche', noHeat: 'kein Wärmeatlas-Datensatz',
    function_label: 'Funktion', function_code: 'Funktionscode', roof_type_label: 'Dachform',
    measured_height_m: 'Gebäudehöhe (measuredHeight)', ground_nhn_m: 'Geländehöhe (NHN)', roof_area_m2: 'Dachfläche gesamt',
    gebtyp: 'Gebäudetyp', baualter: 'Baualter', heat_demand_kwh_a: 'Wärmebedarf Modell (unkalibriert)',
    specific_heat_kwh_m2a: 'Spez. Wärmebedarf', heated_area_m2: 'Bezugsfläche', pv_suitable_roof_m2: 'PV-geeignete Dachfläche',
    pv_potential_kwh_a: 'PV-Potenzial', alkis_match: 'Wärmeatlas-Zuordnung', match_iou: 'Grundriss-Übereinstimmung (IoU)',
    gebid: 'GEBID', tilt_deg: 'Neigung', azimuth_deg: 'Ausrichtung (Azimut)', area_m2_face: 'Fläche', pv_class: 'PV-Eignung',
    pv_kwh_a: 'PV-Ertrag (Modell)', yes: 'ja', no: 'nein', flat: 'flach',
    faceHint: 'Für Neigung/Ausrichtung je Dachfläche Einfärbung „PV-Potenzial je Dachfläche“ wählen.',
    pvNote: 'Einfaches Screening-Modell v1 (Fläche ≥ 10 m², Neigung ≤ 60°, nicht nach Norden; Ertrag aus Tabelle) – keine Verschattung, kein Solarkataster.',
    heightNote: 'Höhen: NHN (DHHN2016) + konstanter Geoid-Offset (Näherung).',
    terrain: 'Gelände', terrainNone: 'Ellipsoid (ohne Gelände)', terrainBasemap: 'basemap.de 3D-Gelände (BKG) – Lizenz prüfen',
    terrainCustom: 'Gelände (konfiguriert)', terrainFail: 'Gelände nicht ladbar – Ellipsoid aktiv',
    offsetApplied: 'Höhenoffset NHN→Ellipsoid', offsetEllipsoid: 'je 1-km-Kachel auf Median-Geländehöhe abgesenkt (Ellipsoid-Modus)',
    offsetTerrain: 'an Gelände angepasst', samples: 'Proben', envShift: 'B-Plan-Hüllen pauschal auf mittlere Geländehöhe gehoben',
    sun: 'Sonne & Schatten', sunNote: 'nur visuell – keine Verschattungsberechnung', shadows: 'Schatten anzeigen',
    date: 'Datum', time: 'Uhrzeit (MEZ/MESZ)', lod2Credit: 'Datenquelle: LGL, www.lgl-bw.de, dl-de/by-2-0',
    // D3 heat planning
    h3Sources: 'Wärmequellen (Abwärme, Kläranlage)', feeder: 'Zubringer von der Wärmequelle',
    src_abwaerme: 'gemeldete Abwärme (BfEE)', src_klaeranlage: 'Kläranlage', src_heat: 'gemeldete Abwärme',
    src_power: 'Leistung', src_temps: 'Temperaturniveaus', src_entries: 'gemeldete Potenziale', src_dist: 'Abstand zum Wärmenetz',
    unknownOperator: 'unbekannt – Betreiberdaten nötig',
    probe_fit: 'Passen die Sonden aufs Flurstück?', fit_passt: 'passt (Sonden ≤ 100 m)', fit_passt_tiefer: 'nur mit Sonden > 100 m (BBergG-Anzeige)',
    fit_passt_nicht: 'passt nicht – Fläche zu klein', fit_wsg_ausschluss: 'ausgeschlossen (Wasserschutzgebiet)',
    fit_kein_flurstueck: 'kein Flurstück im Datensatz', parcel: 'Flurstück', buildingsN: 'Gebäude',
    borehole_length_m: 'benötigte Bohrlänge', probes_placed: 'Sonden auf dem Flurstück', probes_fit_max: 'freie Sondenplätze (6-m-Raster)',
    coverage_share: 'Deckung der Bohrlänge', parcel_area_m2: 'Flurstücksfläche', free_area_m2: 'freie Fläche',
    probeRule: 'Regeln: 6 m Sondenabstand (VDI 4640), 3 m zur Flurstücksgrenze, 1 m zu Gebäuden; 50 W/m bei 1800 h (VDI 4640 Standardwert, Geologie nicht geprüft).',
    h3Group: 'Wärmeplanung 3D', h3Network: 'Wärmenetz-Ausbau (Szenario)', h3Probes: 'Erdwärmesonden',
    h3Subsurface: 'Wasserschutzgebiete (Untergrund)', underground: 'Untergrund-Ansicht (Gelände durchsichtig)',
    flyUnder: 'Blick unter die Stadt', lod2_scenario: 'Wärmewende-Szenario (Jahr)', grpScenario: 'Wärmeplanung',
    wende: 'Wärmewende 2025–2045', tabWende: 'Wärmewende', tabBplan: 'Neubau (B-Plan)',
    wendeShort: 'Illustratives Szenario; CO₂-Pfad aus dem Wärmeplanungsmodell (WPG § 17). Details: Legende.',
    wendeNote: 'ILLUSTRATIV – keine Entscheidung der Kommune. Ausbaujahre, Trassen und Sondenauslegung sind Annahmen (Parameter in heat3d/summary.json); Wasserschutzzonen und Wärmedaten sind amtliche bzw. abgeleitete Eingangsdaten.',
    preset: 'CO₂-Pfad des Wärmeplanungsmodells', preset_trend: 'Trend', preset_zielpfad: 'Zielpfad (klimaneutral 2045)',
    co2: 'CO₂ Wärme (gesamte Stadt)', reduction: 'Minderung ggü. Basisjahr', trench: 'Wärmenetz-Trassen',
    trenchOpt: 'optional (Prüfgebiete)', connected: 'Gebäude am Wärmenetz', heatConnected: 'Wärmebedarf am Netz',
    ofModel: 'des Wärmebedarfs im 3D-Modell', baseYear: 'Basis', sourceModel: 'Quelle CO₂-Pfad',
    path_netz: 'Wärmenetz – angeschlossen', path_netz_later: 'Wärmenetz – Anschluss später',
    path_netz_option: 'Netz-Option (Prüfgebiet) – angeschlossen', path_netz_option_later: 'Netz-Option (Prüfgebiet) – später',
    path_ews: 'dezentral: Erdwärmesonde möglich', path_ews_pruefen: 'dezentral: Erdwärmesonde genehmigungspflichtig',
    path_luft_wp: 'dezentral: Luft-WP (Sonde ausgeschlossen oder passt nicht)', path_kein_bedarf: 'kein Wärmebedarf',
    drill_frei: 'keine WSG-Zone (Geologie nicht geprüft)', drill_pruefen: 'WSG Zone III: Einzelfallprüfung',
    drill_eingeschraenkt: 'WSG Zone IIB: i. d. R. unzulässig', drill_verboten: 'WSG Zone I/II: ausgeschlossen',
    legendScenario: 'Versorgungspfad der Gebäude im Jahr', legendNetwork: 'Trassen nach Ausbaujahr', stageOption: 'Option 2045',
    legendProbes: 'Erdwärmesonden je Flurstück (echte Lage und Tiefe):',
    h3Info: 'Wärmeplanung (Szenario)', heat_path: 'Versorgungspfad', connect_year: 'Netzanschluss im Jahr',
    drill_class: 'Erdwärmesonde (WSG)', probes_needed: 'Sonden nötig (Annahme)', heat_area_id: 'Wärmeversorgungsgebiet',
    seg: 'Wärmenetz-Trasse', probe: 'Erdwärmesondenfeld', zoneWsg: 'Wasserschutzgebietszone',
    street_name: 'Straße', area_name: 'Gebiet', line_density_mwh_m_a: 'Wärmeliniendichte', length_m: 'Trassenlänge',
    build_year: 'Ausbaujahr', optional: 'optional (Prüfgebiet)', connected_buildings: 'angeschlossene Gebäude',
    connected_heat_mwh_a: 'angeschlossener Wärmebedarf', ground_heat_kwh_a: 'Entzug aus dem Untergrund',
    probe_depth_m: 'Sondentiefe', restriction_label: 'Folge für Erdwärmesonden', zone_raw: 'Zone', area_km2: 'Fläche im Modell',
    depth_m: 'dargestellte Tiefe', areaVerdict: 'Bewertung des Gebiets', areaSupply: 'Wärmequelle (Modell)',
    lcohNet: 'Wärmegestehungskosten Netz', lcohDez: 'Wärmegestehungskosten dezentral',
    geothermal_check: 'Erdwärme-Regel des Plans vs. LUBW', lubw_drill_classes: 'LUBW-Zonen im Plangebiet', ground_nhn_plan: 'Geländehöhe (Median)',
    gc_consistent: 'stimmt mit LUBW-Zone überein', gc_plan_stricter: 'Plan strenger als die LUBW-Zone (Plan maßgeblich)',
    gc_plan_silent: 'Plan nennt keine Regel – LUBW-Zone beachten', gc_plan_permits_but_lubw_restricts: 'Widerspruch: Plan erlaubt, LUBW schränkt ein',
    gc_zone_named: 'WSG im Plan genannt, liegt laut LUBW in der Zone', gc_plan_names_zone_not_in_lubw: 'Plan nennt WSG, LUBW-Layer ohne Zone – prüfen',
    gc_no_zone: 'keine WSG-Zone', gc_no_outline: 'kein Umring',
    envShiftTerrain: 'B-Plan-Hüllen und Blöcke auf das lokale Gelände gesetzt (LoD2-Bodenhöhen)',
    undergroundHint: 'Kamera flach neigen oder unter die Oberfläche zoomen; Sondentiefe je Flurstück berechnet.',
    h3Credit: 'Wasserschutzgebiete: LUBW · Wärmeliniendichte: Wärmeatlas BW · Flurstücke: ALKIS/LGL (dl-de/by-2-0) · Abwärme: BfEE', year: 'Jahr',
  },
  en: {
    title: 'Planning Law in 3D',
    subtitle: 'Regulatory envelopes from XPlanGML development plans',
    layers: 'Layers',
    envelopes: 'Regulatory envelopes (B-Plan)',
    buildings: 'Existing buildings',
    colorBy: 'Colour by',
    byHeadroom: 'Volume headroom',
    byConfidence: 'Confidence',
    legendHeadroom: 'Volume headroom (m³)',
    legendConfidence: 'Confidence of derivation',
    noHeadroom: 'no headroom',
    why: 'Why this classification?',
    clickHint: 'Click a zone or building to see its provenance and figures.',
    zone: 'Building zone (BP_BaugebietsTeilFlaeche)',
    building: 'Existing building',
    source: 'Source',
    legal_ref: 'Legal basis',
    confidence: 'Confidence',
    data_gap: 'Data gaps / assumptions',
    noGap: 'none – all values taken from the plan',
    conf_high: 'high', conf_medium: 'medium', conf_low: 'low',
    plan_id: 'Plan ID',
    zone_id: 'Object ID (gml:id)',
    gebiet_art: 'Type of land use',
    grz: 'Site coverage ratio (GRZ)',
    gfz: 'Floor area ratio (GFZ)',
    z_max: 'Max. number of full storeys (Z)',
    height_max_m: 'Envelope height',
    area_m2: 'Zone area',
    buildable_area_m2: 'Permitted ground coverage',
    gfa_allowed_m2: 'Permitted gross floor area',
    envelope_volume_m3: 'Envelope volume',
    existing_volume_m3: 'Existing volume',
    headroom_m3: 'Volume headroom',
    headroom_gfa_m2: 'Floor-area headroom',
    building_id: 'Building ID',
    height_m: 'Building height',
    footprint_area_m2: 'Footprint area',
    figures: 'Figures',
    audit: 'Provenance',
    scenario: 'Illustrative heat scenario',
    assumption: 'ASSUMPTION',
    scenarioNote: 'What-if calculation – not a forecast and not a result of municipal heat planning under the WPG.',
    year: 'Year',
    buildout: 'Build-out of floor-area headroom',
    addGfa: 'Additional floor area',
    addHeat: 'Additional heat demand',
    specDemand: 'Specific heat demand',
    selectedZone: 'of which selected zone',
    loadError: 'Loading failed',
    langSwitch: 'DE',
    none: '–',
    // pilot dataset
    pilotNotice: 'Real pilot data: plan outlines only, no zone polygons; values read from the plan drawing (image analysis/OCR).',
    notBinding: 'not legally binding – for information only (Hinweis)',
    byHeightLimit: 'Height limit (plan)',
    byHeightCheck: 'Building height vs. plan values',
    byHeat: 'Heat demand (calibrated)',
    legendHeightLimit: 'Highest zone height limit per plan (m)',
    noLimit: 'no height derivable (drawn flat)',
    legendHeat: 'Calibrated heat demand (MWh/a)',
    missing: 'missing',
    plan: 'Development plan (pilot)',
    valid_from: 'In force since (validFrom)',
    art: 'Type of use',
    zones: 'Zones according to the plan drawing',
    zoneCol: 'Zone', heightCol: 'Height', basisCol: 'Basis',
    rules: 'Energy-related provisions',
    pv_rule: 'PV / solar', heat_pump_rule: 'Heat pump', geothermal_rule: 'Geothermal / water protection',
    height_limit_min_m: 'Lowest zone height', height_limit_max_m: 'Highest zone height (envelope)',
    n_buildings: 'Existing buildings inside outline', n_within: 'of which below all zone limits',
    n_depends_on_zone: 'of which zone-dependent', n_exceeds: 'of which above all zone limits',
    heat_demand_cal_mwh_a: 'Calibrated heat demand',
    building_type: 'Building type', address: 'Address', heat_demand_cal_kwh_a: 'Calibrated heat demand',
    plan_name: 'Development plan', height_check: 'Height check',
    hc_within_all_zone_limits: 'below all zone limits',
    hc_exceeds_all_zone_limits: 'above all zone limits',
    hc_depends_on_zone: 'depends on the (unknown) zone',
    hc_no_limit_known: 'no comparable limit known',
    hc_outside_plans: 'outside the pilot plans',
    hcNote: 'LoD2 height compared with the min/max zone values of the plan; reference point and roof type not checked. Existing buildings may predate the plan.',
    back: '← Heat planning',
    subtitlePilot: 'Height envelopes from B-Plan pilot data (INSPIRE PLU, plan drawing)',
    zoomTo: 'Go to plan', outline_area_m2: 'Plan outline area',
    // LoD2 city model
    titleLod2: 'City model & planning law in 3D', titleLod2Only: 'City model in 3D', subtitleLod2: 'LoD2 buildings with heat demand and PV screening',
    lod2: 'City model (LoD2)', pilotBuildings: 'Existing buildings (pilot, LoD1 blocks)',
    grpPlan: 'Development plan (pilot)', grpLod2: 'City model (LoD2)',
    lod2_heat: 'Calibrated heat demand (kWh/a)', lod2_spec: 'Specific heat demand (kWh/m²a)',
    lod2_age: 'Construction age class', lod2_pv: 'PV potential per roof face', lod2_function: 'Building function',
    legendSpec: 'Calibrated heat demand per reference area (kWh/(m²·a))', legendAge: 'Construction age (Wärmeatlas)',
    legendPv: 'PV suitability per roof face (model v1, no shading)', legendFunction: 'Function (AdV code group)',
    legendHeatKwh: 'Calibrated heat demand (MWh/a)',
    pv_good: 'good', pv_medium: 'medium', pv_poor: 'poor', pv_unsuitable: 'unsuitable', walls: 'walls (neutral)',
    fg_residential: 'residential', fg_mixed_use: 'mixed use with housing', fg_commercial_industrial: 'commercial/industrial',
    fg_supply_disposal: 'utilities', fg_agriculture: 'agriculture/forestry', fg_public: 'public',
    fg_ancillary: 'garage/ancillary', fg_structure: 'structure (Bauwerk)', fg_unknown: 'unknown',
    lod2Building: 'Building (LoD2)', roofFace: 'Roof face', noHeat: 'no Wärmeatlas record',
    function_label: 'Function', function_code: 'Function code', roof_type_label: 'Roof type',
    measured_height_m: 'Building height (measuredHeight)', ground_nhn_m: 'Ground height (NHN)', roof_area_m2: 'Total roof area',
    gebtyp: 'Building type', baualter: 'Construction age', heat_demand_kwh_a: 'Model heat demand (uncalibrated)',
    specific_heat_kwh_m2a: 'Specific heat demand', heated_area_m2: 'Reference area', pv_suitable_roof_m2: 'PV-suitable roof area',
    pv_potential_kwh_a: 'PV potential', alkis_match: 'Wärmeatlas match', match_iou: 'Footprint agreement (IoU)',
    gebid: 'GEBID', tilt_deg: 'Tilt', azimuth_deg: 'Orientation (azimuth)', area_m2_face: 'Area', pv_class: 'PV suitability',
    pv_kwh_a: 'PV yield (model)', yes: 'yes', no: 'no', flat: 'flat',
    faceHint: 'Choose the colour mode "PV potential per roof face" for tilt/orientation per roof face.',
    pvNote: 'Simple screening model v1 (area ≥ 10 m², tilt ≤ 60°, not north-facing; yield from a lookup table) – no shading, not a solar cadastre.',
    heightNote: 'Heights: NHN (DHHN2016) + constant geoid offset (approximation).',
    terrain: 'Terrain', terrainNone: 'Ellipsoid (no terrain)', terrainBasemap: 'basemap.de 3D terrain (BKG) – check licence',
    terrainCustom: 'Terrain (configured)', terrainFail: 'Terrain could not be loaded – ellipsoid active',
    offsetApplied: 'Height offset NHN→ellipsoid', offsetEllipsoid: 'each 1 km tile lowered by its median ground height (ellipsoid mode)',
    offsetTerrain: 'aligned to terrain', samples: 'samples', envShift: 'B-Plan envelopes raised to the mean terrain height (approx.)',
    sun: 'Sun & shadows', sunNote: 'visual only – not a shading analysis', shadows: 'show shadows',
    date: 'Date', time: 'Time (CET/CEST)', lod2Credit: 'Data source: LGL, www.lgl-bw.de, dl-de/by-2-0',
    // D3 heat planning
    h3Sources: 'Heat sources (waste heat, wastewater plant)', feeder: 'Feeder from the heat source',
    src_abwaerme: 'reported waste heat (BfEE)', src_klaeranlage: 'Wastewater plant', src_heat: 'Reported waste heat',
    src_power: 'Power', src_temps: 'Temperature levels', src_entries: 'Reported potentials', src_dist: 'Distance to the network',
    unknownOperator: 'unknown – operator data needed',
    probe_fit: 'Do the probes fit on the parcel?', fit_passt: 'fits (probes ≤ 100 m)', fit_passt_tiefer: 'only with probes > 100 m (mining-law notification)',
    fit_passt_nicht: 'does not fit – area too small', fit_wsg_ausschluss: 'excluded (water protection zone)',
    fit_kein_flurstueck: 'no parcel in the data set', parcel: 'Parcel', buildingsN: 'buildings',
    borehole_length_m: 'Borehole length needed', probes_placed: 'Probes on the parcel', probes_fit_max: 'Free probe positions (6 m grid)',
    coverage_share: 'Share of the length covered', parcel_area_m2: 'Parcel area', free_area_m2: 'Free area',
    probeRule: 'Rules: 6 m between probes (VDI 4640), 3 m to the parcel boundary, 1 m to buildings; 50 W/m at 1800 h (VDI 4640 standard value, geology not checked).',
    h3Group: 'Heat planning in 3D', h3Network: 'Heat network expansion (scenario)', h3Probes: 'Borehole heat exchangers',
    h3Subsurface: 'Water protection zones (underground)', underground: 'Underground view (transparent ground)',
    flyUnder: 'Look below the city', lod2_scenario: 'Heat transition scenario (year)', grpScenario: 'Heat planning',
    wende: 'Heat transition 2025–2045', tabWende: 'Heat transition', tabBplan: 'New build (B-Plan)',
    wendeShort: 'Illustrative scenario; CO₂ path from the heat-planning model (WPG § 17). Details: legend.',
    wendeNote: 'ILLUSTRATIVE – not a municipal decision. Build years, routes and probe sizing are assumptions (parameters in heat3d/summary.json); water protection zones and heat data are official or derived inputs.',
    preset: 'CO₂ path of the heat-planning model', preset_trend: 'Trend', preset_zielpfad: 'Target path (climate-neutral 2045)',
    co2: 'Heat CO₂ (whole city)', reduction: 'Reduction vs. base year', trench: 'Heat network trenches',
    trenchOpt: 'optional (review areas)', connected: 'Buildings on the network', heatConnected: 'Heat demand on the network',
    ofModel: 'of the heat demand in the 3D model', baseYear: 'base', sourceModel: 'Source of CO₂ path',
    path_netz: 'Heat network – connected', path_netz_later: 'Heat network – connected later',
    path_netz_option: 'Network option (review area) – connected', path_netz_option_later: 'Network option (review area) – later',
    path_ews: 'decentral: borehole possible', path_ews_pruefen: 'decentral: borehole needs a permit',
    path_luft_wp: 'decentral: air-source HP (borehole excluded or does not fit)', path_kein_bedarf: 'no heat demand',
    drill_frei: 'no protection zone (geology not checked)', drill_pruefen: 'Zone III: case-by-case permit',
    drill_eingeschraenkt: 'Zone IIB: as a rule not permitted', drill_verboten: 'Zone I/II: excluded',
    legendScenario: 'Supply path of the buildings in', legendNetwork: 'Trenches by build year', stageOption: 'option 2045',
    legendProbes: 'Borehole fields per parcel (actual position and depth):',
    h3Info: 'Heat planning (scenario)', heat_path: 'Supply path', connect_year: 'Network connection in',
    drill_class: 'Borehole (protection zone)', probes_needed: 'Probes needed (assumption)', heat_area_id: 'Heat supply area',
    seg: 'Heat network trench', probe: 'Borehole field', zoneWsg: 'Water protection zone',
    street_name: 'Street', area_name: 'Area', line_density_mwh_m_a: 'Heat line density', length_m: 'Trench length',
    build_year: 'Build year', optional: 'optional (review area)', connected_buildings: 'Connected buildings',
    connected_heat_mwh_a: 'Connected heat demand', ground_heat_kwh_a: 'Heat drawn from the ground',
    probe_depth_m: 'Probe depth', restriction_label: 'Consequence for boreholes', zone_raw: 'Zone', area_km2: 'Area in the model',
    depth_m: 'Drawn depth', areaVerdict: 'Assessment of the area', areaSupply: 'Heat source (model)',
    lcohNet: 'Levelised cost of heat, network', lcohDez: 'Levelised cost of heat, decentral',
    geothermal_check: 'Plan rule on geothermal vs. LUBW', lubw_drill_classes: 'LUBW zones in the plan area', ground_nhn_plan: 'Ground height (median)',
    gc_consistent: 'consistent with the LUBW zone', gc_plan_stricter: 'plan stricter than the LUBW zone (plan governs)',
    gc_plan_silent: 'plan has no rule – observe the LUBW zone', gc_plan_permits_but_lubw_restricts: 'conflict: plan permits, LUBW restricts',
    gc_zone_named: 'plan names the zone, LUBW confirms', gc_plan_names_zone_not_in_lubw: 'plan names a zone, LUBW layer has none – check',
    gc_no_zone: 'no protection zone', gc_no_outline: 'no outline',
    envShiftTerrain: 'B-Plan envelopes and blocks placed on the local ground (LoD2 ground heights)',
    undergroundHint: 'Tilt the camera or zoom below the surface; probe depth computed per parcel.',
    h3Credit: 'Water protection zones: LUBW · heat line density: Wärmeatlas BW · parcels: ALKIS/LGL (dl-de/by-2-0) · waste heat: BfEE', year: 'Year',
  },
};

const UNITS = {
  height_max_m: 'm', height_m: 'm', area_m2: 'm²', buildable_area_m2: 'm²', gfa_allowed_m2: 'm²',
  envelope_volume_m3: 'm³', existing_volume_m3: 'm³', headroom_m3: 'm³', headroom_gfa_m2: 'm²',
  footprint_area_m2: 'm²', height_limit_min_m: 'm', height_limit_max_m: 'm', heat_demand_cal_mwh_a: 'MWh/a',
  heat_demand_cal_kwh_a: 'kWh/a', measured_height_m: 'm', ground_nhn_m: 'm NHN', roof_area_m2: 'm²',
  heat_demand_kwh_a: 'kWh/a', specific_heat_kwh_m2a: 'kWh/(m²·a)', heated_area_m2: 'm²', pv_suitable_roof_m2: 'm²',
  pv_potential_kwh_a: 'kWh/a', tilt_deg: '°', azimuth_deg: '°', area_m2_face: 'm²', pv_kwh_a: 'kWh/a',
  line_density_mwh_m_a: 'MWh/(m·a)', length_m: 'm', connected_heat_mwh_a: 'MWh/a', ground_heat_kwh_a: 'kWh/a',
  probe_depth_m: 'm', area_km2: 'km²', depth_m: 'm', ground_nhn_plan: 'm NHN',
};
const LOD2_FIGURES = ['address', 'function_label', 'gebtyp', 'baualter', 'roof_type_label', 'measured_height_m',
  'ground_nhn_m', 'footprint_area_m2', 'roof_area_m2', 'heat_demand_cal_kwh_a', 'heat_demand_kwh_a', 'heated_area_m2',
  'specific_heat_kwh_m2a'];
const LOD2_NODATA = new Set(['measured_height_m', 'heat_demand_cal_kwh_a', 'heat_demand_kwh_a', 'specific_heat_kwh_m2a',
  'heated_area_m2', 'match_iou', 'tilt_deg', 'azimuth_deg']);
const ZONE_FIGURES = ['gebiet_art', 'grz', 'gfz', 'z_max', 'height_max_m', 'area_m2', 'buildable_area_m2',
  'gfa_allowed_m2', 'envelope_volume_m3', 'existing_volume_m3', 'headroom_m3', 'headroom_gfa_m2'];
const BUILDING_FIGURES = ['height_m', 'footprint_area_m2'];
const PILOT_PLAN_FIGURES = ['height_limit_min_m', 'height_limit_max_m', 'outline_area_m2', 'n_buildings', 'n_within',
  'n_depends_on_zone', 'n_exceeds', 'heat_demand_cal_mwh_a'];
const PILOT_BUILDING_FIGURES = ['building_type', 'address', 'height_m', 'heat_demand_cal_kwh_a', 'plan_name'];
const NODATA_KEYS = new Set(['z_max', 'height_limit_min_m', 'height_limit_max_m', 'envelope_height_m', 'height_m',
  'heat_demand_cal_kwh_a']);

// ------------------------------------------------------------------ helpers
function loadCesium(base) {
  if (window.Cesium) return Promise.resolve(window.Cesium);
  window.CESIUM_BASE_URL = base;
  if (!document.querySelector('link[data-xplan3d-cesium]')) {
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = `${base}Widgets/widgets.css`;
    css.dataset.xplan3dCesium = '1';
    document.head.appendChild(css);
  }
  return new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = `${base}Cesium.js`;
    s.onload = () => resolve(window.Cesium);
    s.onerror = () => reject(new Error(`CesiumJS could not be loaded from ${base}`));
    document.head.appendChild(s);
  });
}

function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const c of children) if (c != null) e.append(c);  // strings become text nodes (no HTML injection)
  return e;
}

function quantileBreaks(values, n) {
  const v = values.filter((x) => x > 0).sort((a, b) => a - b);
  if (!v.length) return [];
  const out = [];
  for (let i = 1; i < n; i++) out.push(v[Math.min(v.length - 1, Math.floor((i * v.length) / n))]);
  return [...new Set(out)];
}

const STYLE_ID = 'xplan3d-style';
const CSS = `
.x3d-root{position:relative;width:100%;height:100%;overflow:hidden;font:13px/1.4 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  --x3d-bg:rgba(17,24,39,.92);--x3d-fg:#e5e7eb;--x3d-mute:#9ca3af;--x3d-line:#374151;--x3d-acc:#38bdf8;--x3d-warn:#fbbf24}
.x3d-globe{position:absolute;inset:0}
/* Dark theme applies to the UI panels only - the basemap canvas is never filtered. */
.x3d-panel{position:absolute;z-index:2;background:var(--x3d-bg);color:var(--x3d-fg);border:1px solid var(--x3d-line);
  border-radius:8px;padding:10px 12px;box-shadow:0 4px 16px rgba(0,0,0,.35);backdrop-filter:blur(4px)}
.x3d-panel h1{font-size:15px;margin:0 28px 2px 0}.x3d-panel h2{font-size:13px;margin:10px 0 4px;color:var(--x3d-acc)}
.x3d-panel .x3d-sub{color:var(--x3d-mute);font-size:12px;margin-bottom:6px}
.x3d-ctl{top:10px;left:10px;width:270px;max-height:calc(100% - 150px);overflow:auto}
.x3d-sun{left:10px;bottom:28px;width:270px}
.x3d-sun input[type=range]{width:100%;accent-color:var(--x3d-acc)}
.x3d-credit{color:var(--x3d-mute);font-size:10px;margin:0 0 4px 22px}.x3d-credit a{color:var(--x3d-mute)}
.x3d-info{top:52px;right:10px;width:330px;max-height:calc(100% - 80px);overflow:auto}
.x3d-scn{left:10px;bottom:28px;width:420px;max-width:calc(100% - 20px)}
.x3d-panel label{display:flex;align-items:center;gap:6px;margin:2px 0;cursor:pointer}
.x3d-panel select{max-width:100%}
.x3d-panel select,.x3d-panel button{background:#1f2937;color:var(--x3d-fg);border:1px solid var(--x3d-line);border-radius:4px;padding:2px 6px;font:inherit}
.x3d-lang{position:absolute;top:8px;right:8px;cursor:pointer}
.x3d-legend div{display:flex;align-items:center;gap:6px;font-size:12px}
.x3d-sw{width:14px;height:10px;border-radius:2px;display:inline-block;border:1px solid rgba(255,255,255,.25)}
.x3d-tbl{width:100%;border-collapse:collapse;font-size:12px}.x3d-tbl td{padding:2px 0;border-bottom:1px solid var(--x3d-line);vertical-align:top}
.x3d-tbl td:last-child{text-align:right;padding-left:8px;font-variant-numeric:tabular-nums;word-break:break-word}
.x3d-badge{display:inline-block;padding:0 6px;border-radius:9px;font-size:11px;font-weight:600;color:#111}
.x3d-assume{background:var(--x3d-warn);color:#111;font-size:10px;font-weight:700;padding:0 4px;border-radius:3px;margin-left:4px}
.x3d-note{color:var(--x3d-mute);font-size:11px;margin-top:4px}
.x3d-synth{background:#7c2d12;color:#fed7aa;font-weight:600;font-size:11px;padding:3px 6px;border-radius:4px;margin:4px 0}
.x3d-scn input[type=range]{width:100%;accent-color:var(--x3d-acc)}
.x3d-ticks{display:flex;justify-content:space-between;color:var(--x3d-mute);font-size:11px}
.x3d-big{font-size:18px;font-weight:600}
.x3d-err{color:#fca5a5}
.x3d-binding{background:#7f1d1d;color:#fecaca;font-weight:700;font-size:12px;padding:4px 8px;border-radius:4px;margin:6px 0;border:1px solid #f87171}
.x3d-pilot{background:#1e3a5f;color:#bfdbfe;font-size:11px;padding:3px 6px;border-radius:4px;margin:4px 0}
.x3d-ztbl{width:100%;border-collapse:collapse;font-size:11px}.x3d-ztbl th{color:var(--x3d-mute);font-weight:600;text-align:left}
.x3d-ztbl td,.x3d-ztbl th{padding:2px 4px 2px 0;border-bottom:1px solid var(--x3d-line);vertical-align:top}
.x3d-gaps{margin:2px 0 0 16px;padding:0;font-size:11px;color:var(--x3d-mute)}
.x3d-tabs{display:flex;gap:4px;margin:0 28px 6px 0}.x3d-tabs button{cursor:pointer}.x3d-tabs .on{border-color:var(--x3d-acc);color:var(--x3d-acc)}
.x3d-kpi{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:6px}.x3d-kpi div{background:#1f2937;border-radius:6px;padding:4px 6px}
.x3d-kpi b{display:block;font-size:16px}.x3d-kpi span{color:var(--x3d-mute);font-size:11px}
.x3d-btn{cursor:pointer;margin:4px 0}
.x3d-back{color:var(--x3d-acc);font-size:12px;text-decoration:none;display:inline-block;margin-bottom:4px}
`;

// ------------------------------------------------------------------ main
export async function mountXPlan3D(container, options = {}) {
  const opts = {
    envelopesUrl: 'envelopes/tileset.json',
    buildingsUrl: 'buildings/tileset.json',
    summaryUrl: 'summary.json',
    lang: 'de',
    cesiumBaseUrl: DEFAULT_CESIUM_BASE,
    imageryUrl: OSM_URL,
    imageryCredit: OSM_CREDIT,
    lod2BaseUrl: null,
    terrainUrl: null,          // custom quantized-mesh terrain (base URL of layer.json)
    terrainCredit: '',
    basemapTerrain: true,      // offer the basemap.de preset in the terrain list (off by default)
    lod2MaxSse: 16,
    heat3dBaseUrl: null,       // D3 layers (xplan3d heat3d output); optional
    ...options,
  };
  let lang = I18N[opts.lang] ? opts.lang : 'de';
  const t = (k) => I18N[lang][k] ?? k;
  const nf = () => new Intl.NumberFormat(lang === 'de' ? 'de-DE' : 'en-GB', { maximumFractionDigits: 2 });

  const Cesium = await loadCesium(opts.cesiumBaseUrl);
  if (!document.getElementById(STYLE_ID)) document.head.append(el('style', { id: STYLE_ID }, CSS));

  container.classList.add('x3d-root');
  const globeDiv = el('div', { class: 'x3d-globe' });
  const ctl = el('div', { class: 'x3d-panel x3d-ctl' });
  const info = el('div', { class: 'x3d-panel x3d-info' });
  const scn = el('div', { class: 'x3d-panel x3d-scn' });
  container.append(globeDiv, ctl, info, scn);

  const viewer = new Cesium.Viewer(globeDiv, {
    baseLayer: new Cesium.ImageryLayer(new Cesium.UrlTemplateImageryProvider({
      url: opts.imageryUrl, maximumLevel: 19, credit: new Cesium.Credit(opts.imageryCredit, false),
    })),
    terrainProvider: new Cesium.EllipsoidTerrainProvider(),
    baseLayerPicker: false, geocoder: false, sceneModePicker: false, navigationHelpButton: false,
    animation: false, timeline: false, fullscreenButton: false, infoBox: false, selectionIndicator: false,
    homeButton: true, requestRenderMode: true, maximumRenderTimeChange: Infinity,
  });
  viewer.scene.globe.depthTestAgainstTerrain = false;
  // neutral ground where no imagery is available (offline / blocked tile server); invisible under imagery
  viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString('#3b4048');
  viewer.clock.shouldAnimate = false;
  viewer.shadowMap.darkness = 0.45;
  viewer.shadowMap.maximumDistance = 4000;

  // --- data
  const state = { colorBy: null, yearIdx: 0, selected: null, summary: null, errors: [], lod2Summary: null,
    terrain: 'ellipsoid', terrainError: null, align: null, envShift: null,
    sun: { on: false, date: '06-21', hour: 14 },
    h3: null, h3Year: 2030, preset: 'zielpfad', under: false, scnTab: 'wende' };
  if (opts.summaryUrl) {
    try {
      const r = await fetch(opts.summaryUrl);
      if (!r.ok) throw new Error(`${r.status} ${opts.summaryUrl}`);
      state.summary = await r.json();
    } catch (e) { state.errors.push(String(e.message || e)); }
  }
  if (opts.lod2BaseUrl) {
    // optional layer: a missing lod2/summary.json simply means "no LoD2 for this city" (no error shown)
    try {
      const r = await fetch(`${opts.lod2BaseUrl}/summary.json`);
      if (r.ok) state.lod2Summary = await r.json();
    } catch { /* not present */ }
  }
  if (opts.heat3dBaseUrl) {
    try {
      const r = await fetch(`${opts.heat3dBaseUrl}/summary.json`);
      if (r.ok) state.h3 = await r.json();
    } catch { /* not present */ }
  }
  const H3 = state.h3;
  if (H3 && !H3.scenario_model?.presets?.[state.preset]) state.preset = Object.keys(H3.scenario_model?.presets ?? {})[0] ?? null;
  const LOD2_MODES = [...LOD2_MODES_BASE, ...(H3 ? ['lod2_scenario'] : [])];
  const L2 = state.lod2Summary;
  const zones = state.summary?.zones ?? [];
  const zoneById = Object.fromEntries(zones.map((z) => [z.zone_id, z]));
  const breaks = quantileBreaks(zones.map((z) => z.headroom_m3), HEADROOM_COLORS.length - 1);
  // 'bplan_pilot' = real pilot data (plan outlines + zone list, no zone polygons)
  const pilot = state.summary?.dataset === 'bplan_pilot';
  const PLAN_MODES = !state.summary ? [] : (pilot ? ['height_limit', 'height_check', 'heat'] : ['headroom', 'confidence']);
  const MODES = [...PLAN_MODES, ...(L2 ? LOD2_MODES : [])];
  const MODE_LABEL = { headroom: 'byHeadroom', confidence: 'byConfidence', height_limit: 'byHeightLimit',
    height_check: 'byHeightCheck', heat: 'byHeat', lod2_heat: 'lod2_heat', lod2_spec: 'lod2_spec', lod2_age: 'lod2_age',
    lod2_pv: 'lod2_pv', lod2_function: 'lod2_function', lod2_scenario: 'lod2_scenario' };
  state.colorBy = MODES.includes(opts.colorBy) ? opts.colorBy : (L2 ? 'lod2_spec' : MODES[0]);
  const lod2HeatBreaks = (L2?.breaks?.heat_demand_cal_kwh_a ?? []).map(Number);
  const specBreaks = (L2?.breaks?.specific_heat_kwh_m2a ?? [50, 100, 150, 200, 250]).map(Number);
  const geoidOffset = Number(L2?.heights?.geoid_offset_m ?? 0);
  const heatBreaks = (state.summary?.buildings?.heat_demand_breaks_kwh_a ?? []).map(Number);

  async function loadTileset(url) {
    try {
      const ts = await Cesium.Cesium3DTileset.fromUrl(url);
      viewer.scene.primitives.add(ts);
      return ts;
    } catch (e) { state.errors.push(`${url}: ${e.message || e}`); return null; }
  }
  let buildings = opts.buildingsUrl ? await loadTileset(opts.buildingsUrl) : null;
  let envelopes = opts.envelopesUrl ? await loadTileset(opts.envelopesUrl) : null;
  // B-Plan layers exist in a terrain variant (xplan3d heat3d: placed on the local ground)
  const planTerrain = !!state.summary?.georeference?.terrain_variant;
  async function swapTileset(old, url) {
    const show = old ? old.show : true;
    if (old) viewer.scene.primitives.remove(old);
    const ts = await loadTileset(url);
    if (ts) ts.show = show;
    return ts;
  }
  async function loadPlanLayers(terrainOn) {
    if (!planTerrain) return;
    const v = (u) => (terrainOn ? u.replace(/tileset\.json$/, 'tileset_terrain.json') : u);
    if (envelopes && opts.envelopesUrl) envelopes = await swapTileset(envelopes, v(opts.envelopesUrl));
    if (buildings && opts.buildingsUrl) buildings = await swapTileset(buildings, v(opts.buildingsUrl));
  }
  let lod2 = null;
  const lgCredit = new Cesium.Credit(LGL_CREDIT_HTML, true);
  let lgCreditOn = false;
  function syncCredit() {
    const want = !!(lod2 && lod2.show);
    if (want && !lgCreditOn) viewer.creditDisplay.addStaticCredit(lgCredit);
    if (!want && lgCreditOn) viewer.creditDisplay.removeStaticCredit(lgCredit);
    lgCreditOn = want;
  }
  async function loadLod2(file) {
    const show = lod2 ? lod2.show : true;
    if (lod2) { viewer.scene.primitives.remove(lod2); lod2 = null; }
    try {
      lod2 = await Cesium.Cesium3DTileset.fromUrl(`${opts.lod2BaseUrl}/${file}`, {
        maximumScreenSpaceError: opts.lod2MaxSse, featureIdLabel: 'building', shadows: Cesium.ShadowMode.ENABLED,
      });
      lod2.show = show;
      viewer.scene.primitives.add(lod2);
    } catch (e) { state.errors.push(`${opts.lod2BaseUrl}/${file}: ${e.message || e}`); }
    syncCredit();
    return lod2;
  }
  if (L2) {
    await loadLod2('tileset_ellipsoid.json');
    if (buildings) buildings.show = false; // LoD1 pilot blocks would overlap the LoD2 roofs
  }
  // --- D3 heat-planning layers: network / probes / subsurface (+ draped protection zones)
  const h3 = { network: null, probes: null, subsurface: null, sources: null };
  const h3Show = { network: true, probes: false, subsurface: false, sources: true };
  let zonesDs = null;
  async function loadH3(mode) {
    if (!H3) return;
    const file = mode === 'terrain' ? 'tileset.json' : 'tileset_ellipsoid.json';
    for (const k of H3_LAYERS) {
      if (h3[k]) { h3Show[k] = h3[k].show; viewer.scene.primitives.remove(h3[k]); h3[k] = null; }
      if (!H3.layers?.[k]?.features) continue;
      try {
        const ts = await Cesium.Cesium3DTileset.fromUrl(`${opts.heat3dBaseUrl}/${k}/${file}`);
        ts.show = h3Show[k];
        viewer.scene.primitives.add(ts);
        h3[k] = ts;
      } catch (e) { state.errors.push(`${opts.heat3dBaseUrl}/${k}/${file}: ${e.message || e}`); }
    }
    h3Style();
  }
  async function loadZones() {
    if (!H3?.subsurface?.zones) return;
    try {
      zonesDs = await Cesium.GeoJsonDataSource.load(`${opts.heat3dBaseUrl}/drilling_zones.json`, { clampToGround: true });
      for (const e of zonesDs.entities.values) {
        const k = e.properties?.restriction_class?.getValue();
        if (e.polygon) {
          e.polygon.material = Cesium.Color.fromCssColorString(DRILL_COLORS[k] || '#9ca3af').withAlpha(0.22);
          e.polygon.outline = false;
          e.polygon.classificationType = Cesium.ClassificationType.TERRAIN;  // drape on the ground only, not on buildings
        }
      }
      zonesDs.show = h3Show.subsurface;
      await viewer.dataSources.add(zonesDs);
    } catch (e) { state.errors.push(`drilling_zones.json: ${e.message || e}`); }
  }
  function h3Style() {
    const Y = state.h3Year;
    const c = (hex, a = 1.0) => `color("${hex}", ${a})`;
    if (h3.network) {
      h3.network.style = new Cesium.Cesium3DTileStyle({
        show: `\${build_year} <= ${Y}`,
        color: { conditions: [['${segment_kind} === "zubringer"', c(FEEDER_COLOR)], ['${optional} === true', c(STAGE_COLORS.option)],
          ['${build_year} <= 2030', c(STAGE_COLORS[2030])], ['${build_year} <= 2035', c(STAGE_COLORS[2035])],
          ['true', c(STAGE_COLORS[2040])]] } });
    }
    if (h3.probes) {
      h3.probes.style = new Cesium.Cesium3DTileStyle({ color: { conditions: [
        ...Object.entries(FIT_COLORS).map(([k, v]) => [`\${probe_fit} === "${k}"`, c(v)]), ['true', c('#9ca3af')]] } });
    }
    if (h3.sources) {
      h3.sources.style = new Cesium.Cesium3DTileStyle({ color: { conditions: [
        ...Object.entries(SOURCE_COLORS).map(([k, v]) => [`\${kind} === "${k}"`, c(v, 0.9)]), ['true', c('#ffffff')]] } });
    }
    if (h3.subsurface) {
      h3.subsurface.style = new Cesium.Cesium3DTileStyle({ color: { conditions: [
        ['${restriction_class} === "verboten"', c(DRILL_COLORS.verboten, 0.35)],
        ['${restriction_class} === "eingeschraenkt"', c(DRILL_COLORS.eingeschraenkt, 0.3)],
        ['true', c(DRILL_COLORS.pruefen, 0.18)]] } });
    }
  }
  if (H3) { await loadH3('ellipsoid'); await loadZones(); }

  function buildingStyle() {
    const c = (hex) => `color("${hex}", 1.0)`;
    if (pilot && state.colorBy === 'height_check') {
      const conditions = Object.entries(HEIGHT_CHECK_COLORS).map(([k, v]) => [`\${height_check} === "${k}"`, c(v)]);
      conditions.push(['true', c('#d6d3d1')]);
      return new Cesium.Cesium3DTileStyle({ color: { conditions } });
    }
    if (pilot && state.colorBy === 'heat') {
      // noData values read back as undefined: test that first, numeric comparisons afterwards
      const conditions = [['${heat_demand_cal_kwh_a} === undefined', c(NO_LIMIT_COLOR)]];
      heatBreaks.forEach((b, i) => conditions.push([`\${heat_demand_cal_kwh_a} <= ${b}`, c(HEAT_COLORS[i])]));
      conditions.push(['true', c(HEAT_COLORS[Math.min(heatBreaks.length, HEAT_COLORS.length - 1)])]);
      return new Cesium.Cesium3DTileStyle({ color: { conditions } });
    }
    return new Cesium.Cesium3DTileStyle({ color: 'color("#d6d3d1", 1.0)' });
  }

  function envelopeStyle() {
    const c = (hex, a = ENVELOPE_ALPHA) => `color("${hex}", ${a})`;
    let conditions;
    if (pilot) {
      if (state.colorBy !== 'height_limit') {
        // building modes: envelopes as faint glass so the coloured buildings stay readable
        return new Cesium.Cesium3DTileStyle({ color: c('#e5e7eb', 0.35) });
      }
      conditions = [['${envelope_height_m} === undefined', c(NO_LIMIT_COLOR)]];
      HEIGHT_LIMIT_CLASSES.forEach(([lim, col]) => conditions.push([
        Number.isFinite(lim) ? `\${envelope_height_m} <= ${lim}` : 'true', c(col)]));
    } else if (state.colorBy === 'confidence') {
      conditions = Object.entries(CONFIDENCE_COLORS).map(([k, v]) => [`\${confidence} === "${k}"`, c(v)]);
      conditions.push(['true', c('#9ca3af')]);
    } else {
      conditions = [['${headroom_m3} <= 0', c(HEADROOM_COLORS[0])]];
      breaks.forEach((b, i) => conditions.push([`\${headroom_m3} <= ${b}`, c(HEADROOM_COLORS[i + 1])]));
      conditions.push(['true', c(HEADROOM_COLORS[Math.min(breaks.length + 1, HEADROOM_COLORS.length - 1)])]);
    }
    return new Cesium.Cesium3DTileStyle({ color: { conditions } });
  }
  function lod2Style() {
    const c = (hex) => `color("${hex}", 1.0)`;
    const grey = c(NO_LIMIT_COLOR);
    let conditions;
    switch (state.colorBy) {
      case 'lod2_heat':
        conditions = [['${heat_demand_cal_kwh_a} === undefined', grey]];
        lod2HeatBreaks.forEach((b, i) => conditions.push([`\${heat_demand_cal_kwh_a} <= ${b}`, c(HEAT_COLORS[i])]));
        conditions.push(['true', c(HEAT_COLORS[Math.min(lod2HeatBreaks.length, HEAT_COLORS.length - 1)])]);
        break;
      case 'lod2_age':
        conditions = AGE_CLASSES.map((a, i) => [`\${baualter} === "${a}"`, c(AGE_COLORS[i])]);
        conditions.push(['true', grey]);
        break;
      case 'lod2_pv':  // feature ID set 1 (roof faces): walls neutral, roofs by PV class
        conditions = [['${surface_type} === "wall_group"', c(WALL_COLOR)],
          ...Object.entries(PV_COLORS).map(([k, v]) => [`\${pv_class} === "${k}"`, c(v)]), ['true', grey]];
        break;
      case 'lod2_function':
        conditions = Object.entries(FUNCTION_COLORS).map(([k, v]) => [`\${function_group} === "${k}"`, c(v)]);
        conditions.push(['true', grey]);
        break;
      case 'lod2_scenario': {
        const Y = state.h3Year;
        conditions = [
          [`\${heat_path} === "netz" && \${connect_year} <= ${Y}`, c(PATH_COLORS.netz)],
          ['${heat_path} === "netz"', c(PATH_COLORS.netz_later)],
          [`\${heat_path} === "netz_option" && \${connect_year} <= ${Y}`, c(PATH_COLORS.netz_option)],
          ['${heat_path} === "netz_option"', c(PATH_COLORS.netz_option_later)],
          ['${heat_path} === "ews"', c(PATH_COLORS.ews)], ['${heat_path} === "ews_pruefen"', c(PATH_COLORS.ews_pruefen)],
          ['${heat_path} === "luft_wp"', c(PATH_COLORS.luft_wp)], ['true', c(PATH_COLORS.kein_bedarf)]];
        break;
      }
      default: // lod2_spec
        conditions = [['${specific_heat_kwh_m2a} === undefined', grey]];
        specBreaks.forEach((b, i) => conditions.push([`\${specific_heat_kwh_m2a} <= ${b}`, c(SPEC_HEAT_COLORS[i])]));
        conditions.push(['true', c(SPEC_HEAT_COLORS[Math.min(specBreaks.length, SPEC_HEAT_COLORS.length - 1)])]);
    }
    return new Cesium.Cesium3DTileStyle({ color: { conditions } });
  }
  function applyStyle() {
    clearSelection();
    if (envelopes) envelopes.style = envelopeStyle();
    if (buildings) buildings.style = buildingStyle();
    h3Style();
    if (lod2) {
      // Cesium3DTileset.featureIdLabel selects the feature ID set used for styling AND picking (both GLB sets
      // carry EXT_mesh_features labels: 'building' = set 0, 'roof_surface' = set 1)
      lod2.featureIdLabel = state.colorBy === 'lod2_pv' ? 'roof_surface' : 'building';
      lod2.style = lod2Style();
    }
    viewer.scene.requestRender();
  }
  function setColorBy(mode) {
    if (!MODES.includes(mode)) return;
    state.colorBy = mode;
    // a mode always shows the layer it colours; LoD2 and the LoD1 pilot blocks are never shown together
    if (LOD2_MODES.includes(mode) && lod2) { lod2.show = true; if (buildings) buildings.show = false; }
    if ((mode === 'height_check' || mode === 'heat') && buildings) { buildings.show = true; if (lod2) lod2.show = false; }
    syncCredit();
    applyStyle(); renderControls(); renderInfo();
  }
  applyStyle();

  // --- picking
  function clearSelection() {
    if (state.selected?.feature) {
      try { state.selected.feature.color = state.selected.color; } catch { /* tile unloaded */ }
    }
    state.selected = null;
  }
  const handler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);
  // Several layers overlap (translucent ground drape, underground volumes around the camera): drill through them
  // and take the most specific object - probe / pipe / building / plan before protection-zone volume / drape.
  function pickBest(pos) {
    const rank = (o) => {
      if (o instanceof Cesium.Cesium3DTileFeature) {
        if (h3.probes && o.tileset === h3.probes) return 0;
        if (h3.sources && o.tileset === h3.sources) return 0;
        if (h3.network && o.tileset === h3.network) return 1;
        if (h3.subsurface && o.tileset === h3.subsurface) return 4;
        return 2;
      }
      return (zonesDs && o?.id instanceof Cesium.Entity) ? 5 : 9;
    };
    const all = viewer.scene.drillPick(pos, 6);
    return all.length ? all.reduce((a, o) => (rank(o) < rank(a) ? o : a)) : undefined;
  }
  handler.setInputAction((ev) => {
    const picked = pickBest(ev.position);
    clearSelection();
    if (picked instanceof Cesium.Cesium3DTileFeature) {
      const h3k = H3_LAYERS.find((k) => h3[k] && picked.tileset === h3[k]);
      state.selected = { feature: picked, color: Cesium.Color.clone(picked.color),
        kind: (lod2 && picked.tileset === lod2) ? 'lod2' : (h3k ? `h3_${h3k}` : (picked.tileset === envelopes ? 'zone' : 'building')),
        face: (lod2 && picked.tileset === lod2 && lod2.featureIdLabel === 'roof_surface') };
      picked.color = Cesium.Color.fromCssColorString('#f472b6').withAlpha(0.8);
    } else if (zonesDs && picked?.id instanceof Cesium.Entity && zonesDs.entities.contains(picked.id)) {
      const pr = picked.id.properties;
      const props = {};
      for (const n of pr.propertyNames) props[n] = pr[n]?.getValue();
      state.selected = { feature: null, kind: 'h3_wsg', props };
    }
    renderInfo();
    renderScenario();
    viewer.scene.requestRender();
  }, Cesium.ScreenSpaceEventType.LEFT_CLICK);

  // --- UI rendering
  function renderControls() {
    ctl.replaceChildren(...[
      el('button', { class: 'x3d-lang', title: 'Sprache / language', onclick: () => setLang(lang === 'de' ? 'en' : 'de') }, t('langSwitch')),
      opts.backUrl ? el('a', { class: 'x3d-back', href: opts.backUrl }, t('back')) : null,
      el('h1', {}, L2 ? t(state.summary ? 'titleLod2' : 'titleLod2Only') : t('title')),
      L2 ? el('div', { class: 'x3d-sub' }, `${t('subtitleLod2')} – ${L2.city || ''}`) : null,
      state.summary ? el('div', { class: 'x3d-sub' }, pilot ? `${t('subtitlePilot')}${L2 ? '' : ` – ${state.summary.city || ''}`}` : t('subtitle')) : null,
      state.summary?.data_notice ? el('div', { class: 'x3d-synth' }, lang === 'de'
        ? 'SYNTHETISCHE Testdaten – keine realen Planungsdaten' : 'SYNTHETIC test data – not real planning data') : null,
      pilot ? el('div', { class: 'x3d-binding' }, t('notBinding')) : null,
      pilot ? el('div', { class: 'x3d-pilot' }, t('pilotNotice')) : null,
      el('h2', {}, t('layers')),
      layerToggle(envelopes, t('envelopes')),
      layerToggle(buildings, L2 ? t('pilotBuildings') : t('buildings')),
      layerToggle(lod2, t('lod2')),
      lod2 ? (() => { const d = el('div', { class: 'x3d-credit' }); d.innerHTML = LGL_CREDIT_HTML; return d; })() : null,
      ...(H3 ? [el('h2', {}, t('h3Group')),
        h3Toggle('network', t('h3Network')), h3Toggle('sources', t('h3Sources')), h3Toggle('probes', t('h3Probes')),
        h3Toggle('subsurface', t('h3Subsurface')),
        (() => {
          const cb = el('input', { type: 'checkbox', onchange: (e) => setUnderground(e.target.checked) });
          cb.checked = state.under;
          return el('label', {}, cb, t('underground'));
        })(),
        el('button', { class: 'x3d-btn', onclick: () => flyUnder() }, `↓ ${t('flyUnder')}`),
        state.under ? el('div', { class: 'x3d-note' }, t('undergroundHint')) : null,
        el('div', { class: 'x3d-credit' }, t('h3Credit'))] : []),
      el('h2', {}, t('colorBy')),
      (() => {
        const opt = (m) => el('option', { value: m }, t(MODE_LABEL[m]));
        const base = LOD2_MODES.filter((m) => m !== 'lod2_scenario');
        const groups = L2 && (PLAN_MODES.length || H3)
          ? [PLAN_MODES.length ? el('optgroup', { label: t('grpPlan') }, ...PLAN_MODES.map(opt)) : null,
            el('optgroup', { label: t('grpLod2') }, ...base.map(opt)),
            H3 ? el('optgroup', { label: t('grpScenario') }, opt('lod2_scenario')) : null].filter(Boolean)
          : MODES.map(opt);
        const s = el('select', { onchange: (e) => setColorBy(e.target.value) }, ...groups);
        s.value = state.colorBy;
        return s;
      })(),
      legend(),
      L2 ? terrainControl() : null,
      pilot ? planPicker() : null,
      ...state.errors.map((m) => el('div', { class: 'x3d-err' }, `${t('loadError')}: ${m}`)),
    ].filter((c) => c != null));  // replaceChildren would print null as text
  }
  function planPicker() {
    const plans = (state.summary?.plans ?? []).filter((p) => Number.isFinite(p.centroid_lon));
    if (!plans.length) return null;
    const s = el('select', { 'aria-label': t('zoomTo'), onchange: async (e) => {
      const p = plans[Number(e.target.value)];
      if (!p) return;
      const r = Math.max(150, p.radius_m || 300);
      const h = await groundAt(p.centroid_lon, p.centroid_lat);
      viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(Cesium.Cartesian3.fromDegrees(p.centroid_lon, p.centroid_lat, h), r),
        { offset: new Cesium.HeadingPitchRange(0.3, -0.6, r * 2.8), duration: 1.2 });
    } }, el('option', { value: '' }, `${t('zoomTo')} …`), ...plans.map((p, i) => el('option', { value: String(i) }, p.plan_name)));
    return el('div', {}, el('h2', {}, t('zoomTo')), s);
  }
  function terrainControl() {
    const optsT = [['ellipsoid', t('terrainNone')]];
    if (opts.basemapTerrain) optsT.push(['basemapde', t('terrainBasemap')]);
    if (opts.terrainUrl || state.terrain === 'custom') optsT.push(['custom', t('terrainCustom')]);
    const s = el('select', { 'aria-label': t('terrain'), onchange: (e) => setTerrain(e.target.value) },
      ...optsT.map(([v, l]) => el('option', { value: v }, l)));
    s.value = state.terrain;
    const f = nf();
    const a = state.align;
    const info = state.terrain === 'ellipsoid'
      ? `${t('offsetApplied')}: ${t('offsetEllipsoid')}`
      : (a ? `${t('offsetApplied')}: ${f.format(a.offset)} m (${t('offsetTerrain')}: ${f.format(geoidOffset)} ${a.delta >= 0 ? '+' : '−'} ${f.format(Math.abs(a.delta))} m, ${a.n} ${t('samples')}, ±${f.format(a.spread)} m)`
        : `${t('offsetApplied')}: ${f.format(geoidOffset)} m`);
    return el('div', {}, el('h2', {}, t('terrain')), s,
      el('div', { class: 'x3d-note' }, info),
      state.envShift === 'terrain' ? el('div', { class: 'x3d-note' }, t('envShiftTerrain'))
        : (state.envShift != null ? el('div', { class: 'x3d-note' }, `${t('envShift')} (+${f.format(state.envShift)} m)`) : null),
      state.terrainError ? el('div', { class: 'x3d-err' }, `${t('terrainFail')}: ${state.terrainError}`) : null,
      el('div', { class: 'x3d-note' }, t('heightNote')));
  }
  function h3Toggle(k, label) {
    if (!h3[k]) return null;
    const cb = el('input', { type: 'checkbox', onchange: (e) => {
      h3[k].show = e.target.checked; h3Show[k] = e.target.checked;
      if (k === 'subsurface' && zonesDs) zonesDs.show = e.target.checked && !state.under;
      viewer.scene.requestRender();
    } });
    cb.checked = h3[k].show;
    return el('label', {}, cb, label);
  }
  function layerToggle(ts, label) {
    if (!ts) return null;
    const cb = el('input', { type: 'checkbox', onchange: (e) => { ts.show = e.target.checked; syncCredit(); viewer.scene.requestRender(); } });
    cb.checked = ts.show;
    return el('label', {}, cb, label);
  }
  function legend() {
    const box = el('div', { class: 'x3d-legend' });
    const f = nf();
    const row = (col, label) => el('div', {}, el('span', { class: 'x3d-sw', style: `background:${col}` }), label);
    if (LOD2_MODES.includes(state.colorBy)) {
      const note = (k) => box.append(el('div', { class: 'x3d-note' }, t(k)));
      if (state.colorBy === 'lod2_heat') {
        note('legendHeatKwh');
        let lo = 0;
        const mwh = (v) => f.format(Math.round(v / 100) / 10);
        lod2HeatBreaks.forEach((b, i) => { box.append(row(HEAT_COLORS[i], `${mwh(lo)} – ${mwh(b)}`)); lo = b; });
        box.append(row(HEAT_COLORS[Math.min(lod2HeatBreaks.length, HEAT_COLORS.length - 1)], `> ${mwh(lo)}`));
        box.append(row(NO_LIMIT_COLOR, t('noHeat')));
      } else if (state.colorBy === 'lod2_age') {
        note('legendAge');
        AGE_CLASSES.forEach((a, i) => box.append(row(AGE_COLORS[i], a.replace('_', '–').replace('vor', lang === 'de' ? 'vor ' : 'before ').replace('–nach', lang === 'de' ? ' und später' : ' and later'))));
        box.append(row(NO_LIMIT_COLOR, t('missing')));
      } else if (state.colorBy === 'lod2_pv') {
        note('legendPv');
        for (const [k, v] of Object.entries(PV_COLORS)) box.append(row(v, t(`pv_${k}`)));
        box.append(row(WALL_COLOR, t('walls')));
        box.append(el('div', { class: 'x3d-note' }, el('span', { class: 'x3d-assume' }, t('assumption')), ' ', t('pvNote')));
      } else if (state.colorBy === 'lod2_scenario') {
        box.append(el('div', { class: 'x3d-note' }, `${t('legendScenario')} ${state.h3Year}`));
        for (const k of ['netz', 'netz_later', 'netz_option', 'netz_option_later', 'ews', 'ews_pruefen', 'luft_wp', 'kein_bedarf']) {
          box.append(row(PATH_COLORS[k], t(`path_${k}`)));
        }
        if (h3.network?.show) {
          box.append(el('div', { class: 'x3d-note' }, t('legendNetwork')));
          for (const y of [2030, 2035, 2040]) box.append(row(STAGE_COLORS[y], `≤ ${y}`));
          box.append(row(STAGE_COLORS.option, t('stageOption')));
        }
        if (h3.network?.show) box.append(row(FEEDER_COLOR, t('feeder')));
        if (h3.sources?.show) for (const [k, v] of Object.entries(SOURCE_COLORS)) box.append(row(v, t(`src_${k}`)));
        if (h3.probes?.show) {
          box.append(el('div', { class: 'x3d-note' }, t('legendProbes')));
          for (const [k, v] of Object.entries(FIT_COLORS)) box.append(row(v, t(`fit_${k}`)));
        }
        box.append(el('div', { class: 'x3d-note' }, el('span', { class: 'x3d-assume' }, t('assumption')), ' ', t('wendeNote')));
      } else if (state.colorBy === 'lod2_function') {
        note('legendFunction');
        for (const [k, v] of Object.entries(FUNCTION_COLORS)) box.append(row(v, t(`fg_${k}`)));
      } else {
        note('legendSpec');
        let lo = 0;
        specBreaks.forEach((b, i) => { box.append(row(SPEC_HEAT_COLORS[i], `${f.format(lo)} – ${f.format(b)}`)); lo = b; });
        box.append(row(SPEC_HEAT_COLORS[Math.min(specBreaks.length, SPEC_HEAT_COLORS.length - 1)], `> ${f.format(lo)}`));
        box.append(row(NO_LIMIT_COLOR, t('noHeat')));
      }
      return box;
    }
    if (pilot) {
      if (state.colorBy === 'height_check') {
        box.append(el('div', { class: 'x3d-note' }, t('byHeightCheck')));
        for (const [k, v] of Object.entries(HEIGHT_CHECK_COLORS)) box.append(row(v, t(`hc_${k}`)));
        box.append(el('div', { class: 'x3d-note' }, t('hcNote')));
      } else if (state.colorBy === 'heat') {
        box.append(el('div', { class: 'x3d-note' }, t('legendHeat')));
        let lo = 0;
        const mwh = (v) => f.format(Math.round(v / 1000));
        heatBreaks.forEach((b, i) => { box.append(row(HEAT_COLORS[i], `${mwh(lo)} – ${mwh(b)}`)); lo = b; });
        box.append(row(HEAT_COLORS[Math.min(heatBreaks.length, HEAT_COLORS.length - 1)], `> ${mwh(lo)}`));
        box.append(row(NO_LIMIT_COLOR, t('missing')));
      } else {
        box.append(el('div', { class: 'x3d-note' }, t('legendHeightLimit')));
        let lo = 0;
        for (const [lim, col] of HEIGHT_LIMIT_CLASSES) {
          box.append(row(col, Number.isFinite(lim) ? `${f.format(lo)} – ${f.format(lim)}` : `> ${f.format(lo)}`));
          lo = lim;
        }
        box.append(row(NO_LIMIT_COLOR, t('noLimit')));
      }
      return box;
    }
    if (state.colorBy === 'confidence') {
      box.append(el('div', { class: 'x3d-note' }, t('legendConfidence')));
      for (const [k, v] of Object.entries(CONFIDENCE_COLORS)) {
        box.append(el('div', {}, el('span', { class: 'x3d-sw', style: `background:${v}` }), t(`conf_${k}`)));
      }
    } else {
      box.append(el('div', { class: 'x3d-note' }, t('legendHeadroom')));
      box.append(el('div', {}, el('span', { class: 'x3d-sw', style: `background:${HEADROOM_COLORS[0]}` }), t('noHeadroom')));
      let lo = 0;
      breaks.forEach((b, i) => {
        box.append(el('div', {}, el('span', { class: 'x3d-sw', style: `background:${HEADROOM_COLORS[i + 1]}` }),
          `${f.format(Math.round(lo))} – ${f.format(Math.round(b))}`));
        lo = b;
      });
      if (breaks.length) {
        box.append(el('div', {}, el('span', { class: 'x3d-sw', style: `background:${HEADROOM_COLORS[Math.min(breaks.length + 1, 4)]}` }),
          `> ${f.format(Math.round(lo))}`));
      }
    }
    return box;
  }

  function featureProps(feature) {
    const out = {};
    for (const id of feature.getPropertyIds()) out[id] = feature.getProperty(id);
    return out;
  }
  function fmt(key, v) {
    if (v === undefined || v === null || v === '' || (NODATA_KEYS.has(key) && v < 0)) return t('none');
    if (typeof v === 'number') return `${nf().format(v)}${UNITS[key] ? ` ${UNITS[key]}` : ''}`;
    return String(v);
  }
  function confidenceBadge(c) {
    return el('span', { class: 'x3d-badge', style: `background:${CONFIDENCE_COLORS[c] || '#9ca3af'}` }, t(`conf_${c}`) || String(c));
  }
  function table(rows) {
    return el('table', { class: 'x3d-tbl' }, ...rows.map(([k, v]) => el('tr', {}, el('td', {}, k), el('td', {}, v))));
  }

  function renderInfo() {
    const sel = state.selected;
    if (!sel) {
      info.replaceChildren(el('h1', {}, t('why')), el('div', { class: 'x3d-sub' }, t('clickHint')));
      return;
    }
    if (sel.kind === 'h3_wsg') { renderH3Info('subsurface', sel.props); return; }
    const p = featureProps(sel.feature);
    if (sel.kind === 'lod2') { renderLod2Info(sel, p); return; }
    if (sel.kind.startsWith('h3_')) { renderH3Info(sel.kind.slice(3), p); return; }
    if (pilot) { renderPilotInfo(p, sel.kind === 'zone'); return; }
    const isZone = sel.kind === 'zone';
    // summary.json is the tabular twin of the tile metadata; prefer tile values, fall back to summary
    const rec = isZone ? { ...(zoneById[p.zone_id] || {}), ...p } : p;
    const keys = isZone ? ZONE_FIGURES : BUILDING_FIGURES;
    info.replaceChildren(
      el('h1', {}, t('why')),
      el('div', { class: 'x3d-sub' }, `${isZone ? t('zone') : t('building')}: ${isZone ? rec.zone_id : rec.building_id}`),
      el('h2', {}, t('audit')),
      table([
        [t('confidence'), confidenceBadge(rec.confidence)],
        [t('source'), fmt('source', rec.source)],
        ...(isZone ? [[t('legal_ref'), fmt('legal_ref', rec.legal_ref)]] : []),
        [t('data_gap'), rec.data_gap ? rec.data_gap : t('noGap')],
      ]),
      el('h2', {}, t('figures')),
      table(keys.map((k) => [t(k), fmt(k, rec[k])])),
    );
  }

  // Building row for a picked roof face: the GLB holds both property tables; Cesium exposes only the table of
  // the active feature ID set, so the building table (index 0) is read from the content's model.
  function lod2BuildingProps(feature, index) {
    try {
      const ft = feature.content?._model?.featureTables?.[0];
      if (!ft) return null;
      const out = {};
      for (const id of ft.getPropertyIds([])) out[id] = ft.getProperty(index, id);
      return out;
    } catch { return null; }
  }
  function lfmt(key, v) {
    if (v === undefined || v === null || v === '' || (LOD2_NODATA.has(key) && v < 0)) return t('none');
    if (typeof v === 'number') return `${nf().format(v)}${UNITS[key] ? ` ${UNITS[key]}` : ''}`;
    return String(v);
  }
  function compass(az) {
    if (!(az >= 0)) return t('flat');
    const dirs = lang === 'de' ? ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'] : ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
    return `${nf().format(Math.round(az))}° (${dirs[Math.round(az / 45) % 8]})`;
  }
  function renderLod2Info(sel, p) {
    const face = sel.face ? p : null;
    const b = face ? (lod2BuildingProps(sel.feature, p.building_index) || { building_id: p.building_id }) : p;
    const f = nf();
    const parts = [el('h1', {}, t('why')),
      el('div', { class: 'x3d-sub' }, `${t('lod2Building')}: ${b.building_id || ''}`),
      el('div', { class: 'x3d-big' }, String(b.function_label || b.function_code || ''))];
    if (face && face.surface_type === 'roof') {
      const badge = el('span', { class: 'x3d-badge', style: `background:${PV_COLORS[face.pv_class] || '#9ca3af'}` }, t(`pv_${face.pv_class}`));
      parts.push(el('h2', {}, t('roofFace')), table([
        [t('tilt_deg'), lfmt('tilt_deg', face.tilt_deg)],
        [t('azimuth_deg'), compass(face.azimuth_deg)],
        [t('area_m2_face'), lfmt('area_m2_face', face.area_m2)],
        [el('span', {}, t('pv_class'), el('span', { class: 'x3d-assume' }, t('assumption'))), badge],
        [el('span', {}, t('pv_kwh_a'), el('span', { class: 'x3d-assume' }, t('assumption'))), lfmt('pv_kwh_a', face.pv_kwh_a)],
      ]), el('div', { class: 'x3d-note' }, t('pvNote')));
    } else if (!face) {
      parts.push(el('div', { class: 'x3d-note' }, t('faceHint')));
    }
    parts.push(el('h2', {}, t('figures')), table([
      ...LOD2_FIGURES.map((k) => [t(k), lfmt(k, b[k])]),
      [el('span', {}, t('pv_suitable_roof_m2'), el('span', { class: 'x3d-assume' }, t('assumption'))), lfmt('pv_suitable_roof_m2', b.pv_suitable_roof_m2)],
      [el('span', {}, t('pv_potential_kwh_a'), el('span', { class: 'x3d-assume' }, t('assumption'))), lfmt('pv_potential_kwh_a', b.pv_potential_kwh_a)],
    ]));
    if (b.heat_path !== undefined) {
      const pk = b.heat_path === 'netz' || b.heat_path === 'netz_option'
        ? (b.connect_year > 0 && b.connect_year <= state.h3Year ? b.heat_path : `${b.heat_path}_later`) : b.heat_path;
      const area = (H3?.network?.areas_detail ?? []).find((a) => a.area_id === b.heat_area_id);
      parts.push(el('h2', {}, t('h3Info')), table([
        [el('span', {}, t('heat_path'), el('span', { class: 'x3d-assume' }, t('assumption'))), pathBadge(pk)],
        ...(b.connect_year > 0 ? [[t('connect_year'), String(b.connect_year)]] : []),
        [t('drill_class'), drillBadge(b.drill_class)],
        ...(b.probe_fit && b.probe_fit !== 'nicht_relevant' ? [[t('probe_fit'),
          el('span', { class: 'x3d-badge', style: `background:${FIT_COLORS[b.probe_fit] || '#9ca3af'}` }, t(`fit_${b.probe_fit}`))]] : []),
        ...(b.probes_needed > 0 ? [[t('probes_placed'), String(b.probes_needed)]] : []),
        ...(area ? [[t('heat_area_id'), `${area.area_id} – ${area.name}`], [t('areaVerdict'), area.status || area.verdict || '']] : []),
      ]));
    }
    parts.push(el('h2', {}, t('audit')), table([
      [t('confidence'), b.confidence ? confidenceBadge(b.confidence) : t('none')],
      [t('alkis_match'), b.alkis_match === undefined ? t('none') : (b.alkis_match ? t('yes') : t('no'))],
      [t('match_iou'), b.match_iou >= 0 ? f.format(b.match_iou) : t('none')],
      [t('gebid'), lfmt('gebid', b.gebid)],
      [t('function_code'), lfmt('function_code', b.function_code)],
      [t('source'), lfmt('source', b.source)],
    ]), el('div', { class: 'x3d-note' }, t('data_gap')), gapList(b.data_gap),
    el('div', { class: 'x3d-note' }, `${t('heightNote')} ${t('lod2Credit')}`));
    info.replaceChildren(...parts);
  }

  function pathBadge(k) {
    return el('span', { class: 'x3d-badge', style: `background:${PATH_COLORS[k] || '#9ca3af'}` }, t(`path_${k}`));
  }
  function drillBadge(k) {
    return el('span', { class: 'x3d-badge', style: `background:${DRILL_COLORS[k] || '#9ca3af'}` }, t(`drill_${k}`));
  }
  function renderH3Info(kind, p) {
    const f = nf();
    const A = el('span', { class: 'x3d-assume' }, t('assumption'));
    const audit = () => [el('h2', {}, t('audit')), table([
      [t('confidence'), p.confidence ? confidenceBadge(p.confidence) : t('none')],
      [t('source'), fmt('source', p.source)]]), el('div', { class: 'x3d-note' }, t('data_gap')), gapList(p.data_gap)];
    let parts;
    if (kind === 'network') {
      const area = (H3?.network?.areas_detail ?? []).find((a) => a.area_id === p.area_id) || {};
      parts = [el('h1', {}, t('why')), el('div', { class: 'x3d-sub' }, `${t('seg')} ${p.segment_id}`),
        el('div', { class: 'x3d-big' }, p.street_name || t('none')),
        table([
          [t('area_name'), `${p.area_id} – ${p.area_name}`],
          [t('line_density_mwh_m_a'), fmt('line_density_mwh_m_a', p.line_density_mwh_m_a)],
          [t('length_m'), fmt('length_m', Math.round(p.length_m))],
          [el('span', {}, t('build_year'), A), `${p.build_year}${p.optional ? ` – ${t('optional')}` : ''}`],
          [t('connected_buildings'), fmt('connected_buildings', p.connected_buildings)],
          [t('connected_heat_mwh_a'), fmt('connected_heat_mwh_a', p.connected_heat_mwh_a)],
        ]),
        el('h2', {}, t('areaVerdict')), table([
          [t('areaVerdict'), area.status || area.verdict || t('none')],
          [t('areaSupply'), area.supply || t('none')],
          ...(area.lcoh_net_eur_mwh ? [[t('lcohNet'), `${f.format(area.lcoh_net_eur_mwh)} €/MWh`]] : []),
          ...(area.lcoh_dez_eur_mwh ? [[t('lcohDez'), `${f.format(area.lcoh_dez_eur_mwh)} €/MWh`]] : []),
        ]), ...audit()];
    } else if (kind === 'probes') {
      const fitB = el('span', { class: 'x3d-badge', style: `background:${FIT_COLORS[p.probe_fit] || '#9ca3af'}` }, t(`fit_${p.probe_fit}`));
      const nb = String(p.building_ids || '').split(';').filter(Boolean).length;
      parts = [el('h1', {}, t('why')), el('div', { class: 'x3d-sub' }, `${t('probe')} – ${t('parcel')} ${p.parcel_label || p.parcel_id || '–'}`),
        el('div', { class: 'x3d-big' }, p.address || ''),
        table([
          [t('probe_fit'), fitB],
          [t('drill_class'), drillBadge(p.drill_class)],
          [t('heat_demand_cal_kwh_a'), `${fmt('heat_demand_cal_kwh_a', Math.round(p.heat_demand_cal_kwh_a))}${nb > 1 ? ` (${nb} ${t('buildingsN')})` : ''}`],
          [el('span', {}, t('ground_heat_kwh_a'), A), fmt('ground_heat_kwh_a', Math.round(p.ground_heat_kwh_a))],
          [t('borehole_length_m'), `${f.format(Math.round(p.borehole_length_m))} m`],
          [t('probes_placed'), p.probes_placed > 0 ? `${p.probes_placed} × ${f.format(Math.round(p.probe_depth_m))} m` : '0'],
          [t('probes_fit_max'), String(p.probes_fit_max)],
          [t('coverage_share'), `${f.format(Math.round(100 * p.coverage_share))} %`],
          [t('parcel_area_m2'), `${f.format(Math.round(p.parcel_area_m2))} m²`],
          [t('free_area_m2'), `${f.format(Math.round(p.free_area_m2))} m²`],
          ...(p.zone_raw ? [[t('zone_raw'), p.zone_raw]] : []),
        ]), el('div', { class: 'x3d-note' }, t('probeRule')), ...audit()];
    } else if (kind === 'sources') {
      parts = [el('h1', {}, t('why')), el('div', { class: 'x3d-sub' }, t(`src_${p.kind}`)),
        el('div', { class: 'x3d-big' }, p.name || ''),
        table([
          [t('src_heat'), p.heat_mwh_a > 0 ? `${f.format(Math.round(p.heat_mwh_a))} MWh/a` : t('unknownOperator')],
          ...(p.power_kw > 0 ? [[t('src_power'), `${f.format(Math.round(p.power_kw))} kW`]] : []),
          ...(p.temps_c ? [[t('src_temps'), p.temps_c]] : []),
          ...(p.entries > 1 && p.kind === 'abwaerme' ? [[t('src_entries'), String(p.entries)]] : []),
          [t('src_dist'), `${f.format(Math.round(p.distance_network_m))} m`],
        ]), ...audit()];
    } else {
      parts = [el('h1', {}, t('why')), el('div', { class: 'x3d-sub' }, t('zoneWsg')),
        el('div', { class: 'x3d-big' }, p.zone_raw || ''),
        table([
          [t('drill_class'), drillBadge(p.restriction_class)],
          [t('restriction_label'), p.restriction_label || ''],
          ...(p.area_km2 !== undefined ? [[t('area_km2'), `${f.format(Math.round(p.area_km2 * 1000) / 10)} ha`]] : []),
          ...(p.depth_m !== undefined ? [[el('span', {}, t('depth_m'), A), fmt('depth_m', p.depth_m)]] : []),
        ]), ...(p.source ? audit() : [el('div', { class: 'x3d-note' }, H3?.sources?.drilling || '')])];
    }
    info.replaceChildren(...parts);
  }
  function gapList(text) {
    if (!text) return t('noGap');
    const sep = String(text).includes(' | ') ? ' | ' : '; ';  // pilot data uses ' | ' (items may contain ';')
    return el('ul', { class: 'x3d-gaps' }, ...String(text).split(sep).map((g) => el('li', {}, g)));
  }
  function parseJson(s) { try { return JSON.parse(s || '[]'); } catch { return []; } }

  function renderPilotInfo(p, isPlan) {
    const audit = [
      [t('confidence'), confidenceBadge(p.confidence)],
      [t('source'), fmt('source', p.source)],
      ...(isPlan ? [[t('legal_ref'), fmt('legal_ref', p.legal_ref)]] : []),
    ];
    if (!isPlan) {
      const hc = el('span', { class: 'x3d-badge', style: `background:${HEIGHT_CHECK_COLORS[p.height_check] || '#9ca3af'}` },
        t(`hc_${p.height_check}`));
      info.replaceChildren(
        el('h1', {}, t('why')),
        el('div', { class: 'x3d-sub' }, `${t('building')}: ${p.building_id}`),
        el('h2', {}, t('height_check')), hc, el('div', { class: 'x3d-note' }, t('hcNote')),
        el('h2', {}, t('figures')),
        table(PILOT_BUILDING_FIGURES.map((k) => [t(k), fmt(k, p[k])])),
        el('h2', {}, t('audit')), table(audit),
        el('div', { class: 'x3d-note' }, t('data_gap')), gapList(p.data_gap),
      );
      return;
    }
    const zones = parseJson(p.zones_json);
    const limits = Object.fromEntries(parseJson(p.zone_limits_json).map((z) => [z.z, z]));
    const f = nf();
    const ztbl = el('table', { class: 'x3d-ztbl' },
      el('tr', {}, ...[t('zoneCol'), 'GRZ', 'GFZ', 'VG', t('heightCol'), t('basisCol')].map((h) => el('th', {}, h))),
      ...zones.map((z) => {
        const lim = limits[z.z] || {};
        return el('tr', {},
          el('td', {}, String(z.z ?? '')),
          el('td', {}, z.grz != null ? f.format(z.grz) : t('none')),
          el('td', {}, z.gfz != null ? f.format(z.gfz) : t('none')),
          el('td', {}, z.vg != null ? String(z.vg) : t('none')),
          el('td', {}, lim.height_limit_m != null ? `${f.format(lim.height_limit_m)} m` : t('none')),
          el('td', {}, lim.basis || z.hinweis || z.grz_hinweis || ''));
      }));
    info.replaceChildren(
      el('h1', {}, t('why')),
      el('div', { class: 'x3d-sub' }, t('plan')),
      el('div', { class: 'x3d-big' }, String(p.plan_name || '')),
      el('div', { class: 'x3d-binding' }, t('notBinding')),
      table([[t('valid_from'), fmt('valid_from', p.valid_from)], [t('art'), fmt('art', p.art)]]),
      el('h2', {}, t('zones')), ztbl,
      el('h2', {}, t('rules')),
      table(['pv_rule', 'heat_pump_rule', 'geothermal_rule'].map((k) => [t(k), fmt(k, p[k])])),
      ...(p.geothermal_check ? [table([
        [t('geothermal_check'), el('span', { class: 'x3d-badge', style: `background:${GC_COLORS[p.geothermal_check] || '#9ca3af'}` }, t(`gc_${p.geothermal_check}`))],
        [t('lubw_drill_classes'), p.lubw_drill_classes || t('none')],
        [t('ground_nhn_plan'), p.ground_nhn_m > -9000 ? fmt('ground_nhn_plan', p.ground_nhn_m) : t('none')],
      ])] : []),
      el('h2', {}, t('figures')),
      table(PILOT_PLAN_FIGURES.map((k) => [t(k), k === 'outline_area_m2' ? fmt('area_m2', p.area_m2) : fmt(k, p[k])])),
      el('h2', {}, t('audit')), table(audit),
      el('div', { class: 'x3d-note' }, t('data_gap')), gapList(p.data_gap),
    );
  }

  function wendeYearsIdx() { return Math.max(0, (H3?.years ?? []).indexOf(state.h3Year)); }
  function renderWende(tabs) {
    const f = nf();
    const years = H3.years;
    const py = H3.per_year.find((r) => r.year === state.h3Year) || H3.per_year[0];
    const slider = el('input', { type: 'range', min: '0', max: String(years.length - 1), step: '1', 'aria-label': t('year'),
      oninput: (e) => setHeatYear(years[Number(e.target.value)]) });
    slider.value = String(wendeYearsIdx());
    const presets = H3.scenario_model?.presets ?? {};
    const tr = presets[state.preset]?.trajectory ?? [];
    const pt = tr.find((q) => q.year === state.h3Year) || (state.h3Year < (tr[0]?.year ?? 0) ? tr[0] : null);
    const kpi = (v, l) => el('div', {}, el('b', {}, v), el('span', {}, l));
    const ps = Object.keys(presets).length ? el('select', { 'aria-label': t('preset'), onchange: (e) => { state.preset = e.target.value; renderScenario(); } },
      ...Object.keys(presets).map((k) => el('option', { value: k }, t(`preset_${k}`)))) : null;
    if (ps) ps.value = state.preset;
    scn.replaceChildren(...[
      tabs,
      el('h1', {}, `${t('wende')} · `, el('span', { class: 'x3d-big' }, String(state.h3Year))),
      slider,
      el('div', { class: 'x3d-ticks' }, ...years.map((v) => el('span', {}, String(v)))),
      el('div', { class: 'x3d-kpi' },
        kpi(`${f.format(py.trench_km)} km`, `${t('trench')}${py.trench_km_optional ? ` (+${f.format(py.trench_km_optional)} km ${t('trenchOpt')})` : ''}`),
        kpi(f.format(py.buildings_connected + (py.buildings_connected_optional || 0)), t('connected')),
        kpi(`${f.format(Math.round(py.heat_connected_mwh_a + (py.heat_connected_optional_mwh_a || 0)))} MWh/a`,
          `${t('heatConnected')} (${f.format(Math.round(100 * (py.heat_connected_mwh_a + (py.heat_connected_optional_mwh_a || 0)) / Math.max(H3.heat_total_mwh_a, 1)))} % ${t('ofModel')})`),
        pt ? kpi(`${f.format(Math.round(pt.co2_t))} t/a`, `${t('co2')}${pt.year !== state.h3Year ? ` (${t('baseYear')} ${pt.year})` : ''} · −${f.format(pt.reduction_vs_base_pct)} %`) : kpi('–', t('co2'))),
      ps ? el('label', { class: 'x3d-note' }, `${t('preset')}: `, ps) : null,
      el('div', { class: 'x3d-note', title: t('wendeNote') }, el('span', { class: 'x3d-assume' }, t('assumption')), ' ', t('wendeShort')),
    ].filter((c) => c != null));
  }
  function renderScenario() {
    const s = state.summary?.heat_scenario;
    const hasB = !!(s && s.years?.length);
    if (H3) {
      scn.style.display = '';
      const tabs = hasB ? el('div', { class: 'x3d-tabs' },
        el('button', { class: state.scnTab === 'wende' ? 'on' : '', onclick: () => { state.scnTab = 'wende'; renderScenario(); renderSun(); } }, t('tabWende')),
        el('button', { class: state.scnTab === 'bplan' ? 'on' : '', onclick: () => { state.scnTab = 'bplan'; renderScenario(); renderSun(); } }, t('tabBplan'))) : null;
      if (!hasB || state.scnTab === 'wende') { renderWende(tabs); fitPanels(); return; }
      renderBplanScenario(s, tabs);
      fitPanels();
      return;
    }
    if (!hasB) { scn.replaceChildren(); scn.style.display = 'none'; return; }
    renderBplanScenario(s, null);
  }
  function renderBplanScenario(s, tabs) {
    scn.style.display = '';
    const y = s.years[state.yearIdx];
    const f = nf();
    const q = s.parameters.specific_heat_demand_kwh_m2a.value;
    const slider = el('input', {
      type: 'range', min: '0', max: String(s.years.length - 1), step: '1',
      'aria-label': t('year'), oninput: (e) => { state.yearIdx = Number(e.target.value); renderScenario(); },
    });
    slider.value = String(state.yearIdx);
    const zoneId = state.selected?.kind === 'zone' ? state.selected.feature.getProperty('zone_id') : null;
    const rows = [
      [t('year'), el('span', { class: 'x3d-big' }, String(y.year))],
      [el('span', {}, t('buildout'), el('span', { class: 'x3d-assume' }, t('assumption'))), `${f.format(y.buildout_fraction * 100)} %`],
      [el('span', {}, t('specDemand'), el('span', { class: 'x3d-assume' }, t('assumption'))), `${f.format(q)} kWh/(m²·a)`],
      [t('addGfa'), `${f.format(Math.round(y.additional_gfa_m2))} m²`],
      [t('addHeat'), el('b', {}, `${f.format(y.additional_heat_mwh_a)} MWh/a`)],
    ];
    if (zoneId && y.per_zone_mwh_a?.[zoneId] !== undefined) rows.push([`${t('selectedZone')} (${zoneId})`, `${f.format(y.per_zone_mwh_a[zoneId])} MWh/a`]);
    scn.replaceChildren(...[
      tabs,
      el('h1', {}, t('scenario')),
      slider,
      el('div', { class: 'x3d-ticks' }, ...s.years.map((v) => el('span', {}, String(v.year)))),
      table(rows),
      el('div', { class: 'x3d-note' }, t('scenarioNote')),
    ].filter((c) => c != null));
  }

  const sunPanel = el('div', { class: 'x3d-panel x3d-sun' });
  container.append(sunPanel);
  function applySun() {
    const [md, tz] = SUN_DATES.find(([d]) => d === state.sun.date) || SUN_DATES[1];
    const [m, d] = md.split('-').map(Number);
    const h = Math.floor(state.sun.hour);
    const min = Math.round((state.sun.hour - h) * 60);
    viewer.clock.currentTime = Cesium.JulianDate.fromDate(new Date(Date.UTC(new Date().getFullYear(), m - 1, d, h - tz, min)));
    viewer.shadows = !!state.sun.on;
    viewer.scene.requestRender();
  }
  function renderSun() {
    if (!L2) { sunPanel.style.display = 'none'; return; }
    sunPanel.style.display = '';
    sunPanel.style.left = scn.style.display === 'none' || !scn.childElementCount ? '10px' : '440px';
    const cb = el('input', { type: 'checkbox', onchange: (e) => { state.sun.on = e.target.checked; applySun(); } });
    cb.checked = state.sun.on;
    const ds = el('select', { 'aria-label': t('date'), onchange: (e) => { state.sun.date = e.target.value; applySun(); } },
      ...SUN_DATES.map(([d]) => el('option', { value: d }, lang === 'de' ? `${d.slice(3)}.${d.slice(0, 2)}.` : d)));
    ds.value = state.sun.date;
    const fmtH = (x) => `${String(Math.floor(x)).padStart(2, '0')}:${String(Math.round((x % 1) * 60)).padStart(2, '0')}`;
    const lbl = el('b', {}, fmtH(state.sun.hour));
    const sl = el('input', { type: 'range', min: '5', max: '21', step: '0.25', 'aria-label': t('time'),
      oninput: (e) => { state.sun.hour = Number(e.target.value); lbl.textContent = fmtH(state.sun.hour); applySun(); } });
    sl.value = String(state.sun.hour);
    sunPanel.replaceChildren(el('h1', {}, t('sun')), el('div', { class: 'x3d-note' }, t('sunNote')),
      el('label', {}, cb, t('shadows')), el('label', {}, `${t('date')} `, ds), el('div', {}, `${t('time')}: `, lbl), sl);
  }
  function median(a) { const v = [...a].sort((x, y) => x - y); return v.length ? v[Math.floor(v.length / 2)] : NaN; }
  function upShift(ts, dh) {
    if (!ts) return;
    const up = Cesium.Ellipsoid.WGS84.geodeticSurfaceNormal(ts.boundingSphere.center, new Cesium.Cartesian3());
    ts.modelMatrix = Cesium.Matrix4.fromTranslation(Cesium.Cartesian3.multiplyByScalar(up, dh, new Cesium.Cartesian3()));
  }
  function sampleHeights(carto) {
    const tp = viewer.terrainProvider;
    // most detailed level needs tile availability (quantized mesh); otherwise sample a fixed level
    return tp.availability ? Cesium.sampleTerrainMostDetailed(tp, carto) : Cesium.sampleTerrain(tp, 13, carto);
  }
  async function alignToTerrain() {
    const pts = L2?.sample_ground_points ?? [];
    state.align = null;
    if (!pts.length || !lod2) return;
    const carto = pts.map((q) => Cesium.Cartographic.fromDegrees(q.lon, q.lat));
    const res = await sampleHeights(carto);
    const d = res.map((c, i) => c.height - (pts[i].ground_nhn_m + geoidOffset)).filter(Number.isFinite);
    if (!d.length) return;
    const delta = median(d);
    const s = [...d].sort((x, y) => x - y);
    upShift(lod2, delta);
    for (const k of H3_LAYERS) upShift(h3[k], delta);
    state.align = { delta, offset: geoidOffset + delta, n: d.length,
      spread: (s[Math.floor(0.9 * (s.length - 1))] - s[Math.floor(0.1 * (s.length - 1))]) / 2 };
    if (planTerrain) {   // terrain variants already sit on the local ground (NHN + geoid offset)
      upShift(envelopes, delta); upShift(buildings, delta); state.envShift = 'terrain';
      return;
    }
    // B-Plan layers are built on the ellipsoid (h = 0): lift them to the median terrain height of the plans
    const plans = (state.summary?.plans ?? []).filter((q) => Number.isFinite(q.centroid_lon));
    if (plans.length && (envelopes || buildings)) {
      const pr = await sampleHeights(plans.map((q) => Cesium.Cartographic.fromDegrees(q.centroid_lon, q.centroid_lat)));
      const hh = median(pr.map((c) => c.height).filter(Number.isFinite));
      if (Number.isFinite(hh)) { upShift(envelopes, hh); upShift(buildings, hh); state.envShift = hh; }
    }
  }
  // setTerrain('ellipsoid' | 'basemapde' | 'custom' [, terrainProvider]) - a provider object (any Cesium
  // TerrainProvider) may be passed for 'custom', e.g. by an embedding page
  // terrain height (m, ellipsoidal) at a point, 0 without terrain - camera targets must sit on the terrain,
  // otherwise views computed for the ellipsoid end up below the ground once terrain is switched on
  async function groundAt(lon, lat) {
    if (state.terrain === 'ellipsoid') return 0;
    try {
      const [c] = await sampleHeights([Cesium.Cartographic.fromDegrees(lon, lat)]);
      return Number.isFinite(c.height) ? c.height : (state.envShift ?? 0);
    } catch (e) { return state.envShift ?? 0; }
  }
  let flyHomeFn = null;  // set in the camera section below
  async function setTerrain(id, provider) {
    state.terrainError = null;
    const url = id === 'basemapde' ? BASEMAP_TERRAIN.url : (id === 'custom' ? opts.terrainUrl : null);
    let ok = false;
    if (id === 'custom' && provider) {
      viewer.terrainProvider = provider;
      ok = true;
    } else if (url) {
      try {
        viewer.terrainProvider = await Cesium.CesiumTerrainProvider.fromUrl(url, {
          requestVertexNormals: true, credit: id === 'basemapde' ? BASEMAP_TERRAIN.credit : (opts.terrainCredit || undefined) });
        ok = true;
      } catch (e) { state.terrainError = String(e.message || e); }
    }
    if (!ok) viewer.terrainProvider = new Cesium.EllipsoidTerrainProvider();
    state.terrain = ok ? id : 'ellipsoid';
    viewer.scene.globe.depthTestAgainstTerrain = ok;
    clearSelection(); state.selected = null;
    await loadLod2(ok ? 'tileset.json' : 'tileset_ellipsoid.json');
    await loadH3(ok ? 'terrain' : 'ellipsoid');
    await loadPlanLayers(ok);
    state.align = null; state.envShift = null;
    if (ok) {
      try { await alignToTerrain(); } catch (e) { state.terrainError = String(e.message || e); }
    } else { if (envelopes) envelopes.modelMatrix = Cesium.Matrix4.IDENTITY.clone(); if (buildings) buildings.modelMatrix = Cesium.Matrix4.IDENTITY.clone(); }
    applyStyle(); renderAll();
    if (flyHomeFn) await flyHomeFn(1.0);
  }
  function setSun(o = {}) { Object.assign(state.sun, o); applySun(); renderSun(); }

  function setHeatYear(y) {
    if (!H3 || !H3.years.includes(Number(y))) return;
    state.h3Year = Number(y);
    if (state.colorBy !== 'lod2_scenario' && lod2) { setColorBy('lod2_scenario'); }
    else { applyStyle(); renderControls(); }
    renderInfo(); renderScenario();
  }
  function setUnderground(on) {
    state.under = !!on;
    const g = viewer.scene.globe;
    g.translucency.enabled = state.under;
    g.translucency.frontFaceAlphaByDistance = new Cesium.NearFarScalar(300.0, 0.3, 5000.0, 0.85);
    g.translucency.backFaceAlpha = 0.35;   // looking up from below the surface
    g.undergroundColor = Cesium.Color.fromCssColorString('#0b1220');
    viewer.scene.screenSpaceCameraController.enableCollisionDetection = !state.under;
    if (state.under) {
      for (const k of ['probes', 'subsurface']) { if (h3[k]) h3[k].show = true; h3Show[k] = true; }
    }
    // the ground drape is for the surface view; below ground the zone volumes show the same zones
    if (zonesDs) zonesDs.show = !state.under && h3Show.subsurface;
    renderControls(); viewer.scene.requestRender();
  }
  async function flyUnder() {
    setUnderground(true);
    const dv = L2?.default_view || H3?.default_view;
    if (!dv) return;
    const g = await groundAt(dv.lon, dv.lat);
    // camera ~70 m below the ground (inside the 100 m probe layer) looking slightly up: probes hang from the
    // buildings, pipes run below the streets, the protection-zone volume forms the floor
    viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(Cesium.Cartesian3.fromDegrees(dv.lon, dv.lat, g - 45), 40),
      { offset: new Cesium.HeadingPitchRange(Cesium.Math.toRadians(dv.heading_deg + 35), Cesium.Math.toRadians(3), 480), duration: 1.6 });
  }
  function fitPanels() {
    const h = scn.style.display === 'none' ? 0 : scn.offsetHeight;
    ctl.style.maxHeight = h ? `calc(100% - ${h + 48}px)` : '';
  }
  function renderAll() { renderControls(); renderInfo(); renderScenario(); renderSun(); }
  function setLang(l) { if (I18N[l]) { lang = l; renderAll(); } }
  function setYear(year) {
    const i = (state.summary?.heat_scenario?.years ?? []).findIndex((v) => v.year === year);
    if (i >= 0) { state.yearIdx = i; renderScenario(); }
  }
  renderAll();
  applySun();

  // --- camera
  const target = envelopes || buildings || lod2;
  const dv = L2?.default_view;
  if (dv && lod2) {
    const flyHome = async (duration) => viewer.camera.flyToBoundingSphere(
      new Cesium.BoundingSphere(Cesium.Cartesian3.fromDegrees(dv.lon, dv.lat, await groundAt(dv.lon, dv.lat)), 50),
      { offset: new Cesium.HeadingPitchRange(Cesium.Math.toRadians(dv.heading_deg), Cesium.Math.toRadians(dv.pitch_deg), dv.range_m), duration });
    flyHomeFn = flyHome;
    viewer.homeButton?.viewModel.command.beforeExecute.addEventListener((e) => { e.cancel = true; flyHome(1.0); });
    flyHome(0);
  } else if (target) {
    const r = target.boundingSphere.radius;
    viewer.homeButton?.viewModel.command.beforeExecute.addEventListener((e) => {
      e.cancel = true;
      viewer.zoomTo(target, new Cesium.HeadingPitchRange(0.3, -0.6, r * 2.6));
    });
    await viewer.zoomTo(target, new Cesium.HeadingPitchRange(0.3, -0.6, r * 2.6));
  }

  return {
    viewer, setLang, setYear, setColorBy, setTerrain, setSun, setHeatYear, setUnderground, flyUnder,
    get envelopes() { return envelopes; }, get buildings() { return buildings; },
    get lod2() { return lod2; }, get heat3d() { return h3; }, get zones() { return zonesDs; }, lod2Summary: L2, heat3dSummary: H3, state,
    destroy() { handler.destroy(); viewer.destroy(); container.replaceChildren(); container.classList.remove('x3d-root'); },
  };
}
