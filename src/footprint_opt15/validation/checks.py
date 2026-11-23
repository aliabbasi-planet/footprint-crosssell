"""Per-place validation: brand match, geo, country, operational status, location
kind -> a landing-ready row with explainable dq_flags. Pure (no network)."""
from __future__ import annotations

import json

from .. import config
from ..resolution import normalize
from ..resolution.matcher import BrandMatcher

_AIRPORT_HINTS = ("airport", "aeroport", "terminal", "duty free", "duty-free")
_CONCESSION_HINTS = ("mall", "shopping", "department store", "concession", "station", "service area")


def _display_name(place: dict) -> str:
    name = place.get("displayName")
    if isinstance(name, dict):
        return name.get("text") or ""
    return name or ""


def _component(place: dict, wanted_type: str) -> str | None:
    for comp in place.get("addressComponents") or []:
        if wanted_type in (comp.get("types") or []):
            return comp.get("longText") or comp.get("shortText")
    return None


def resolve_country(place: dict) -> str:
    return normalize.normalize_country(_component(place, "country") or "")


def resolve_city(place: dict) -> str | None:
    for level in ("locality", "postal_town", "administrative_area_level_2"):
        value = _component(place, level)
        if value:
            return value
    return None


def classify_location(name: str, place_types) -> str:
    hay = (normalize.strip_accents(name).lower() + " " + " ".join(place_types or [])).lower()
    if any(h in hay for h in _AIRPORT_HINTS):
        return "airport"
    if any(h in hay for h in _CONCESSION_HINTS):
        return "concession"
    return "own_store"


def validate_place(place: dict, job: dict, matcher: BrandMatcher) -> dict:
    """Return a LANDING_EXT_PLACES-ready row (minus discovery_run_id)."""
    merchant = job["merchant"]
    requested_country = normalize.normalize_country(job.get("country") or "")
    name = _display_name(place)
    types = place.get("types") or []
    location = place.get("location") or {}
    latitude = location.get("latitude")
    longitude = location.get("longitude")
    business_status = place.get("businessStatus")
    resolved_country = resolve_country(place)

    match = matcher.match(name, merchant, job.get("country"))
    resolved = match.method != "no_match"

    flags: list[str] = []
    if not resolved:
        flags.append("MATCH_UNRESOLVED")
    if match.score < config.BRAND_MATCH_MIN and match.method != "operator_map":
        flags.append("BRAND_MATCH_LOW")
    if resolved_country and requested_country and resolved_country != requested_country:
        flags.append("COUNTRY_MISMATCH")
    if latitude is None or longitude is None:
        flags.append("NO_GEO")
    if business_status and business_status != "OPERATIONAL":
        flags.append("NOT_OPERATIONAL")

    return {
        "requested_merchant": merchant,
        "requested_country": requested_country,
        "search_area": job.get("search_area"),
        "place_id": place.get("id"),
        "matched_name": name,
        "brand_match_score": round(match.score, 4),
        "brand_match_method": match.method,
        "merchant_id": merchant if resolved else None,
        "formatted_address": place.get("formattedAddress"),
        "resolved_country": resolved_country or None,
        "resolved_city": resolve_city(place),
        "latitude": latitude,
        "longitude": longitude,
        "location_kind": classify_location(name, types),
        "business_status": business_status,
        "place_types": ", ".join(types) if types else None,
        "website": place.get("websiteUri"),
        "source_url": place.get("googleMapsUri"),
        "review_state": "UNREVIEWED",
        "qualifies_for_sizing": False,
        "dq_flags": "|".join(flags) if flags else None,
        "raw_payload": json.dumps(place, ensure_ascii=False),
    }


def is_countable(row: dict) -> bool:
    """A row we may show as a candidate location (still NON-sizing)."""
    flags = set((row.get("dq_flags") or "").split("|")) if row.get("dq_flags") else set()
    blocking = {"MATCH_UNRESOLVED", "COUNTRY_MISMATCH", "NO_GEO", "NOT_OPERATIONAL"}
    return (
        row.get("merchant_id") is not None
        and not (flags & blocking)
        and row.get("location_kind") in ("own_store", "concession")
    )
