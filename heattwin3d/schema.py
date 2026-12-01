"""The "Auditable 3D Tiles" metadata profile (EXT_structural_metadata schema).

Single source of truth: :data:`SCHEMA` is embedded in every GLB and written
to ``schema/xplan_zone.schema.json`` (``python3 -m heattwin3d schema``).

Profile rule: every feature class carries the four audit properties
``source``, ``legal_ref`` (zones), ``confidence`` and ``data_gap`` so a
viewer can always answer "Why this classification?".
"""

from __future__ import annotations

from . import __version__

_AUDIT_ZONE = {
    "source": {"type": "STRING", "required": True,
               "description": "Provenance: source file name + '#' + gml:id of the XPlanGML object."},
    "legal_ref": {"type": "STRING", "required": True,
                  "description": "Legal basis of the derived values (e.g. 'BauGB §9 Abs.1 Nr.1; BauNVO §16-§20')."},
    "confidence": {"type": "ENUM", "enumType": "Confidence", "required": True,
                   "description": "high: GRZ, GFZ and Z/height all explicitly present; medium: one defaulted; "
                                  "low: two or more defaulted or Gebietsart unknown."},
    # Not 'required' so that an all-empty column can be omitted from a property table
    # (a zero-length bufferView is invalid glTF); noData/default make it read back as "".
    "data_gap": {"type": "STRING", "required": False, "noData": "", "default": "",
                 "description": "Semicolon-separated list of missing/defaulted attributes; empty string if none."},
}


def _f64(desc, required=True):
    return {"type": "SCALAR", "componentType": "FLOAT64", "required": required, "description": desc}


