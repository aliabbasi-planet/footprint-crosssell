"""Capture assumption bands + expected value + the explainability block.

IMPORTANT: capture/win here is an ASSUMPTION band labelled ASSUMPTION_UNFIT, not a
fitted model. It is never presented as a modelled probability. Take rate and
revenue-per-store are observed (from Planet's book) and used directly elsewhere."""
from __future__ import annotations

from .. import config


def capture_band(relationship_strength: str) -> dict:
    low, mid, high = config.CAPTURE_BANDS.get(
        relationship_strength, config.CAPTURE_BANDS["UNKNOWN"]
    )
    return {
        "low": low,
        "mid": mid,
        "high": high,
        "label": config.CAPTURE_LABEL,
        "basis": config.CAPTURE_BASIS,
    }


def expected_value(sam_eur, capture_rate, price_realisation: float = 1.0):
    """EV = SAM x capture x price_realisation. None if SAM or capture is missing."""
    if sam_eur is None or capture_rate is None:
        return None
    realisation = 1.0 if price_realisation is None else price_realisation
    return round(sam_eur * capture_rate * realisation, 2)


def expected_value_range(sam_eur, relationship_strength: str, price_realisation: float = 1.0) -> dict:
    band = capture_band(relationship_strength)
    return {
        "ev_low_eur": expected_value(sam_eur, band["low"], price_realisation),
        "ev_mid_eur": expected_value(sam_eur, band["mid"], price_realisation),
        "ev_high_eur": expected_value(sam_eur, band["high"], price_realisation),
        "capture_label": band["label"],
        "capture_basis": band["basis"],
    }


def explainability_block(
    *,
    merchant: str,
    country: str,
    scenario_code: str,
    scenario_label: str,
    relationship_strength: str,
    opportunity_type: str,
    internal_served_stores,
    internal_revenue_per_store_eur,
    internal_served_countries=None,
    option_a_total,
    option_a_source_url=None,
    option_a_as_of=None,
    places_candidate_count=None,
    brand_match_method=None,
    brand_match_score=None,
    penetration=None,
    footprint_gap=None,
    sam_eur=None,
    reconcile_status=None,
) -> dict:
    """A decomposable, auditable evidence block for one opportunity row.

    Every figure either traces to a source or is explicitly WITHHELD/ASSUMPTION."""
    band = capture_band(relationship_strength)
    return {
        "subject": {"merchant": merchant, "country": country},
        "classification": {
            "scenario_code": scenario_code,
            "scenario_label": scenario_label,
            "relationship_strength": relationship_strength,
            "opportunity_type": opportunity_type,
        },
        "internal_facts": {
            "served_stores": internal_served_stores,
            "revenue_per_store_eur": internal_revenue_per_store_eur,
            "served_countries": internal_served_countries,
            "currency_status": config.CURRENCY_STATUS,
            "basis": "Observed from Planet CCL revenue (truth).",
        },
        "external_facts": {
            "option_a_total": option_a_total,
            "option_a_source_url": option_a_source_url,
            "option_a_as_of": option_a_as_of,
            "places_candidate_count": places_candidate_count,
            "places_note": "Google Places (standard API) = candidate presence, NON-sizing.",
        },
        "match": {"method": brand_match_method, "score": brand_match_score},
        "funnel": {
            "penetration": penetration,
            "footprint_gap": footprint_gap,
            "sam_eur": sam_eur,
            "withheld": sam_eur is None,
        },
        "capture_assumption": band,
        "expected_value": expected_value_range(sam_eur, relationship_strength),
        "reconciliation": {"status": reconcile_status},
    }
