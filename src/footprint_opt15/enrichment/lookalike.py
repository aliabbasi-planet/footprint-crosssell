"""AI ICP-lookalike: score how closely a net-new / unknown brand resembles the
known mid-market ICP (the 9 PoC merchants), using Cortex AI_SIMILARITY over
firmographic descriptors.

The scoring runs IN-WAREHOUSE (AI_SIMILARITY) and is executed from Python so no AI
ever enters the dbt candidate build. The ICP descriptors come from the committed
poc_target_merchants seed (so the job is self-contained); candidates come from the
landed LEAD_ENRICHMENT firmographics. Output is CANDIDATE / NON-SIZING — a net-new
prioritization signal only, never a sizing input. Pure helpers (descriptor_text,
load_icp_descriptors, build_lookalike_sql) have no network and are unit-tested.
"""
from __future__ import annotations

import csv

from .. import config
from ..resolution import normalize

DEFAULT_MODEL = "AI_SIMILARITY_DEFAULT"


def descriptor_text(brand, *, vertical=None, hq_country=None,
                    operating_model=None, legal_name=None) -> str:
    """The firmographic string embedded for similarity. Only known facts are included."""
    parts = [f"Brand: {legal_name or brand}."]
    if vertical:
        parts.append(f"Vertical: {vertical}.")
    if hq_country:
        parts.append(f"HQ: {hq_country}.")
    if operating_model:
        parts.append(f"Operating model: {operating_model}.")
    return " ".join(parts)


def load_icp_descriptors(path=None) -> list[dict]:
    """Known-ICP (brand_key, descriptor) from the poc_target_merchants seed."""
    path = path or config.POC_TARGET_MERCHANTS
    out: list[dict] = []
    seen: set[str] = set()
    with open(path, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            merchant = (row.get("merchant") or "").strip()
            vertical = (row.get("vertical") or "").strip()
            key = normalize.brand_key(merchant)
            if not key or key in seen:
                continue
            seen.add(key)
            out.append({
                "brand_key": key,
                "descriptor": descriptor_text(merchant, vertical=vertical),
            })
    return out


def _lit(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def build_lookalike_sql(run_id: str, icp: list[dict], *, model: str = DEFAULT_MODEL) -> str:
    """INSERT ... SELECT that scores each candidate's max AI_SIMILARITY to the ICP set."""
    target = config.fqn(config.SCHEMA_OPT15, config.LEAD_ENRICHMENT_LOOKALIKE_TABLE)
    source = config.fqn(config.SCHEMA_OPT15, config.LEAD_ENRICHMENT_TABLE)
    icp_values = ",\n    ".join(f"({_lit(r['brand_key'])}, {_lit(r['descriptor'])})" for r in icp)
    return (
        f"INSERT INTO {target} "
        f"(lookalike_run_id, brand_key, nearest_icp, icp_lookalike_score, vertical, embed_model, basis)\n"
        f"with icp(brand_key, descriptor) as (\n  values\n    {icp_values}\n),\n"
        f"cand as (\n"
        f"  select brand_key,\n"
        f"    'Brand: ' || coalesce(legal_name, brand) || '. Vertical: ' || coalesce(primary_vertical, '')\n"
        f"       || '. HQ: ' || coalesce(hq_country, '') || '. Operating model: ' || coalesce(operating_model, '') || '.' as descriptor,\n"
        f"    primary_vertical as vertical\n"
        f"  from {source}\n"
        f"  where brand_key is not null\n"
        f"),\n"
        f"scored as (\n"
        f"  select c.brand_key, c.vertical, i.brand_key as icp_brand,\n"
        f"    AI_SIMILARITY(c.descriptor, i.descriptor) as sim\n"
        f"  from cand c cross join icp i\n"
        f")\n"
        f"select {_lit(run_id)}, brand_key, max_by(icp_brand, sim), max(sim), any_value(vertical),\n"
        f"  {_lit(model)}, 'Max AI_SIMILARITY of firmographic descriptor vs known ICP set'\n"
        f"from scored\n"
        f"where brand_key not in (select brand_key from icp)\n"
        f"group by brand_key;"
    )


def run_lookalike(conn, run_id: str, *, model: str = DEFAULT_MODEL) -> int:
    """Execute the in-warehouse scoring and land the rows. Returns rows scored."""
    icp = load_icp_descriptors()
    if not icp:
        return 0
    sql = build_lookalike_sql(run_id, icp, model=model)
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.rowcount or 0
