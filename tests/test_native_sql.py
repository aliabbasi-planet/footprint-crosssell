"""Static contract checks on the native SQL under snowflake/ (no Snowflake needed).

Guards the rules that `dbt build` and `only_compile` do not catch on their own:
stable procedure signatures the n8n loop calls, float UDF bodies that are cast
(a bare '0.15' is NUMBER(p,s) and fails a RETURNS FLOAT create), persistent
tables that a redeploy never drops, and an orchestration task that stays
suspended and is never auto-run.
"""
from __future__ import annotations

import re

from footprint import config, sql

SNOWFLAKE = config.REPO_ROOT / "snowflake"
VARS = config.load("dev").env_vars()


def _rendered(path):
    return sql.render(path.read_text(encoding="utf-8"), VARS)


def _flat(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().upper()


def _all_sql():
    return sorted(SNOWFLAKE.rglob("*.sql"))


def test_every_file_splits_cleanly():
    for path in _all_sql():
        text = _rendered(path)
        assert text.count("$$") % 2 == 0, path
        assert sql.split_statements(text), path


def test_float_udf_bodies_are_cast():
    found = 0
    for path in _all_sql():
        for s in sql.split_statements(_rendered(path)):
            m = re.match(r"CREATE OR REPLACE FUNCTION \S+ RETURNS FLOAT AS '([^']*)'$", _flat_body(s))
            if m:
                found += 1
                assert m.group(1).upper().endswith("::FLOAT"), (path, s)
    assert found >= 2  # FP_AGREE_TOL + FP_AGREE_ABS_TOL


def _flat_body(s: str) -> str:
    # collapse whitespace but keep the single-quoted body readable for the regex
    return re.sub(r"\s+", " ", s).strip()


def _proc_args(proc: str) -> list[str]:
    for path in _all_sql():
        for s in sql.split_statements(_rendered(path)):
            flat = _flat(s)
            if re.search(rf"CREATE OR REPLACE PROCEDURE \S*{proc}\(", flat):
                m = re.search(rf"PROCEDURE \S*{proc}\((.*?)\) RETURNS", flat)
                assert m, proc
                return [a.split()[0] for a in m.group(1).split(",") if a.strip()]
    raise AssertionError(f"procedure {proc} not found")


def test_research_procedure_signatures_are_stable():
    # n8n calls these with a fixed arg list; a changed signature strands a stale overload.
    assert _proc_args("SP_FI_PLAN") == ["P_MODEL", "P_TOP_N", "P_MIN_VOI", "P_ENGINE", "P_KIND", "P_BRAND"]
    assert _proc_args("SP_FI_EXTRACT") == ["P_RUN_ID", "P_MODEL", "P_LIMIT", "P_FORCE"]
    assert _proc_args("SP_OP_EXTRACT") == ["P_RUN_ID", "P_MODEL", "P_LIMIT", "P_FORCE"]


def test_persistent_tables_are_never_replaced():
    persistent = ["AE_FEEDBACK", "OPERATOR_REVIEW", "FACT_EXTERNAL_EVIDENCE", "FACT_OPERATOR_EVIDENCE",
                  "RESEARCH_JOBS", "RESEARCH_OPERATOR_JOBS"]
    joined = "\n".join(_flat(_rendered(p)) for p in _all_sql())
    assert "CREATE TABLE IF NOT EXISTS" in joined  # the append-only idiom is used
    core = f"{VARS['FOOTPRINT_CORE_DB']}.{VARS['FOOTPRINT_SCHEMA']}".upper()
    for table in persistent:
        assert f"CREATE OR REPLACE TABLE {core}.{table}" not in joined, table


def test_nothing_auto_runs_research_or_resumes_the_task():
    for path in _all_sql():
        for s in sql.split_statements(_rendered(path)):
            flat = _flat(s)
            assert not re.search(r"\bCALL \S*SP_(FI|OP)_(PLAN|EXTRACT|REFRESH)\b", flat), path
            assert not re.search(r"\bALTER TASK \S+ RESUME\b", flat), path
            assert not re.search(r"\bEXECUTE TASK\b", flat), path


def test_refresh_task_is_create_or_alter():
    task_sql = _flat(_rendered(SNOWFLAKE / "90_orchestration" / "01_refresh_task.sql"))
    assert "CREATE OR ALTER TASK" in task_sql
    assert "EXECUTE DBT PROJECT" in task_sql
