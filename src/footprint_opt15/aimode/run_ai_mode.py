"""Per-job AI Mode discovery loop + pure helpers (questions, extraction, flatten).

Seeded per merchant x country from FOOTPRINT_DISCOVERY_JOBS. For each job we ask one
or more Google AI Mode questions and land:
  * RAW    — the answer markdown/text + the references[] citation list (audit trail).
  * SIGNAL — conservative, CITATION-GATED typed signals extracted from the answer:
             FOOTPRINT_COUNT (uncovered-market), PRODUCT_PRESENCE / PRODUCT_PROVIDER
             (eligibility-gated cross-sell), REVENUE_HINT (non-sizing).

Anti-fabrication: a signal is emitted ONLY when the answer carried >=1 citation; the
citation URL is stored as source_url and the raw answer is kept so a human (or a later
Cortex AI_EXTRACT pass) can re-verify. Nothing here qualifies for sizing. The pure
helpers (question/normalize/extract) have no network and are unit-tested; only the
discover_* wrappers call the client.
"""
from __future__ import annotations

import datetime as _dt
import json
import re

from .. import config

# Nouns that mark a countable physical presence; integers next to one are a candidate
# site count. Ordered longest-first so multi-word nouns match before their heads.
_LOCATION_NOUNS = [
    "coffee shops", "coffee shop", "locations", "location", "outlets", "outlet",
    "restaurants", "restaurant", "properties", "property", "branches", "branch",
    "stores", "store", "hotels", "hotel", "cafes", "cafe", "shops", "shop",
    "sites", "site", "bars", "bar", "kiosks", "kiosk",
]
_AFFIRMATIVE = [
    "offer", "offers", "offered", "use", "uses", "used", "provide", "provides",
    "provided", "accept", "accepts", "accepted", "support", "supports", "supported",
    "partner", "partnered", "powered by", "available", "via", "through", "has", "have",
]
_COUNT_RE = re.compile(
    r"([0-9][0-9,\. ]{0,9})\s*\+?\s*(?:" + "|".join(re.escape(n) for n in _LOCATION_NOUNS) + r")\b",
    re.IGNORECASE,
)
_REVENUE_RE = re.compile(
    r"(?:€|EUR|US\$|\$|USD|£|GBP|CHF)\s?[0-9][0-9,\.]*\s?(?:billion|million|bn|mn|m|k)?",
    re.IGNORECASE,
)


# -- pure helpers ------------------------------------------------------------
def normalize_brand_key(name: str | None) -> str:
    """Same rule as the dbt models: upper, non-alnum -> single space, trimmed."""
    return re.sub(r"[^A-Z0-9]+", " ", (name or "").upper()).strip()


def build_question(kind: str, merchant: str, country: str) -> str:
    if kind == "FOOTPRINT_COUNT":
        return (
            f"How many {merchant} stores or locations are operating in {country}? "
            f"Give the total number of {merchant} outlets in {country} and cite your sources."
        )
    return (
        f"For {merchant} in {country}: do they offer tax-free shopping or VAT refunds, "
        "dynamic currency conversion (DCC), card acquiring, an online payment gateway, a "
        "property management system, tokenization, or fraud prevention — and which payment "
        f"or tax-free provider do they use? Also estimate their annual revenue or number of "
        f"outlets in {country}. Cite your sources for each fact."
    )


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def _to_int(raw: str) -> int | None:
    digits = re.sub(r"[.,\s]", "", raw or "")
    if digits.isdigit() and 0 < len(digits) <= 7:
        return int(digits)
    return None


def _first_ref(references: list[dict]) -> dict | None:
    return references[0] if references else None


def _signal(signal_type, *, product_family=None, value_number=None, value_text=None,
            value_unit=None, source_url, citation_title=None, snippet=None,
            confidence=None) -> dict:
    return {
        "signal_type": signal_type,
        "product_family": product_family,
        "value_number": value_number,
        "value_text": value_text,
        "value_unit": value_unit,
        "source_url": source_url,
        "citation_title": citation_title,
        "snippet": (snippet or "")[:500] or None,
        "confidence": confidence,
    }


def extract_footprint_count(text: str, references: list[dict], *, country: str | None = None):
    """A candidate site count + its citation, or None. Prefers country-mentioning
    sentences, then the largest plausible number. WITHHELD if no citation."""
    ref = _first_ref(references)
    if not ref:
        return None
    best = None  # (prefers_country, value, snippet)
    for sent in _sentences(text):
        mentions = bool(country) and country.lower() in sent.lower()
        for m in _COUNT_RE.finditer(sent):
            value = _to_int(m.group(1))
            if value is None:
                continue
            cand = (1 if mentions else 0, value, sent)
            if best is None or cand[:2] > best[:2]:
                best = cand
    if best is None:
        return None
    return _signal("FOOTPRINT_COUNT", value_number=best[1], value_unit="locations_candidate",
                   source_url=ref["url"], citation_title=ref.get("title"),
                   snippet=best[2], confidence=0.4)


