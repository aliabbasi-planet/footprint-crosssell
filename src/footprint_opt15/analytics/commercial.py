"""Per-opportunity commercial assembly: the recommended next action + its route, the
commercial_action_status, and a transparent priority tier. Deterministic and
explainable; mirrors the dbt mart_commercial_actions_opt15. Pure (no network/DB).
"""
from __future__ import annotations

from .. import config

# relationship_strength -> the warm route to take.
ROUTE_BY_STRENGTH = {
    "SAME_BRAND": "DIRECT_INCUMBENT_AE",
    "PLANET_BRAND_PRODUCT_GAP": "DIRECT_PRODUCT_ATTACH",
    "SAME_OPERATOR": "OPERATOR_LED_WARM",
    "SAME_PARENT": "GROUP_PORTFOLIO",
    "SAME_FRANCHISEE": "FRANCHISEE_LED_WARM",
    "NET_NEW": "NEW_LOGO_COLD",
    "UNKNOWN": "NEW_LOGO_COLD",
}


def recommended_action(
    *, opportunity_type, relationship_strength, scenario_code, brand,
    country=None, operator_name=None, top_gap_product=None, lookalike_score=None,
) -> dict:
    """The next commercial move + route. Deterministic from the classification."""
    route = ROUTE_BY_STRENGTH.get(relationship_strength, "NEW_LOGO_COLD")
    where = f" in {country}" if country else ""
    if opportunity_type == "PRODUCT_CROSS_SELL":
        action = f"Attach {top_gap_product or 'an eligible product'} to the existing {brand} relationship"
    elif opportunity_type == "NET_NEW_ACQUISITION":
        extra = f" (ICP lookalike {lookalike_score})" if lookalike_score is not None else ""
        action = f"New-logo outreach to {brand}{extra}"
    elif scenario_code == "S1_SAME_BRAND_NEW_STORE":
        action = f"Add stores to the existing {brand} estate{where}"
    elif scenario_code == "S2_SAME_BRAND_NEW_COUNTRY":
        action = f"Open {country or 'a new country'} for {brand} (new-country expansion)"
    elif scenario_code in ("S3_SAME_OPERATOR_SAME_BRAND", "S4_SAME_OPERATOR_DIFF_BRAND"):
        action = f"Warm intro via operator {operator_name or '(known operator)'} for {brand}{where}"
    elif scenario_code == "S5_SAME_PARENT_DIFF_BRAND":
        action = f"Group/portfolio play into {brand} via the parent relationship"
    elif scenario_code == "S6_SAME_FRANCHISEE_ADDITIONAL":
        action = f"Franchisee-led expansion for {brand}{where}"
    else:
        action = f"Expand the {brand} relationship{where}"
    return {"recommended_action": action, "route": route}


def commercial_action_status(*, has_open_opp=False, ev_withheld=True,
                             qualifies_for_sizing=False) -> str:
    """NEW / QUALIFIED / WITHHELD / IN_CRM. Today everything is non-sizing, so a row
    is IN_CRM (open opp), WITHHELD (no computable value) or NEW; QUALIFIED is reserved
    for when the sizing gates pass."""
    if has_open_opp:
        return "IN_CRM"
    if qualifies_for_sizing and not ev_withheld:
        return "QUALIFIED"
    if ev_withheld:
        return "WITHHELD"
    return "NEW"


def priority_score(components: dict) -> dict:
    """Glass-box 0-100 priority tier, renormalised over present components (NOT a
    probability). components: {name: 0..1 or None}."""
    weights = config.PRIORITY_WEIGHTS
    present = {k: v for k, v in (components or {}).items() if k in weights and v is not None}
    if not present:
        return {"score": None, "components_used": [], "weight_covered": 0.0}
    weight_covered = sum(weights[k] for k in present)
    score = round(100 * sum(weights[k] * present[k] for k in present) / weight_covered, 1)
    return {"score": score, "components_used": sorted(present),
            "weight_covered": round(weight_covered, 3)}
