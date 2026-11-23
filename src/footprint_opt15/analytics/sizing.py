"""Scientific market sizing: TAM / SAM / SOM as RANGES, gate-bounded.

Pure-Python mirror of mart_market_sizing_opt15 so the arithmetic is unit-
testable and auditable. Principles (commercial-analytics best practice):

  * TAM / SAM / SOM are an explicit funnel, not one undifferentiated "market".
  * Every output is a low/base/high RANGE, never a false-precision point.
  * Nothing is invented: a missing input returns None (WITHHELD), never 0 or a
    guessed value.
  * Google Places is a LOWER BOUND (presence), never a denominator.
  * Internal counts are payment points (UIDs); external counts are physical
    sites. Penetration is therefore never an exact share — it is reported raw
    with an OVER_UNITY/grain flag, and a grain bridge (points-per-site) is the
    only route to a site-comparable figure.

The authoritative qualification discipline lives in the footprint_v2 readiness
gates; this module computes the numbers, the gates decide whether they may be
labelled QUALIFIED or stay ILLUSTRATIVE.
"""
from __future__ import annotations

from .. import config


# --- ARPU band --------------------------------------------------------------
def _percentile(sorted_vals, p):
    """Linear-interpolated percentile (matches numpy 'linear'/Snowflake
    PERCENTILE_CONT). sorted_vals must be pre-sorted and non-empty."""
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    idx = p * (len(sorted_vals) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo))


def arpu_band(revenues_per_unit):
    """Robust ARPU band (P25/median/P75) from observed revenue-per-UID values.

    None (WITHHELD) if there are no observations — we never assume a per-store
    value. The band, not a mean, because revenue per point is skewed.
    """
    vals = sorted(v for v in (revenues_per_unit or []) if v is not None)
    if not vals:
        return None
    low_p, base_p, high_p = config.ARPU_PERCENTILES
    return {
        "arpu_low_eur": round(_percentile(vals, low_p), 2),
        "arpu_base_eur": round(_percentile(vals, base_p), 2),
        "arpu_high_eur": round(_percentile(vals, high_p), 2),
        "n_observations": len(vals),
        "basis": config.ARPU_BASIS,
    }


# --- TAM / SAM / SOM (unit funnel) ------------------------------------------
def tam_units(brand_total_sites):
    """TAM = admissible brand-published total physical sites. None if absent."""
    if brand_total_sites is None or brand_total_sites < 0:
        return None
    return brand_total_sites


def sam_units(serviceable_country_units):
    """SAM = sum of external units in SERVICEABLE-NOW countries (already filtered
    to product-eligible x WAP-proven-serviceable). None if none provided."""
    vals = [u for u in (serviceable_country_units or []) if u is not None and u >= 0]
    if not vals:
        return None
    return sum(vals)


def is_serviceable_now(*, wap_serves_country, vertical_has_eligible_product):
    """Evidence-based serviceability: WAP has proven it can operate in the
    country AND the product is eligible for the vertical. No invented list."""
    return bool(wap_serves_country) and bool(vertical_has_eligible_product)


def som_units(gap_units, capture_band):
    """SOM = obtainable whitespace = gap x capture band (low/base/high).

    capture_band: dict with low/mid/high (config.CAPTURE_BANDS). None if either
    input missing. SOM is ILLUSTRATIVE until the ASSUMPTION_APPROVAL gate PASSes.
    """
    if gap_units is None or gap_units < 0 or not capture_band:
        return None
    return {
        "som_low_units": round(gap_units * capture_band["low"], 1),
        "som_base_units": round(gap_units * capture_band["mid"], 1),
        "som_high_units": round(gap_units * capture_band["high"], 1),
    }


def value_range(units, band):
    """Monetise a unit COUNT with an ARPU band -> value low/base/high.
    None (WITHHELD) if either is missing — never a fabricated euro figure."""
    if units is None or units < 0 or not band:
        return None
    return {
        "value_low_eur": round(units * band["arpu_low_eur"]),
        "value_base_eur": round(units * band["arpu_base_eur"]),
        "value_high_eur": round(units * band["arpu_high_eur"]),
        "currency_status": config.CURRENCY_STATUS,
    }


