"""Compliance gate for PII fields in an enrichment record.

Contact name, title and email are PERSONAL DATA. We keep them only when they
come from a verified provider (Apollo, method == APOLLO_VERIFIED) and we stamp a
recorded lawful basis. A grounded/LLM-sourced contact is WITHHELD — we never
store LLM-invented or merely-cited personal data. Non-PII firmographics are left
untouched. Pure; no network/DB.
"""
from __future__ import annotations

from .. import config
from . import schema

# Documented B2B legitimate-interest basis; applied to Apollo-verified contacts.
LAWFUL_BASIS = "LEGITIMATE_INTEREST_B2B"
PII_POLICY = "contacts_verified_provider_only"


def apply(record: dict, *, lawful_basis: str = LAWFUL_BASIS) -> dict:
    """Enforce the PII policy in place and return the record."""
    fields = record.get("fields", {})
    for name in config.ENRICHMENT_CONTACT_FIELDS:
        current = fields.get(name) or schema.withheld()
        if current.get("value") is None:
            continue
        if current.get("method") == schema.METHOD_APOLLO:
            current["pii"] = True
            current["lawful_basis"] = lawful_basis
            fields[name] = current
        else:
            # PII without a verified provider -> withhold (never store it).
            fields[name] = schema.withheld("PII_REQUIRES_VERIFIED_SOURCE")
    record["pii_policy"] = PII_POLICY
    return record


def has_admissible_pii(record: dict) -> bool:
    """True if any contact field survived the gate (useful for the run log)."""
    fields = record.get("fields", {})
    return any(
        (fields.get(name) or {}).get("value") is not None and (fields.get(name) or {}).get("pii")
        for name in config.ENRICHMENT_CONTACT_FIELDS
    )