SCHEMA = {
    "id": "heattwin3d_auditable",
    "name": "HeatTwin3D Auditable 3D Tiles profile",
    "description": "Regulatory envelopes derived from XPlanGML Bebauungspläne and existing buildings, "
                   "with per-feature provenance. Units: metres, square metres, cubic metres.",
    "version": __version__,
    "enums": {
        "Confidence": {
            "valueType": "UINT8",
            "values": [
                {"name": "high", "value": 0},
                {"name": "medium", "value": 1},
                {"name": "low", "value": 2},
            ],
        },
        "HeightCheck": {
            "description": "Existing building height vs. the min/max zone height limits of the plan it lies in.",
            "valueType": "UINT8",
            "values": [
                {"name": "within_all_zone_limits", "value": 0},
                {"name": "exceeds_all_zone_limits", "value": 1},
                {"name": "depends_on_zone", "value": 2},
                {"name": "no_limit_known", "value": 3},
                {"name": "outside_plans", "value": 4},
            ],
        },
    },
    "classes": {
        "XPlanZone": {
            "name": "XPlan zone envelope",
            "description": "One BP_BaugebietsTeilFlaeche extruded to its maximum permitted height.",
            "properties": {
                "plan_id": {"type": "STRING", "required": True, "description": "gml:id of the BP_Plan."},
                "zone_id": {"type": "STRING", "required": True,
                            "description": "gml:id of the BP_BaugebietsTeilFlaeche."},
                "gebiet_art": {"type": "STRING", "required": True,
                               "description": "Art der baulichen Nutzung, e.g. 'WA (Allgemeines Wohngebiet)'."},
                "grz": _f64("Grundflächenzahl used (BauNVO §19); may be defaulted, see data_gap."),
                "gfz": _f64("Geschossflächenzahl used (BauNVO §20); may be defaulted, see data_gap."),
                "z_max": {"type": "SCALAR", "componentType": "INT32", "required": False, "noData": -1,
                          "description": "Maximum number of full storeys (Vollgeschosse) used; -1 = none."},
                "height_max_m": _f64("Envelope height in m above ground: min(Hmax, Z x storey height)."),
                "area_m2": _f64("Zone area in m² (proxy for the Grundstücksfläche)."),
                "footprint_area_m2": _f64("Area of the extruded footprint (zone clipped by Baugrenze) in m²."),
                "buildable_area_m2": _f64("Permitted ground coverage: min(GRZ x area, footprint area) in m²."),
                "gfa_allowed_m2": _f64("Permitted floor area: GFZ x area in m²."),
                "envelope_volume_m3": _f64("Footprint area x height_max_m in m³."),
                "existing_volume_m3": _f64("Volume of existing buildings inside the zone in m³."),
                "existing_floor_area_m2": _f64("Estimated existing floor area: footprint x round(h/storey) in m²."),
                "headroom_m3": _f64("max(0, envelope_volume_m3 - existing_volume_m3)."),
                "headroom_gfa_m2": _f64("max(0, gfa_allowed_m2 - existing_floor_area_m2)."),
                **_AUDIT_ZONE,
            },
        },
        "ExistingBuilding": {
            "name": "Existing building",
            "description": "Existing building footprint extruded to its height (LoD1 block from LoD2-like input).",
            "properties": {
                "building_id": {"type": "STRING", "required": True, "description": "Building identifier."},
                "height_m": _f64("Building height in m used for extrusion."),
                "footprint_area_m2": _f64("Footprint area in m²."),
                "source": _AUDIT_ZONE["source"] | {"description": "Source file + '#' + building id."},
                "confidence": _AUDIT_ZONE["confidence"] | {
                    "description": "high: height_m present in source; low: default height used."},
                "data_gap": _AUDIT_ZONE["data_gap"],
            },
        },
        "PilotPlanEnvelope": {
            "name": "B-Plan pilot envelope (plan outline only)",
            "description": "One Bebauungsplan from a pilot extract WITHOUT zone polygons: the plan outline extruded "
                           "to the highest zone height limit. Not legally binding (Hinweis).",
            "properties": {
                "plan_name": {"type": "STRING", "required": True, "description": "Plan name."},
                "plan_idx": {"type": "SCALAR", "componentType": "INT32", "required": True,
                             "description": "Index of the plan in the source service."},
                "valid_from": {"type": "STRING", "required": True, "description": "validFrom as given (may be uncertain)."},
                "art": {"type": "STRING", "required": True, "description": "Art der baulichen Nutzung (text)."},
                "legal_status": {"type": "STRING", "required": True,
                                 "description": "Status label of the source, e.g. 'nicht rechtsverbindlich - Hinweis'."},
                "zones_json": {"type": "STRING", "required": True,
                               "description": "Compact JSON of the extracted zone attributes (zonen)."},
                "zone_limits_json": {"type": "STRING", "required": True,
                                     "description": "Compact JSON: per zone the derived height limit and its basis."},
                "zone_count": {"type": "SCALAR", "componentType": "INT32", "required": True,
                               "description": "Number of zones listed for the plan."},
                "height_limit_min_m": {"type": "SCALAR", "componentType": "FLOAT64", "required": False,
                                       "noData": -1.0, "description": "Lowest zone height limit in m; -1 = none."},
                "height_limit_max_m": {"type": "SCALAR", "componentType": "FLOAT64", "required": False,
                                       "noData": -1.0, "description": "Highest zone height limit in m; -1 = none."},
                "envelope_height_m": {"type": "SCALAR", "componentType": "FLOAT64", "required": False, "noData": -1.0,
                                      "description": "Extrusion height (= height_limit_max_m); -1 = no limit known "
                                                     "(geometry is a flat display slab)."},
                "grz_values": {"type": "STRING", "required": True, "description": "Distinct GRZ values of the zones."},
                "gfz_values": {"type": "STRING", "required": True, "description": "Distinct GFZ values of the zones."},
                "pv_rule": {"type": "STRING", "required": True, "description": "Legal context: PV/solar provisions (text)."},
                "heat_pump_rule": {"type": "STRING", "required": True,
                                   "description": "Legal context: heat-pump provisions (text)."},
                "geothermal_rule": {"type": "STRING", "required": True,
                                    "description": "Legal context: geothermal / water protection (text)."},
                "area_m2": _f64("Area of the plan outline in m²."),
                "n_buildings": {"type": "SCALAR", "componentType": "INT32", "required": True,
                                "description": "Existing buildings inside the outline."},
                "n_within": {"type": "SCALAR", "componentType": "INT32", "required": True,
                             "description": "... of which height <= lowest zone limit."},
                "n_depends_on_zone": {"type": "SCALAR", "componentType": "INT32", "required": True,
                                      "description": "... of which height between lowest and highest zone limit."},
                "n_exceeds": {"type": "SCALAR", "componentType": "INT32", "required": True,
                              "description": "... of which height > highest zone limit."},
                "heat_demand_cal_mwh_a": _f64("Calibrated heat demand of the buildings inside, MWh/a."),
                **_AUDIT_ZONE,
            },
        },
        "PilotBuilding": {
            "name": "Existing building (pilot)",
            "description": "Existing building with LoD2-derived height and calibrated heat demand, checked against "
                           "the plan's zone height limits.",
            "properties": {
                "building_id": {"type": "STRING", "required": True, "description": "GEBID (Wärmeatlas BW) or fid."},
                "building_type": {"type": "STRING", "required": True, "description": "GEBTYP_GEM."},
                "address": {"type": "STRING", "required": True, "description": "Street, house number, Ortsteil."},
                "height_m": {"type": "SCALAR", "componentType": "FLOAT64", "required": False, "noData": -1.0,
                             "description": "LoD2-derived height in m; -1 = missing."},
                "heat_demand_cal_kwh_a": {"type": "SCALAR", "componentType": "FLOAT64", "required": False,
                                          "noData": -1.0, "description": "Calibrated heat demand kWh/a; -1 = missing."},
                "plan_name": {"type": "STRING", "required": False, "noData": "", "default": "",
                              "description": "Plan the building lies in (empty = outside)."},
                "height_check": {"type": "ENUM", "enumType": "HeightCheck", "required": True,
                                 "description": "Conservative check against the plan's min/max zone limits."},
                "source": _AUDIT_ZONE["source"] | {"description": "Source GeoPackage + fid."},
                "confidence": _AUDIT_ZONE["confidence"] | {
                    "description": "high: outside plans, clear; medium: within/exceeds all limits or near outline; "
                                   "low: depends on zone, no limit or no height."},
                "data_gap": _AUDIT_ZONE["data_gap"],
            },
        },
    },
}


