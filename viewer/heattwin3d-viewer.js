/**
 * HeatTwin3D viewer - ES module.
 *
 *   import { mountHeatTwin3D } from './heattwin3d-viewer.js';
 *   const app = await mountHeatTwin3D(document.getElementById('map3d'), {
 *     envelopesUrl: '/static/heattwin3d/envelopes/tileset.json',
 *     buildingsUrl: '/static/heattwin3d/buildings/tileset.json',
 *     summaryUrl:   '/static/heattwin3d/summary.json',
 *     lang: 'de',            // 'de' | 'en'
 *   });
 *   // app.setLang('en'); app.setYear(2035); app.destroy();
 *
 * LoD2 city model (Deliverable D1, output of `heattwin3d lod2`):
 *   lod2BaseUrl: '/static/heattwin3d/lod2'   // loads summary.json + tileset_ellipsoid.json | tileset.json
 *   terrainUrl:  'https://…/layer.json-dir' // optional quantized-mesh terrain (CesiumTerrainProvider)
 *   // app.setColorBy('lod2_pv'); app.setTerrain('ellipsoid'); app.setSun({on: true, hour: 15});
 * Set envelopesUrl / buildingsUrl / summaryUrl to null to show the LoD2 model alone.
 *
 * 3D heat-planning layers (Deliverable D3, output of `heattwin3d heat3d`):
 *   heat3dBaseUrl: '/static/heattwin3d/heat3d' // network/, probes/, subsurface/, drilling_zones.json, summary.json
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
  credit: '© basemap.de / <a href="https://www.bkg.bund.de" target="_blank" rel="noopener">BKG</a> (2026) <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a>, basemap.de 3D Gelände (DGM5)' };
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
    terrain: 'Gelände', terrainNone: 'Ohne Gelände (flach)', terrainBasemap: 'basemap.de 3D-Gelände (BKG, CC BY 4.0)',
    terrainCustom: 'Gelände (konfiguriert)', terrainFail: 'Gelände nicht ladbar – Ellipsoid aktiv',
    offsetApplied: 'Höhenoffset NHN→Ellipsoid', offsetEllipsoid: 'jedes Gebäude mit seinem Gelände auf die Kartenebene gesetzt (Höhen über Gelände bleiben)',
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
    h3Group: 'Wärmeplanung 3D', h3Network: 'Wärmenetz-Ausbau (Szenario)', h3Probes: 'Erdwärmesonden (Potenzial)',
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
    legendProbes: 'Erdwärmesonden je Flurstück – Potenzial, keine bestehenden Sonden (berechnete Lage und Tiefe):',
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
    terrain: 'Terrain', terrainNone: 'No terrain (flat)', terrainBasemap: 'basemap.de 3D terrain (BKG, CC BY 4.0)',
    terrainCustom: 'Terrain (configured)', terrainFail: 'Terrain could not be loaded – ellipsoid active',
    offsetApplied: 'Height offset NHN→ellipsoid', offsetEllipsoid: 'every building set with its ground onto the map plane (heights above ground kept)',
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
    h3Group: 'Heat planning in 3D', h3Network: 'Heat network expansion (scenario)', h3Probes: 'Borehole heat exchangers (potential)',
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
    legendProbes: 'Borehole fields per parcel – potential, not existing probes (computed position and depth):',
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

// UI strings of the v2 interface (merged into I18N) + a few corrected English terms
const I18N_UI = {
  de: {
    grpCity: 'Stadtmodell', grpHeat: 'Wärmeplanung 3D', grpPlanS: 'Bebauungsplan', grpView: 'Ansicht & Gelände',
    legend: 'Legende', colourMode: 'Einfärbung', layersOn: 'Ebenen an', layersLbl: 'Ebenen', close: 'Schließen',
    allFigures: 'Alle Kennzahlen', provenance: 'Herkunft & Annahmen', details: 'Details', play: 'Abspielen', pause: 'Anhalten',
    collapse: 'Einklappen', expand: 'Ausklappen', home: 'Startansicht', fullscreen: 'Vollbild', menu: 'Ebenen & Einstellungen',
    loading: 'Stadtmodell wird geladen …', tour: 'Kurze Tour', tourNext: 'Weiter', tourBack: 'Zurück', tourDone: 'Los geht’s',
    tourSkip: 'Überspringen', step: 'Schritt', of: 'von',
    tour1T: 'Wärmeplanung in 3D – nachvollziehbar', tour1: 'Gebäude, Untergrund und Wärmenetz einer Stadt in 3D, gebaut aus offenen amtlichen Daten. Jede Zahl trägt ihre Quelle, ihre Konfidenz und ihre Annahmen.',
    tour2T: 'Ebenen & Einfärbung', tour2: 'Die Ebenen sind nach Themen gruppiert. Öffnen Sie eine Gruppe, schalten Sie Ebenen an und wählen Sie die Einfärbung – die Legende steht direkt darunter.',
    tour3T: 'Alles ist anklickbar', tour3: 'Klicken Sie auf ein Gebäude, eine Trasse, ein Sondenfeld oder eine Wärmequelle. Die Karte zeigt die wichtigsten Kennzahlen und darunter Herkunft und Annahmen.',
    tour4T: 'Wärmewende 2025–2045', tour4: 'Ziehen Sie den Regler oder drücken Sie ▶: Trassen, Anschlüsse und der CO₂-Pfad ändern sich Jahr für Jahr. Illustratives Szenario, keine Entscheidung der Kommune.',
    tour5T: 'Unter die Stadt', tour5: 'Hier schalten Sie die Untergrund-Ansicht ein: Erdwärmesonden je Flurstück, Leitungen und Wasserschutzgebiete werden sichtbar.',
    hintClick: 'Gebäude, Trasse oder Sondenfeld anklicken', scenarioMode: 'Gebäude nach Versorgungspfad färben',
    surfaceView: 'Oberfläche', underView: 'Untergrund-Ansicht', modelHeat: 'Wärmebedarf', kpiHeat: 'Wärmebedarf kalibriert',
    kpiSpec: 'spezifisch', kpiHeight: 'Höhe', kpiPv: 'PV-Potenzial (Modell)', kpiLen: 'Trassenlänge', kpiBuild: 'Gebäude angeschlossen',
    kpiConn: 'angeschlossener Bedarf', kpiDens: 'Wärmeliniendichte', kpiBore: 'benötigte Bohrlänge', kpiProbes: 'Sonden auf dem Flurstück',
    kpiCov: 'Deckung', kpiArea: 'Fläche', kpiDist: 'Abstand zum Netz', kpiHmin: 'Höhe min', kpiHmax: 'Höhe max',
    kpiNb: 'Bestandsgebäude', heatPlanning: 'Wärmeplanung', networkLegend: 'Wärmenetz & Quellen', probeLegend: 'Erdwärmesonden',
    wsgLegend: 'Wasserschutzgebiete', dataNote: 'Hinweis zu den Daten', viewTerrain: 'Gelände', moreInfo: 'Mehr zur Höhenreferenz',
    builtWith: 'Offene Daten · OGC 3D Tiles 1.1 · CesiumJS', buildings3d: 'LoD2-Gebäude', presetShort: 'CO₂-Pfad',
    chip_lod2_heat: 'Wärmebedarf', chip_lod2_spec: 'Spez. Wärmebedarf', chip_lod2_age: 'Baualter', chip_lod2_pv: 'PV je Dachfläche',
    chip_lod2_function: 'Funktion', chip_lod2_scenario: 'Versorgungspfad', chip_height_limit: 'Höhengrenze', chip_height_check: 'Höhenvergleich',
    chip_heat: 'Wärmebedarf', chip_headroom: 'Volumenreserve', chip_confidence: 'Konfidenz',
    // tools
    tools: 'Werkzeuge', toolSearch: 'Adresse suchen', toolMeasure: 'Messen', toolProfile: 'Höhenprofil', toolShare: 'Ansicht teilen',
    toolExport: 'Bild & Druck', searchPh: 'Straße und Hausnummer …', searchNone: 'Für diese Stadt gibt es noch keinen Adressindex.',
    noResults: 'Keine Treffer.', searchNote: 'Adressen aus den amtlichen Gebäudedaten (ALKIS / Wärmeatlas). Treffer öffnet die Gebäudekarte.',
    loadingShort: 'Wird geladen …', measureDist: 'Strecke', measureArea: 'Fläche',
    measureHint: 'Punkte auf Gebäude oder Gelände klicken, Doppelklick beendet.', measureHintArea: 'Eckpunkte klicken, Doppelklick schließt die Fläche.',
    mTotal: 'Länge (3D)', mHoriz: 'Länge horizontal', mHeight: 'Höhenunterschied', mArea: 'Fläche (horizontal)', mPerim: 'Umfang',
    mNew: 'Neu messen', finish: 'Beenden', measureNote: 'Messung im 3D-Modell, Genauigkeit etwa ±1 m. Keine amtliche Vermessung.',
    profileHint: 'Linie mit zwei oder mehr Punkten zeichnen, Doppelklick berechnet das Profil.', pSurface: 'Oberfläche (Gebäude, Gelände)',
    pGround: 'Gelände (basemap.de)', pLength: 'Länge', pGroundRange: 'Gelände', pUpDown: 'Anstieg / Gefälle',
    pNoteTerrain: 'Höhen in m NHN (Gelände: basemap.de DGM, Näherung über konstanten Geoid-Offset).',
    probeFocus: 'Nur Umgebung zeigen (150 m um Auswahl bzw. Bildmitte)',
    pNoteEllipsoid: 'Ohne Gelände: Höhen über dem eigenen Gelände (Gelände = 0 m). Für echte Höhen über NHN unter „Ansicht & Gelände“ das basemap.de-Gelände wählen.',
    shareHint: 'Der Link öffnet genau diese Ansicht: Blickwinkel, Einfärbung, Jahr und Ebenen.', copyLink: 'Link kopieren',
    copied: 'Link kopiert.', copyManual: 'Link markiert – mit Strg/⌘+C kopieren.', shareNative: 'Teilen …',
    exportHint: 'Speichert die aktuelle Ansicht mit Titel, Legende und Quellenangaben, z. B. für Gemeinderatsvorlagen.',
    exportPng: 'Bild (PNG)', printPdf: 'Drucken / PDF', exportDone: 'Fertig.', exportFoot: 'HeatTwin3D · Szenario-Werte sind illustrativ',
    sunrise: 'Sonnenaufgang', sunset: 'Sonnenuntergang', day: 'Tag',
  },
  en: {
    grpCity: 'City model', grpHeat: 'Heat planning in 3D', grpPlanS: 'Development plan', grpView: 'View & terrain',
    legend: 'Legend', colourMode: 'Colour by', layersOn: 'layers on', layersLbl: 'Layers', close: 'Close',
    allFigures: 'All figures', provenance: 'Provenance & assumptions', details: 'Details', play: 'Play', pause: 'Pause',
    collapse: 'Collapse', expand: 'Expand', home: 'Home view', fullscreen: 'Full screen', menu: 'Layers & settings',
    loading: 'Loading city model …', tour: 'Quick tour', tourNext: 'Next', tourBack: 'Back', tourDone: 'Get started',
    tourSkip: 'Skip', step: 'Step', of: 'of',
    tour1T: 'Heat planning in 3D – fully traceable', tour1: 'Buildings, subsurface and heat network of a town in 3D, built from open official data. Every figure carries its source, its confidence and its assumptions.',
    tour2T: 'Layers & colouring', tour2: 'Layers are grouped by topic. Open a group, switch layers on and pick a colour mode – the legend appears right below.',
    tour3T: 'Everything is clickable', tour3: 'Click a building, a network trench, a borehole field or a heat source. The card shows the key figures, followed by provenance and assumptions.',
    tour4T: 'Heat transition 2025–2045', tour4: 'Drag the slider or press ▶: trenches, connections and the CO₂ path change year by year. Illustrative scenario, not a municipal decision.',
    tour5T: 'Below the city', tour5: 'Switch on the underground view here: borehole heat exchangers per parcel, pipes and water protection zones become visible.',
    hintClick: 'Click a building, trench or borehole field', scenarioMode: 'Colour buildings by supply path',
    surfaceView: 'Surface', underView: 'Underground view', modelHeat: 'Heat demand', kpiHeat: 'Calibrated heat demand',
    kpiSpec: 'specific', kpiHeight: 'Height', kpiPv: 'PV potential (model)', kpiLen: 'Trench length', kpiBuild: 'Buildings connected',
    kpiConn: 'Connected demand', kpiDens: 'Linear heat density', kpiBore: 'Borehole length needed', kpiProbes: 'Probes on the parcel',
    kpiCov: 'Coverage', kpiArea: 'Area', kpiDist: 'Distance to network', kpiHmin: 'Height min', kpiHmax: 'Height max',
    kpiNb: 'Existing buildings', heatPlanning: 'Heat planning', networkLegend: 'Heat network & sources', probeLegend: 'Borehole heat exchangers',
    wsgLegend: 'Water protection zones', dataNote: 'Note on the data', viewTerrain: 'Terrain', moreInfo: 'More on the height reference',
    builtWith: 'Open data · OGC 3D Tiles 1.1 · CesiumJS', buildings3d: 'LoD2 buildings', presetShort: 'CO₂ path',
    chip_lod2_heat: 'Heat demand', chip_lod2_spec: 'Specific heat demand', chip_lod2_age: 'Construction age', chip_lod2_pv: 'PV per roof face',
    chip_lod2_function: 'Function', chip_lod2_scenario: 'Supply path', chip_height_limit: 'Height limit', chip_height_check: 'Height check',
    chip_heat: 'Heat demand', chip_headroom: 'Volume headroom', chip_confidence: 'Confidence',
    // corrected / clearer English terms
    line_density_mwh_m_a: 'Linear heat density', co2: 'Heating CO₂ emissions (whole town)',
    fit_passt_tiefer: 'only with probes > 100 m (notification under the Federal Mining Act)',
    path_netz_option: 'Network option (area under review) – connected', path_netz_option_later: 'Network option (area under review) – later',
    trenchOpt: 'optional (areas under review)', lcohDez: 'Levelised cost of heat, decentralised', optional: 'optional (area under review)',
    h3Subsurface: 'Water protection zones (subsurface)', envelopes: 'Regulatory building envelopes (B-Plan)',
    h3Network: 'Heat network build-out (scenario)', titleLod2: 'City model & planning law in 3D',
    // tools
    tools: 'Tools', toolSearch: 'Find address', toolMeasure: 'Measure', toolProfile: 'Height profile', toolShare: 'Share this view',
    toolExport: 'Image & print', searchPh: 'Street and house number …', searchNone: 'No address index for this town yet.',
    noResults: 'No results.', searchNote: 'Addresses from the official building data (ALKIS / heat atlas). A result opens the building card.',
    loadingShort: 'Loading …', measureDist: 'Distance', measureArea: 'Area',
    measureHint: 'Click points on buildings or ground, double-click to finish.', measureHintArea: 'Click the corners, double-click closes the area.',
    mTotal: 'Length (3D)', mHoriz: 'Horizontal length', mHeight: 'Height difference', mArea: 'Area (horizontal)', mPerim: 'Perimeter',
    mNew: 'Measure again', finish: 'Finish', measureNote: 'Measured in the 3D model, accuracy about ±1 m. Not an official survey.',
    profileHint: 'Draw a line with two or more points, double-click computes the profile.', pSurface: 'Surface (buildings, terrain)',
    pGround: 'Terrain (basemap.de)', pLength: 'Length', pGroundRange: 'Terrain', pUpDown: 'Ascent / descent',
    pNoteTerrain: 'Heights in m above sea level (NHN; terrain: basemap.de DEM, approximated with a constant geoid offset).',
    probeFocus: 'Only nearby (150 m around the selection or view centre)',
    pNoteEllipsoid: 'Without terrain, heights are above the local ground (ground = 0 m). For real heights above sea level choose the basemap.de terrain under “View & terrain”.',
    shareHint: 'The link opens exactly this view: camera, colouring, year and layers.', copyLink: 'Copy link',
    copied: 'Link copied.', copyManual: 'Link selected – press Ctrl/⌘+C to copy.', shareNative: 'Share …',
    exportHint: 'Saves the current view with title, legend and data credits, e.g. for a council report.',
    exportPng: 'Image (PNG)', printPdf: 'Print / PDF', exportDone: 'Done.', exportFoot: 'HeatTwin3D · scenario values are illustrative',
    sunrise: 'Sunrise', sunset: 'Sunset', day: 'Day',
  },
};
for (const l of ['de', 'en']) Object.assign(I18N[l], I18N_UI[l]);

// inline icons (static strings, 24-unit viewBox, stroke = currentColor)
const ICONS = {
  city: '<path d="M3 21h18M5 21V8l5-3v16M10 21V5l9 4v12M14 11h2M14 15h2"/>',
  heat: '<path d="M12 3c1 3.5 5 5.5 5 10a5 5 0 0 1-10 0c0-2.4 1.3-3.9 2.5-5 .3 2 1.2 3 2.5 3-.7-2.6-.4-5.4 0-8Z"/>',
  plan: '<path d="M4 6l5-2 6 2 5-2v14l-5 2-6-2-5 2V6ZM9 4v14M15 6v14"/>',
  view: '<path d="M3 18l6-7 4 4 3-3 5 6H3ZM16 7.5a1.5 1.5 0 1 0 0-.01"/>',
  chev: '<path d="M6 9l6 6 6-6"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  play: '<path d="M8 5.5v13l11-6.5-11-6.5Z" fill="currentColor"/>',
  pause: '<path d="M8 5h3v14H8zM13 5h3v14h-3z" fill="currentColor"/>',
  home: '<path d="M4 11l8-7 8 7v9h-5v-6H9v6H4v-9Z"/>',
  under: '<path d="M3 9h18M6 9v7M12 9v11M18 9v5M9 4l3 2 3-2"/>',
  dive: '<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>',
  help: '<path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17.5v.01"/><circle cx="12" cy="12" r="9"/>',
  full: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  back: '<path d="M15 6l-6 6 6 6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
  ruler: '<path d="M3 17L17 3l4 4L7 21l-4-4ZM7 13l2 2M10 10l2 2M13 7l2 2"/>',
  profile: '<path d="M3 19h18M3 16l4-5 3 3 4-7 3 5 4-2"/>',
  share: '<circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8.2 10.8l7.6-3.6M8.2 13.2l7.6 3.6"/>',
  camera: '<path d="M4 8h3l2-3h6l2 3h3v11H4V8Z"/><circle cx="12" cy="13" r="3.5"/>',
  print: '<path d="M7 9V3h10v6M7 17H4v-7h16v7h-3M7 14h10v7H7v-7Z"/>',
  pin: '<path d="M12 21s-6-5.6-6-11a6 6 0 0 1 12 0c0 5.4-6 11-6 11Z"/><circle cx="12" cy="10" r="2"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M4 16V5a1 1 0 0 1 1-1h11"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  pointer: '<path d="M6 3l12 7-5 1.5L10.5 17 6 3Z"/>',
};
function svgIcon(name, size = 16) {
  const s = document.createElement('span');
  s.className = 'x3d-ico-i';
  s.style.display = 'inline-flex';
  // trusted static markup from ICONS only
  s.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ''}</svg>`;
  return s;
}
// readable text colour on a coloured pill
function inkFor(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''));
  if (!m) return '#0b1220';
  const n = parseInt(m[1], 16);
  const lum = (0.2126 * ((n >> 16) & 255) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255)) / 255;
  return lum > 0.55 ? '#0b1220' : '#ffffff';
}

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
  if (!document.querySelector('link[data-heattwin3d-cesium]')) {
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = `${base}Widgets/widgets.css`;
    css.dataset.heattwin3dCesium = '1';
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

const STYLE_ID = 'heattwin3d-style-v2';
// Dark theme applies to the UI only - the basemap / 3D canvas is never filtered.
const CSS = `
.x3d-root{position:relative;width:100%;height:100%;overflow:hidden;color-scheme:dark;
  font:13px/1.45 Inter,"Segoe UI",system-ui,-apple-system,Roboto,"Helvetica Neue",sans-serif;
  --x-bg:rgba(13,18,28,.84);--x-bg-solid:#0f1520;--x-el:rgba(255,255,255,.045);--x-el2:rgba(255,255,255,.08);
  --x-line:rgba(255,255,255,.09);--x-fg:#e8ecf3;--x-mute:#97a1b3;--x-dim:#6b7486;
  --x-acc:#38bdf8;--x-acc-bg:rgba(56,189,248,.14);--x-heat:#fb923c;--x-warn:#fbbf24;--x-bad:#f87171;
  --x-r:14px;--x-top:56px;--x-side:316px;--x-shadow:0 10px 30px rgba(0,0,0,.38),0 1px 0 rgba(255,255,255,.04) inset}
.x3d-root *{box-sizing:border-box}
.x3d-globe{position:absolute;inset:0}
.x3d-glass{background:var(--x-bg);color:var(--x-fg);border:1px solid var(--x-line);border-radius:var(--x-r);
  box-shadow:var(--x-shadow);backdrop-filter:blur(16px) saturate(1.3);-webkit-backdrop-filter:blur(16px) saturate(1.3)}
:where(.x3d-root) button{font:inherit;color:inherit}
.x3d-root a{color:var(--x-acc)}
/* hide Cesium chrome we replace */
.x3d-root .cesium-viewer-toolbar{display:none}
.x3d-root .cesium-widget-credits{left:auto!important;right:10px!important;bottom:6px!important;font-size:10px;opacity:.8;text-align:right}
.x3d-root .cesium-credit-logoContainer img{height:16px}
/* ---------------------------------------------------------------- top bar */
.x3d-top{position:absolute;z-index:5;top:10px;left:10px;right:10px;height:var(--x-top);display:flex;align-items:center;gap:10px;padding:0 10px 0 12px}
.x3d-brand{display:flex;align-items:center;gap:10px;min-width:0}
.x3d-logo{flex:none;width:32px;height:32px;border-radius:9px;display:grid;place-items:center;font-weight:800;font-size:12px;letter-spacing:.02em;color:#0b1220;
  background:conic-gradient(from 210deg,#38bdf8,#a78bfa,#fb923c,#38bdf8)}
.x3d-ttl{min-width:0}.x3d-ttl b{display:block;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.x3d-ttl span{display:block;font-size:11.5px;color:var(--x-mute);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.x3d-city{flex:none;font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;background:var(--x-acc-bg);color:var(--x-acc);border:1px solid rgba(56,189,248,.3)}
.x3d-spacer{flex:1}
.x3d-back{flex:none;display:inline-flex;align-items:center;gap:6px;text-decoration:none;font-size:12.5px;padding:6px 10px;border-radius:9px;border:1px solid var(--x-line);background:var(--x-el)}
.x3d-root .x3d-back{color:var(--x-fg)}
.x3d-back:hover{background:var(--x-el2)}
.x3d-seg{display:inline-flex;padding:3px;border-radius:10px;background:var(--x-el);border:1px solid var(--x-line)}
.x3d-seg button{border:0;background:none;padding:4px 10px;border-radius:7px;cursor:pointer;font-size:12px;font-weight:600;color:var(--x-mute)}
.x3d-seg button.on{background:var(--x-fg);color:#0b1220}
.x3d-ibtn{flex:none;display:inline-grid;place-items:center;width:34px;height:34px;border-radius:10px;border:1px solid var(--x-line);background:var(--x-el);cursor:pointer}
.x3d-ibtn:hover{background:var(--x-el2)}.x3d-ibtn.on{background:var(--x-acc-bg);border-color:rgba(56,189,248,.45);color:var(--x-acc)}
.x3d-ibtn svg,.x3d-ico svg{display:block}
.x3d-menu{display:none}
/* ---------------------------------------------------------------- sidebar */
.x3d-side{position:absolute;z-index:4;top:calc(var(--x-top) + 20px);left:10px;bottom:34px;width:var(--x-side);display:flex;flex-direction:column;overflow:hidden}
.x3d-scroll{overflow:auto;padding:6px;flex:1;scrollbar-width:thin;scrollbar-color:rgba(255,255,255,.15) transparent}
.x3d-sec{border-radius:11px;margin-bottom:4px}
.x3d-sec.open{background:var(--x-el)}
.x3d-sh{width:100%;display:flex;align-items:center;gap:10px;padding:9px 10px;border:0;background:none;cursor:pointer;border-radius:11px;text-align:left}
.x3d-sh:hover{background:var(--x-el)}
.x3d-sh .x3d-ico{flex:none;width:30px;height:30px;border-radius:9px;display:grid;place-items:center;background:var(--x-el2)}
.x3d-sec.open .x3d-sh .x3d-ico{background:var(--x-acc-bg);color:var(--x-acc)}
.x3d-sh b{display:block;font-size:13px}.x3d-sh small{display:block;color:var(--x-mute);font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:200px}
.x3d-sh .x3d-chev{margin-left:auto;color:var(--x-dim);transition:transform .18s}
.x3d-sec.open .x3d-chev{transform:rotate(180deg)}
.x3d-sb{padding:2px 12px 12px}
.x3d-lbl{font-size:10.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--x-dim);margin:12px 0 6px}
.x3d-row{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:6px 0;cursor:pointer}
.x3d-row span{display:flex;align-items:center;gap:8px}
.x3d-dot{width:10px;height:10px;border-radius:3px;flex:none;border:1px solid rgba(255,255,255,.2)}
.x3d-tg{appearance:none;-webkit-appearance:none;flex:none;width:34px;height:20px;border-radius:999px;background:rgba(255,255,255,.16);position:relative;cursor:pointer;transition:background .15s;margin:0}
.x3d-tg::after{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:#fff;transition:transform .15s;box-shadow:0 1px 3px rgba(0,0,0,.4)}
.x3d-tg:checked{background:var(--x-acc)}.x3d-tg:checked::after{transform:translateX(14px)}
.x3d-tg:focus-visible,.x3d-root button:focus-visible,.x3d-root select:focus-visible{outline:2px solid var(--x-acc);outline-offset:2px}
.x3d-chips{display:flex;flex-wrap:wrap;gap:6px}
.x3d-chip{border:1px solid var(--x-line);background:var(--x-el);padding:5px 10px;border-radius:999px;cursor:pointer;font-size:12px}
.x3d-chip:hover{background:var(--x-el2)}.x3d-chip.on{background:var(--x-acc);border-color:var(--x-acc);color:#06121f;font-weight:600}
.x3d-root select{width:100%;background:var(--x-bg-solid);color:var(--x-fg);border:1px solid var(--x-line);border-radius:9px;padding:6px 8px;font:inherit;font-size:12.5px}
.x3d-btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;width:100%;padding:8px 10px;border-radius:10px;border:1px solid rgba(56,189,248,.35);background:var(--x-acc-bg);color:var(--x-acc);cursor:pointer;font-weight:600;font-size:12.5px;margin-top:8px}
.x3d-btn:hover{background:rgba(56,189,248,.22)}
.x3d-legend{margin-top:10px;padding:10px;border-radius:10px;background:rgba(0,0,0,.22);border:1px solid var(--x-line)}
.x3d-legend .x3d-lt{font-size:11.5px;color:var(--x-mute);margin-bottom:6px}
.x3d-li{display:flex;align-items:center;gap:8px;font-size:12px;padding:1.5px 0}
.x3d-li i{width:12px;height:12px;border-radius:3px;flex:none;border:1px solid rgba(255,255,255,.18)}
.x3d-ramp{height:10px;border-radius:4px;border:1px solid rgba(255,255,255,.15)}
.x3d-rampl{display:flex;justify-content:space-between;font-size:11px;color:var(--x-mute);margin-top:3px;font-variant-numeric:tabular-nums}
.x3d-note{color:var(--x-mute);font-size:11.5px;margin-top:6px}
.x3d-credit{color:var(--x-dim);font-size:10.5px;margin-top:8px}.x3d-credit a{color:var(--x-dim)}
.x3d-call{display:flex;gap:8px;align-items:flex-start;font-size:11.5px;padding:8px 10px;border-radius:10px;margin:8px 0;border:1px solid}
.x3d-call.warn{background:rgba(251,191,36,.08);border-color:rgba(251,191,36,.3);color:#fde68a}
.x3d-call.bad{background:rgba(248,113,113,.1);border-color:rgba(248,113,113,.35);color:#fecaca;font-weight:600}
.x3d-call.info{background:rgba(56,189,248,.08);border-color:rgba(56,189,248,.28);color:#bae6fd}
.x3d-assume{display:inline-block;background:var(--x-warn);color:#1a1300;font-size:9.5px;font-weight:800;letter-spacing:.04em;padding:1px 5px;border-radius:4px;margin-left:6px;vertical-align:1px}
.x3d-err{color:#fca5a5;font-size:11.5px;padding:6px 12px}
.x3d-slider{width:100%;accent-color:var(--x-acc)}
.x3d-kv{display:flex;justify-content:space-between;gap:8px;font-size:12px}
.x3d-foot{padding:8px 14px;border-top:1px solid var(--x-line);font-size:10.5px;color:var(--x-dim);display:flex;justify-content:space-between;gap:8px}
/* ---------------------------------------------------------------- info card */
.x3d-card{position:absolute;z-index:4;top:calc(var(--x-top) + 20px);right:10px;width:372px;max-height:calc(100% - var(--x-top) - 54px);display:flex;flex-direction:column;overflow:hidden;
  transition:opacity .18s,transform .18s}
.x3d-card.hide{opacity:0;transform:translateX(16px);pointer-events:none}
.x3d-ch{padding:14px 14px 10px;border-bottom:1px solid var(--x-line);position:relative}
.x3d-kick{font-size:10.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--x-acc);padding-right:34px}
.x3d-ch h2{margin:3px 34px 2px 0;font-size:17px;line-height:1.25}
.x3d-ch .x3d-sub{color:var(--x-mute);font-size:12px}
.x3d-x{position:absolute;top:10px;right:10px}
.x3d-pills{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.x3d-pill{display:inline-flex;align-items:center;gap:4px;padding:2px 9px;border-radius:999px;font-size:11.5px;font-weight:600;line-height:1.5}
.x3d-cb{overflow:auto;padding:10px 14px 14px;scrollbar-width:thin;scrollbar-color:rgba(255,255,255,.15) transparent}
.x3d-kpis{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin-bottom:6px}
.x3d-kpi{background:var(--x-el);border:1px solid var(--x-line);border-radius:11px;padding:8px 10px;min-width:0}
.x3d-kpi b{display:block;font-size:17px;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.x3d-kpi>span{display:block;font-size:11px;color:var(--x-mute);line-height:1.3}
.x3d-root details{border-top:1px solid var(--x-line)}
.x3d-root details:first-of-type{border-top:0}
.x3d-root summary{list-style:none;cursor:pointer;display:flex;align-items:center;justify-content:space-between;padding:10px 0;font-weight:600;font-size:12.5px}
.x3d-root summary::-webkit-details-marker{display:none}
.x3d-root summary .x3d-chev{color:var(--x-dim);transition:transform .18s}
.x3d-root details[open] summary .x3d-chev{transform:rotate(180deg)}
.x3d-root details>div{padding-bottom:10px}
.x3d-tbl{width:100%;border-collapse:collapse;font-size:12px}
.x3d-tbl td{padding:5px 0;border-bottom:1px solid var(--x-line);vertical-align:top;color:var(--x-mute)}
.x3d-tbl tr:last-child td{border-bottom:0}
.x3d-tbl td:first-child{width:44%;padding-right:10px}
.x3d-subrow{margin:-4px 0 2px 18px;font-size:12px;color:var(--x-mute)}
.x3d-tbl td:last-child{text-align:left;padding-left:0;font-variant-numeric:tabular-nums;word-break:break-word;color:var(--x-fg)}
.x3d-ztbl{width:100%;border-collapse:collapse;font-size:11.5px}.x3d-ztbl th{color:var(--x-mute);font-weight:600;text-align:left}
.x3d-ztbl td,.x3d-ztbl th{padding:4px 6px 4px 0;border-bottom:1px solid var(--x-line);vertical-align:top}
.x3d-gaps{margin:4px 0 0 16px;padding:0;font-size:11.5px;color:var(--x-mute)}.x3d-gaps li{margin:2px 0}
/* ---------------------------------------------------------------- timeline dock */
.x3d-dock{position:absolute;z-index:4;bottom:34px;left:calc(var(--x-side) + 22px);right:394px;max-width:760px;margin:0 auto;padding:12px 14px}
.x3d-root.nocard .x3d-dock{right:10px}
.x3d-dh{display:flex;align-items:center;gap:10px}
.x3d-dh .x3d-tabs{display:inline-flex;gap:4px}
.x3d-tab{border:0;background:none;padding:4px 10px;border-radius:8px;cursor:pointer;font-weight:600;font-size:12.5px;color:var(--x-mute)}
.x3d-tab.on{background:var(--x-el2);color:var(--x-fg)}
.x3d-dt{font-weight:700;font-size:13px}
.x3d-year{font-size:22px;font-weight:800;font-variant-numeric:tabular-nums;letter-spacing:-.01em;margin-left:auto}
.x3d-tl{display:flex;align-items:center;gap:12px;margin-top:8px}
.x3d-play{flex:none;width:38px;height:38px;border-radius:50%;border:0;display:grid;place-items:center;cursor:pointer;background:var(--x-fg);color:#0b1220}
.x3d-play:hover{background:#fff}
.x3d-track{flex:1;position:relative;padding-top:2px}
.x3d-ticks{display:flex;justify-content:space-between;margin-top:2px}
.x3d-ticks button{border:0;background:none;cursor:pointer;font-size:11.5px;color:var(--x-mute);padding:2px 4px;border-radius:6px;font-variant-numeric:tabular-nums}
.x3d-ticks button.on{color:var(--x-fg);font-weight:700;background:var(--x-el2)}
.x3d-dk{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:10px}
.x3d-df{display:flex;align-items:center;gap:10px;margin-top:8px;font-size:11.5px;color:var(--x-mute)}
.x3d-df select{width:auto;max-width:240px;padding:3px 6px;font-size:11.5px}
.x3d-dock.min{right:auto;left:calc(var(--x-side) + 22px);width:auto;padding:8px 10px}
/* ---------------------------------------------------------------- map controls, hint, loader */
.x3d-mapctl{position:absolute;z-index:4;left:calc(var(--x-side) + 22px);top:calc(var(--x-top) + 20px);display:flex;flex-direction:column;gap:6px;padding:6px}
.x3d-hint{position:absolute;z-index:3;left:50%;top:calc(var(--x-top) + 22px);transform:translateX(-50%);padding:7px 14px;font-size:12.5px;border-radius:999px;display:flex;align-items:center;gap:8px;
  transition:opacity .3s;pointer-events:none}
.x3d-hint.hide{opacity:0}
.x3d-loader{position:absolute;inset:0;z-index:20;display:grid;place-items:center;background:radial-gradient(circle at 50% 40%,#172033,#0b0f17 70%);transition:opacity .4s}
.x3d-loader.hide{opacity:0;pointer-events:none}
.x3d-loader div{display:flex;flex-direction:column;align-items:center;gap:14px;color:var(--x-mute);font-size:13px}
.x3d-spin{width:38px;height:38px;border-radius:50%;border:3px solid rgba(255,255,255,.1);border-top-color:var(--x-acc);animation:x3dspin 1s linear infinite}
@keyframes x3dspin{to{transform:rotate(360deg)}}
/* ---------------------------------------------------------------- tools panel */
.x3d-mapctl .x3d-sep{height:1px;background:var(--x-line);margin:2px 4px}
.x3d-toolp{position:absolute;z-index:6;left:calc(var(--x-side) + 76px);top:calc(var(--x-top) + 20px);width:318px;max-height:calc(100% - var(--x-top) - 54px);
  display:flex;flex-direction:column;overflow:hidden;transition:opacity .18s,transform .18s}
.x3d-toolp.hide{opacity:0;transform:translateX(-10px);pointer-events:none}
.x3d-th{display:flex;align-items:center;gap:8px;padding:10px 10px 8px 12px;border-bottom:1px solid var(--x-line)}
.x3d-th b{font-size:13.5px}
.x3d-ibtn.x3d-sm{width:28px;height:28px;border-radius:8px}
.x3d-tb2{padding:10px 12px 12px;overflow:auto;display:flex;flex-direction:column;gap:8px}
.x3d-in{width:100%;padding:8px 10px;border-radius:9px;border:1px solid var(--x-line);background:rgba(0,0,0,.25);color:var(--x-fg);font:inherit}
.x3d-in:focus{outline:2px solid rgba(56,189,248,.5);outline-offset:0}
.x3d-sres{display:flex;flex-direction:column;gap:2px}
.x3d-sitem{display:flex;align-items:center;gap:8px;text-align:left;padding:7px 8px;border-radius:8px;border:0;background:none;cursor:pointer}
.x3d-sitem:hover,.x3d-sitem:focus{background:var(--x-el2)}
.x3d-sitem .x3d-ico-i{color:var(--x-acc)}
.x3d-trow{display:flex;gap:8px;flex-wrap:wrap}
.x3d-btn2{display:inline-flex;align-items:center;gap:6px;padding:7px 12px;border-radius:9px;border:1px solid var(--x-line);background:var(--x-el);cursor:pointer;font-size:12.5px}
.x3d-btn2:hover{background:var(--x-el2)}
.x3d-btn2.pri{background:var(--x-acc);border-color:var(--x-acc);color:#06121f;font-weight:700}
.x3d-toolp .x3d-kv{display:flex;justify-content:space-between;gap:10px;font-size:12.5px;padding:3px 0;border-bottom:1px dashed var(--x-line)}
.x3d-toolp .x3d-kv span{color:var(--x-mute)}
.x3d-prof{width:100%;height:auto;background:rgba(0,0,0,.2);border-radius:9px}
.x3d-root.tooling .x3d-hint{opacity:0}
/* ---------------------------------------------------------------- tour */
.x3d-tour{position:absolute;inset:0;z-index:30}
.x3d-hole{position:absolute;border-radius:14px;box-shadow:0 0 0 9999px rgba(3,6,12,.62);border:2px solid var(--x-acc);transition:all .25s;pointer-events:none}
.x3d-tip{position:absolute;width:330px;padding:16px;transition:top .25s,left .25s}
.x3d-tip h3{margin:2px 0 6px;font-size:15px}.x3d-tip p{margin:0;color:#c9d1de;font-size:12.5px}
.x3d-tip .x3d-step{font-size:11px;color:var(--x-acc);font-weight:700;letter-spacing:.05em;text-transform:uppercase}
.x3d-tb{display:flex;gap:8px;margin-top:14px;align-items:center}
.x3d-tb .x3d-spacer{flex:1}
.x3d-tb button{border:1px solid var(--x-line);background:var(--x-el);border-radius:9px;padding:6px 12px;cursor:pointer;font-size:12.5px}
.x3d-tb button.pri{background:var(--x-acc);border-color:var(--x-acc);color:#06121f;font-weight:700}
.x3d-tb .x3d-skip{border:0;background:none;color:var(--x-mute);padding:6px 4px}
/* ---------------------------------------------------------------- responsive */
@media (max-width:1180px){.x3d-dk{grid-template-columns:repeat(2,1fr)}}
@media (max-width:980px){
  .x3d-dock,.x3d-root.nocard .x3d-dock{left:calc(var(--x-side) + 22px);right:10px}
  .x3d-root:not(.nocard) .x3d-dock{display:none}
}
@media (max-width:760px){
  .x3d-root{--x-top:50px}
  .x3d-menu{display:inline-grid}
  .x3d-ttl span,.x3d-city{display:none}
  .x3d-side{z-index:7;bottom:10px;width:min(340px,calc(100% - 20px));transform:translateX(-110%);transition:transform .22s}
  .x3d-root.sideopen .x3d-side{transform:none}
  .x3d-card{left:10px;right:10px;width:auto;top:auto;bottom:10px;max-height:58%}
  .x3d-dock,.x3d-root.nocard .x3d-dock{left:10px;right:10px;bottom:30px;padding:10px}
  .x3d-dock.min{right:auto}
  .x3d-df{display:none}
  .x3d-dk{gap:6px}.x3d-dk .x3d-kpi b{font-size:15px}
  .x3d-year{font-size:18px}
  .x3d-mapctl{left:auto;right:10px}
  .x3d-toolp{left:10px;right:70px;width:auto;max-height:55%}
  .x3d-back b{display:none}
  .x3d-tip{left:10px!important;right:10px;width:auto}
}
`;

// ------------------------------------------------------------------ main
export async function mountHeatTwin3D(container, options = {}) {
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
    basemapTerrain: true,      // offer the basemap.de preset in the terrain list
    terrain: 'basemapde',      // start terrain: 'basemapde' (falls back to the flat model) or 'ellipsoid' (flat)
    lod2MaxSse: 16,
    heat3dBaseUrl: null,       // D3 layers (heattwin3d heat3d output); optional
    tour: true,                // guided tour on the first visit (remembered in localStorage)
    syncUrl: false,            // write ?lang= into the address on language change even if absent
    ...options,
  };
  let lang = I18N[opts.lang] ? opts.lang : 'de';
  const t = (k) => I18N[lang][k] ?? k;
  const nf = () => new Intl.NumberFormat(lang === 'de' ? 'de-DE' : 'en-GB', { maximumFractionDigits: 2 });

  // UI shell first, so the page shows a loading screen while CesiumJS and the tilesets load
  if (!document.getElementById(STYLE_ID)) document.head.append(el('style', { id: STYLE_ID }, CSS));
  container.classList.add('x3d-root', 'nocard');
  const loader = el('div', { class: 'x3d-loader' }, el('div', {}, el('div', { class: 'x3d-spin' }), el('span', {}, t('loading'))));
  container.append(loader);
  let Cesium;
  try { Cesium = await loadCesium(opts.cesiumBaseUrl); } catch (e) { loader.querySelector('span').textContent = String(e.message || e); throw e; }

  const globeDiv = el('div', { class: 'x3d-globe' });
  const top = el('header', { class: 'x3d-glass x3d-top' });
  const side = el('aside', { class: 'x3d-glass x3d-side', 'aria-label': 'Ebenen / Layers' });
  const card = el('section', { class: 'x3d-glass x3d-card hide', 'aria-live': 'polite' });
  const dock = el('div', { class: 'x3d-glass x3d-dock', style: 'display:none' });
  const mapctl = el('div', { class: 'x3d-glass x3d-mapctl' });
  const hint = el('div', { class: 'x3d-glass x3d-hint' });
  container.prepend(globeDiv);
  container.append(top, side, card, dock, mapctl, hint);
  const viewer = new Cesium.Viewer(globeDiv, {
    baseLayer: new Cesium.ImageryLayer(new Cesium.UrlTemplateImageryProvider({
      url: opts.imageryUrl, maximumLevel: 19, credit: new Cesium.Credit(opts.imageryCredit, false),
    })),
    terrainProvider: new Cesium.EllipsoidTerrainProvider(),
    baseLayerPicker: false, geocoder: false, sceneModePicker: false, navigationHelpButton: false,
    animation: false, timeline: false, fullscreenButton: false, infoBox: false, selectionIndicator: false,
    homeButton: false, requestRenderMode: true, maximumRenderTimeChange: Infinity,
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
    h3: null, h3Year: 2030, preset: 'zielpfad', under: false, scnTab: 'wende', open: null, dockOpen: true };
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
  // B-Plan layers exist in a terrain variant (heattwin3d heat3d: placed on the local ground)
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
  // start terrain. A link with ?ter= decides; links shared before terrain became the default carry a camera
  // height for the flat model (?cam= without ?ter=) and therefore open flat.
  {
    let want = opts.terrain === 'ellipsoid' ? 'ellipsoid' : 'basemapde';
    try {
      const q = new URLSearchParams(window.location.search);
      if (['ellipsoid', 'basemapde'].includes(q.get('ter'))) want = q.get('ter');
      else if (q.get('cam')) want = 'ellipsoid';
    } catch { /* not in a browser page */ }
    if (want === 'basemapde' && opts.basemapTerrain) {
      try {
        viewer.terrainProvider = await Promise.race([
          Cesium.CesiumTerrainProvider.fromUrl(BASEMAP_TERRAIN.url, { requestVertexNormals: true, credit: BASEMAP_TERRAIN.credit }),
          new Promise((_, rej) => setTimeout(() => rej(new Error('terrain service: no answer in 8 s')), 8000))]);
        state.terrain = 'basemapde';
        viewer.scene.globe.depthTestAgainstTerrain = true;
      } catch (e) { state.terrainError = String(e.message || e); viewer.terrainProvider = new Cesium.EllipsoidTerrainProvider(); }
    }
  }
  if (L2) {
    await loadLod2(state.terrain === 'ellipsoid' ? 'tileset_ellipsoid.json' : 'tileset.json');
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
      zonesDs.show = h3Show.subsurface && !state.under;
      await viewer.dataSources.add(zonesDs);
    } catch (e) { state.errors.push(`drilling_zones.json: ${e.message || e}`); }
  }
  // probes near the selection or the view centre (see the tools block); 'true' when off or without field centres
  function probeShowExpr() {
    if (state.probeFocus === false || !H3?.probes?.focus_lonlat) return 'true';
    let ll = state.selected ? state.focusLL : null;
    if (!ll) {
      try {
        const cv = viewer.scene.canvas;
        const p = viewer.camera.pickEllipsoid(new Cesium.Cartesian2(cv.clientWidth / 2, cv.clientHeight / 2));
        const c = p ? Cesium.Cartographic.fromCartesian(p) : viewer.camera.positionCartographic;
        ll = [Cesium.Math.toDegrees(c.longitude), Cesium.Math.toDegrees(c.latitude)];
      } catch { return 'true'; }
    }
    const r = 150, dLat = r / 111320, dLon = r / (111320 * Math.cos(Cesium.Math.toRadians(ll[1])));
    return `abs(\${lon} - ${ll[0].toFixed(7)}) <= ${dLon.toFixed(7)} && abs(\${lat} - ${ll[1].toFixed(7)}) <= ${dLat.toFixed(7)}`;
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
      h3.probes.style = new Cesium.Cesium3DTileStyle({ show: probeShowExpr(), color: { conditions: [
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
  // The draped protection zones (ground primitives) are loaded on first use only: created hidden at start-up they
  // leave scene.pick / drillPick returning nothing for the whole scene (observed with CesiumJS 1.147).
  if (H3) await loadH3(state.terrain === 'ellipsoid' ? 'ellipsoid' : 'terrain');
  let zonesLoading = null;
  function ensureZones() {
    if (zonesDs || !H3?.subsurface?.zones) return Promise.resolve();
    zonesLoading ??= loadZones().then(() => { renderControls(); viewer.scene.requestRender(); });
    return zonesLoading;
  }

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
  function setColorBy(mode, { keepOpen = false } = {}) {
    if (!MODES.includes(mode)) return;
    state.colorBy = mode;
    if (!keepOpen) state.open = sectionOfMode(mode);   // show the legend of the new mode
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
    if (toolClick(ev)) return;   // measure / profile take the click
    const picked = pickBest(ev.position);
    clearSelection();
    if (picked instanceof Cesium.Cesium3DTileFeature) {
      const h3k = H3_LAYERS.find((k) => h3[k] && picked.tileset === h3[k]);
      state.selected = { feature: picked, color: Cesium.Color.clone(picked.color),
        kind: (lod2 && picked.tileset === lod2) ? 'lod2' : (h3k ? `h3_${h3k}` : (picked.tileset === envelopes ? 'zone' : 'building')),
        face: (lod2 && picked.tileset === lod2 && lod2.featureIdLabel === 'roof_surface') };
      picked.color = Cesium.Color.fromCssColorString('#22d3ee').withAlpha(0.9);
      state.focusLL = focusFromPick(picked, ev.position);
    } else if (zonesDs && picked?.id instanceof Cesium.Entity && zonesDs.entities.contains(picked.id)) {
      const pr = picked.id.properties;
      const props = {};
      for (const n of pr.propertyNames) props[n] = pr[n]?.getValue();
      state.selected = { feature: null, kind: 'h3_wsg', props };
    }
    renderInfo();
    renderScenario();
    refreshProbeFocus();
    viewer.scene.requestRender();
  }, Cesium.ScreenSpaceEventType.LEFT_CLICK);

  // ------------------------------------------------------------------ UI (v2: top bar, sidebar, card, dock)
  const f0 = (v) => nf().format(Math.round(v));
  const mwhFromKwh = (v) => `${nf().format(Math.round(v / 100) / 10)} MWh/a`;
  function lbl(text) { return el('div', { class: 'x3d-lbl' }, text); }
  function A() { return el('span', { class: 'x3d-assume', title: t('scenarioNote') }, t('assumption')); }
  function pill(color, text) {
    return el('span', { class: 'x3d-pill', style: `background:${color};color:${inkFor(color)}` }, text);
  }
  function confidenceBadge(c) { return pill(CONFIDENCE_COLORS[c] || '#9ca3af', `${t('confidence')}: ${t(`conf_${c}`) || String(c)}`); }
  function pathBadge(k) { return pill(PATH_COLORS[k] || '#9ca3af', t(`path_${k}`)); }
  function drillBadge(k) { return pill(DRILL_COLORS[k] || '#9ca3af', t(`drill_${k}`)); }
  function fitBadge(k) { return pill(FIT_COLORS[k] || '#9ca3af', t(`fit_${k}`)); }
  function table(rows) {
    return el('table', { class: 'x3d-tbl' }, ...rows.map(([k, v]) => el('tr', {}, el('td', {}, k), el('td', {}, v))));
  }
  function callout(kind, ...content) { return el('div', { class: `x3d-call ${kind}` }, svgIcon('info', 14), el('div', {}, ...content)); }
  function chev() { const c = svgIcon('chev', 16); c.classList.add('x3d-chev'); return c; }
  function toggleRow(label, checked, onchange, swatch) {
    const cb = el('input', { type: 'checkbox', class: 'x3d-tg', 'aria-label': label, onchange: (e) => onchange(e.target.checked) });
    cb.checked = !!checked;
    return el('label', { class: 'x3d-row' }, el('span', {}, swatch ? el('i', { class: 'x3d-dot', style: `background:${swatch}` }) : null, label), cb);
  }
  function chips(modes) {
    return el('div', { class: 'x3d-chips' }, ...modes.map((m) => el('button', {
      class: `x3d-chip${state.colorBy === m ? ' on' : ''}`, 'aria-pressed': String(state.colorBy === m),
      onclick: () => setColorBy(m), title: t(MODE_LABEL[m]) }, t(`chip_${m}`))));
  }
  function legendBox(title, rows, extra) {
    return el('div', { class: 'x3d-legend' }, title ? el('div', { class: 'x3d-lt' }, title) : null,
      ...rows.map(([col, text]) => el('div', { class: 'x3d-li' }, el('i', { style: `background:${col}` }), text)), ...(extra || []));
  }
  function rampLegend(title, colors, labels, extraRows = []) {
    return el('div', { class: 'x3d-legend' }, el('div', { class: 'x3d-lt' }, title),
      el('div', { class: 'x3d-ramp', style: `background:linear-gradient(90deg,${colors.join(',')})` }),
      el('div', { class: 'x3d-rampl' }, ...labels.map((s) => el('span', {}, s))),
      ...extraRows.map(([col, text]) => el('div', { class: 'x3d-li', style: 'margin-top:6px' }, el('i', { style: `background:${col}` }), text)));
  }

  // classed legend: one cell per class, lower bound under each cell
  function stepLegend(title, colors, brks, fmtv, extraRows = []) {
    const n = Math.min(brks.length + 1, colors.length);
    const labels = ['0', ...brks.slice(0, n - 2).map(fmtv), `> ${fmtv(brks[n - 2] ?? 0)}`];
    return el('div', { class: 'x3d-legend' }, el('div', { class: 'x3d-lt' }, title),
      el('div', { style: `display:grid;grid-template-columns:repeat(${n},1fr);gap:2px` },
        ...colors.slice(0, n).map((c) => el('div', { class: 'x3d-ramp', style: `background:${c}` }))),
      el('div', { style: `display:grid;grid-template-columns:repeat(${n},1fr);gap:2px` },
        ...labels.map((l) => el('span', { class: 'x3d-rampl', style: 'margin-top:3px' }, l))),
      ...extraRows.map(([col, text]) => el('div', { class: 'x3d-li', style: 'margin-top:6px' }, el('i', { style: `background:${col}` }), text)));
  }
  // ---- legends per colour mode
  function modeLegend() {
    const f = nf();
    const m = state.colorBy;
    if (m === 'lod2_heat') {
      const mwh = (v) => f.format(Math.round(v / 100) / 10);
      return stepLegend(t('legendHeatKwh'), HEAT_COLORS, lod2HeatBreaks, mwh, [[NO_LIMIT_COLOR, t('noHeat')]]);
    }
    if (m === 'lod2_spec') {
      return stepLegend(t('legendSpec'), SPEC_HEAT_COLORS, specBreaks, (v) => f.format(v), [[NO_LIMIT_COLOR, t('noHeat')]]);
    }
    if (m === 'lod2_age') {
      const lab = (a) => a.replace('_', '–').replace('vor', lang === 'de' ? 'vor ' : 'before ').replace('–nach', lang === 'de' ? ' und später' : ' and later');
      return rampLegend(t('legendAge'), AGE_COLORS, [lab(AGE_CLASSES[0]), '1958–1968', lab(AGE_CLASSES.at(-1))], [[NO_LIMIT_COLOR, t('missing')]]);
    }
    if (m === 'lod2_pv') {
      return legendBox(t('legendPv'), [...Object.entries(PV_COLORS).map(([k, v]) => [v, t(`pv_${k}`)]), [WALL_COLOR, t('walls')]],
        [el('div', { class: 'x3d-note' }, A(), ' ', t('pvNote'))]);
    }
    if (m === 'lod2_function') return legendBox(t('legendFunction'), Object.entries(FUNCTION_COLORS).map(([k, v]) => [v, t(`fg_${k}`)]));
    if (m === 'lod2_scenario') {
      return legendBox(`${t('legendScenario')} ${state.h3Year}`,
        ['netz', 'netz_later', 'netz_option', 'netz_option_later', 'ews', 'ews_pruefen', 'luft_wp', 'kein_bedarf'].map((k) => [PATH_COLORS[k], t(`path_${k}`)]));
    }
    if (m === 'height_check') {
      return legendBox(t('byHeightCheck'), Object.entries(HEIGHT_CHECK_COLORS).map(([k, v]) => [v, t(`hc_${k}`)]), [el('div', { class: 'x3d-note' }, t('hcNote'))]);
    }
    if (m === 'heat') {
      const mwh = (v) => f.format(Math.round(v / 1000));
      let lo = 0;
      const rows = heatBreaks.map((b, i) => { const r = [HEAT_COLORS[i], `${mwh(lo)} – ${mwh(b)}`]; lo = b; return r; });
      rows.push([HEAT_COLORS[Math.min(heatBreaks.length, HEAT_COLORS.length - 1)], `> ${mwh(lo)}`], [NO_LIMIT_COLOR, t('missing')]);
      return legendBox(t('legendHeat'), rows);
    }
    if (m === 'height_limit') {
      let lo = 0;
      const rows = HEIGHT_LIMIT_CLASSES.map(([lim, col]) => { const r = [col, Number.isFinite(lim) ? `${f.format(lo)} – ${f.format(lim)}` : `> ${f.format(lo)}`]; lo = lim; return r; });
      rows.push([NO_LIMIT_COLOR, t('noLimit')]);
      return legendBox(t('legendHeightLimit'), rows);
    }
    if (m === 'confidence') return legendBox(t('legendConfidence'), Object.entries(CONFIDENCE_COLORS).map(([k, v]) => [v, t(`conf_${k}`)]));
    if (m === 'headroom') {
      let lo = 0;
      const rows = [[HEADROOM_COLORS[0], t('noHeadroom')], ...breaks.map((b, i) => { const r = [HEADROOM_COLORS[i + 1], `${f0(lo)} – ${f0(b)}`]; lo = b; return r; })];
      if (breaks.length) rows.push([HEADROOM_COLORS[Math.min(breaks.length + 1, 4)], `> ${f0(lo)}`]);
      return legendBox(t('legendHeadroom'), rows);
    }
    return null;
  }
  function h3LayerLegend() {
    const rows = [];
    const parts = [];
    if (h3.network?.show) {
      rows.push(...[2030, 2035, 2040].map((y) => [STAGE_COLORS[y], `${t('build_year')} ≤ ${y}`]), [STAGE_COLORS.option, t('stageOption')], [FEEDER_COLOR, t('feeder')]);
    }
    if (h3.sources?.show) rows.push(...Object.entries(SOURCE_COLORS).map(([k, v]) => [v, t(`src_${k}`)]));
    if (rows.length) parts.push(legendBox(t('networkLegend'), rows));
    if (h3.probes?.show) {
      parts.push(legendBox(t('legendProbes'), Object.entries(FIT_COLORS).map(([k, v]) => [v, t(`fit_${k}`)]),
        [el('div', { class: 'x3d-note' }, t('probeRule'))]));
    }
    if (h3.subsurface?.show) parts.push(legendBox(t('wsgLegend'), Object.entries(DRILL_COLORS).map(([k, v]) => [v, t(`drill_${k}`)])));
    return parts;
  }

  // ---- sidebar
  const BASE_L2_MODES = LOD2_MODES.filter((m) => m !== 'lod2_scenario');
  function sectionOfMode(m) {
    if (m === 'lod2_scenario') return 'heat';
    if (PLAN_MODES.includes(m)) return 'plan';
    return 'city';
  }
  function sections() {
    const out = [];
    if (lod2) out.push('city');
    if (H3) out.push('heat');
    if (state.summary && (envelopes || buildings)) out.push('plan');
    out.push('view');
    return out;
  }
  function sectionMeta(id) {
    if (id === 'city') {
      return { icon: 'city', title: t('grpCity'), sub: lod2?.show ? (BASE_L2_MODES.includes(state.colorBy) ? t(MODE_LABEL[state.colorBy]) : t('buildings3d')) : t('none') };
    }
    if (id === 'heat') {
      const n = H3_LAYERS.filter((k) => h3[k]?.show).length;
      return { icon: 'heat', title: t('grpHeat'), sub: `${n} ${t('layersOn')}${state.under ? ` · ${t('underView')}` : ''}` };
    }
    if (id === 'plan') return { icon: 'plan', title: pilot ? t('grpPlan') : t('grpPlanS'), sub: PLAN_MODES.includes(state.colorBy) ? t(MODE_LABEL[state.colorBy]) : t('envelopes') };
    return { icon: 'view', title: t('grpView'), sub: `${state.terrain === 'ellipsoid' ? t('terrainNone') : t('viewTerrain')}${state.sun.on ? ` · ${t('sun')}` : ''}` };
  }
  function sectionBody(id) {
    if (id === 'city') {
      return [
        toggleRow(t('lod2'), lod2.show, (v) => { lod2.show = v; if (v && buildings) buildings.show = false; syncCredit(); renderControls(); viewer.scene.requestRender(); }),
        lbl(t('colourMode')), chips(BASE_L2_MODES),
        BASE_L2_MODES.includes(state.colorBy) ? modeLegend() : null,
        (() => { const d = el('div', { class: 'x3d-credit' }); d.innerHTML = LGL_CREDIT_HTML; return d; })(),
      ];
    }
    if (id === 'heat') {
      const on = state.colorBy === 'lod2_scenario';
      return [
        el('button', { class: 'x3d-btn', style: on ? 'background:var(--x-acc);color:#06121f' : '', 'aria-pressed': String(on),
          onclick: () => setColorBy(on ? 'lod2_spec' : 'lod2_scenario', { keepOpen: true }) }, svgIcon('city', 15), t('scenarioMode')),
        on ? modeLegend() : null,
        lbl(t('layersLbl')),
        h3Row('network', t('h3Network'), STAGE_COLORS[2030]), h3Row('sources', t('h3Sources'), SOURCE_COLORS.abwaerme),
        h3Row('probes', t('h3Probes'), FIT_COLORS.passt),
        h3.probes?.show && H3?.probes?.focus_lonlat ? el('div', { class: 'x3d-subrow' }, toggleRow(t('probeFocus'), state.probeFocus !== false, (v) => {
          state.probeFocus = v; h3Style(); renderControls(); viewer.scene.requestRender(); })) : null,
        h3Row('subsurface', t('h3Subsurface'), DRILL_COLORS.pruefen),
        toggleRow(t('underground'), state.under, (v) => setUnderground(v)),
        el('button', { class: 'x3d-btn', onclick: () => flyUnder() }, svgIcon('dive', 15), t('flyUnder')),
        state.under ? el('div', { class: 'x3d-note' }, t('undergroundHint')) : null,
        ...h3LayerLegend(),
        el('div', { class: 'x3d-credit' }, t('h3Credit')),
      ];
    }
    if (id === 'plan') {
      return [
        state.summary?.data_notice ? callout('bad', lang === 'de' ? 'SYNTHETISCHE Testdaten – keine realen Planungsdaten' : 'SYNTHETIC test data – not real planning data') : null,
        pilot ? callout('bad', t('notBinding')) : null,
        pilot ? callout('info', t('pilotNotice')) : null,
        lbl(t('layersLbl')),
        envelopes ? toggleRow(t('envelopes'), envelopes.show, (v) => { envelopes.show = v; renderControls(); viewer.scene.requestRender(); }) : null,
        buildings ? toggleRow(L2 ? t('pilotBuildings') : t('buildings'), buildings.show, (v) => {
          buildings.show = v; if (v && lod2) lod2.show = false; syncCredit(); renderControls(); viewer.scene.requestRender(); }) : null,
        lbl(t('colourMode')), chips(PLAN_MODES),
        PLAN_MODES.includes(state.colorBy) ? modeLegend() : null,
        pilot ? planPicker() : null,
      ];
    }
    return viewBody();
  }
  function h3Row(k, label, swatch) {
    if (!h3[k]) return null;
    return toggleRow(label, h3[k].show, (v) => {
      h3[k].show = v; h3Show[k] = v;
      if (k === 'subsurface' && zonesDs) zonesDs.show = v && !state.under;
      if (k === 'subsurface' && v) ensureZones();
      renderControls(); viewer.scene.requestRender();
    }, swatch);
  }
  function viewBody() {
    const out = [];
    if (L2) {
      const optsT = [['ellipsoid', t('terrainNone')]];
      if (opts.basemapTerrain) optsT.push(['basemapde', t('terrainBasemap')]);
      if (opts.terrainUrl || state.terrain === 'custom') optsT.push(['custom', t('terrainCustom')]);
      const s = el('select', { 'aria-label': t('terrain'), onchange: (e) => setTerrain(e.target.value) },
        ...optsT.map(([v, l]) => el('option', { value: v }, l)));
      s.value = state.terrain;
      const f = nf();
      const a = state.align;
      const info = state.terrain === 'ellipsoid' ? `${t('offsetApplied')}: ${t('offsetEllipsoid')}`
        : (a ? `${t('offsetApplied')}: ${f.format(a.offset)} m (${t('offsetTerrain')}: ${f.format(geoidOffset)} ${a.delta >= 0 ? '+' : '−'} ${f.format(Math.abs(a.delta))} m, ${a.n} ${t('samples')}, ±${f.format(a.spread)} m)`
          : `${t('offsetApplied')}: ${f.format(geoidOffset)} m`);
      out.push(lbl(t('terrain')), s,
        state.terrainError ? el('div', { class: 'x3d-err', style: 'padding:6px 0' }, `${t('terrainFail')}: ${state.terrainError}`) : null,
        el('details', {}, el('summary', {}, t('moreInfo'), chev()), el('div', {},
          el('div', { class: 'x3d-note' }, info),
          state.envShift === 'terrain' ? el('div', { class: 'x3d-note' }, t('envShiftTerrain'))
            : (state.envShift != null ? el('div', { class: 'x3d-note' }, `${t('envShift')} (+${f.format(state.envShift)} m)`) : null),
          el('div', { class: 'x3d-note' }, t('heightNote')))));
      // sun & shadows: any day of the year, time in local time (CET/CEST)
      const [sm, sd] = state.sun.date.split('-').map(Number);
      const doy = mdToDoy(sm, sd);
      const fmtD = (m, d) => (lang === 'de' ? `${String(d).padStart(2, '0')}.${String(m).padStart(2, '0')}.`
        : new Date(Date.UTC(2026, m - 1, d)).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }));
      const fmtH = (x) => `${String(Math.floor(x)).padStart(2, '0')}:${String(Math.round((x % 1) * 60)).padStart(2, '0')}`;
      const dv = el('b', {}, fmtD(sm, sd));
      const hv = el('b', {}, fmtH(state.sun.hour));
      const ref = L2?.default_view || { lon: 9.72, lat: 48.28 };
      const st = el('div', { class: 'x3d-note' });
      const upd = () => {
        const [m, d] = state.sun.date.split('-').map(Number);
        const tt = sunTimes(mdToDoy(m, d), ref.lat, ref.lon, berlinUtcOffset(new Date().getFullYear(), m, d));
        st.textContent = tt ? `${t('sunrise')} ${tt[0]} · ${t('sunset')} ${tt[1]}` : '';
      };
      const dsl = el('input', { type: 'range', class: 'x3d-slider', min: '1', max: '365', step: '1', 'aria-label': t('day'),
        oninput: (e) => {
          const [m, d] = doyToMd(Number(e.target.value));
          state.sun.date = `${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
          dv.textContent = fmtD(m, d); upd(); applySun();
        } });
      dsl.value = String(doy);
      const sl = el('input', { type: 'range', class: 'x3d-slider', min: '4', max: '22', step: '0.25', 'aria-label': t('time'),
        oninput: (e) => { state.sun.hour = Number(e.target.value); hv.textContent = fmtH(state.sun.hour); applySun(); } });
      sl.value = String(state.sun.hour);
      upd();
      out.push(lbl(t('sun')), toggleRow(t('shadows'), state.sun.on, (v) => { state.sun.on = v; applySun(); renderControls(); }),
        el('div', { class: 'x3d-kv', style: 'margin:6px 0 0' }, el('span', {}, t('day')), dv), dsl,
        el('div', { class: 'x3d-kv', style: 'margin:6px 0 0' }, el('span', {}, t('time')), hv), sl,
        st, el('div', { class: 'x3d-note' }, t('sunNote')));
    }
    return out;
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
    return el('div', {}, lbl(t('zoomTo')), s);
  }
  function renderControls() {
    const ids = sections();
    if (!ids.includes(state.open)) state.open = ids[0];
    const secs = ids.map((id) => {
      const m = sectionMeta(id);
      const open = state.open === id;
      return el('div', { class: `x3d-sec${open ? ' open' : ''}`, 'data-sec': id },
        el('button', { class: 'x3d-sh', 'aria-expanded': String(open), onclick: () => { state.open = open ? null : id; renderControls(); } },
          el('span', { class: 'x3d-ico' }, svgIcon(m.icon, 17)), el('span', {}, el('b', {}, m.title), el('small', {}, m.sub)), chev()),
        open ? el('div', { class: 'x3d-sb' }, ...sectionBody(id).filter((c) => c != null)) : null);
    });
    const scroll = el('div', { class: 'x3d-scroll' }, ...secs,
      ...state.errors.map((msg) => el('div', { class: 'x3d-err' }, `${t('loadError')}: ${msg}`)));
    side.replaceChildren(scroll, el('div', { class: 'x3d-foot' }, el('span', {}, t('builtWith')), el('span', {}, `HeatTwin3D`)));
    renderTop();
  }
  function renderSun() { renderControls(); }

  // ---- top bar
  // the back link carries the current language (same-origin path only, checked by the embedding page)
  function backHref() {
    try {
      const u = new URL(opts.backUrl, window.location.origin);
      if (u.origin !== window.location.origin) return opts.backUrl;
      u.searchParams.set('lang', lang);
      return u.pathname + u.search + u.hash;
    } catch { return opts.backUrl; }
  }
  function renderTop() {
    const city = L2?.city || H3?.city || state.summary?.city || '';
    const seg = el('div', { class: 'x3d-seg', role: 'group', 'aria-label': 'Sprache / Language' },
      ...['de', 'en'].map((l) => el('button', { class: lang === l ? 'on' : '', 'aria-pressed': String(lang === l), lang: l, onclick: () => setLang(l) }, l.toUpperCase())));
    top.replaceChildren(...[
      el('button', { class: 'x3d-ibtn x3d-menu', 'aria-label': t('menu'), title: t('menu'), onclick: () => container.classList.toggle('sideopen') }, svgIcon('menu', 18)),
      opts.backUrl ? el('a', { class: 'x3d-back', href: backHref() }, svgIcon('back', 15), el('b', {}, t('back').replace(/^←\s*/, ''))) : null,
      el('div', { class: 'x3d-brand' }, el('div', { class: 'x3d-logo' }, '3D'),
        el('div', { class: 'x3d-ttl' }, el('b', {}, L2 ? t(state.summary ? 'titleLod2' : 'titleLod2Only') : t('title')),
          el('span', {}, L2 ? t('subtitleLod2') : (pilot ? t('subtitlePilot') : t('subtitle'))))),
      city ? el('span', { class: 'x3d-city' }, city) : null,
      el('div', { class: 'x3d-spacer' }),
      seg,
      el('button', { class: 'x3d-ibtn', 'aria-label': t('tour'), title: t('tour'), onclick: () => startTour(0) }, svgIcon('help', 18)),
    ].filter((c) => c != null));
  }

  // ---- info card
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
  function lfmt(key, v) {
    if (v === undefined || v === null || v === '' || (LOD2_NODATA.has(key) && v < 0)) return t('none');
    if (typeof v === 'number') return `${nf().format(v)}${UNITS[key] ? ` ${UNITS[key]}` : ''}`;
    return String(v);
  }
  function gapList(text) {
    if (!text) return el('div', { class: 'x3d-note' }, t('noGap'));
    const sep = String(text).includes(' | ') ? ' | ' : '; ';  // pilot data uses ' | ' (items may contain ';')
    return el('ul', { class: 'x3d-gaps' }, ...String(text).split(sep).map((g) => el('li', {}, g)));
  }
  function parseJson(s) { try { return JSON.parse(s || '[]'); } catch { return []; } }
  function compass(az) {
    if (!(az >= 0)) return t('flat');
    const dirs = lang === 'de' ? ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW'] : ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
    return `${nf().format(Math.round(az))}° (${dirs[Math.round(az / 45) % 8]})`;
  }
  function provenance(rows, gap, extraNote) {
    return { title: t('provenance'), open: false, body: [table(rows.filter(Boolean)), el('div', { class: 'x3d-note' }, t('data_gap')), gapList(gap),
      extraNote ? el('div', { class: 'x3d-note' }, extraNote) : null] };
  }
  function showCard({ kicker, title, sub, pills = [], kpis = [], sections: secs = [], top: topNodes = [] }) {
    const body = el('div', { class: 'x3d-cb' }, ...topNodes.filter(Boolean),
      kpis.length ? el('div', { class: 'x3d-kpis' }, ...kpis.filter(Boolean).map(([v, l, assume]) => el('div', { class: 'x3d-kpi' },
        el('b', { title: String(v) }, v), el('span', {}, l, assume ? A() : null)))) : null,
      ...secs.filter(Boolean).map((s) => {
        const d = el('details', {}, el('summary', {}, s.title, chev()), el('div', {}, ...[].concat(s.body).filter((c) => c != null)));
        d.open = !!s.open;
        return d;
      }));
    card.replaceChildren(
      el('div', { class: 'x3d-ch' },
        el('button', { class: 'x3d-ibtn x3d-x', 'aria-label': t('close'), title: t('close'), onclick: () => { clearSelection(); renderInfo(); renderScenario(); viewer.scene.requestRender(); } }, svgIcon('close', 16)),
        el('div', { class: 'x3d-kick' }, kicker || ''), el('h2', {}, title || t('none')),
        sub ? el('div', { class: 'x3d-sub' }, sub) : null,
        pills.filter(Boolean).length ? el('div', { class: 'x3d-pills' }, ...pills.filter(Boolean)) : null),
      body);
    card.classList.remove('hide');
    container.classList.remove('nocard');
  }
  function hideCard() { card.classList.add('hide'); container.classList.add('nocard'); }

  function renderInfo() {
    const sel = state.selected;
    if (!sel) { hideCard(); return; }
    hint.classList.add('hide');
    container.classList.remove('sideopen');
    if (sel.kind === 'h3_wsg') { renderH3Info('subsurface', sel.props); return; }
    const p = featureProps(sel.feature);
    if (sel.kind === 'lod2') { renderLod2Info(sel, p); return; }
    if (sel.kind.startsWith('h3_')) { renderH3Info(sel.kind.slice(3), p); return; }
    if (pilot) { renderPilotInfo(p, sel.kind === 'zone'); return; }
    const isZone = sel.kind === 'zone';
    // summary.json is the tabular twin of the tile metadata; prefer tile values, fall back to summary
    const rec = isZone ? { ...(zoneById[p.zone_id] || {}), ...p } : p;
    const keys = isZone ? ZONE_FIGURES : BUILDING_FIGURES;
    showCard({
      kicker: isZone ? t('zone') : t('building'), title: isZone ? (rec.gebiet_art || rec.zone_id) : rec.building_id,
      sub: isZone ? rec.zone_id : null, pills: [confidenceBadge(rec.confidence)],
      kpis: isZone ? [[fmt('headroom_m3', rec.headroom_m3), t('headroom_m3')], [fmt('height_max_m', rec.height_max_m), t('height_max_m')]]
        : [[fmt('height_m', rec.height_m), t('height_m')], [fmt('footprint_area_m2', rec.footprint_area_m2), t('footprint_area_m2')]],
      sections: [{ title: t('allFigures'), open: true, body: table(keys.map((k) => [t(k), fmt(k, rec[k])])) },
        provenance([[t('source'), fmt('source', rec.source)], isZone ? [t('legal_ref'), fmt('legal_ref', rec.legal_ref)] : null], rec.data_gap)],
    });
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
  function renderLod2Info(sel, p) {
    const face = sel.face ? p : null;
    const b = face ? (lod2BuildingProps(sel.feature, p.building_index) || { building_id: p.building_id }) : p;
    const f = nf();
    const pk = b.heat_path === undefined ? null : ((b.heat_path === 'netz' || b.heat_path === 'netz_option')
      ? (b.connect_year > 0 && b.connect_year <= state.h3Year ? b.heat_path : `${b.heat_path}_later`) : b.heat_path);
    const area = (H3?.network?.areas_detail ?? []).find((a) => a.area_id === b.heat_area_id);
    const secs = [];
    if (face && face.surface_type === 'roof') {
      secs.push({ title: t('roofFace'), open: true, body: [table([
        [t('tilt_deg'), lfmt('tilt_deg', face.tilt_deg)],
        [t('azimuth_deg'), compass(face.azimuth_deg)],
        [t('area_m2_face'), lfmt('area_m2_face', face.area_m2)],
        [el('span', {}, t('pv_class'), A()), pill(PV_COLORS[face.pv_class] || '#9ca3af', t(`pv_${face.pv_class}`))],
        [el('span', {}, t('pv_kwh_a'), A()), lfmt('pv_kwh_a', face.pv_kwh_a)],
      ]), el('div', { class: 'x3d-note' }, t('pvNote'))] });
    }
    if (pk) {
      secs.push({ title: t('heatPlanning'), open: true, body: [table([
        [el('span', {}, t('heat_path'), A()), pathBadge(pk)],
        b.connect_year > 0 ? [t('connect_year'), String(b.connect_year)] : null,
        [t('drill_class'), drillBadge(b.drill_class)],
        b.probe_fit && b.probe_fit !== 'nicht_relevant' ? [t('probe_fit'), fitBadge(b.probe_fit)] : null,
        b.probes_needed > 0 ? [t('probes_placed'), String(b.probes_needed)] : null,
        area ? [t('heat_area_id'), `${area.area_id} – ${area.name}`] : null,
        area ? [t('areaVerdict'), areaVerdict(area)] : null,
      ].filter(Boolean))] });
    }
    secs.push({ title: t('allFigures'), open: !pk && !face, body: [table([
      ...LOD2_FIGURES.map((k) => [t(k), lfmt(k, b[k])]),
      [el('span', {}, t('pv_suitable_roof_m2'), A()), lfmt('pv_suitable_roof_m2', b.pv_suitable_roof_m2)],
      [el('span', {}, t('pv_potential_kwh_a'), A()), lfmt('pv_potential_kwh_a', b.pv_potential_kwh_a)],
    ]), !face ? el('div', { class: 'x3d-note' }, t('faceHint')) : null] });
    secs.push(provenance([
      [t('alkis_match'), b.alkis_match === undefined ? t('none') : (b.alkis_match ? t('yes') : t('no'))],
      [t('match_iou'), b.match_iou >= 0 ? f.format(b.match_iou) : t('none')],
      [t('gebid'), lfmt('gebid', b.gebid)], [t('building_id'), lfmt('building_id', b.building_id)],
      [t('function_code'), lfmt('function_code', b.function_code)], [t('source'), lfmt('source', b.source)],
    ], b.data_gap, `${t('heightNote')} ${t('lod2Credit')}`));
    const heat = b.heat_demand_cal_kwh_a;
    showCard({
      kicker: face && face.surface_type === 'roof' ? `${t('roofFace')} · ${t('lod2Building')}` : t('lod2Building'),
      title: b.address || String(b.function_label || b.function_code || b.building_id || ''),
      sub: [b.address ? b.function_label : null, b.baualter ? `${t('baualter')} ${String(b.baualter).replace('_', '–')}` : null].filter(Boolean).join(' · '),
      pills: [pk ? pathBadge(pk) : null, b.confidence ? confidenceBadge(b.confidence) : null],
      kpis: [
        [heat >= 0 ? mwhFromKwh(heat) : t('none'), t('kpiHeat')],
        [b.specific_heat_kwh_m2a >= 0 ? `${f0(b.specific_heat_kwh_m2a)} kWh/(m²·a)` : t('none'), t('specDemand')],
        [lfmt('measured_height_m', b.measured_height_m), t('kpiHeight')],
        [b.pv_potential_kwh_a > 0 ? mwhFromKwh(b.pv_potential_kwh_a) : t('none'), t('kpiPv'), true],
      ],
      sections: secs,
    });
  }

  // area verdict / supply come from the German heat-planning model: English via the verdict key and a term list
  const VERDICT_EN = {
    netz_tendenz: 'A heat network is cheaper on average, but the cost ranges overlap – needs a feasibility study',
    dezentral_tendenz: 'Dense enough for a network, but economic only with a low-cost heat source – check sources',
    netz: 'Heat network recommended', dezentral: 'Decentralised supply recommended',
  };
  function areaVerdict(a) {
    if (lang === 'de') return a.status || a.verdict || '';
    return VERDICT_EN[a.verdict] || a.status || a.verdict || '';
  }
  function areaSupply(a) {
    if (!a.supply || lang === 'de') return a.supply || '';
    return a.supply.replace(/Groß-WP/g, 'large-scale heat pump').replace(/Elektrodenkessel/g, 'electrode boiler')
      .replace(/Abwärme/g, 'waste heat').replace(/Biomasse/g, 'biomass').replace(/Solarthermie/g, 'solar thermal');
  }
  function renderH3Info(kind, p) {
    const f = nf();
    const audit = () => provenance([[t('confidence'), p.confidence ? confidenceBadge(p.confidence) : t('none')], [t('source'), fmt('source', p.source)]], p.data_gap);
    if (kind === 'network') {
      const area = (H3?.network?.areas_detail ?? []).find((a) => a.area_id === p.area_id) || {};
      const feeder = p.segment_kind === 'zubringer';
      showCard({
        kicker: `${feeder ? t('feeder') : t('seg')} · ${p.segment_id}`, title: p.street_name || t('none'), sub: `${p.area_id} – ${p.area_name}`,
        pills: [pill(feeder ? FEEDER_COLOR : (p.optional ? STAGE_COLORS.option : (STAGE_COLORS[p.build_year] || STAGE_COLORS[2040])),
          `${t('build_year')} ${p.build_year}${p.optional ? ` · ${t('optional')}` : ''}`), p.confidence ? confidenceBadge(p.confidence) : null],
        kpis: [
          [fmt('line_density_mwh_m_a', p.line_density_mwh_m_a), t('kpiDens')], [`${f0(p.length_m)} m`, t('kpiLen')],
          [fmt('connected_buildings', p.connected_buildings), t('kpiBuild')], [fmt('connected_heat_mwh_a', p.connected_heat_mwh_a), t('kpiConn')],
        ],
        sections: [{ title: t('areaVerdict'), open: true, body: table([
          [t('areaVerdict'), areaVerdict(area) || t('none')],
          [t('areaSupply'), areaSupply(area) || t('none')],
          area.lcoh_net_eur_mwh ? [t('lcohNet'), `${f.format(area.lcoh_net_eur_mwh)} €/MWh`] : null,
          area.lcoh_dez_eur_mwh ? [t('lcohDez'), `${f.format(area.lcoh_dez_eur_mwh)} €/MWh`] : null,
          [el('span', {}, t('build_year'), A()), `${p.build_year}${p.optional ? ` – ${t('optional')}` : ''}`],
        ].filter(Boolean)) }, audit()],
      });
    } else if (kind === 'probes') {
      const nb = String(p.building_ids || '').split(';').filter(Boolean).length;
      showCard({
        kicker: `${t('probe')} · ${t('parcel')} ${p.parcel_label || p.parcel_id || '–'}`, title: p.address || t('none'),
        sub: nb > 1 ? `${nb} ${t('buildingsN')}` : null,
        pills: [fitBadge(p.probe_fit), drillBadge(p.drill_class)],
        kpis: [
          [`${f0(p.borehole_length_m)} m`, t('kpiBore')],
          [p.probes_placed > 0 ? `${p.probes_placed} × ${f0(p.probe_depth_m)} m` : '0', t('kpiProbes')],
          [`${f0(100 * p.coverage_share)} %`, t('kpiCov')],
          [mwhFromKwh(p.heat_demand_cal_kwh_a), t('kpiHeat')],
        ],
        sections: [{ title: t('details'), open: true, body: [table([
          [el('span', {}, t('ground_heat_kwh_a'), A()), fmt('ground_heat_kwh_a', Math.round(p.ground_heat_kwh_a))],
          [t('probes_fit_max'), String(p.probes_fit_max)],
          [t('parcel_area_m2'), `${f0(p.parcel_area_m2)} m²`],
          [t('free_area_m2'), `${f0(p.free_area_m2)} m²`],
          p.zone_raw ? [t('zone_raw'), p.zone_raw] : null,
        ].filter(Boolean)), el('div', { class: 'x3d-note' }, t('probeRule'))] }, audit()],
      });
    } else if (kind === 'sources') {
      showCard({
        kicker: t(`src_${p.kind}`), title: p.name || t('none'),
        pills: [pill(SOURCE_COLORS[p.kind] || '#9ca3af', t(`src_${p.kind}`)), p.confidence ? confidenceBadge(p.confidence) : null],
        kpis: [
          [p.heat_mwh_a > 0 ? `${f0(p.heat_mwh_a)} MWh/a` : t('none'), t('src_heat')],
          [`${f0(p.distance_network_m)} m`, t('kpiDist')],
          p.power_kw > 0 ? [`${f0(p.power_kw)} kW`, t('src_power')] : null,
        ],
        top: [p.heat_mwh_a > 0 ? null : callout('warn', t('unknownOperator'))],
        sections: [{ title: t('details'), open: true, body: table([
          p.temps_c ? [t('src_temps'), p.temps_c] : null,
          p.entries > 1 && p.kind === 'abwaerme' ? [t('src_entries'), String(p.entries)] : null,
          [t('src_dist'), `${f0(p.distance_network_m)} m`],
        ].filter(Boolean)) }, audit()],
      });
    } else {
      showCard({
        kicker: t('zoneWsg'), title: p.zone_raw || t('none'),
        pills: [drillBadge(p.restriction_class)],
        kpis: [p.area_km2 !== undefined ? [`${f.format(Math.round(p.area_km2 * 1000) / 10)} ha`, t('area_km2')] : null,
          p.depth_m !== undefined ? [fmt('depth_m', p.depth_m), t('depth_m'), true] : null],
        sections: [{ title: t('details'), open: true, body: table([
          [t('drill_class'), drillBadge(p.restriction_class)],
          // the LUBW label is German source text: in English the translated class says the same
          [t('restriction_label'), lang === 'de' ? (p.restriction_label || '') : t(`drill_${p.restriction_class}`)],
        ]) }, p.source ? audit() : { title: t('provenance'), open: false, body: el('div', { class: 'x3d-note' }, H3?.sources?.drilling || '') }],
      });
    }
  }

  function renderPilotInfo(p, isPlan) {
    const auditRows = [[t('source'), fmt('source', p.source)], isPlan ? [t('legal_ref'), fmt('legal_ref', p.legal_ref)] : null];
    if (!isPlan) {
      showCard({
        kicker: t('building'), title: p.address || p.building_type || p.building_id, sub: p.plan_name || null,
        pills: [pill(HEIGHT_CHECK_COLORS[p.height_check] || '#9ca3af', t(`hc_${p.height_check}`)), confidenceBadge(p.confidence)],
        kpis: [[fmt('height_m', p.height_m), t('height_m')], [p.heat_demand_cal_kwh_a >= 0 ? mwhFromKwh(p.heat_demand_cal_kwh_a) : t('none'), t('kpiHeat')]],
        top: [el('div', { class: 'x3d-note', style: 'margin:0 0 8px' }, t('hcNote'))],
        sections: [{ title: t('allFigures'), open: true, body: table(PILOT_BUILDING_FIGURES.map((k) => [t(k), fmt(k, p[k])])) },
          provenance(auditRows, p.data_gap)],
      });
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
    showCard({
      kicker: t('plan'), title: String(p.plan_name || ''), sub: [fmt('valid_from', p.valid_from), p.art].filter((x) => x && x !== t('none')).join(' · '),
      pills: [p.geothermal_check ? pill(GC_COLORS[p.geothermal_check] || '#9ca3af', t(`gc_${p.geothermal_check}`)) : null, confidenceBadge(p.confidence)],
      top: [callout('bad', t('notBinding'))],
      kpis: [[fmt('height_limit_max_m', p.height_limit_max_m), t('kpiHmax')], [fmt('height_limit_min_m', p.height_limit_min_m), t('kpiHmin')],
        [fmt('n_buildings', p.n_buildings), t('kpiNb')], [fmt('heat_demand_cal_mwh_a', p.heat_demand_cal_mwh_a), t('heat_demand_cal_mwh_a')]],
      sections: [
        { title: t('zones'), open: true, body: ztbl },
        { title: t('rules'), open: true, body: [table(['pv_rule', 'heat_pump_rule', 'geothermal_rule'].map((k) => [t(k), fmt(k, p[k])])),
          p.geothermal_check ? table([
            [t('geothermal_check'), pill(GC_COLORS[p.geothermal_check] || '#9ca3af', t(`gc_${p.geothermal_check}`))],
            [t('lubw_drill_classes'), p.lubw_drill_classes || t('none')],
            [t('ground_nhn_plan'), p.ground_nhn_m > -9000 ? fmt('ground_nhn_plan', p.ground_nhn_m) : t('none')],
          ]) : null] },
        { title: t('allFigures'), open: false, body: table(PILOT_PLAN_FIGURES.map((k) => [t(k), k === 'outline_area_m2' ? fmt('area_m2', p.area_m2) : fmt(k, p[k])])) },
        provenance(auditRows, p.data_gap),
      ],
    });
  }

  // ---- timeline dock (heat transition 2025-2045 / B-Plan new-build scenario)
  let playTimer = null;
  function stopPlay() { if (playTimer) { clearInterval(playTimer); playTimer = null; } }
  function togglePlay() {
    if (playTimer) { stopPlay(); renderScenario(); return; }
    const years = H3.years;
    if (state.h3Year >= years.at(-1)) setHeatYear(years[0]);
    playTimer = setInterval(() => {
      const i = years.indexOf(state.h3Year);
      if (i < 0 || i >= years.length - 1) { stopPlay(); renderScenario(); return; }
      setHeatYear(years[i + 1]);
    }, 1600);
    renderScenario();
  }
  function dockHead(hasB, titleNode, yearNode) {
    const tabs = hasB && H3 ? el('div', { class: 'x3d-tabs' },
      el('button', { class: `x3d-tab${state.scnTab === 'wende' ? ' on' : ''}`, onclick: () => { state.scnTab = 'wende'; renderScenario(); } }, t('tabWende')),
      el('button', { class: `x3d-tab${state.scnTab === 'bplan' ? ' on' : ''}`, onclick: () => { stopPlay(); state.scnTab = 'bplan'; renderScenario(); } }, t('tabBplan'))) : titleNode;
    return el('div', { class: 'x3d-dh' }, tabs, yearNode,
      el('button', { class: 'x3d-ibtn', style: 'width:28px;height:28px', 'aria-label': t('collapse'), title: t('collapse'),
        onclick: () => { state.dockOpen = false; renderScenario(); } }, svgIcon('chev', 15)));
  }
  function renderWende(hasB) {
    const f = nf();
    const years = H3.years;
    const py = H3.per_year.find((r) => r.year === state.h3Year) || H3.per_year[0];
    const slider = el('input', { type: 'range', class: 'x3d-slider', min: '0', max: String(years.length - 1), step: '1', 'aria-label': t('year'),
      oninput: (e) => { stopPlay(); setHeatYear(years[Number(e.target.value)]); } });
    slider.value = String(Math.max(0, years.indexOf(state.h3Year)));
    const presets = H3.scenario_model?.presets ?? {};
    const tr = presets[state.preset]?.trajectory ?? [];
    const pt = tr.find((q) => q.year === state.h3Year) || (state.h3Year < (tr[0]?.year ?? 0) ? tr[0] : null);
    const kpi = (v, l, assume) => el('div', { class: 'x3d-kpi' }, el('b', {}, v), el('span', {}, l, assume ? A() : null));
    const ps = Object.keys(presets).length ? el('select', { 'aria-label': t('preset'), onchange: (e) => { state.preset = e.target.value; renderScenario(); } },
      ...Object.keys(presets).map((k) => el('option', { value: k }, t(`preset_${k}`)))) : null;
    if (ps) ps.value = state.preset;
    const heatOn = py.heat_connected_mwh_a + (py.heat_connected_optional_mwh_a || 0);
    dock.replaceChildren(
      dockHead(hasB, el('span', { class: 'x3d-dt' }, t('wende')), el('span', { class: 'x3d-year' }, String(state.h3Year))),
      el('div', { class: 'x3d-tl' },
        el('button', { class: 'x3d-play', 'aria-label': playTimer ? t('pause') : t('play'), title: playTimer ? t('pause') : t('play'), onclick: togglePlay },
          svgIcon(playTimer ? 'pause' : 'play', 18)),
        el('div', { class: 'x3d-track' }, slider,
          el('div', { class: 'x3d-ticks' }, ...years.map((y) => el('button', { class: y === state.h3Year ? 'on' : '', onclick: () => { stopPlay(); setHeatYear(y); } }, String(y)))))),
      el('div', { class: 'x3d-dk' },
        kpi(`${f.format(py.trench_km)} km`, `${t('trench')}${py.trench_km_optional ? ` (+${f.format(py.trench_km_optional)} km ${t('trenchOpt')})` : ''}`, true),
        kpi(f.format(py.buildings_connected + (py.buildings_connected_optional || 0)), t('connected')),
        el('div', { class: 'x3d-kpi', title: `${f0(100 * heatOn / Math.max(H3.heat_total_mwh_a, 1))} % ${t('ofModel')}` }, el('b', {}, `${f.format(Math.round(heatOn / 100) / 10)} GWh/a`),
          el('span', {}, `${t('heatConnected')} · ${f0(100 * heatOn / Math.max(H3.heat_total_mwh_a, 1))} %`)),
        pt ? kpi(`${f0(pt.co2_t)} t/a`, `${t('co2')}${pt.year !== state.h3Year ? ` (${t('baseYear')} ${pt.year})` : ''} · −${f.format(pt.reduction_vs_base_pct)} %`) : kpi('–', t('co2'))),
      el('div', { class: 'x3d-df' }, ps ? el('span', { style: 'white-space:nowrap' }, t('presetShort')) : null, ps, el('span', { class: 'x3d-spacer', style: 'flex:1' }),
        el('span', { title: t('wendeNote') }, A(), ' ', t('wendeShort'))));
  }
  function renderBplanScenario(s, hasB) {
    const y = s.years[state.yearIdx];
    const f = nf();
    const q = s.parameters.specific_heat_demand_kwh_m2a.value;
    const slider = el('input', { type: 'range', class: 'x3d-slider', min: '0', max: String(s.years.length - 1), step: '1',
      'aria-label': t('year'), oninput: (e) => { state.yearIdx = Number(e.target.value); renderScenario(); } });
    slider.value = String(state.yearIdx);
    const zoneId = state.selected?.kind === 'zone' ? state.selected.feature.getProperty('zone_id') : null;
    const kpi = (v, l, assume) => el('div', { class: 'x3d-kpi' }, el('b', {}, v), el('span', {}, l, assume ? A() : null));
    dock.replaceChildren(
      dockHead(hasB, el('span', { class: 'x3d-dt' }, t('scenario')), el('span', { class: 'x3d-year' }, String(y.year))),
      el('div', { class: 'x3d-tl' }, el('div', { class: 'x3d-track' }, slider,
        el('div', { class: 'x3d-ticks' }, ...s.years.map((v, i) => el('button', { class: i === state.yearIdx ? 'on' : '', onclick: () => { state.yearIdx = i; renderScenario(); } }, String(v.year)))))),
      el('div', { class: 'x3d-dk' },
        kpi(`${f.format(y.buildout_fraction * 100)} %`, t('buildout'), true),
        kpi(`${f.format(q)} kWh/(m²·a)`, t('specDemand'), true),
        kpi(`${f0(y.additional_gfa_m2)} m²`, t('addGfa')),
        kpi(`${f.format(y.additional_heat_mwh_a)} MWh/a`, zoneId && y.per_zone_mwh_a?.[zoneId] !== undefined
          ? `${t('addHeat')} · ${t('selectedZone')}: ${f.format(y.per_zone_mwh_a[zoneId])}` : t('addHeat'))),
      el('div', { class: 'x3d-df' }, el('span', {}, t('scenarioNote'))));
  }
  function renderScenario() {
    const s = state.summary?.heat_scenario;
    const hasB = !!(s && s.years?.length);
    if (!H3 && !hasB) { dock.style.display = 'none'; return; }
    dock.style.display = '';
    dock.classList.toggle('min', !state.dockOpen);
    if (!state.dockOpen) {
      const showW = H3 && (!hasB || state.scnTab === 'wende');
      dock.replaceChildren(el('button', { class: 'x3d-tab on', style: 'display:flex;align-items:center;gap:8px',
        'aria-label': t('expand'), onclick: () => { state.dockOpen = true; renderScenario(); } },
      svgIcon('play', 12), showW ? `${t('wende')} · ${state.h3Year}` : t('scenario')));
      return;
    }
    if (H3 && (!hasB || state.scnTab === 'wende')) renderWende(hasB);
    else renderBplanScenario(s, hasB);
  }

  // ---- map controls, hint
  function renderMapCtl() {
    const b = (icon, label, fn, on) => el('button', { class: `x3d-ibtn${on ? ' on' : ''}`, 'aria-label': label, title: label, onclick: fn }, svgIcon(icon, 17));
    mapctl.replaceChildren(...[
      b('home', t('home'), () => goHome(1.0)),
      H3 ? b('under', t('underView'), () => setUnderground(!state.under), state.under) : null,
      H3 ? b('dive', t('flyUnder'), () => flyUnder()) : null,
      document.fullscreenEnabled ? b('full', t('fullscreen'), () => {
        if (document.fullscreenElement) document.exitFullscreen(); else container.requestFullscreen?.();
      }) : null,
      el('div', { class: 'x3d-sep', role: 'separator' }),
      lod2 ? b('search', t('toolSearch'), () => openTool('search'), TOOL.name === 'search') : null,
      b('ruler', t('toolMeasure'), () => openTool('measure'), TOOL.name === 'measure'),
      b('profile', t('toolProfile'), () => openTool('profile'), TOOL.name === 'profile'),
      b('share', t('toolShare'), () => openTool('share'), TOOL.name === 'share'),
      b('camera', t('toolExport'), () => openTool('export'), TOOL.name === 'export'),
    ].filter(Boolean));
    hint.replaceChildren(svgIcon('pointer', 14), t('hintClick'));
  }

  // ---- guided tour (spotlight on the real UI)
  function tourSteps() {
    return [
      { el: null, title: t('tour1T'), text: t('tour1') },
      { el: side, title: t('tour2T'), text: t('tour2') },
      { el: globeDiv, title: t('tour3T'), text: t('tour3'), pad: -120 },
      H3 && dock.style.display !== 'none' ? { el: dock, title: t('tour4T'), text: t('tour4') } : null,
      H3 ? { el: mapctl, title: t('tour5T'), text: t('tour5') } : null,
    ].filter(Boolean);
  }
  let tourLayer = null;
  function endTour() {
    tourLayer?.remove(); tourLayer = null;
    try { localStorage.setItem('x3d-tour-v2', '1'); } catch { /* storage unavailable */ }
  }
  function startTour(i) {
    const steps = tourSteps();
    const st = steps[i];
    if (!st) { endTour(); return; }
    container.classList.toggle('sideopen', st.el === side);
    if (!tourLayer) { tourLayer = el('div', { class: 'x3d-tour', role: 'dialog', 'aria-modal': 'true' }); container.append(tourLayer); }
    const root = container.getBoundingClientRect();
    const hole = el('div', { class: 'x3d-hole' });
    const tip = el('div', { class: 'x3d-glass x3d-tip' },
      el('div', { class: 'x3d-step' }, `${t('step')} ${i + 1} ${t('of')} ${steps.length}`),
      el('h3', {}, st.title), el('p', {}, st.text),
      el('div', { class: 'x3d-tb' },
        el('button', { class: 'x3d-skip', onclick: endTour }, t('tourSkip')), el('span', { class: 'x3d-spacer' }),
        i > 0 ? el('button', { onclick: () => startTour(i - 1) }, t('tourBack')) : null,
        el('button', { class: 'pri', onclick: () => startTour(i + 1) }, i === steps.length - 1 ? t('tourDone') : t('tourNext'))));
    tourLayer.replaceChildren(hole, tip);
    const W = root.width; const H = root.height;
    let r;
    if (st.el) {
      const b = st.el.getBoundingClientRect();
      const pad = st.pad ?? 6;
      r = { x: b.left - root.left - pad, y: b.top - root.top - pad, w: b.width + 2 * pad, h: b.height + 2 * pad };
      if (st.el === globeDiv) r = { x: W * 0.36, y: H * 0.3, w: W * 0.28, h: H * 0.34 };
    } else r = { x: W / 2, y: H / 2, w: 0, h: 0 };
    Object.assign(hole.style, { left: `${r.x}px`, top: `${r.y}px`, width: `${r.w}px`, height: `${r.h}px`, opacity: st.el ? '1' : '0' });
    // tooltip next to the spotlight, inside the container
    const tw = Math.min(330, W - 20); const th = 190;
    let x; let y;
    if (!st.el) { x = (W - tw) / 2; y = (H - th) / 2; } else if (r.x + r.w + tw + 20 < W) { x = r.x + r.w + 14; y = r.y + 10; } else if (r.y > th + 20) { x = r.x; y = r.y - th - 14; } else { x = r.x; y = r.y + r.h + 14; }
    x = Math.max(10, Math.min(W - tw - 10, x)); y = Math.max(10, Math.min(H - th - 10, y));
    Object.assign(tip.style, { left: `${x}px`, top: `${y}px` });
    tip.querySelector('.pri')?.focus();
  }

  function applySun() {
    const [m, d] = String(state.sun.date || '06-21').split('-').map(Number);
    const tz = berlinUtcOffset(new Date().getFullYear(), m, d);
    const h = Math.floor(state.sun.hour);
    const min = Math.round((state.sun.hour - h) * 60);
    viewer.clock.currentTime = Cesium.JulianDate.fromDate(new Date(Date.UTC(new Date().getFullYear(), m - 1, d, h - tz, min)));
    viewer.shadows = !!state.sun.on;
    viewer.scene.requestRender();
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
    else if (!state.under && h3Show.subsurface) ensureZones();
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
  // ================================================================ tools: search, measure, profile, share, export
  // One tool at a time, in a small panel next to the map buttons. While a tool that takes clicks on the map is
  // active (measure, profile), clicks set points instead of selecting features.
  const toolp = el('section', { class: 'x3d-glass x3d-toolp hide', 'aria-live': 'polite' });
  container.append(toolp);
  var TOOL = { name: null, pts: [], done: false, move: null, result: null, busy: false };
  const measureDs = new Cesium.CustomDataSource('x3d-measure');
  viewer.dataSources.add(measureDs);
  // Cesium's own double-click zooms to entities - we use double-click to finish a line
  viewer.screenSpaceEventHandler.removeInputAction(Cesium.ScreenSpaceEventType.LEFT_DOUBLE_CLICK);

  function openTool(name) {
    const same = TOOL.name === name;
    closeTool();
    if (same) return;
    TOOL.name = name;
    if (name === 'measure') TOOL.mode = TOOL.mode || 'dist';
    toolp.classList.remove('hide');
    container.classList.add('tooling');
    if (container.clientWidth <= 760) container.classList.remove('sideopen');
    renderTool(); renderMapCtl();
    if (name === 'search') setTimeout(() => toolp.querySelector('input')?.focus(), 30);
  }
  function closeTool() {
    TOOL.name = null; TOOL.pts = []; TOOL.done = false; TOOL.move = null; TOOL.result = null;
    measureDs.entities.removeAll();
    toolp.classList.add('hide'); toolp.replaceChildren();
    container.classList.remove('tooling');
    renderMapCtl(); viewer.scene.requestRender();
  }
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && TOOL.name) closeTool(); });

  function toolHead(icon, title, extra) {
    return el('div', { class: 'x3d-th' }, svgIcon(icon, 16), el('b', {}, title), el('span', { class: 'x3d-spacer' }), extra || null,
      el('button', { class: 'x3d-ibtn x3d-sm', 'aria-label': t('close'), title: t('close'), onclick: closeTool }, svgIcon('close', 14)));
  }
  function renderTool() {
    const n = TOOL.name;
    if (!n) return;
    const body = n === 'search' ? searchBody() : n === 'measure' ? measureBody() : n === 'profile' ? profileBody()
      : n === 'share' ? shareBody() : exportBody();
    const icon = { search: 'search', measure: 'ruler', profile: 'profile', share: 'share', export: 'camera' }[n];
    const title = { search: t('toolSearch'), measure: t('toolMeasure'), profile: t('toolProfile'), share: t('toolShare'), export: t('toolExport') }[n];
    toolp.replaceChildren(toolHead(icon, title), el('div', { class: 'x3d-tb2' }, ...body));
  }

  // ---------------------------------------------------------------- address search
  let searchIdx = null;
  let searchLoad = null;
  const norm = (s) => String(s).toLowerCase().replace(/ß/g, 'ss').replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue')
    .replace(/strasse\b|str\.|str\b/g, 'str').replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();
  function loadSearch() {
    if (!opts.lod2BaseUrl) return Promise.resolve(null);
    searchLoad ??= fetch(`${opts.lod2BaseUrl}/search_index.json`).then((r) => (r.ok ? r.json() : null))
      .then((j) => { searchIdx = j?.rows ? j.rows.map((r) => ({ a: r[0], lon: r[1], lat: r[2], id: r[3], k: norm(r[0]) })) : null; return searchIdx; })
      .catch(() => null);
    return searchLoad;
  }
  function searchFind(q) {
    const toks = norm(q).split(' ').filter(Boolean);
    if (!toks.length || !searchIdx) return [];
    const out = searchIdx.filter((r) => toks.every((tk) => r.k.includes(tk)));
    // street-name hits first, then natural house-number order; one row per address text
    const first = toks[0];
    out.sort((a, b) => (b.k.startsWith(first) - a.k.startsWith(first)) || a.a.localeCompare(b.a, lang, { numeric: true }));
    const seenA = new Set();
    return out.filter((r) => (seenA.has(r.a) ? false : seenA.add(r.a))).slice(0, 8);
  }
  function searchBody() {
    const list = el('div', { class: 'x3d-sres', role: 'listbox' });
    const status = el('div', { class: 'x3d-note' });
    let hits = [];
    const show = () => {
      list.replaceChildren(...hits.map((h, i) => el('button', { class: 'x3d-sitem', role: 'option', onclick: () => goAddress(h) },
        svgIcon('pin', 14), el('span', {}, h.a))));
    };
    const inp = el('input', { type: 'search', class: 'x3d-in', placeholder: t('searchPh'), 'aria-label': t('toolSearch'),
      autocomplete: 'off',
      oninput: async (e) => {
        const q = e.target.value;
        if (!searchIdx) { status.textContent = t('loadingShort'); await loadSearch(); }
        if (!searchIdx) { status.textContent = t('searchNone'); return; }
        hits = q.trim().length >= 2 ? searchFind(q) : [];
        status.textContent = q.trim().length >= 2 && !hits.length ? t('noResults') : '';
        show();
      },
      onkeydown: (e) => { if (e.key === 'Enter' && hits[0]) goAddress(hits[0]); } });
    loadSearch().then((ix) => { if (!ix) status.textContent = t('searchNone'); });
    return [inp, status, list, el('div', { class: 'x3d-note' }, t('searchNote'))];
  }
  async function goAddress(h) {
    const ground = await groundAt(h.lon, h.lat);
    const cam = viewer.camera;
    await new Promise((res) => cam.flyToBoundingSphere(
      new Cesium.BoundingSphere(Cesium.Cartesian3.fromDegrees(h.lon, h.lat, ground + 6), 18),
      { offset: new Cesium.HeadingPitchRange(cam.heading, Cesium.Math.toRadians(-38), 170), duration: 1.4, complete: res, cancel: res }));
    // the building's tile may still be loading: look for the feature for up to 6 s
    for (let i = 0; i < 20; i++) {
      const f = findBuilding(h.id);
      if (f) { selectFeature(f, [h.lon, h.lat]); return; }
      viewer.scene.requestRender();
      await new Promise((r) => setTimeout(r, 300));
    }
  }
  function findBuilding(id) {
    if (!lod2) return null;
    const stack = [lod2.root];
    while (stack.length) {
      const tile = stack.pop();
      const c = tile.content;
      if (c && c.featuresLength) {
        for (let i = 0; i < c.featuresLength; i++) {
          const f = c.getFeature(i);
          if (f.getProperty('building_id') === id) return f;
        }
      }
      if (tile.children) stack.push(...tile.children);
    }
    return null;
  }
  function selectFeature(f, ll) {
    clearSelection();
    state.focusLL = ll || null;
    state.selected = { feature: f, color: Cesium.Color.clone(f.color), kind: 'lod2', face: lod2.featureIdLabel === 'roof_surface' };
    f.color = Cesium.Color.fromCssColorString('#22d3ee').withAlpha(0.9);
    renderInfo(); renderScenario(); refreshProbeFocus(); viewer.scene.requestRender();
  }

  // ---------------------------------------------------------------- picking points (measure, profile)
  function groundPick(pos) {
    const s = viewer.scene;
    // without terrain the ground is the ellipsoid itself: intersect it exactly (coarse globe tiles can sag below it)
    if (state.terrain === 'ellipsoid') return viewer.camera.pickEllipsoid(pos, s.globe.ellipsoid);
    return s.globe.pick(viewer.camera.getPickRay(pos), s) || viewer.camera.pickEllipsoid(pos, s.globe.ellipsoid);
  }
  function pickPoint(pos) {
    const s = viewer.scene;
    const g = groundPick(pos);
    // on a building or other 3D object: the depth-buffer position; it must lie in front of the ground hit
    let p = null;
    const hit = s.pick(pos);
    if (hit && s.pickPositionSupported && !(hit.id && measureDs.entities.contains(hit.id))) {
      const q = s.pickPosition(pos);
      if (q && (!g || Cesium.Cartesian3.distance(viewer.camera.positionWC, q) <= Cesium.Cartesian3.distance(viewer.camera.positionWC, g) + 2)) p = q;
    }
    p = p || g;
    return p ? Cesium.Cartesian3.clone(p) : null;
  }
  // called by the map click handler before feature selection; true = the click was used by a tool
  function toolClick(ev) {
    if (TOOL.name !== 'measure' && TOOL.name !== 'profile') return false;
    if (TOOL.done) { TOOL.pts = []; TOOL.done = false; TOOL.result = null; }
    const p = pickPoint(ev.position);
    if (p) { TOOL.pts.push(p); drawLine(); }
    if (TOOL.name === 'measure') TOOL.result = measureNow();
    renderTool();
    return true;
  }
  const toolHandler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);
  toolHandler.setInputAction(() => {
    if ((TOOL.name !== 'measure' && TOOL.name !== 'profile') || TOOL.done) return;
    // the two clicks of a double-click have both added the same point
    if (TOOL.pts.length >= 2 && Cesium.Cartesian3.distance(TOOL.pts.at(-1), TOOL.pts.at(-2)) < 0.01) TOOL.pts.pop();
    try { window.getSelection()?.removeAllRanges(); } catch { /* no selection API */ }
    finishLine();
  }, Cesium.ScreenSpaceEventType.LEFT_DOUBLE_CLICK);
  toolHandler.setInputAction((m) => {
    if ((TOOL.name !== 'measure' && TOOL.name !== 'profile') || TOOL.done || !TOOL.pts.length) return;
    TOOL.move = pickPoint(m.endPosition);
    viewer.scene.requestRender();
  }, Cesium.ScreenSpaceEventType.MOUSE_MOVE);
  function finishLine() {
    const need = TOOL.name === 'measure' && TOOL.mode === 'area' ? 3 : 2;
    if (TOOL.pts.length < need) return;
    TOOL.done = true; TOOL.move = null;
    drawLine();
    if (TOOL.name === 'measure') { TOOL.result = measureNow(); renderTool(); } else runProfile();
  }
  function drawLine() {
    measureDs.entities.removeAll();
    const col = Cesium.Color.fromCssColorString('#fde047');
    const closed = TOOL.name === 'measure' && TOOL.mode === 'area';
    const positions = new Cesium.CallbackProperty(() => {
      const ps = TOOL.pts.slice();
      if (!TOOL.done && TOOL.move) ps.push(TOOL.move);
      if (closed && ps.length >= 3) ps.push(ps[0]);
      return ps;
    }, false);
    measureDs.entities.add({ polyline: { positions, width: 3, arcType: Cesium.ArcType.NONE, material: col,
      depthFailMaterial: new Cesium.PolylineDashMaterialProperty({ color: col.withAlpha(0.7) }) } });
    if (closed) {
      measureDs.entities.add({ polygon: { hierarchy: new Cesium.CallbackProperty(() => new Cesium.PolygonHierarchy(
        TOOL.pts.length >= 3 ? TOOL.pts : []), false), perPositionHeight: true, material: col.withAlpha(0.22) } });
    }
    TOOL.pts.forEach((p) => measureDs.entities.add({ position: p,
      point: { pixelSize: 8, color: col, outlineColor: Cesium.Color.BLACK, outlineWidth: 1.5, disableDepthTestDistance: Number.POSITIVE_INFINITY } }));
    viewer.scene.requestRender();
  }
  function enuOf(pts) {
    const m = Cesium.Transforms.eastNorthUpToFixedFrame(pts[0]);
    const inv = Cesium.Matrix4.inverseTransformation(m, new Cesium.Matrix4());
    return pts.map((p) => Cesium.Matrix4.multiplyByPoint(inv, p, new Cesium.Cartesian3()));
  }
  function measureNow() {
    const P = TOOL.pts;
    if (P.length < 2) return null;
    const E = enuOf(P);
    let d3 = 0; let d2 = 0;
    for (let i = 1; i < E.length; i++) {
      const dx = E[i].x - E[i - 1].x; const dy = E[i].y - E[i - 1].y; const dz = E[i].z - E[i - 1].z;
      d3 += Math.hypot(dx, dy, dz); d2 += Math.hypot(dx, dy);
    }
    const dh = E.at(-1).z - E[0].z;
    let area = null; let perim = null;
    if (TOOL.mode === 'area' && E.length >= 3) {
      let a = 0;
      for (let i = 0; i < E.length; i++) { const p = E[i]; const q = E[(i + 1) % E.length]; a += p.x * q.y - q.x * p.y; }
      area = Math.abs(a) / 2;
      perim = d2 + Math.hypot(E.at(-1).x - E[0].x, E.at(-1).y - E[0].y);
    }
    return { d3, d2, dh, area, perim, n: P.length };
  }
  const fmtM = (v) => {
    const f = nf();
    return v >= 1000 ? `${f.format(Math.round(v / 10) / 100)} km` : `${f.format(Math.round(v * 10) / 10)} m`;
  };
  const fmtA = (v) => {
    const f = nf();
    return v >= 10000 ? `${f.format(Math.round(v / 100) / 100)} ha` : `${f.format(Math.round(v))} m²`;
  };
  function measureBody() {
    const r = TOOL.result;
    const seg = el('div', { class: 'x3d-seg', role: 'group', 'aria-label': t('toolMeasure') },
      ...[['dist', t('measureDist')], ['area', t('measureArea')]].map(([k, l]) => el('button', { class: TOOL.mode === k ? 'on' : '',
        'aria-pressed': String(TOOL.mode === k), onclick: () => { TOOL.mode = k; TOOL.pts = []; TOOL.done = false; TOOL.result = null; drawLine(); renderTool(); } }, l)));
    const kv = (k, v) => el('div', { class: 'x3d-kv' }, el('span', {}, k), el('b', {}, v));
    const rows = [];
    if (r && TOOL.mode === 'dist') {
      rows.push(kv(t('mTotal'), fmtM(r.d3)), kv(t('mHoriz'), fmtM(r.d2)), kv(t('mHeight'), `${Math.round(Math.abs(r.dh) * 10) === 0 ? '' : r.dh > 0 ? '+' : '−'}${fmtM(Math.abs(r.dh))}`));
    }
    if (r && TOOL.mode === 'area') {
      rows.push(r.area != null ? kv(t('mArea'), fmtA(r.area)) : null, r.perim != null ? kv(t('mPerim'), fmtM(r.perim)) : null);
    }
    return [seg, el('div', { class: 'x3d-note' }, TOOL.mode === 'area' ? t('measureHintArea') : t('measureHint')), ...rows.filter(Boolean),
      TOOL.pts.length ? el('div', { class: 'x3d-trow' },
        !TOOL.done ? el('button', { class: 'x3d-btn2', onclick: () => finishLine() }, t('finish')) : null,
        el('button', { class: 'x3d-btn2', onclick: () => { TOOL.pts = []; TOOL.done = false; TOOL.result = null; drawLine(); renderTool(); } }, t('mNew'))) : null,
      el('div', { class: 'x3d-note' }, t('measureNote'))];
  }

  // ---------------------------------------------------------------- height profile
  async function runProfile() {
    TOOL.busy = true; TOOL.result = null; renderTool();
    const P = TOOL.pts;
    const E = enuOf(P);
    const seglen = E.slice(1).map((p, i) => Math.hypot(p.x - E[i].x, p.y - E[i].y));
    const L = seglen.reduce((a, b) => a + b, 0);
    const N = Math.min(240, Math.max(40, Math.round(L / 2)));
    const cartos = []; const dist = [];
    for (let k = 0; k <= N; k++) {
      let s = (k / N) * L; let i = 0;
      while (i < seglen.length - 1 && s > seglen[i]) { s -= seglen[i]; i++; }
      const f = seglen[i] ? Math.min(1, s / seglen[i]) : 0;
      const c = Cesium.Cartographic.fromCartesian(Cesium.Cartesian3.lerp(P[i], P[i + 1], f, new Cesium.Cartesian3()));
      cartos.push(c); dist.push((k / N) * L);
    }
    const terrainOn = state.terrain !== 'ellipsoid';
    let ground = null;
    if (terrainOn) {
      try { ground = (await Cesium.sampleTerrainMostDetailed(viewer.terrainProvider, cartos.map((c) => c.clone()))).map((c) => c.height); } catch { ground = null; }
    }
    // surface = highest rendered surface (buildings, terrain); planning volumes and measurement lines excluded
    const exclude = [h3?.subsurface, h3?.probes, h3?.network, h3?.sources, envelopes].filter(Boolean);
    let surf = null;
    // hide our own line while sampling, otherwise the samples hit the drawn polyline instead of the roofs
    const dsShown = measureDs.show;
    measureDs.show = false;
    try {
      surf = (await viewer.scene.sampleHeightMostDetailed(cartos.map((c) => c.clone()), exclude)).map((c) => (Number.isFinite(c?.height) ? c.height : null));
    } catch { surf = null; } finally { measureDs.show = dsShown; viewer.scene.requestRender(); }
    const off = terrainOn ? geoidOffset : 0;
    // the surface never lies below the ground (samples that miss every object fall back to the ground)
    const base = cartos.map((c, i) => (ground ? ground[i] : 0));
    surf = cartos.map((c, i) => (surf && Number.isFinite(surf[i]) && surf[i] > base[i] - 1 ? Math.max(surf[i], base[i]) : base[i]));
    TOOL.result = { L, dist, ground: ground && ground.map((h) => h - off), surf: surf.map((h) => h - off), terrainOn };
    TOOL.busy = false;
    renderTool();
  }
  function profileSvg(r) {
    const W = 300; const H = 150; const pl = 34; const pb = 18; const pt = 8; const pr = 6;
    const vals = [...(r.surf || []), ...(r.ground || [])].filter((v) => Number.isFinite(v));
    if (!vals.length) return el('div', { class: 'x3d-note' }, t('noResults'));
    let lo = Math.min(...vals); let hi = Math.max(...vals);
    if (hi - lo < 5) { hi += 2.5; lo -= 2.5; }
    const X = (d) => pl + (d / r.L) * (W - pl - pr);
    const Y = (h) => pt + (1 - (h - lo) / (hi - lo)) * (H - pt - pb);
    const pathOf = (arr) => arr.map((h, i) => (Number.isFinite(h) ? `${i && Number.isFinite(arr[i - 1]) ? 'L' : 'M'}${X(r.dist[i]).toFixed(1)},${Y(h).toFixed(1)}` : '')).join('');
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('class', 'x3d-prof'); svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', t('toolProfile'));
    const mk = (tag, a) => { const e = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); svg.append(e); return e; };
    const f = nf();
    for (const v of [lo, (lo + hi) / 2, hi]) {
      mk('line', { x1: pl, x2: W - pr, y1: Y(v), y2: Y(v), stroke: 'rgba(255,255,255,.08)' });
      mk('text', { x: pl - 4, y: Y(v) + 3, 'text-anchor': 'end', 'font-size': 9, fill: '#97a1b3' }).textContent = f.format(Math.round(v));
    }
    mk('text', { x: pl, y: H - 4, 'font-size': 9, fill: '#97a1b3' }).textContent = '0';
    mk('text', { x: W - pr, y: H - 4, 'text-anchor': 'end', 'font-size': 9, fill: '#97a1b3' }).textContent = fmtM(r.L);
    if (r.surf) {
      const s = r.surf;
      const area = `${pathOf(s)}L${X(r.L)},${H - pb}L${X(0)},${H - pb}Z`;
      mk('path', { d: area, fill: 'rgba(56,189,248,.18)', stroke: 'none' });
      mk('path', { d: pathOf(s), fill: 'none', stroke: '#38bdf8', 'stroke-width': 1.6 });
    }
    if (r.ground) mk('path', { d: pathOf(r.ground), fill: 'none', stroke: '#fb923c', 'stroke-width': 1.6 });
    return svg;
  }
  function profileBody() {
    const r = TOOL.result;
    const out = [el('div', { class: 'x3d-note' }, t('profileHint'))];
    if (TOOL.busy) out.push(el('div', { class: 'x3d-note' }, t('loadingShort')));
    if (r) {
      const f = nf();
      const g = r.ground || r.surf || [];
      let up = 0; let down = 0;
      for (let i = 1; i < g.length; i++) {
        if (!Number.isFinite(g[i]) || !Number.isFinite(g[i - 1])) continue;
        const d = g[i] - g[i - 1]; if (d > 0) up += d; else down -= d;
      }
      const fin = (a) => (a || []).filter(Number.isFinite);
      const kv = (k, v) => el('div', { class: 'x3d-kv' }, el('span', {}, k), el('b', {}, v));
      out.push(profileSvg(r),
        el('div', { class: 'x3d-li' }, el('i', { style: 'background:#38bdf8' }), t('pSurface')),
        r.ground ? el('div', { class: 'x3d-li' }, el('i', { style: 'background:#fb923c' }), t('pGround')) : null,
        kv(t('pLength'), fmtM(r.L)),
        r.ground ? kv(t('pGroundRange'), `${f.format(Math.round(Math.min(...fin(r.ground))))}–${f.format(Math.round(Math.max(...fin(r.ground))))} m NHN`) : null,
        r.ground ? kv(t('pUpDown'), `+${f.format(Math.round(up))} m / −${f.format(Math.round(down))} m`) : null,
        el('div', { class: 'x3d-note' }, r.terrainOn ? t('pNoteTerrain') : t('pNoteEllipsoid')));
    }
    if (TOOL.pts.length && !TOOL.done) out.push(el('div', { class: 'x3d-trow' }, el('button', { class: 'x3d-btn2', onclick: () => finishLine() }, t('finish'))));
    if (TOOL.done) out.push(el('div', { class: 'x3d-trow' }, el('button', { class: 'x3d-btn2', onclick: () => { TOOL.pts = []; TOOL.done = false; TOOL.result = null; drawLine(); renderTool(); } }, t('mNew'))));
    return out;
  }

  // ---------------------------------------------------------------- share this view
  function shareUrl() {
    const u = new URL(window.location.href);
    const c = viewer.camera.positionCartographic;
    const r5 = (x) => Math.round(x * 1e6) / 1e6;
    u.searchParams.set('cam', [r5(Cesium.Math.toDegrees(c.longitude)), r5(Cesium.Math.toDegrees(c.latitude)), Math.round(c.height * 10) / 10,
      Math.round(Cesium.Math.toDegrees(viewer.camera.heading) * 10) / 10, Math.round(Cesium.Math.toDegrees(viewer.camera.pitch) * 10) / 10].join(','));
    u.searchParams.set('colorBy', state.colorBy);
    u.searchParams.set('lang', lang);
    u.searchParams.set('tour', '0');
    if (H3) {
      u.searchParams.set('yr', String(state.h3Year));
      u.searchParams.set('h3', H3_LAYERS.filter((k) => h3[k]?.show).join(',') || 'none');
      if (state.under) u.searchParams.set('und', '1'); else u.searchParams.delete('und');
    }
    u.searchParams.set('ter', state.terrain === 'basemapde' ? 'basemapde' : 'ellipsoid');
    u.searchParams.delete('back');   // a shared link never points into a protected area
    return u.toString();
  }
  function shareBody() {
    const url = shareUrl();
    const msg = el('div', { class: 'x3d-note' }, t('shareHint'));
    const inp = el('input', { class: 'x3d-in', readonly: 'readonly', value: url, 'aria-label': t('toolShare'), onfocus: (e) => e.target.select() });
    const copy = async () => {
      try { await navigator.clipboard.writeText(url); msg.textContent = t('copied'); } catch { inp.focus(); inp.select(); msg.textContent = t('copyManual'); }
    };
    return [msg, inp, el('div', { class: 'x3d-trow' },
      el('button', { class: 'x3d-btn2 pri', onclick: copy }, svgIcon('copy', 14), t('copyLink')),
      navigator.share ? el('button', { class: 'x3d-btn2', onclick: () => navigator.share({ title: document.title, url }).catch(() => {}) }, t('shareNative')) : null)];
  }
  function shareCam() {
    try {
      const c = (new URLSearchParams(window.location.search).get('cam') || '').split(',').map(Number);
      return c.length === 5 && c.every(Number.isFinite) && Math.abs(c[0]) <= 180 && Math.abs(c[1]) <= 90 ? c : null;
    } catch { return null; }
  }
  // a shared link restores camera, colour mode, year, layers, underground view and terrain
  async function applyShareParams() {
    let q;
    try { q = new URLSearchParams(window.location.search); } catch { return false; }
    if (H3 && q.get('h3')) {
      const on = q.get('h3').split(',');
      for (const k of H3_LAYERS) {
        if (!h3[k]) continue;
        h3[k].show = on.includes(k); h3Show[k] = h3[k].show;
        if (k === 'subsurface' && h3[k].show) ensureZones();
      }
    }
    if (H3 && q.get('yr') && H3.years.includes(Number(q.get('yr')))) state.h3Year = Number(q.get('yr'));
    if (H3 && q.get('und') === '1') setUnderground(true);
    applyStyle(); renderAll();
    const cam = shareCam();
    if (cam) {
      viewer.camera.setView({ destination: Cesium.Cartesian3.fromDegrees(cam[0], cam[1], cam[2]),
        orientation: { heading: Cesium.Math.toRadians(cam[3]), pitch: Cesium.Math.toRadians(cam[4]), roll: 0 } });
      viewer.scene.requestRender();
      return true;
    }
    return false;
  }

  // ---------------------------------------------------------------- export image / print
  function captureCanvas() {
    return new Promise((resolve) => {
      const s = viewer.scene;
      const rm = s.postRender.addEventListener(() => { rm(); resolve(s.canvas.toDataURL('image/png')); });
      s.requestRender();
    });
  }
  function legendData() {
    // reuse the panel legends: the DOM nodes carry colours and labels
    const boxes = [];
    const roots = [];
    const add = (x) => { if (Array.isArray(x)) x.forEach(add); else if (x && x.nodeType === 1) roots.push(x); };
    if (L2 && MODES.includes(state.colorBy)) add(modeLegend());
    if (H3) add(h3LayerLegend());
    for (const r of roots) {
      const legends = r.classList?.contains('x3d-legend') ? [r] : [...r.querySelectorAll('.x3d-legend')];
      for (const lg of legends) {
        const box = { title: lg.querySelector('.x3d-lt')?.textContent || '', ramp: [], rampLabels: [], rows: [] };
        lg.querySelectorAll('.x3d-ramp').forEach((d) => {
          const cols = String(d.style.background || d.style.backgroundColor || '').match(/#[0-9a-f]{3,8}|rgba?\([^)]*\)/gi) || [];
          box.ramp.push(...cols);
        });
        lg.querySelectorAll('.x3d-rampl').forEach((d) => {
          const spans = d.children.length ? [...d.children].map((s) => s.textContent) : [d.textContent];
          box.rampLabels.push(...spans);
        });
        lg.querySelectorAll('.x3d-li').forEach((d) => {
          const i = d.querySelector('i');
          box.rows.push([i?.style.background || '#888', d.textContent.trim()]);
        });
        if (box.ramp.length || box.rows.length) boxes.push(box);
      }
    }
    return boxes;
  }
  async function composeImage() {
    const src = await captureCanvas();
    const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
    const W = img.width; const Hm = img.height;
    const s = Math.max(1, W / 1600);
    const head = Math.round(64 * s); const foot = Math.round(34 * s);
    const cv = document.createElement('canvas');
    cv.width = W; cv.height = Hm + head + foot;
    const g = cv.getContext('2d');
    g.fillStyle = '#0f1520'; g.fillRect(0, 0, W, cv.height);
    g.drawImage(img, 0, head);
    const font = (px, w = 400) => `${w} ${Math.round(px * s)}px Inter,"Segoe UI",system-ui,sans-serif`;
    g.fillStyle = '#e8ecf3'; g.font = font(20, 700); g.textBaseline = 'middle';
    const title = `${L2 ? t(state.summary ? 'titleLod2' : 'titleLod2Only') : t('title')}${L2?.city ? ` – ${L2.city}` : ''}`;
    g.fillText(title, 16 * s, head * 0.36);
    g.fillStyle = '#97a1b3'; g.font = font(13);
    const mode = t(`chip_${state.colorBy}`) !== `chip_${state.colorBy}` ? t(`chip_${state.colorBy}`) : state.colorBy;
    const when = new Date().toLocaleDateString(lang === 'de' ? 'de-DE' : 'en-GB');
    g.fillText(`${t('colourMode')}: ${mode}${H3 ? ` · ${t('year')} ${state.h3Year}` : ''} · ${when}`, 16 * s, head * 0.72);
    // legend box, bottom left of the map
    const boxes = legendData();
    if (boxes.length) {
      const pad = 10 * s; const rowH = 16 * s;
      let tw = 230 * s;
      for (const b of boxes) {
        g.font = font(11.5, 600); tw = Math.max(tw, g.measureText(b.title).width);
        g.font = font(10.5); for (const [, txt] of b.rows) tw = Math.max(tw, g.measureText(txt).width + 16 * s);
      }
      const lw = Math.min(Math.round(tw + 2 * pad), Math.round(W * 0.45));
      let lh = pad;
      for (const b of boxes) lh += rowH + (b.ramp.length ? rowH * 2 : 0) + b.rows.length * rowH + pad;
      const x0 = 12 * s; let y = head + Hm - lh - 12 * s;
      g.fillStyle = 'rgba(13,18,28,.86)'; g.fillRect(x0, y, lw, lh);
      y += pad;
      for (const b of boxes) {
        g.fillStyle = '#e8ecf3'; g.font = font(11.5, 600); g.fillText(b.title, x0 + pad, y + rowH / 2, lw - 2 * pad); y += rowH;
        if (b.ramp.length) {
          const bw = (lw - 2 * pad) / b.ramp.length;
          b.ramp.forEach((c, i) => { g.fillStyle = c; g.fillRect(x0 + pad + i * bw, y + 2 * s, bw - 1, rowH - 6 * s); });
          y += rowH;
          g.fillStyle = '#97a1b3'; g.font = font(10);
          const n = b.rampLabels.length;
          b.rampLabels.forEach((l, i) => {
            const x = n > 1 ? x0 + pad + (i / (n - 1)) * (lw - 2 * pad) : x0 + pad;
            g.textAlign = n > 1 && i === n - 1 ? 'right' : (i === 0 ? 'left' : 'center'); g.fillText(l, x, y + rowH / 2);
          });
          g.textAlign = 'left'; y += rowH;
        }
        for (const [c, txt] of b.rows) {
          g.fillStyle = c; g.fillRect(x0 + pad, y + 4 * s, 10 * s, 10 * s);
          g.fillStyle = '#c9d1de'; g.font = font(10.5); g.fillText(txt, x0 + pad + 16 * s, y + rowH / 2, lw - 2 * pad - 16 * s); y += rowH;
        }
        y += pad;
      }
    }
    // footer: data credits as shown in the viewer
    const credits = (viewer.cesiumWidget.creditContainer?.innerText || '').replace(/data attribution|datenquellen?(?![:\w])/gi, '\n')
      .split(/\n+/).map((x) => x.trim().replace(/[·,;]+$/, '').trim()).filter(Boolean).join(' · ');
    g.fillStyle = '#97a1b3'; g.font = font(10.5);
    g.fillText(`${credits ? `${credits} · ` : ''}${t('exportFoot')}`.slice(0, 260), 16 * s, head + Hm + foot / 2);
    return cv;
  }
  async function exportPng() {
    const cv = await composeImage();
    const blob = await new Promise((r) => cv.toBlob(r, 'image/png'));
    const a = el('a', { href: URL.createObjectURL(blob), download: `${(L2?.city || 'view').replace(/[^\w-]+/g, '_')}_${state.colorBy}.png` });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  async function printView() {
    const cv = await composeImage();
    const src = cv.toDataURL('image/png');
    const fr = el('iframe', { style: 'position:fixed;right:0;bottom:0;width:0;height:0;border:0', 'aria-hidden': 'true' });
    document.body.append(fr);
    const d = fr.contentDocument;
    d.open();
    d.write('<!DOCTYPE html><html><head><title></title><style>@page{size:A4 landscape;margin:10mm}html,body{margin:0}img{width:100%;height:auto;display:block}</style></head><body></body></html>');
    d.close();
    const im = d.createElement('img');
    im.src = src;
    im.onload = () => { fr.contentWindow.focus(); fr.contentWindow.print(); setTimeout(() => fr.remove(), 1500); };
    d.body.append(im);
  }
  function exportBody() {
    const msg = el('div', { class: 'x3d-note' }, t('exportHint'));
    const run = (fn) => async () => { msg.textContent = t('loadingShort'); try { await fn(); msg.textContent = t('exportDone'); } catch (e) { msg.textContent = String(e.message || e); } };
    return [msg, el('div', { class: 'x3d-trow' },
      el('button', { class: 'x3d-btn2 pri', onclick: run(exportPng) }, svgIcon('camera', 14), t('exportPng')),
      el('button', { class: 'x3d-btn2', onclick: run(printView) }, svgIcon('print', 14), t('printPdf')))];
  }

  // ---------------------------------------------------------------- sun: any day of the year, local time incl. DST
  function berlinUtcOffset(y, m, d) {
    // CET/CEST: summer time from the last Sunday in March to the last Sunday in October (01:00 UTC)
    const lastSun = (mm) => { const x = new Date(Date.UTC(y, mm, 0)); return x.getUTCDate() - x.getUTCDay(); };
    const v = m * 100 + d;
    return v > 300 + lastSun(3) && v < 1000 + lastSun(10) ? 2 : 1;
  }
  function doyToMd(doy) {
    const dt = new Date(Date.UTC(2026, 0, doy));
    return [dt.getUTCMonth() + 1, dt.getUTCDate()];
  }
  function mdToDoy(m, d) { return Math.round((Date.UTC(2026, m - 1, d) - Date.UTC(2026, 0, 0)) / 864e5); }
  function sunTimes(doy, lat, lon, tz) {
    // NOAA approximation, ±2 min
    const g = (2 * Math.PI / 365) * (doy - 1);
    const eqt = 229.18 * (0.000075 + 0.001868 * Math.cos(g) - 0.032077 * Math.sin(g) - 0.014615 * Math.cos(2 * g) - 0.040849 * Math.sin(2 * g));
    const decl = 0.006918 - 0.399912 * Math.cos(g) + 0.070257 * Math.sin(g) - 0.006758 * Math.cos(2 * g) + 0.000907 * Math.sin(2 * g)
      - 0.002697 * Math.cos(3 * g) + 0.00148 * Math.sin(3 * g);
    const la = lat * Math.PI / 180;
    const c = (Math.cos(90.833 * Math.PI / 180) / (Math.cos(la) * Math.cos(decl))) - Math.tan(la) * Math.tan(decl);
    if (c < -1 || c > 1) return null;
    const ha = Math.acos(c) * 180 / Math.PI;
    const toHM = (mins) => { const x = ((mins % 1440) + 1440) % 1440; return `${String(Math.floor(x / 60)).padStart(2, '0')}:${String(Math.round(x % 60)).padStart(2, '0')}`; };
    return [toHM(720 - 4 * (lon + ha) - eqt + tz * 60), toHM(720 - 4 * (lon - ha) - eqt + tz * 60)];
  }

  // ---------------------------------------------------------------- probes around the selection / view centre
  // The probe layer is a POTENTIAL (every heated building outside the network scenario with a ground-source heat
  // pump, ~16 000 probes in Ehingen). All at once they hide each other, so by default only the fields within
  // 150 m of the selected object - or of the view centre when nothing is selected - are drawn.
  function focusFromPick(picked, pos) {
    try {
      const lon = picked?.getProperty?.('lon'), lat = picked?.getProperty?.('lat');
      if (Number.isFinite(lon) && Number.isFinite(lat)) return [lon, lat];
      const p = viewer.scene.pickPosition(pos);
      if (!p) return null;
      const c = Cesium.Cartographic.fromCartesian(p);
      return [Cesium.Math.toDegrees(c.longitude), Cesium.Math.toDegrees(c.latitude)];
    } catch { return null; }
  }
  function refreshProbeFocus() {
    if (h3.probes?.show && state.probeFocus !== false && H3?.probes?.focus_lonlat) { h3Style(); viewer.scene.requestRender(); }
  }
  viewer.camera.moveEnd.addEventListener(() => { if (!state.selected) refreshProbeFocus(); });
  function renderAll() { renderControls(); renderInfo(); renderScenario(); renderMapCtl(); }
  function setLang(l) {
    if (!I18N[l]) return;
    lang = l;
    try {   // keep the language in the address, so a shared link opens in the same language
      document.documentElement.lang = l;
      const u = new URL(window.location.href);
      if (u.searchParams.has('lang') || opts.syncUrl) { u.searchParams.set('lang', l); window.history.replaceState(null, '', u); }
    } catch { /* not in a browser page */ }
    renderAll();
  }
  function setYear(year) {
    const i = (state.summary?.heat_scenario?.years ?? []).findIndex((v) => v.year === year);
    if (i >= 0) { state.yearIdx = i; renderScenario(); }
  }
  // small screens: start with the timeline folded so the model stays visible
  try { if (container.clientWidth <= 760) state.dockOpen = false; } catch { /* no layout */ }
  renderAll();
  applySun();

  // terrain at start: B-Plan layers on the ground, then everything aligned to the terrain heights
  if (state.terrain !== 'ellipsoid') {
    await loadPlanLayers(true);
    try { await alignToTerrain(); } catch (e) { state.terrainError = String(e.message || e); }
    applyStyle(); renderAll();
  }
  // --- camera
  const target = envelopes || buildings || lod2;
  const dv = L2?.default_view;
  let goHome = async () => {};
  if (dv && lod2) {
    const flyHome = async (duration) => viewer.camera.flyToBoundingSphere(
      new Cesium.BoundingSphere(Cesium.Cartesian3.fromDegrees(dv.lon, dv.lat, await groundAt(dv.lon, dv.lat)), 50),
      { offset: new Cesium.HeadingPitchRange(Cesium.Math.toRadians(dv.heading_deg), Cesium.Math.toRadians(dv.pitch_deg), dv.range_m), duration });
    flyHomeFn = flyHome;
    goHome = (d = 1.0) => { if (state.under) setUnderground(false); return flyHome(d); };
    if (!shareCam()) flyHome(0);
  } else if (target) {
    const r = target.boundingSphere.radius;
    goHome = () => viewer.zoomTo(target, new Cesium.HeadingPitchRange(0.3, -0.6, r * 2.6));
    if (!shareCam()) await goHome();
  }
  // a shared link (?cam=…) restores its view on top of the home view
  await applyShareParams();
  loader.classList.add('hide');
  setTimeout(() => loader.remove(), 500);
  let seenTour = false;
  try { seenTour = localStorage.getItem('x3d-tour-v2') === '1'; } catch { /* storage unavailable */ }
  if (opts.tour && !seenTour) setTimeout(() => startTour(0), 700);

  return {
    viewer, setLang, setYear, setColorBy, openTool, closeTool, goAddress, shareUrl, composeImage, searchFind, loadSearch, toolState: () => TOOL, setTerrain, setSun, setHeatYear, setUnderground, flyUnder,
    get envelopes() { return envelopes; }, get buildings() { return buildings; },
    get lod2() { return lod2; }, get heat3d() { return h3; }, get zones() { return zonesDs; }, lod2Summary: L2, heat3dSummary: H3, state,
    destroy() { handler.destroy(); viewer.destroy(); container.replaceChildren(); container.classList.remove('x3d-root'); },
  };
}
