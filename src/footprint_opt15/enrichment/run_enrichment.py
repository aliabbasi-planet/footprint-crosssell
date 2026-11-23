"""Per-seed enrichment loop + pure helpers (prompts, response schema, flatten).

Step 1 (enrich_*):   grounded retrieve per brand -> RAW row (text + citations).
Step 2 (structure_*): grounded notes -> typed record -> compliance -> LEAD row.

The pure helpers (prompt builders, response schema, to_lead_row) have no network
and are unit-tested; only the enrich_*/structure_* wrappers call the clients.
"""
from __future__ import annotations

import datetime as _dt
import json

from .. import config
from . import compliance, extract, schema

# Rough per-call cost used only for the run-log estimate (not billing-grade).
GEMINI_EST_COST_PER_CALL = 0.002


# -- pure helpers ------------------------------------------------------------
def build_firmographic_prompt(brand: str) -> str:
    fields = ", ".join(config.ENRICHMENT_FIRMOGRAPHIC_FIELDS)
    return (
        f"Using Google Search, research the company/brand \"{brand}\". "
        f"Report these facts, each with the source you used: {fields}. "
        "operating_model = whether locations are company-owned, franchised, or mixed. "
        "revenue_band and store_count_hint are approximate ranges, not precise figures. "
        "If a fact cannot be found in a reliable source, say it is unknown. "
        "Do not guess and do not state anything you cannot attribute to a source."
    )


def build_extraction_prompt(brand: str, grounded_text: str, citations: list[dict]) -> str:
    urls = [c.get("url") for c in (citations or []) if c.get("url")]
    sources = "\n".join(f"- {u}" for u in urls) or "(none)"
    fields = ", ".join(schema.ALL_FIELDS)
    return (
        f"From the research notes about \"{brand}\" below, extract these fields as JSON: "
        f"{fields}. For each field return an object {{\"value\": ..., \"source_url\": ...}}. "
        "source_url MUST be copied verbatim from the SOURCES list; if a field is not "
        "supported by one of those sources, set value to null and source_url to null. "
        "Never invent a URL and never fill a value you cannot attribute to a listed source.\n\n"
        f"SOURCES:\n{sources}\n\nNOTES:\n{grounded_text}"
    )


def gemini_response_schema() -> dict:
    """Gemini responseSchema: an object of {field: {value, source_url}} strings."""
    field_obj = {
        "type": "OBJECT",
        "properties": {"value": {"type": "STRING"}, "source_url": {"type": "STRING"}},
    }
    return {
        "type": "OBJECT",
        "properties": {name: field_obj for name in schema.ALL_FIELDS},
    }


def _today() -> str:
    return _dt.date.today().isoformat()


def to_lead_row(record: dict) -> dict:
    """Flatten a typed record to a LEAD_ENRICHMENT column dict (pure)."""
    fields = record.get("fields", {})
    cov = schema.coverage(record)
    headline = {name: (fields.get(name) or {}).get("value") for name in config.ENRICHMENT_HEADLINE_FIELDS}
    lawful_basis = None
    for name in config.ENRICHMENT_CONTACT_FIELDS:
        basis = (fields.get(name) or {}).get("lawful_basis")
        if basis:
            lawful_basis = basis
            break
    return {
        "brand": record.get("brand"),
        "brand_key": record.get("brand_key"),
        **headline,
        "fields_json": json.dumps(fields, ensure_ascii=False),
        "fields_grounded": cov["fields_grounded"],
        "fields_withheld": cov["fields_withheld"],
        "has_contact_pii": compliance.has_admissible_pii(record),
        "pii_lawful_basis": lawful_basis,
        "pii_policy": record.get("pii_policy", compliance.PII_POLICY),
    }


def _domain_from_website(website: str | None) -> str | None:
    if not website:
        return None
    host = website.split("//")[-1].split("/")[0]
    return host[4:] if host.startswith("www.") else host or None


# -- network wrappers (step 1) ----------------------------------------------
def enrich_brand(gemini, brand: str, brand_key: str) -> dict:
    prompt = build_firmographic_prompt(brand)
    result = gemini.grounded_retrieve(prompt)
    citations = result.get("citations") or []
    text = result.get("text") or ""
    flags = []
    if not text:
        flags.append("EMPTY_ANSWER")
    if not citations:
        flags.append("NO_CITATIONS")
    return {
        "brand": brand,
        "brand_key": brand_key,
        "model": result.get("model"),
        "grounding_enabled": result.get("grounding_enabled", True),
        "prompt": prompt,
        "grounded_text": text,
        "citations_json": json.dumps(citations, ensure_ascii=False),
        "citation_count": len(citations),
        "dq_flags": "|".join(flags) if flags else None,
        "raw_payload": json.dumps(result.get("raw"), ensure_ascii=False),
    }


def enrich_all(gemini, seeds) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    calls = 0
    for seed in seeds:
        brand = (seed.get("brand") or "").strip()
        brand_key = (seed.get("brand_key") or "").strip()
        if not brand or not brand_key:
            continue
        rows.append(enrich_brand(gemini, brand, brand_key))
        calls += 1
    stats = {"brands_processed": len(rows), "api_calls": calls,
             "est_cost_usd": round(calls * GEMINI_EST_COST_PER_CALL, 4)}
    return rows, stats


# -- network wrappers (step 2) ----------------------------------------------
def structure_brand(gemini, raw_row: dict, *, apollo=None) -> dict:
    brand = raw_row.get("brand") or ""
    brand_key = raw_row.get("brand_key") or ""
    text = raw_row.get("grounded_text") or ""
    try:
        citations = json.loads(raw_row.get("citations_json") or "[]")
    except json.JSONDecodeError:
        citations = []

    if not text:
        record = schema.empty_record(brand, brand_key)
    else:
        prompt = build_extraction_prompt(brand, text, citations)
        out = gemini.generate_json(prompt, response_schema=gemini_response_schema())
        record = extract.build_record(
            brand, brand_key,
            extracted_fields=out.get("data"),
            citations=citations,
            as_of=_today(),
        )

    if apollo is not None:
        website = (record["fields"].get("website") or {}).get("value")
        contacts = apollo.find_contact(
            domain=_domain_from_website(website), organization=brand,
            titles=["CEO", "Chief Financial Officer", "Head of Payments", "VP Finance"],
        )
        if contacts:
            extract.merge_contacts(record, contacts, as_of=_today())

    compliance.apply(record)
    return to_lead_row(record)


def structure_all(gemini, raw_rows, *, apollo=None) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    grounded_total = 0
    withheld_total = 0
    contacts = 0
    calls = 0
    for raw in raw_rows:
        lead = structure_brand(gemini, raw, apollo=apollo)
        rows.append(lead)
        grounded_total += lead.get("fields_grounded", 0)
        withheld_total += lead.get("fields_withheld", 0)
        contacts += 1 if lead.get("has_contact_pii") else 0
        calls += 1 if raw.get("grounded_text") else 0
    stats = {
        "brands_processed": len(rows),
        "fields_grounded_total": grounded_total,
        "fields_withheld_total": withheld_total,
        "contacts_admitted": contacts,
        "api_calls": calls,
        "est_cost_usd": round(calls * GEMINI_EST_COST_PER_CALL, 4),
    }
    return rows, stats
