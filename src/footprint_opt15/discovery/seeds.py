"""Build the Option 1.5 discovery job list from the ENTERPRISE POPULATION.

Order of truth (matches the agreed development order):
  1. Population  = every brand from Enterprise_brands.xlsx (loaded to Snowflake).
  2. Option A    = countries a brand is EVIDENCED in (ext_country_units, a resolvable
                   source_url per row)  -> country_basis = OPTION_A_EVIDENCED (preferred).
  3. HQ fallback = if Option A has not covered a brand yet, one job in the brand's HQ
                   country (ext_brand_hq, also sourced) -> country_basis =
                   HQ_FALLBACK_UNVERIFIED (bootstrap; still needs confirmation).
  4. Backlog     = brand has neither -> no job emitted; returned separately so it is
                   visible (never a guessed country).

Every job is brand x country (optionally tiled by search_area), never a city sweep.
The population is read from Snowflake (it is confidential); the evidence + HQ + region
lookups are the committed, non-confidential seeds. build_jobs itself is pure (takes the
population as an argument) so it is unit-testable without a database.
"""
from __future__ import annotations

import csv

from .. import config
from ..resolution import normalize


def load_region_codes(path=None) -> dict[str, str]:
    """Normalized canonical country -> ISO-3166 alpha-2, from dim_country_region."""
    path = path or config.DIM_COUNTRY_REGION
    out: dict[str, str] = {}
    with open(path, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            country = normalize.normalize_country(row.get("country_canonical") or "")
            iso2 = (row.get("iso2") or "").strip().upper()
            if country and iso2:
                out[country] = iso2
    return out


def _brand_keys_for(label: str) -> set[str]:
    """Population-style key(s) for an evidence/HQ label. A multi-label merchant such as
    'Burger King / King Foods' also yields its '/'-segments so it lines up with a
    population brand stored as just 'BURGER KING'."""
    keys = {normalize.brand_key(label)}
    if "/" in label:
        keys |= {normalize.brand_key(part) for part in label.split("/")}
    return {k for k in keys if k}


def load_option_a_evidence(path=None) -> dict[str, set[str]]:
    """brand_key -> set of EVIDENCED canonical countries (country-granularity only).

    Region-granularity rows (e.g. Luxottica NORTH AMERICA) are skipped: they cannot be
    turned into a Places regionCode, so they do not seed a discovery job."""
    path = path or config.EXT_COUNTRY_UNITS
    out: dict[str, set[str]] = {}
    with open(path, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if (row.get("granularity") or "").strip().lower() != "country":
                continue
            country = normalize.normalize_country(row.get("country") or "")
            if not country:
                continue
            for key in _brand_keys_for((row.get("merchant") or "").strip()):
                out.setdefault(key, set()).add(country)
    return out


def load_brand_hq(path=None) -> dict[str, str]:
    """brand_key -> HQ canonical country, from the ext_brand_hq seed."""
    path = path or config.EXT_BRAND_HQ
    out: dict[str, str] = {}
    with open(path, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            country = normalize.normalize_country(row.get("hq_country") or "")
            if not country:
                continue
            for key in _brand_keys_for((row.get("brand") or "").strip()):
                out.setdefault(key, country)
    return out


def _text_query(brand: str) -> str:
    """'Burger King / King Foods' -> 'Burger King' for the Places textQuery stem."""
    return brand.split("/")[0].strip() or brand


def build_jobs(
    population,
    *,
    option_a_evidence,
    brand_hq,
    region_codes,
    enterprise_only: bool = False,
) -> tuple[list[dict], list[dict]]:
    """Return (jobs, backlog).

    population: iterable of dicts with at least 'brand', 'brand_key', 'enterprise_flag'.
    jobs:      brand x country rows ready for FOOTPRINT_DISCOVERY_JOBS.
    backlog:   brands with no Option A country and no HQ -> reported, never guessed.
    """
    jobs: list[dict] = []
    backlog: list[dict] = []
    seen: set[tuple[str, str]] = set()

    for brand_row in population:
        key = (brand_row.get("brand_key") or normalize.brand_key(brand_row.get("brand") or "")).strip()
        brand = (brand_row.get("brand") or "").strip()
        flag = (brand_row.get("enterprise_flag") or "N").strip().upper()
        if not key or not brand:
            continue
        if enterprise_only and flag != "Y":
            continue

        evidenced = sorted(option_a_evidence.get(key, set()))
        if evidenced:
            countries = [(c, "OPTION_A_EVIDENCED") for c in evidenced]
        elif key in brand_hq:
            countries = [(brand_hq[key], "HQ_FALLBACK_UNVERIFIED")]
        else:
            backlog.append({"brand": brand, "brand_key": key, "enterprise_flag": flag,
                            "reason": "NO_OPTION_A_AND_NO_HQ"})
            continue

        for country, basis in countries:
            dedupe = (key, country)
            if dedupe in seen:
                continue
            seen.add(dedupe)
            jobs.append({
                "merchant": brand,
                "brand_aliases": _text_query(brand).lower(),
                "text_query": _text_query(brand),
                "country": country,
                "region_code": region_codes.get(country),
                "search_area": None,
                "included_type": None,
                "status": "APPROVED",
                "country_basis": basis,
                "enterprise_flag": flag,
            })
    return jobs, backlog


_JOB_COLS = ["merchant", "brand_aliases", "text_query", "country", "region_code",
             "search_area", "included_type", "status", "country_basis", "enterprise_flag"]


def _sql_literal(value) -> str:
    if value is None:
        return "NULL"
    return "'" + str(value).replace("'", "''") + "'"


def jobs_merge_sql(jobs) -> str:
    """Idempotent MERGE into FOOTPRINT_DISCOVERY_JOBS on (merchant, country) so
    re-running does not duplicate jobs (the table also has an AUTOINCREMENT job_id)."""
    target = config.fqn(config.SCHEMA_OPT15, config.JOBS_TABLE)
    values = ",\n  ".join(
        "(" + ", ".join(_sql_literal(job.get(c)) for c in _JOB_COLS) + ")" for job in jobs
    )
    col_list = ", ".join(_JOB_COLS)
    set_list = ", ".join(f"t.{c} = s.{c}" for c in _JOB_COLS if c not in ("merchant", "country"))
    return (
        f"MERGE INTO {target} AS t\n"
        f"USING (SELECT * FROM VALUES\n  {values}\n  AS s({col_list})) AS s\n"
        f"ON t.merchant = s.merchant AND t.country = s.country\n"
        f"WHEN MATCHED THEN UPDATE SET {set_list}\n"
        f"WHEN NOT MATCHED THEN INSERT ({col_list}) VALUES ({', '.join('s.' + c for c in _JOB_COLS)});"
    )