# ---------------------------------------------------------------------------------------------
# LoD2 city model profile (Deliverable D1): AdV LoD2 CityGML -> 3D Tiles with heat-planning data.
# Two classes in two property tables of every LoD2 GLB:
#   table 0 LoD2Building  <- feature ID set 0 (_FEATURE_ID_0, label "building")
#   table 1 LoD2Surface   <- feature ID set 1 (_FEATURE_ID_1, label "roof_surface"): one row per
#           roof polygon plus one "wall_group" row per building for all its other rendered polygons.

def _f32(desc, nodata=None):
    p = {"type": "SCALAR", "componentType": "FLOAT32", "required": nodata is None, "description": desc}
    if nodata is not None:
        p["noData"] = nodata
    return p


def _f64n(desc):
    return {"type": "SCALAR", "componentType": "FLOAT64", "required": False, "noData": -1.0, "description": desc}


def _str(desc, required=True):
    p = {"type": "STRING", "required": required, "description": desc}
    if not required:
        p.update(noData="", default="")
    return p


LOD2_SCHEMA = {
    "id": "heattwin3d_lod2",
    "name": "HeatTwin3D LoD2 heat-planning city model",
    "description": "AdV LoD2 CityGML buildings with real roof shapes, joined to building-level heat demand and a "
                   "simple roof-face PV screening model. Every building carries source, confidence and data_gap. "
                   "Units: m, m², kWh/a, kWh/(m²·a), degrees.",
    "version": __version__,
    "enums": {
        "Confidence": SCHEMA["enums"]["Confidence"],
        "FunctionGroup": {
            "description": "Coarse group of the AdV building function code (derived from the code prefix).",
            "valueType": "UINT8",
            "values": [{"name": n, "value": i} for i, n in enumerate(
                ["residential", "mixed_use", "commercial_industrial", "supply_disposal", "agriculture",
                 "public", "ancillary", "structure", "unknown"])],
        },
        "SurfaceType": {
            "valueType": "UINT8",
            "values": [{"name": "roof", "value": 0}, {"name": "wall_group", "value": 1}],
        },
        "PvClass": {
            "description": "PV screening class of a roof face (pv_params.json): good/medium/poor = suitable with "
                           "decreasing specific yield; unsuitable = failed area, tilt or orientation criterion.",
            "valueType": "UINT8",
            "values": [{"name": n, "value": i} for i, n in enumerate(["good", "medium", "poor", "unsuitable"])],
        },
    },
    "classes": {
        "LoD2Building": {
            "name": "LoD2 building with heat-planning attributes",
            "description": "One bldg:Building (incl. its BuildingParts) of an AdV LoD2 CityGML tile.",
            "properties": {
                "building_id": _str("gml:id of the bldg:Building (e.g. DEBW_B010000BWOT)."),
                "function_code": _str("bldg:function as given (AdV: '<object type>_<code>', e.g. 31001_1010).",
                                      required=False),
                "function_label": _str("German label of function_code from the AdV code list "
                                       "BuildingFunctionTypeAdV; empty if the code is unknown.", required=False),
                "function_group": {"type": "ENUM", "enumType": "FunctionGroup", "required": True,
                                   "description": "Coarse function group for styling."},
                "roof_type": _str("bldg:roofType code(s); several codes ';'-joined if building parts differ.",
                                  required=False),
                "roof_type_label": _str("German label(s) of roof_type (AdV RoofTypeTypeAdV).", required=False),
                "measured_height_m": _f32("bldg:measuredHeight (max over parts) in m; -1 = missing.", -1.0),
                "ground_nhn_m": _f32("Lowest GroundSurface z in m above NHN (DHHN2016) as delivered."),
                "roof_area_m2": _f32("Sum of the 3D areas of all roof polygons, m²."),
                "footprint_area_m2": _f32("Sum of the GroundSurface polygon areas, m² (roof projection if no "
                                          "GroundSurface, see data_gap)."),
                "alkis_match": {"type": "BOOLEAN", "required": True,
                                "description": "true if at least one heat-data building (Wärmeatlas/ALKIS) "
                                               "was joined, by ALKIS id or spatially (see data_gap)."},
                "match_iou": _f32("Intersection over union of the LoD2 footprint with the joined heat-data "
                                  "footprints; -1 = no match.", -1.0),
                "gebid": _str("GEBID(s) of the joined Wärmeatlas building(s), ';'-joined.", required=False),
                "address": _str("Address from the heat data (street, no., Ortsteil), else from the CityGML "
                                "xAL address.", required=False),
                "gebtyp": _str("Building type of the heat data (GEBTYP_GEM, e.g. EFH/RH/MFH).", required=False),
                "baualter": _str("Construction-age class of the heat data (GEBALTER_T, e.g. 1969_1978).",
                                 required=False),
                "heat_demand_cal_kwh_a": _f64n("Calibrated heat demand (Atlas Step02b), sum over joined "
                                               "records, kWh/a; -1 = no match."),
                "heat_demand_kwh_a": _f64n("Uncalibrated model heat demand (Atlas Step02), kWh/a; -1 = no match."),
                "specific_heat_kwh_m2a": _f32("heat_demand_cal_kwh_a / heated_area_m2, kWh/(m²·a); -1 = n/a.",
                                              -1.0),
                "heated_area_m2": _f32("Reference area for specific_heat: Wärmeatlas ENERGIEF_M if > 0, else "
                                       "the Atlas floor-area estimate; -1 = n/a.", -1.0),
                "pv_suitable_roof_m2": _f32("Area of roof faces rated suitable by the PV model v1, m² "
                                            "(ASSUMPTION model, no shading)."),
                "pv_potential_kwh_a": {"type": "SCALAR", "componentType": "FLOAT64", "required": True,
                                       "description": "Sum of pv_kwh_a of the building's roof faces, kWh/a "
                                                      "(ASSUMPTION model v1, no shading)."},
                "source": _str("Provenance: LoD2 file#gml:id and licence; heat data source and record ids."),
                "confidence": {"type": "ENUM", "enumType": "Confidence", "required": True,
                               "description": "Confidence of the heat-planning attributes: high = one record joined by "
                                              "ALKIS id (externalReference) with footprint IoU >= 0.8; medium = ID "
                                              "join with lower IoU, several records aggregated, or spatial join "
                                              "with IoU >= 0.5; low = weak or no match."},
                "data_gap": _str("' | '-separated list of missing, defaulted or modelled values.", required=False),
            },
        },
        "LoD2Surface": {
            "name": "LoD2 roof face (or wall group)",
            "description": "One roof polygon of a LoD2 building with orientation and PV screening; plus one "
                           "'wall_group' row per building that addresses all its non-roof polygons.",
            "properties": {
                "building_index": {"type": "SCALAR", "componentType": "UINT32", "required": True,
                                   "description": "Row of the building in the LoD2Building table of the same GLB."},
                "building_id": _str("gml:id of the building (repeated for convenience)."),
                "surface_id": _str("gml:id of the bldg:RoofSurface the polygon belongs to.", required=False),
                "surface_type": {"type": "ENUM", "enumType": "SurfaceType", "required": True,
                                 "description": "roof = one roof polygon; wall_group = all other polygons."},
                "tilt_deg": _f32("Tilt of the roof face from horizontal, degrees; -1 for wall_group.", -1.0),
                "azimuth_deg": _f32("Compass azimuth of the face normal (0 = N, 90 = E, 180 = S); -1 for "
                                    "(almost) flat faces and wall_group.", -1.0),
                "area_m2": _f32("3D area of the face (wall_group: sum of the polygons), m²."),
                "pv_class": {"type": "ENUM", "enumType": "PvClass", "required": True,
                             "description": "PV screening class (wall_group: unsuitable)."},
                "pv_kwh_a": _f32("Annual PV yield of the face from the v1 model, kWh/a (ASSUMPTION, no shading)."),
            },
        },
    },
}
