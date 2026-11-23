"""Snowflake IO for Option 1.5 — read jobs, MERGE landing rows, mark jobs done.

All writes target the isolated OPT15 schema. snowflake.connector is imported
lazily so the rest of the package (and the unit tests) need no driver installed.
"""
from __future__ import annotations

import os

from .. import config

# Columns we write explicitly; table defaults fill source_id/tier/kind/name/as_of_basis.
_LANDING_COLS = [
    "discovery_run_id", "requested_merchant", "requested_country", "search_area",
    "place_id", "matched_name", "brand_match_score", "brand_match_method", "merchant_id",
    "formatted_address", "resolved_country", "resolved_city", "latitude", "longitude",
    "location_kind", "business_status", "place_types", "website", "source_url",
    "review_state", "qualifies_for_sizing", "dq_flags", "raw_payload",
]


def get_connection(connection_name: str | None = None):
    import snowflake.connector  # lazy

    name = connection_name or os.environ.get("SNOWFLAKE_CONNECTION_NAME", "EHJCFME-DS90480")
    return snowflake.connector.connect(connection_name=name)


def _dict_rows(cursor):
    cols = [c[0].lower() for c in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]


def read_approved_jobs(conn) -> list[dict]:
    target = config.fqn(config.SCHEMA_OPT15, config.JOBS_TABLE)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT merchant, brand_aliases, text_query, country, region_code, "
            f"search_area, included_type FROM {target} WHERE status = 'APPROVED'"
        )
        return _dict_rows(cur)


def read_population(conn, *, enterprise_only: bool = False) -> list[dict]:
    """Brand-grain population from ENTERPRISE_POPULATION (non-confidential projection:
    brand, brand_key, enterprise_flag only — revenue / AE / SF stay in Snowflake)."""
    target = config.fqn(config.SCHEMA_OPT15, "ENTERPRISE_POPULATION")
    where = "WHERE enterprise_flag = 'Y'" if enterprise_only else ""
    with conn.cursor() as cur:
        cur.execute(f"SELECT brand, brand_key, enterprise_flag FROM {target} {where}")
        return _dict_rows(cur)


def _lit(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def merge_landing(conn, rows, run_id: str) -> int:
    """Idempotent MERGE on (discovery_run_id, place_id). Returns rows merged."""
    rows = [r for r in rows if r.get("place_id")]
    if not rows:
        return 0
    target = config.fqn(config.SCHEMA_OPT15, config.LANDING_TABLE)
    values = []
    for r in rows:
        record = dict(r)
        record["discovery_run_id"] = run_id
        values.append("(" + ", ".join(_lit(record.get(c)) for c in _LANDING_COLS) + ", CURRENT_TIMESTAMP())")
    cols = ", ".join(_LANDING_COLS) + ", retrieval_timestamp"
    src_cols = ", ".join(f"s.{c}" for c in _LANDING_COLS) + ", s.retrieval_timestamp"
    values_sql = ",\n  ".join(values)
    sql = (
        f"MERGE INTO {target} AS t USING (\n"
        f"  SELECT * FROM VALUES\n  {values_sql}\n"
        f"  AS s({cols})\n) AS s\n"
        f"ON t.discovery_run_id = s.discovery_run_id AND t.place_id = s.place_id\n"
        f"WHEN NOT MATCHED THEN INSERT ({cols}) VALUES ({src_cols});"
    )
    with conn.cursor() as cur:
        cur.execute(sql)
    return len(rows)


def mark_jobs_done(conn, run_id: str) -> None:
    target = config.fqn(config.SCHEMA_OPT15, config.JOBS_TABLE)
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {target} SET status = 'DONE', run_id = {_lit(run_id)} WHERE status = 'APPROVED'"
        )


