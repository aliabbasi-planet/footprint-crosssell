"""Typed lead-gen enrichment record with per-field provenance.

Every field is a provenance-wrapped value:
    {value, source_url, as_of, confidence, method, grounded}
A field with no admissible citation is WITHHELD (value None) — never a guessed
value. This module is pure (no network, no DB) so it is fully unit-testable.
"""
from __future__ import annotations

from .. import config

# How a field's value was obtained (recorded on every field for audit).
METHOD_GROUNDED = "GEMINI_GROUNDED"   # Gemini + Google Search, backed by a citation
METHOD_APOLLO = "APOLLO_VERIFIED"     # verified-contact provider (PII-admissible)
METHOD_WITHHELD = "WITHHELD"          # no admissible source -> no value

# Firmographics (non-PII) + contacts (PII) = the full field set per brand.
ALL_FIELDS = list(config.ENRICHMENT_FIRMOGRAPHIC_FIELDS) + list(config.ENRICHMENT_CONTACT_FIELDS)


def field(
    value=None,
    *,
    source_url: str | None = None,
    as_of: str | None = None,
    confidence: float | None = None,
    method: str = METHOD_WITHHELD,
    grounded: bool = False,
) -> dict:
    """One provenance-wrapped field. An empty value is forced to WITHHELD so a
    blank can never masquerade as a sourced fact."""
    if value is None or value == "" or value == []:
        return {
            "value": None, "source_url": None, "as_of": as_of,
            "confidence": None, "method": METHOD_WITHHELD, "grounded": False,
        }
    return {
        "value": value, "source_url": source_url, "as_of": as_of,
        "confidence": confidence, "method": method, "grounded": bool(grounded),
    }


def withheld(reason: str | None = None) -> dict:
    """A WITHHELD field, optionally carrying why it was withheld."""
    out = field()
    if reason:
        out["withheld_reason"] = reason
    return out


def empty_record(brand: str, brand_key: str) -> dict:
    """Fully-WITHHELD skeleton: every field present, no values asserted."""
    return {
        "brand": brand,
        "brand_key": brand_key,
        "fields": {name: withheld("NO_SOURCE_YET") for name in ALL_FIELDS},
    }


def is_grounded(field_dict: dict) -> bool:
    """A field counts as grounded only if it has a value AND a source_url."""
    return bool(field_dict) and field_dict.get("value") is not None and bool(field_dict.get("source_url"))


def coverage(record: dict) -> dict:
    """Grounded vs withheld counts — feeds the run log and the eval harness."""
    fields = record.get("fields", {})
    grounded = sum(1 for f in fields.values() if is_grounded(f))
    total = len(fields)
    return {
        "fields_total": total,
        "fields_grounded": grounded,
        "fields_withheld": total - grounded,
    }