def extract_commercial_signals(text: str, references: list[dict], families: list[str]) -> list[dict]:
    """Citation-gated product-presence / provider / revenue signals. WITHHELD (empty)
    if no citation. One presence + at most one provider per family."""
    ref = _first_ref(references)
    if not ref:
        return []
    url, title = ref["url"], ref.get("title")
    out: list[dict] = []
    for fam in families:
        keywords = config.AI_MODE_FAMILY_KEYWORDS.get(fam, [])
        for sent in _sentences(text):
            low = sent.lower()
            if any(kw in low for kw in keywords) and any(a in low for a in _AFFIRMATIVE):
                out.append(_signal("PRODUCT_PRESENCE", product_family=fam, value_text=sent[:300],
                                   source_url=url, citation_title=title, snippet=sent, confidence=0.4))
                for prov in config.AI_MODE_KNOWN_PROVIDERS:
                    if prov.lower() in low:
                        out.append(_signal("PRODUCT_PROVIDER", product_family=fam, value_text=prov,
                                           source_url=url, citation_title=title, snippet=sent,
                                           confidence=0.3))
                        break
                break
    rev = _REVENUE_RE.search(text or "")
    if rev:
        sent = next((s for s in _sentences(text) if rev.group(0) in s), rev.group(0))
        out.append(_signal("REVENUE_HINT", value_text=rev.group(0).strip(), value_unit="currency_text",
                           source_url=url, citation_title=title, snippet=sent, confidence=0.3))
    return out


def _as_of(created_at: str | None) -> str:
    if created_at and re.match(r"^\d{4}-\d{2}-\d{2}", created_at):
        return created_at[:10]
    return _dt.date.today().isoformat()


def _finalize(job: dict, brand_key: str, partial: dict, *, as_of: str) -> dict:
    fam = partial.get("product_family")
    return {
        "job_id": job.get("job_id"),
        "merchant": job.get("merchant"),
        "brand_key": brand_key,
        "country": job.get("country"),
        "signal_key": fam or "ALL",
        "method": "AI_MODE_SYNTHESIS",
        "as_of_period": as_of,
        "dq_flags": None,
        **partial,
    }


# -- network wrappers --------------------------------------------------------
def discover_job(client, job: dict, kinds: list[str]) -> tuple[list[dict], list[dict]]:
    merchant = (job.get("merchant") or "").strip()
    country = (job.get("country") or "").strip()
    brand_key = normalize_brand_key(merchant)
    raw_rows: list[dict] = []
    signal_rows: list[dict] = []
    for kind in kinds:
        question = build_question(kind, merchant, country)
        result = client.ai_mode_search(question)
        text, md, refs = result.get("text") or "", result.get("markdown"), result.get("references") or []
        answer = text or (md or "")
        as_of = _as_of(result.get("created_at"))
        flags = []
        if not answer:
            flags.append("EMPTY_ANSWER")
        if not refs:
            flags.append("NO_CITATIONS")
        raw_rows.append({
            "job_id": job.get("job_id"),
            "merchant": merchant,
            "brand_key": brand_key,
            "country": country,
            "enterprise_flag": job.get("enterprise_flag"),
            "question_kind": kind,
            "question": question,
            "engine": client.engine,
            "answer_markdown": md,
            "answer_text": text,
            "references_json": json.dumps(refs, ensure_ascii=False),
            "citation_count": len(refs),
            "ai_mode_url": result.get("ai_mode_url"),
            "search_id": result.get("search_id"),
            "dq_flags": "|".join(flags) if flags else None,
            "raw_payload": json.dumps(result.get("raw"), ensure_ascii=False)[:1000000],
        })
        if kind == "FOOTPRINT_COUNT":
            sig = extract_footprint_count(answer, refs, country=country)
            if sig:
                signal_rows.append(_finalize(job, brand_key, sig, as_of=as_of))
        else:
            for sig in extract_commercial_signals(answer, refs, config.AI_MODE_PRODUCT_FAMILIES):
                signal_rows.append(_finalize(job, brand_key, sig, as_of=as_of))
    return raw_rows, signal_rows


def discover_all(client, jobs, *, kinds: list[str] | None = None) -> tuple[list[dict], list[dict], dict]:
    kinds = kinds or config.AI_MODE_QUESTION_KINDS
    raw_all: list[dict] = []
    signal_all: list[dict] = []
    calls = 0
    for job in jobs:
        raw, signals = discover_job(client, job, kinds)
        raw_all.extend(raw)
        signal_all.extend(signals)
        calls += len(raw)
    stats = {
        "jobs_processed": len(jobs),
        "questions_asked": calls,
        "api_calls": calls,
        "signals_grounded": len(signal_all),
        "signals_withheld": max(len(jobs) * len(kinds) - len(signal_all), 0),
        "est_cost_usd": round(calls * config.AI_MODE_EST_COST_PER_CALL, 4),
    }
    return raw_all, signal_all, stats