# --- Lead-gen enrichment IO (OPT15, non-sizing) -----------------------------
_ENRICH_RAW_COLS = [
    "enrichment_run_id", "brand", "brand_key", "model", "grounding_enabled",
    "prompt", "grounded_text", "citations_json", "citation_count", "dq_flags",
    "raw_payload",
]
_ENRICH_COLS = [
    "enrichment_run_id", "brand", "brand_key", "legal_name", "hq_country",
    "hq_city", "website", "primary_vertical", "operating_model", "revenue_band",
    "store_count_hint", "fields_json", "fields_grounded", "fields_withheld",
    "has_contact_pii", "pii_lawful_basis", "pii_policy",
]


def _merge(conn, target, cols, rows, on_cols, *, update: bool = False) -> int:
    """Idempotent MERGE via SELECT * FROM VALUES. Optional UPDATE-on-match."""
    rows = [r for r in rows if all(r.get(k) for k in on_cols)]
    if not rows:
        return 0
    values = ",\n  ".join(
        "(" + ", ".join(_lit(r.get(c)) for c in cols) + ")" for r in rows
    )
    col_list = ", ".join(cols)
    on_clause = " AND ".join(f"t.{c} = s.{c}" for c in on_cols)
    matched = ""
    set_cols = [c for c in cols if c not in on_cols]
    if update and set_cols:
        matched = "WHEN MATCHED THEN UPDATE SET " + ", ".join(
            f"t.{c} = s.{c}" for c in set_cols
        ) + "\n"
    insert = (
        f"WHEN NOT MATCHED THEN INSERT ({col_list}) "
        f"VALUES ({', '.join('s.' + c for c in cols)})"
    )
    sql = (
        f"MERGE INTO {target} AS t USING (\n"
        f"  SELECT * FROM VALUES\n  {values}\n  AS s({col_list})\n) AS s\n"
        f"ON {on_clause}\n{matched}{insert};"
    )
    with conn.cursor() as cur:
        cur.execute(sql)
    return len(rows)


def merge_enrichment_raw(conn, rows, run_id: str) -> int:
    """Land step-1 grounded answers (idempotent on run_id + brand_key)."""
    target = config.fqn(config.SCHEMA_OPT15, config.LEAD_ENRICHMENT_RAW_TABLE)
    rows = [dict(r, enrichment_run_id=run_id) for r in rows]
    return _merge(conn, target, _ENRICH_RAW_COLS, rows, ["enrichment_run_id", "brand_key"])


def merge_enrichment(conn, rows, run_id: str) -> int:
    """Upsert step-2 typed rows (re-extract overwrites, on run_id + brand_key)."""
    target = config.fqn(config.SCHEMA_OPT15, config.LEAD_ENRICHMENT_TABLE)
    rows = [dict(r, enrichment_run_id=run_id) for r in rows]
    return _merge(conn, target, _ENRICH_COLS, rows, ["enrichment_run_id", "brand_key"], update=True)


def read_enrichment_raw(conn, run_id: str | None = None) -> list[dict]:
    """Read landed grounded answers for the structuring step."""
    target = config.fqn(config.SCHEMA_OPT15, config.LEAD_ENRICHMENT_RAW_TABLE)
    where = f"WHERE enrichment_run_id = {_lit(run_id)}" if run_id else ""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT brand, brand_key, grounded_text, citations_json FROM {target} {where}"
        )
        return _dict_rows(cur)


def start_enrichment_run(conn, run_id: str, *, model, grounding_enabled,
                         apollo_enabled, brands_requested) -> None:
    target = config.fqn(config.SCHEMA_OPT15, config.LEAD_ENRICHMENT_RUNS_TABLE)
    cols = ["enrichment_run_id", "model", "grounding_enabled", "apollo_enabled",
            "brands_requested", "status"]
    vals = [run_id, model, grounding_enabled, apollo_enabled, brands_requested, "RUNNING"]
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO {target} ({', '.join(cols)}) "
            f"VALUES ({', '.join(_lit(v) for v in vals)})"
        )


