"""Mid-market cross-sell analytics: OUR OWN transparent fit/propensity.

Deliberately NOT a black box and NOT the lead-gen team's ICP output. cross_sell_fit is
a glass-box weighted PRIORITY score (0-100), built only from components we have evidence
for and renormalised over those present, so a missing input lowers CONFIDENCE rather than
inventing a value. It is a priority tier, never a modelled probability.

Expected deal value is WITHHELD unless we have product-level revenue; until then mid-market
opportunities are ranked by fit, not by a fabricated euro figure.
"""
from __future__ import annotations

import math

from .. import config


def _footprint_scale(sites) -> float | None:
    """Log-scaled site count in [0,1]; None if unknown (component withheld)."""
    if sites is None or sites < 0:
        return None
    pivot = math.log10(config.FIT_SCALE_PIVOT_SITES + 1)
    return round(min(math.log10(sites + 1) / pivot, 1.0), 4)


def _vertical_relevance(vertical) -> float | None:
    if not vertical:
        return None
    return config.VERTICAL_RELEVANCE.get(vertical.strip(), None)


def _relationship_warmth(relationship_strength) -> float | None:
    if not relationship_strength:
        return None
    return config.RELATIONSHIP_WARMTH.get(relationship_strength.strip().upper())


def fit_components(
    *,
    vertical=None,
    sites=None,
    relationship_strength=None,
    product_whitespace_ratio=None,
) -> dict:
    """Resolve the four fit components to 0..1 or None (None = no evidence -> withheld).

    footprint_scale is credited ONLY once the vertical (the key fit signal) is
    known. Otherwise a large but unclassified brand would rank on sheer size
    alone — scale masquerading as fit. With vertical unknown, scale is withheld
    and the score stays provisional / low-confidence.
    """
    vr = _vertical_relevance(vertical)
    fs = _footprint_scale(sites) if vr is not None else None
    return {
        "product_whitespace": product_whitespace_ratio,
        "vertical_relevance": vr,
        "footprint_scale": fs,
        "relationship_warmth": _relationship_warmth(relationship_strength),
    }


def _confidence(components: dict) -> str:
    """HIGH only once product whitespace is known AND >=3 signals; MED once we have a
    vertical (the key fit signal); else LOW. Mirrors the SQL ledger's fit_conf."""
    present = {k for k, v in components.items() if v is not None}
    if "product_whitespace" in present and len(present) >= 3:
        return "HIGH"
    if "vertical_relevance" in present:
        return "MED"
    return "LOW"


def cross_sell_fit(components: dict) -> dict:
    """Weighted score renormalised over PRESENT components. Returns score (0..100 or
    None if no component present), the components used, weight covered, confidence."""
    weights = config.MIDMARKET_FIT_WEIGHTS
    num = 0.0
    denom = 0.0
    used = []
    for name, value in components.items():
        if value is None:
            continue
        weight = weights.get(name, 0.0)
        num += weight * value
        denom += weight
        used.append(name)
    score = None if denom == 0 else round(100 * num / denom, 1)
    return {
        "cross_sell_fit": score,
        "components_used": sorted(used),
        "weight_covered": round(denom, 2),
        "confidence_tier": _confidence(components),
        "provisional": components.get("vertical_relevance") is None,
        "label": config.MIDMARKET_FIT_LABEL,
    }


def expected_deal_value(whitespace_products, sites, product_arpu_eur):
    """Mid-market / product cross-sell value = whitespace families x sites x per-product
    ARPU. None (WITHHELD) if any input is missing - we never fabricate per-product revenue."""
    if whitespace_products is None or sites is None or product_arpu_eur is None:
        return None
    return round(whitespace_products * sites * product_arpu_eur, 2)
