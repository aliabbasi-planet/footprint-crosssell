"""Segmentation / routing: decide whether a population brand is analysed on the
ENTERPRISE FOOTPRINT track (market-sizing) or the MID-MARKET track (fit/propensity).

This is the anti-conflation gate. Footprint penetration/SAM are only ever computed
for a brand that genuinely HAS a footprint to penetrate (a sizing-grade external
total or multi-country evidence); everything else is routed to mid-market, where the
primary signal is a transparent cross-sell fit score, not a share-of-footprint.

Routing is HYBRID (user-chosen): Enterprise=Y AND footprint-qualifying -> footprint;
otherwise mid-market. Pure + deterministic + explainable.
"""
from __future__ import annotations

ENTERPRISE_FOOTPRINT = "ENTERPRISE_FOOTPRINT"
MID_MARKET = "MID_MARKET"


def footprint_qualifying(
    *,
    option_a_sizing_total=None,
    option_a_countries=None,
    internal_served_countries=None,
) -> bool:
    """True if the brand has a real footprint to size: a sizing-grade Option-A brand
    total, OR multi-country presence (external or internal). No total and single-country
    -> not a footprint-sizing object (goes to mid-market). Never guesses."""
    if option_a_sizing_total is not None and option_a_sizing_total > 0:
        return True
    for countries in (option_a_countries, internal_served_countries):
        if countries is not None and countries >= 2:
            return True
    return False


def route(enterprise_flag, qualifying: bool) -> str:
    """Hybrid: Enterprise=Y AND footprint-qualifying -> ENTERPRISE_FOOTPRINT, else MID_MARKET."""
    is_enterprise = str(enterprise_flag or "").strip().upper() == "Y"
    return ENTERPRISE_FOOTPRINT if (is_enterprise and qualifying) else MID_MARKET


def route_brand(
    *,
    enterprise_flag,
    option_a_sizing_total=None,
    option_a_countries=None,
    internal_served_countries=None,
) -> tuple[str, bool]:
    """Convenience: (primary_track, footprint_qualifying)."""
    qualifying = footprint_qualifying(
        option_a_sizing_total=option_a_sizing_total,
        option_a_countries=option_a_countries,
        internal_served_countries=internal_served_countries,
    )
    return route(enterprise_flag, qualifying), qualifying
