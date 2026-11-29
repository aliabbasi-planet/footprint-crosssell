"""Central configuration for Footprint Intelligence (LIMITED). Pure constants, no I/O.

Canonical source of the study scope (25 brands x 21 countries), the Snowflake
locations, the TTM revenue window, and the glass-box scoring weights. Imported by
the build/CLI; the Streamlit dashboard mirrors the same constants standalone.
"""
from __future__ import annotations

from pathlib import Path

# --- Snowflake locations (medallion split) ---------------------------------
CORE_DB = "DEV_CORE_AAB"              # bronze/silver: seeds, internal footprint, operators
PRES_DB = "DEV_PRESENTATION_AAB"     # gold: marts, scores, NBA, dashboard sources
SCHEMA = "FOOTPRINT_INTELLIGENCE"
CORE = f"{CORE_DB}.{SCHEMA}"
PRES = f"{PRES_DB}.{SCHEMA}"
# option15 is NOT a runtime dependency. Its adjudicated footprint is copied ONCE into
# our own schema (sql/footprint_intel/10_benchmark_snapshot.sql) purely for the
# dashboard head-to-head; the apps read BENCHMARK_OPT15, never the opt15 schema.
BENCHMARK = "DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.BENCHMARK_OPT15"

# --- Study scope: the 25 selected enterprise brands (brand -> vertical) ------
BRANDS: dict[str, str] = {
    "MARRIOTT": "Hotels", "IHG HOTELS": "Hotels", "RADISSON": "Hotels",
    "SCANDIC HOTELS": "Hotels", "NH HOTEL GROUP": "Hotels", "MANDARIN ORIENTAL": "Hotels",
    "ROSEWOOD HOTELS": "Hotels", "SOHO HOUSE": "Hotels", "WHITBREAD": "Hotels",
    "CLERMONT HOTELS": "Hotels", "GLH HOTELS": "Hotels",
    "STARBUCKS": "F&B / QSR", "BURGER KING": "F&B / QSR", "SSP": "F&B / QSR",
    "KRISPY KREME": "F&B / QSR",
    "DOLCE & GABBANA": "Luxury / Retail", "LUXOTTICA": "Luxury / Retail",
    "SUBDUED": "Luxury / Retail", "FNAC": "Luxury / Retail", "PRINTEMPS": "Luxury / Retail",
    "SELFRIDGES & CO": "Luxury / Retail", "AMERICAN VINTAGE": "Luxury / Retail",
    "ISABEL MARANT": "Luxury / Retail", "APM MONACO": "Luxury / Retail",
    "EUROPCAR": "Travel / Mobility",
}

# --- Study scope: the 21 in-scope Western-European markets --------------------
COUNTRIES: list[str] = [
    "AUSTRIA", "BELGIUM", "CZECH REPUBLIC", "DENMARK", "FINLAND", "FRANCE",
    "GERMANY", "GREECE", "ICELAND", "IRELAND", "ITALY", "LUXEMBOURG", "MONACO",
    "NETHERLANDS", "NORWAY", "POLAND", "PORTUGAL", "SPAIN", "SWEDEN",
    "SWITZERLAND", "UNITED KINGDOM",
]

# --- Measurement windows & labels --------------------------------------------
REVENUE_WINDOW_START = "2024-04-01"   # TTM (Apr 2024 - Mar 2025)
CURRENCY_STATUS = "UNVERIFIED_ASSUMED_EUR"

# --- Cortex (native; no external key) ----------------------------------------
CORTEX_MODEL = "claude-sonnet-4-5"    # Planner (query authoring) + Verifier (grained extract)

# --- Phase-2 research contract (the n8n <-> Snowflake blackboard) -------------
JOBS_TABLE = f"{CORE}.RESEARCH_JOBS"
RUNS_TABLE = f"{CORE}.RESEARCH_RUNS"
LANDING_RAW = f"{CORE}.LANDING_SERP_RAW"
LANDING_SIGNAL = f"{CORE}.LANDING_SERP_SIGNAL"
LANDING_PLACE = f"{CORE}.LANDING_PLACE_MATCH"
FACT_EXTERNAL = f"{CORE}.FACT_EXTERNAL_EVIDENCE"
PLANNER_PROC = f"{CORE}.SP_FI_PLAN"
VERIFY_PROC = f"{CORE}.SP_FI_EXTRACT"

# --- Glass-box scoring weights (transparent; never a probability) ------------
# Reliability (0-1): internal economic basis + internal market coverage.
RELIABILITY_WEIGHTS = {"economic_basis": 0.60, "internal_coverage": 0.40}
RELIABILITY_PIVOT_STORES = 1000       # ln-scale pivot: >= this served -> economic ~1.0
RELIABILITY_TIERS = {"High": 65, "Medium": 45}  # else Low
# Priority is a provisional revenue-proxy tier until the external gap lands (Phase 2).
PRIORITY_BASIS = "PROVISIONAL_REVENUE_PROXY_PENDING_GAP"

# --- Build (reproducible SQL) ------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = REPO_ROOT / "sql" / "footprint_intel"
# Order matters: 11/12/14 create tables 09 joins, so they run BEFORE 09; 13's TASK calls
# SP_FI_REFRESH (defined in 09), so it runs AFTER 09; the benchmark snapshot stays last.
SQL_FILES = [
    "00_resolve_udf.sql",         # own brand-resolution UDF (FP_RESOLVE_BRAND25)
    "01_schema_and_seeds.sql",
    "02_internal_footprint.sql",
    "03_operator_resolution.sql",
    "04_marts.sql",
    "05_scoring_nba.sql",
    "06_research_contract.sql",   # Phase-2 queue + landing + run-log DDL
    "07_planner.sql",             # SP_FI_PLAN (Cortex Planner)
    "08_verify_extract.sql",      # SP_FI_EXTRACT (Cortex Verifier)
    "11_feedback.sql",            # AE_FEEDBACK + V_AE_FEEDBACK_LATEST (Feedback lane)
    "12_operator_resolution.sql", # DIM_OPERATOR_RESOLUTION (SF ultimate parent; D&B substitute)
    "14_gold_eval.sql",           # GOLD_EVAL_LABELS seed (Eval lane ground truth)
    "09_reconcile_marts.sql",     # external reconcile + gap marts (+ SP_FI_REFRESH)
    "13_recurring.sql",           # TASK_FI_REFRESH (created SUSPENDED) -> CALL SP_FI_REFRESH()
    "10_benchmark_snapshot.sql",  # one-time opt15 comparison snapshot (apps read our copy)
]
