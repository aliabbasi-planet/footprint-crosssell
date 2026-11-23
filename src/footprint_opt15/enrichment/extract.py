"""Pure extraction: turn a grounded Gemini answer + its structured field guesses
into a provenance-wrapped enrichment record.

Anti-hallucination rule (the whole point): a field value is kept ONLY if the
structured-extract step attributed it to a source_url that is a REAL citation
from the grounded step. A value with no admissible citation is dropped
(WITHHELD), never stored. No network, no DB — unit-testable.
"""
from __future__ import annotations

from . import schema


def _allowed_citations(citations) -> set[str]:
    """Citation URLs the grounded step actually returned (the allowlist)."""
    out: set[str] = set()
    for c in citations or []:
        url = c.get("url") if isinstance(c, dict) else c
        if url:
            out.add(url)
    return out


def build_record(
    brand: str,
    brand_key: str,
    *,
    extracted_fields: dict | None,
    citations,
    as_of: str | None,
    default_confidence: float = 0.6,
) -> dict:
    """Assemble the typed record.

    extracted_fields: {field_name: {"value": ..., "source_url": ...}} produced by
        the structured-extract step (Cortex AI_EXTRACT or a 2nd Gemini call).
    citations: list of source URLs (or {"url": ...}) from the grounded step.
    A field is kept only when its source_url is one of those citations.
    """
    allowed = _allowed_citations(citations)
    record = schema.empty_record(brand, brand_key)
    extracted = extracted_fields or {}

    for name in schema.ALL_FIELDS:
        raw = extracted.get(name) or {}
        value = raw.get("value") if isinstance(raw, dict) else raw
        source_url = raw.get("source_url") if isinstance(raw, dict) else None

        if value is None or value == "" or value == []:
            record["fields"][name] = schema.withheld("NO_VALUE")
        elif source_url and source_url in allowed:
            record["fields"][name] = schema.field(
                value,
                source_url=source_url,
                as_of=as_of,
                confidence=raw.get("confidence", default_confidence) if isinstance(raw, dict) else default_confidence,
                method=schema.METHOD_GROUNDED,
                grounded=True,
            )
        else:
            # Value present but no admissible citation -> hallucination guard.
            record["fields"][name] = schema.withheld("UNCITED_DROPPED")

    return record


def merge_contacts(record: dict, apollo_fields: dict | None, *, as_of: str | None) -> dict:
    """Overlay verified-contact (Apollo) PII onto the record. Apollo values carry
    METHOD_APOLLO so the compliance gate recognises them as admissible PII.
    Firmographics are untouched. A missing/empty Apollo value stays WITHHELD."""
    apollo = apollo_fields or {}
    for name, raw in apollo.items():
        if name not in record["fields"]:
            continue
        value = raw.get("value") if isinstance(raw, dict) else raw
        source_url = raw.get("source_url") if isinstance(raw, dict) else None
        if value in (None, "", []):
            continue
        record["fields"][name] = schema.field(
            value,
            source_url=source_url,
            as_of=as_of,
            confidence=raw.get("confidence", 0.8) if isinstance(raw, dict) else 0.8,
            method=schema.METHOD_APOLLO,
            grounded=bool(source_url),
        )
    return record