def som_value_range(som, band):
    """SOM value: both unit and ARPU bands vary, combined conservatively
    (low x low, base x base, high x high). None if either missing."""
    if not som or not band:
        return None
    return {
        "som_value_low_eur": round(som["som_low_units"] * band["arpu_low_eur"]),
        "som_value_base_eur": round(som["som_base_units"] * band["arpu_base_eur"]),
        "som_value_high_eur": round(som["som_high_units"] * band["arpu_high_eur"]),
        "currency_status": config.CURRENCY_STATUS,
    }


# --- Penetration / gap (grain-honest) ---------------------------------------
def penetration(internal_points, external_total):
    """Raw penetration = internal/external. Does NOT silently clamp: a ratio > 1
    is surfaced as OVER_UNITY (grain mismatch or understated external), not
    hidden. Returns (value, flag); (None, reason) when no total."""
    if external_total is None or external_total <= 0 or internal_points is None:
        return None, "WITHHELD_NO_TOTAL"
    raw = round(internal_points / external_total, 4)
    return raw, ("OVER_UNITY_GRAIN_OR_SOURCE" if raw > 1.0 else "OK")


def footprint_gap(external_total, internal_points):
    """Unserved units = max(external - internal, 0). None if no total. Carries
    the grain caveat implicitly (points vs sites) — see grain_bridge."""
    if external_total is None:
        return None
    return max(external_total - (internal_points or 0), 0)


# --- Grain bridge (payment points <-> physical sites) -----------------------
def grain_bridge(internal_points, places_sites):
    """Empirical payment-points-per-site from overlapping internal UIDs and
    deduped Places sites (same merchant x country). None (WITHHELD) if sites are
    missing or too few to be stable. Flags implausible ratios for review.

    This is a CANDIDATE estimator — it never auto-qualifies PHYSICAL_SITE_GRAIN.
    """
    if internal_points is None or places_sites is None:
        return None
    if places_sites < config.GRAIN_BRIDGE_MIN_SITES:
        return None
    ratio = round(internal_points / places_sites, 3)
    lo, hi = config.GRAIN_BRIDGE_PLAUSIBLE_RANGE
    return {
        "points_per_site": ratio,
        "flag": "OK" if lo <= ratio <= hi else "IMPLAUSIBLE_REVIEW",
        "basis": config.GRAIN_BRIDGE_BASIS,
    }


# --- Triangulation / reconciliation -----------------------------------------
def triangulate(country_units_sum, brand_total_units):
    """Bottom-up (sum of country units) vs top-down (brand total). Reports the
    coverage ratio and a status. None if either side is missing."""
    if country_units_sum is None or brand_total_units is None or brand_total_units <= 0:
        return None
    ratio = round(country_units_sum / brand_total_units, 4)
    if ratio > 1.05:
        status = "BOTTOM_UP_EXCEEDS_TOTAL_REVIEW"
    elif ratio >= 0.80:
        status = "RECONCILED"
    elif ratio >= 0.40:
        status = "PARTIAL_COUNTRY_COVERAGE"
    else:
        status = "SPARSE_COUNTRY_COVERAGE"
    return {"coverage_ratio": ratio, "status": status}


def reconcile_places(places_found, option_a_total):
    """Google Places is a LOWER BOUND. places <= total is expected incompleteness
    (a discovery-coverage signal); only places > total meaningfully challenges
    Option A or flags false positives. None if either side missing."""
    if places_found is None or option_a_total is None or option_a_total <= 0:
        return None
    ratio = round(places_found / option_a_total, 4)
    status = "PLACES_EXCEEDS_OPTION_A_REVIEW" if ratio > 1.10 else "PLACES_LOWER_BOUND_OK"
    return {"coverage_ratio": ratio, "status": status}


# --- Qualification (reuses the readiness-gate verdict) ----------------------
def qualification(mandatory_gates_not_passed):
    """Map the count of mandatory readiness gates not PASSed to a sizing verdict.

    QUALIFIED only when every mandatory gate PASSes; otherwise the value stays
    ILLUSTRATIVE (shown as a range, never presented as a defensible number).
    """
    if mandatory_gates_not_passed is None:
        return "UNKNOWN"
    return "QUALIFIED" if mandatory_gates_not_passed == 0 else "WITHHELD"
