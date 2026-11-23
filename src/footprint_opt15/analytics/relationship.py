"""The 8 relationship scenarios -> a relationship_strength label that drives the
capture band. Deterministic and explainable."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RelationshipSignals:
    served_same_brand_same_country: bool = False   # brand already served in this country
    served_same_brand_other_country: bool = False  # brand served, but elsewhere
    operator_is_planet_client: bool = False        # operator/franchisee runs this, is a client
    same_parent_other_brand: bool = False          # same parent/group, different brand served
    same_franchisee_other_site: bool = False       # same franchisee, additional site/brand
    product_gap_only: bool = False                 # served here already; only a product is missing
    any_relationship: bool = False                 # any identifiable relationship at all


# scenario code -> (human label, relationship_strength)
SCENARIOS = {
    "S1_SAME_BRAND_NEW_STORE": ("Same brand, new store", "SAME_BRAND"),
    "S2_SAME_BRAND_NEW_COUNTRY": ("Same brand, new country", "SAME_BRAND"),
    "S3_SAME_OPERATOR_SAME_BRAND": ("Same operator, same brand", "SAME_OPERATOR"),
    "S4_SAME_OPERATOR_DIFF_BRAND": ("Same operator, different brand", "SAME_OPERATOR"),
    "S5_SAME_PARENT_DIFF_BRAND": ("Same parent/group, different brand", "SAME_PARENT"),
    "S6_SAME_FRANCHISEE_ADDITIONAL": ("Same franchisee, additional site/brand", "SAME_FRANCHISEE"),
    "S7_PLANET_BRAND_PRODUCT_GAP": ("Existing Planet brand, additional product", "PLANET_BRAND_PRODUCT_GAP"),
    "S8_NET_NEW": ("No identifiable existing relationship", "NET_NEW"),
}


def classify(signals: RelationshipSignals) -> tuple[str, str, str]:
    """Return (scenario_code, scenario_label, relationship_strength).

    Priority: product gap on an already-served site first, then brand depth, then
    operator / parent / franchisee warmth, else net-new.
    """
    if signals.product_gap_only:
        code = "S7_PLANET_BRAND_PRODUCT_GAP"
    elif signals.served_same_brand_same_country:
        code = "S1_SAME_BRAND_NEW_STORE"
    elif signals.served_same_brand_other_country:
        code = "S2_SAME_BRAND_NEW_COUNTRY"
    elif signals.operator_is_planet_client:
        # same operator; same brand if the brand is also served, else different brand
        code = (
            "S3_SAME_OPERATOR_SAME_BRAND"
            if (signals.served_same_brand_same_country or signals.served_same_brand_other_country)
            else "S4_SAME_OPERATOR_DIFF_BRAND"
        )
    elif signals.same_franchisee_other_site:
        code = "S6_SAME_FRANCHISEE_ADDITIONAL"
    elif signals.same_parent_other_brand:
        code = "S5_SAME_PARENT_DIFF_BRAND"
    elif not signals.any_relationship:
        code = "S8_NET_NEW"
    else:
        code = "S8_NET_NEW"
    label, strength = SCENARIOS[code]
    return code, label, strength


def opportunity_type(strength: str) -> str:
    """Map relationship strength to the three commercial classes."""
    if strength == "PLANET_BRAND_PRODUCT_GAP":
        return "PRODUCT_CROSS_SELL"
    if strength == "NET_NEW":
        return "NET_NEW_ACQUISITION"
    return "FOOTPRINT_EXPANSION"
