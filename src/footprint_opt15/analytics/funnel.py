"""The market-sizing funnel for enterprise footprint.

Every function returns None (WITHHELD) when a required input is missing - never a
fabricated number. SAM is valued on Planet's OWN observed revenue-per-store, and
totals come only from Option A (Places is never a denominator)."""
from __future__ import annotations


def penetration(served_stores, option_a_total):
    """served / total, clamped to [0,1]. None if no authoritative total."""
    if option_a_total is None or option_a_total <= 0 or served_stores is None:
        return None
    return round(min(served_stores / option_a_total, 1.0), 4)


def footprint_gap(option_a_total, served_stores):
    """Unserved part of a KNOWN brand = max(total - served, 0). None if no total."""
    if option_a_total is None:
        return None
    served = served_stores or 0
    return max(option_a_total - served, 0)


def eligible_product_families(vertical: str, eligibility_rows) -> list[str]:
    """Product families eligible for a vertical, from product_eligibility seed rows.

    eligibility_rows: iterable of dicts with vertical, product_family, is_eligible.
    """
    out = []
    for row in eligibility_rows:
        if (row.get("vertical") or "").strip().lower() != (vertical or "").strip().lower():
            continue
        flag = row.get("is_eligible")
        is_true = flag is True or str(flag).strip().upper() in ("TRUE", "1", "YES")
        if is_true:
            out.append(row.get("product_family"))
    return [p for p in out if p]


def sam_eur(gap_units, revenue_per_store_eur):
    """Addressable value = eligible gap units x observed revenue per store.
    None if either input is missing (we do not assume a per-store value)."""
    if gap_units is None or revenue_per_store_eur is None:
        return None
    return round(gap_units * revenue_per_store_eur, 2)


def product_cross_sell_value(missing_families, served_sites, product_revenue_per_site_eur):
    """Value of adding eligible-but-missing product families across already-served sites.
    None (WITHHELD) if any input is missing - never assume product holdings or a per-
    product value. missing_families: count of eligible families the brand does NOT hold."""
    if missing_families is None or served_sites is None or product_revenue_per_site_eur is None:
        return None
    if missing_families < 0 or served_sites < 0:
        return None
    return round(missing_families * served_sites * product_revenue_per_site_eur, 2)