def update_enrichment_run(conn, run_id: str, **fields) -> None:
    """Update run-log fields (coverage/cost/status) and stamp ended_at."""
    if not fields:
        return
    target = config.fqn(config.SCHEMA_OPT15, config.LEAD_ENRICHMENT_RUNS_TABLE)
    set_list = ", ".join(f"{k} = {_lit(v)}" for k, v in fields.items())
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {target} SET {set_list}, ended_at = CURRENT_TIMESTAMP() "
            f"WHERE enrichment_run_id = {_lit(run_id)}"
        )


# --- Google AI Mode discovery IO (OPT15, non-sizing) ------------------------
# Table defaults fill source_id/tier/kind/name, as_of_basis, review_state,
# qualifies_for_sizing and retrieval_timestamp — we never write them from Python.
_AI_MODE_RAW_COLS = [
    "ai_run_id", "job_id", "merchant", "brand_key", "country", "enterprise_flag",
    "question_kind", "question", "engine", "answer_markdown", "answer_text",
    "references_json", "citation_count", "ai_mode_url", "search_id", "dq_flags",
    "raw_payload",
]
_AI_MODE_SIGNAL_COLS = [
    "ai_run_id", "job_id", "merchant", "brand_key", "country", "signal_type",
    "product_family", "signal_key", "value_number", "value_text", "value_unit",
    "source_url", "citation_title", "snippet", "confidence", "method",
    "as_of_period", "dq_flags",
]


def read_discovery_jobs_full(conn, *, enterprise_only: bool = False) -> list[dict]:
    """APPROVED merchant x country jobs with the enterprise flag + country basis."""
    target = config.fqn(config.SCHEMA_OPT15, config.JOBS_TABLE)
    where = "WHERE status = 'APPROVED'"
    if enterprise_only:
        where += " AND enterprise_flag = 'Y'"
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT job_id, merchant, brand_aliases, country, region_code, "
            f"enterprise_flag, country_basis FROM {target} {where} ORDER BY job_id"
        )
        return _dict_rows(cur)


def merge_ai_mode_raw(conn, rows, run_id: str) -> int:
    """Land AI Mode answers + citations (idempotent on run_id + job_id + question_kind)."""
    target = config.fqn(config.SCHEMA_OPT15, config.AI_MODE_RAW_TABLE)
    rows = [dict(r, ai_run_id=run_id) for r in rows]
    return _merge(conn, target, _AI_MODE_RAW_COLS, rows,
                  ["ai_run_id", "job_id", "question_kind"])


def merge_ai_mode_signal(conn, rows, run_id: str) -> int:
    """Upsert extracted signals (re-extract overwrites, on run_id + job + type + key)."""
    target = config.fqn(config.SCHEMA_OPT15, config.AI_MODE_SIGNAL_TABLE)
    rows = [dict(r, ai_run_id=run_id) for r in rows]
    return _merge(conn, target, _AI_MODE_SIGNAL_COLS, rows,
                  ["ai_run_id", "job_id", "signal_type", "signal_key"], update=True)


def start_ai_mode_run(conn, run_id: str, *, engine: str, jobs_requested: int) -> None:
    target = config.fqn(config.SCHEMA_OPT15, config.AI_MODE_RUNS_TABLE)
    cols = ["ai_run_id", "engine", "jobs_requested", "status"]
    vals = [run_id, engine, jobs_requested, "RUNNING"]
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO {target} ({', '.join(cols)}) "
            f"VALUES ({', '.join(_lit(v) for v in vals)})"
        )


def update_ai_mode_run(conn, run_id: str, **fields) -> None:
    """Update AI Mode run-log fields (coverage/cost/status) and stamp ended_at."""
    if not fields:
        return
    target = config.fqn(config.SCHEMA_OPT15, config.AI_MODE_RUNS_TABLE)
    set_list = ", ".join(f"{k} = {_lit(v)}" for k, v in fields.items())
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {target} SET {set_list}, ended_at = CURRENT_TIMESTAMP() "
            f"WHERE ai_run_id = {_lit(run_id)}"
        )
