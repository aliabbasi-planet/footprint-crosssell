"""SQL / build contract tests for the Tier 1/2/3 upgrade (pure, no Snowflake).

Static checks on sql/footprint_intel/*.sql and config.SQL_FILES that guard the
build-breaking and data-loss rules of the plan: run order, idempotent DDL,
stable procedure signatures, SP_FI_REFRESH as the single refresh unit, the
suspended TASK, and the gold seed mirroring its CSV.
"""
from __future__ import annotations

import csv
import re

from footprint_intel import build, config
from footprint_intel.eval import harness

STRICT_TIERS = {"HIGH_AUTHORITY", "CORROBORATED", "CONFLICTED", "SINGLE_SOURCE", "LOW_SOURCE_REVIEW"}


def _sql(fname: str) -> str:
    return (config.SQL_DIR / fname).read_text(encoding="utf-8")


def _flat(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().upper()


def _stmts(fname: str) -> list[str]:
    return [_flat(s) for s in build._statements(_sql(fname))]


def test_every_sql_file_listed_exactly_once():
    on_disk = sorted(p.name for p in config.SQL_DIR.glob("*.sql"))
    assert sorted(config.SQL_FILES) == on_disk
    assert len(set(config.SQL_FILES)) == len(config.SQL_FILES)


def test_sql_files_run_in_dependency_order():
    pos = {f: i for i, f in enumerate(config.SQL_FILES)}
    for producer in ("08_verify_extract.sql", "11_feedback.sql", "12_operator_resolution.sql",
                     "14_gold_eval.sql"):
        assert pos[producer] < pos["09_reconcile_marts.sql"], producer
    assert pos["03_operator_resolution.sql"] < pos["12_operator_resolution.sql"]
    assert pos["09_reconcile_marts.sql"] < pos["13_recurring.sql"]
    assert config.SQL_FILES[-1] == "10_benchmark_snapshot.sql"


def test_sql_files_split_cleanly():
    # build._statements ignores /* */ comments, so an apostrophe or ';' inside one mis-splits a file.
    for fname in config.SQL_FILES:
        text = _sql(fname)
        assert "/*" not in text, fname
        assert text.count("$$") % 2 == 0, fname
        assert build._statements(text), fname


def test_build_never_plans_or_extracts():
    # A build must not queue SerpApi jobs or re-grain landed answers (both live in n8n's flow).
    for fname in config.SQL_FILES:
        for s in _stmts(fname):
            assert not re.match(r"CALL \S*SP_FI_(PLAN|EXTRACT)\b", s), (fname, s[:80])


def test_new_columns_are_added_idempotently():
    # RESEARCH_JOBS / FACT_EXTERNAL_EVIDENCE already exist, so new columns must come from
    # one-column ALTER ... ADD COLUMN IF NOT EXISTS (re-runnable), never from the CREATE DDL.
    alters = [s for f in ("06_research_contract.sql", "08_verify_extract.sql") for s in _stmts(f)
              if s.startswith("ALTER TABLE")]
    added = set()
    for s in alters:
        assert "ADD COLUMN IF NOT EXISTS" in s, s
        assert s.count(" ADD ") == 1 and "," not in s.split("ADD COLUMN IF NOT EXISTS", 1)[1], s
        added.add((s.split(".")[2].split()[0], s.split("ADD COLUMN IF NOT EXISTS", 1)[1].split()[0]))
    for col in ("SOURCE_LANE", "ATTEMPT_NO", "ABSTAIN_REASON", "ESCALATION_STATE"):
        assert ("RESEARCH_JOBS", col) in added, col
    assert ("FACT_EXTERNAL_EVIDENCE", "SOURCE_LANE") in added


def _proc_args(fname: str, proc: str) -> list[str]:
    header = next(s for s in _stmts(fname) if re.match(rf"CREATE OR REPLACE PROCEDURE \S*{proc}\(", s))
    m = re.search(rf"PROCEDURE \S*{proc}\((.*?)\) RETURNS", header)
    assert m, proc
    return [a.split()[0] for a in m.group(1).split(",") if a.strip()]


def test_procedure_signatures_are_stable():
    # n8n calls SP_FI_EXTRACT with 2 args; a changed arg list would leave a stale overload behind.
    assert _proc_args("07_planner.sql", "SP_FI_PLAN") == [
        "P_MODEL", "P_TOP_N", "P_MIN_VOI", "P_ENGINE", "P_KIND", "P_BRAND"]
    assert _proc_args("08_verify_extract.sql", "SP_FI_EXTRACT") == [
        "P_RUN_ID", "P_MODEL", "P_LIMIT", "P_FORCE"]


def test_refresh_unit_is_one_zero_arg_procedure():
    stmts = _stmts("09_reconcile_marts.sql")
    assert any(s.startswith("CREATE OR REPLACE PROCEDURE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_REFRESH()")
               for s in stmts)
    assert stmts[-1] == "CALL DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_REFRESH()"
    # The four marts are rebuilt only inside the proc body, never as top-level statements.
    assert not any(s.startswith("CREATE OR REPLACE TABLE") for s in stmts)
    body = _flat(_sql("09_reconcile_marts.sql").split("$$")[3])
    for obj in ("INT_EXTERNAL_FOOTPRINT", "MART_GAP_CELL", "MART_BRAND_SOW", "MART_NEXT_BEST_ACTION"):
        assert f"CREATE OR REPLACE TABLE {'DEV_CORE_AAB' if obj.startswith('INT') else 'DEV_PRESENTATION_AAB'}" \
               f".FOOTPRINT_INTELLIGENCE.{obj} AS" in body, obj


def test_float_udf_bodies_are_cast():
    # Regression: RETURNS FLOAT AS '0.15' fails at CREATE time (body is NUMBER(3,2)); only_compile misses it.
    found = 0
    for fname in config.SQL_FILES:
        for s in _stmts(fname):
            m = re.match(r"CREATE OR REPLACE FUNCTION \S+ RETURNS FLOAT AS '([^']*)'$", s)
            if m:
                found += 1
                assert m.group(1).endswith("::FLOAT"), (fname, s)
    assert found >= 2  # FP_AGREE_TOL + FP_AGREE_ABS_TOL


def test_strict_and_legacy_tier_vocabulary():
    text = _sql("09_reconcile_marts.sql")
    for tier in STRICT_TIERS:
        assert f"'{tier}'" in text, tier
    assert "AS LEGACY_TIER" in _flat(text)
    for col in ("CONFIDENCE_SCORE", "CONFIDENCE_BAND", "OPERATING_MODEL", "PLAY_TYPE", "FEEDBACK_RANK"):
        assert col in _flat(text), col


def test_feedback_join_is_brand_level():
    # NBA is brand grain: only country-NULL verdicts may join, one per brand (no 25-row fan-out).
    nba = _flat(_sql("09_reconcile_marts.sql")).split("MART_NEXT_BEST_ACTION AS", 1)[1]
    assert "WHERE NULLIF(TRIM(COUNTRY), '') IS NULL" in nba
    assert "QUALIFY ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(BRAND))" in nba
    assert "AS PRIORITY_RANK" in nba and "AS FEEDBACK_RANK" in nba


def test_task_is_created_suspended_and_never_replaced():
    stmts = _stmts("13_recurring.sql")
    assert len(stmts) == 1
    s = stmts[0]
    assert s.startswith("CREATE TASK IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.TASK_FI_REFRESH")
    assert s.endswith("CALL DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_REFRESH()")
    for fname in config.SQL_FILES:
        for st in _stmts(fname):
            assert not re.match(r"(ALTER TASK \S+ RESUME|EXECUTE TASK)\b", st), fname


def test_persistent_state_is_never_dropped_by_build():
    for fname, table in (("11_feedback.sql", "AE_FEEDBACK"),
                         ("12_operator_resolution.sql", "DIM_OPERATOR_RESOLUTION"),
                         ("14_gold_eval.sql", "GOLD_EVAL_LABELS")):
        stmts = _stmts(fname)
        assert any(s.startswith(f"CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.{table}")
                   for s in stmts), table
        assert not any(s.startswith(f"CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.{table}")
                       for s in stmts), table


def test_gold_seed_mirrors_csv():
    merge = _sql("14_gold_eval.sql").split("FROM VALUES", 1)[1].split(") s", 1)[0]
    rows = re.findall(r"\('((?:[^']|'')*)', '((?:[^']|'')*)', (\d+), '((?:[^']|'')*)', '([\d-]+)', '((?:[^']|'')*)'\)",
                      merge)
    seeded = {(b, c): (int(u), url, as_of, note.replace("''", "'")) for b, c, u, url, as_of, note in rows}
    with open(harness.GOLD_CSV, encoding="utf-8", newline="") as fh:
        csv_rows = {(r["brand"], r["country"]): (int(r["external_units"]), r["source_url"], r["as_of"], r["note"])
                    for r in csv.DictReader(fh)}
    assert len(rows) == len(csv_rows) == 39
    assert seeded == csv_rows
