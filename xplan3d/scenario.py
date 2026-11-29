"""Illustrative heat-demand scenario for the headroom floor area.

THIS IS NOT A FORECAST. It answers one transparent "what if" question:
if a fraction f(year) of the remaining permitted floor area (headroom GFA)
were built with a specific heat demand q [kWh/(m²·a)], how much additional
annual heat demand would that add?

    additional_heat_MWh_a(year) = headroom_gfa_m2 * f(year) * q / 1000

Both q and the build-out schedule f are ASSUMPTION parameters (CLI flags).
"""

from __future__ import annotations

DEFAULT_SPECIFIC_DEMAND = 40.0  # kWh/(m²·a), roughly a new-build standard incl. hot water (assumption)
DEFAULT_BUILDOUT = {2030: 0.2, 2035: 0.5, 2045: 1.0}  # cumulative build-out fraction (assumption)


def parse_buildout(text: str | None) -> dict[int, float]:
    """'2030:0.2,2035:0.5,2045:1.0' -> {2030: 0.2, ...}; validated, sorted by year."""
    if not text:
        return dict(DEFAULT_BUILDOUT)
    out: dict[int, float] = {}
    for part in text.split(","):
        y, f = part.split(":")
        f = float(f)
        if not 0.0 <= f <= 1.0:
            raise ValueError(f"build-out fraction must be within [0, 1]: {part}")
        out[int(y)] = f
    return dict(sorted(out.items()))


def heat_scenario(zone_records: list[dict], specific_demand: float = DEFAULT_SPECIFIC_DEMAND,
                  buildout: dict[int, float] | None = None) -> dict:
    buildout = buildout or dict(DEFAULT_BUILDOUT)
    years = []
    for year, frac in buildout.items():
        per_zone = {
            r["zone_id"]: round(r["headroom_gfa_m2"] * frac * specific_demand / 1000.0, 3)
            for r in zone_records
        }
        gfa = sum(r["headroom_gfa_m2"] for r in zone_records) * frac
        years.append({
            "year": year,
            "buildout_fraction": frac,
            "additional_gfa_m2": round(gfa, 1),
            "additional_heat_mwh_a": round(gfa * specific_demand / 1000.0, 2),
            "per_zone_mwh_a": per_zone,
        })
    return {
        "type": "ILLUSTRATIVE_SCENARIO",
        "disclaimer": "Illustrative what-if calculation, not a forecast and not a heat-planning result "
                      "under WPG. All parameters marked ASSUMPTION are user-configurable.",
        "formula": "additional_heat_mwh_a = headroom_gfa_m2 * buildout_fraction(year) * "
                   "specific_heat_demand_kwh_m2a / 1000",
        "parameters": {
            "specific_heat_demand_kwh_m2a": {"value": specific_demand, "ASSUMPTION": True,
                                             "unit": "kWh/(m²·a)"},
            "buildout_fraction_by_year": {"value": {str(k): v for k, v in buildout.items()},
                                          "ASSUMPTION": True, "unit": "fraction of headroom GFA (cumulative)"},
        },
        "years": years,
    }
