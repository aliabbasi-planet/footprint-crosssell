"""Snowflake loading: probe the v2 run context, pin one snapshot, else legacy marts.

Loaded data is kept per user in st.session_state with a TTL (no cross-user data
cache). The query function is injected so this module stays Streamlit-free.
Legacy marts are reshaped into the v2 columns with every value labelled
illustrative/unvalidated and no coverage percentages.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, MutableMapping

import pandas as pd

from lib.metrics import CAPTURE_FRACTIONS, QUALIFIED_SCENARIO, SUMMARY_ILLUSTRATIVE_COLUMNS, is_missing

RUN_CONTEXT_TABLE = "MART_RUN_CONTEXT"
V2_TABLES = {
    "summary": "MART_STEERING_SUMMARY",
    "ledger": "MART_VALUE_LEDGER",
    "readiness": "MART_EVIDENCE_READINESS",
    "insights": "MART_OPPORTUNITY_INSIGHTS",
}
LEGACY_TABLES = {
    "coverage": "MART_FOOTPRINT_COVERAGE",
    "whitespace": "MART_COUNTRY_WHITESPACE",
    "operators": "MART_OPERATOR_OPPORTUNITIES",
}
LEGACY_SNAPSHOT = "LEGACY_UNVERSIONED"
LEGACY_POLICY = "LEGACY_NO_POLICY"
SESSION_KEY = "_footprint_bundle"
_LEGACY_VALUE_COLUMNS = {
    "legacy_v0_capture_10": "value_10pct_eur",
    "legacy_v0_capture_25": "value_25pct_eur",
    "legacy_v0_capture_100": "value_full_eur",
}
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_$]{0,254}")

Query = Callable[[str], pd.DataFrame]


class InvalidTarget(ValueError):
    """FOOTPRINT_DB / FOOTPRINT_SCHEMA is not a plain unquoted identifier."""


@dataclass
class Bundle:
    mode: str  # "v2" or "legacy"
    run: dict[str, Any]
    summary: pd.DataFrame
    ledger: pd.DataFrame
    readiness: pd.DataFrame
    operators: pd.DataFrame
    notices: list[str] = field(default_factory=list)
    insights: pd.DataFrame = field(default_factory=pd.DataFrame)


def target(db: str, schema: str) -> str:
    for label, value in (("FOOTPRINT_DB", db), ("FOOTPRINT_SCHEMA", schema)):
        if not _IDENTIFIER.fullmatch(value or ""):
            raise InvalidTarget(f"{label} must be an unquoted Snowflake identifier.")
    return f"{db}.{schema}"


def column(frame: pd.DataFrame, name: str) -> pd.Series:
    """The named column, or an all-None column when the mart does not carry it."""
    if name in frame.columns:
        return frame[name]
    return pd.Series([None] * len(frame), index=frame.index, dtype="object")


def _read(run_query: Query, location: str, table: str) -> pd.DataFrame:
    frame = run_query(f"select * from {location}.{table}").copy()
    frame.columns = [str(name).lower() for name in frame.columns]
    return frame


def _load_v2(run_query: Query, location: str, run_frame: pd.DataFrame) -> Bundle:
    if len(run_frame) != 1:
        raise RuntimeError(f"{RUN_CONTEXT_TABLE} must contain exactly one row.")
    run = run_frame.iloc[0].to_dict()
    if run.get("contract_version") != "footprint-v2.0":
        raise RuntimeError("Unsupported v2 contract version; no legacy fallback was used.")
    snapshot, policy = run.get("snapshot_id"), run.get("policy_version")
    if is_missing(snapshot) or is_missing(policy):
        raise RuntimeError(f"{RUN_CONTEXT_TABLE} has no snapshot_id or policy_version.")
    frames, notices = {}, []
    for key, table in V2_TABLES.items():
        frame = _read(run_query, location, table)
        if not {"snapshot_id", "policy_version", "merchant"} <= set(frame.columns):
            raise RuntimeError(f"{table} is missing required context columns.")
        pinned = frame[(column(frame, "snapshot_id") == snapshot) & (column(frame, "policy_version") == policy)]
        if len(pinned) < len(frame):
            raise RuntimeError(f"{table} mixes snapshots or policies; publication is incomplete.")
        if key == "summary" and (len(frame) != 9 or frame["merchant"].isna().any() or frame["merchant"].duplicated().any()):
            raise RuntimeError("footprint-v2.0 requires exactly nine unique nonempty steering merchants.")
        frames[key] = pinned.reset_index(drop=True)
    return Bundle(
        "v2", run, frames["summary"], frames["ledger"], frames["readiness"], pd.DataFrame(), notices,
        insights=frames["insights"],
    )


def _legacy_ledger(whitespace: pd.DataFrame) -> pd.DataFrame:
    base = pd.DataFrame({
        "economic_opportunity_id": (
            whitespace["merchant"].astype(str) + "|" + whitespace["country"].astype(str)
            + "|" + column(whitespace, "gap_kind").astype(str)
        ),
        "merchant": whitespace["merchant"],
        "country": whitespace["country"],
        "region": column(whitespace, "region"),
        "initiative": "FOOTPRINT_EXPANSION",
        "opportunity_type": column(whitespace, "gap_kind"),
        "product_scope": "ALL_PRODUCTS",
        "first_year_value_eur": None,
        "first_year_status": "NOT_MODELLED_NO_APPROVED_ROLLOUT",
        "units_basis": "EXTERNAL_UNITS_MINUS_PAYMENT_POINTS",
        "currency_status": "UNVERIFIED_ASSUMED_EUR",
        "source_url": column(whitespace, "source_url"),
        "source_as_of_period": column(whitespace, "as_of_period"),
        "source_admissibility": "NOT_EVALUATED_LEGACY",
        "operator_count": None,
        "snapshot_id": LEGACY_SNAPSHOT,
        "policy_version": LEGACY_POLICY,
    })
    scenarios = [
        base.assign(
            scenario_id=scenario,
            scenario_kind="LEGACY_ILLUSTRATIVE",
            output_class="ILLUSTRATIVE",
            annual_run_rate_value_eur=column(whitespace, value_column),
            value_status="ILLUSTRATIVE_LEGACY_UNVALIDATED",
            capture_fraction=CAPTURE_FRACTIONS[scenario],
            capture_basis="ILLUSTRATIVE_FIXED_SENSITIVITY",
            additional_units=column(whitespace, "gap_units"),
            benchmark_per_unit_eur=column(whitespace, "benchmark_per_store_eur"),
            benchmark_basis="LEGACY_REVENUE_PER_REPORTING_UID",
            qualification_status="NOT_APPLICABLE",
            withheld_reasons=None,
        )
        for scenario, value_column in _LEGACY_VALUE_COLUMNS.items()
    ]
    scenarios.append(base.assign(
        scenario_id=QUALIFIED_SCENARIO,
        scenario_kind="APPROVED_POLICY",
        output_class="WITHHELD",
        annual_run_rate_value_eur=None,
        value_status="WITHHELD_UNTIL_ALL_GATES_PASS",
        capture_fraction=None,
        capture_basis="NOT_APPROVED",
        additional_units=None,
        benchmark_per_unit_eur=None,
        benchmark_basis="NOT_EVALUATED_LEGACY",
        qualification_status="NOT_EVALUATED_LEGACY",
        withheld_reasons="Legacy marts carry no evidence gates",
    ))
    return pd.concat([frame.astype(object) for frame in scenarios], ignore_index=True)


def _legacy_summary(coverage: pd.DataFrame, ledger: pd.DataFrame) -> pd.DataFrame:
    summary = pd.DataFrame({
        "merchant": coverage["merchant"],
        "vertical": column(coverage, "vertical"),
        "merchant_scope_status": "NOT_EVALUATED_LEGACY",
        "active_payment_points": column(coverage, "planet_stores"),
        "payment_point_grain": "SOURCE_UID",
        "served_countries": column(coverage, "planet_countries"),
        "observed_revenue_ttm_eur": None,
        "observed_revenue_status": "NOT_IN_LEGACY_MARTS",
        "observed_revenue_window_start": None,
        "observed_revenue_window_end": None,
        "revenue_data_through": None,
        "shared_uid_revenue_residual_eur": None,
        "currency_status": "UNVERIFIED_ASSUMED_EUR",
        "brand_total_units": column(coverage, "brand_total_units"),
        "brand_total_countries": column(coverage, "brand_total_countries"),
        "brand_source_url": column(coverage, "brand_source_url"),
        "brand_as_of_period": column(coverage, "brand_as_of_period"),
        # The legacy ratio divides independent counts; it is not set coverage.
        "country_coverage_pct": None,
        "country_coverage_status": "LEGACY_COUNT_RATIO_HIDDEN_NOT_SET_COVERAGE",
        "qualified_annual_value_eur": None,
        "qualified_first_year_value_eur": None,
        "qualified_status": "NO_SUPPORTED_TOTAL_YET",
        "illustrative_label": "ILLUSTRATIVE_LEGACY_UNVALIDATED",
        "share_of_wallet_pct": None,
        "share_of_wallet_status": "NOT_AVAILABLE_NO_WALLET_DENOMINATOR",
        "gates_passed": None,
        "gates_failed": None,
        "gates_unknown": None,
        "top_blocker_gate": "V2_MARTS_NOT_BUILT",
        "next_action": "Build the footprint_v2 candidate marts to evaluate evidence gates",
        "snapshot_id": LEGACY_SNAPSHOT,
        "policy_version": LEGACY_POLICY,
    })
    for scenario, summary_column in SUMMARY_ILLUSTRATIVE_COLUMNS.items():
        values = ledger[ledger["scenario_id"] == scenario].groupby("merchant")["annual_run_rate_value_eur"]
        summary[summary_column] = summary["merchant"].map(values.sum(min_count=1))
    return summary


def _load_legacy(run_query: Query, location: str) -> Bundle:
    coverage = _read(run_query, location, LEGACY_TABLES["coverage"])
    whitespace = _read(run_query, location, LEGACY_TABLES["whitespace"])
    notices = []
    try:
        operators = _read(run_query, location, LEGACY_TABLES["operators"])
    except Exception as exc:
        operators = pd.DataFrame()
        notices.append(f"{LEGACY_TABLES['operators']} unavailable ({type(exc).__name__}).")
    ledger = _legacy_ledger(whitespace)
    run = {
        "contract_version": None,
        "snapshot_id": LEGACY_SNAPSHOT,
        "policy_version": LEGACY_POLICY,
        "target_schema": location,
        "revenue_month_completeness_status": "UNVERIFIED",
    }
    return Bundle(
        "legacy", run, _legacy_summary(coverage, ledger), ledger, pd.DataFrame(), operators, notices,
    )


def load_bundle(run_query: Query, db: str, schema: str) -> Bundle:
    """Only an unavailable run-context probe permits a clearly labelled legacy path."""
    location = target(db, schema)
    try:
        run_frame = _read(run_query, location, RUN_CONTEXT_TABLE)
    except Exception as exc:
        reason = type(exc).__name__
        bundle = _load_legacy(run_query, location)
        bundle.notices.insert(0, f"v2 marts not available in {location} ({reason}); run context may be missing or inaccessible. Showing legacy marts.")
        return bundle
    return _load_v2(run_query, location, run_frame)


def session_bundle(
    state: MutableMapping[str, Any],
    loader: Callable[[], Bundle],
    *,
    ttl_seconds: int,
    refresh: bool = False,
    now: float | None = None,
) -> tuple[Bundle, float]:
    """Per-session cache with TTL and explicit refresh; failures are never cached."""
    now = time.time() if now is None else now
    cached = state.get(SESSION_KEY)
    if not refresh and cached is not None and now - cached[0] < ttl_seconds:
        return cached[1], cached[0]
    bundle = loader()
    state[SESSION_KEY] = (now, bundle)
    return bundle, now


# -----------------------------------------------------------------------------
# Candidate study tracks (Tier B, non-sizing) - surfaced entirely apart from the
# v2 contract Bundle above and never merged into it. Each track loads on its own;
# a missing mart (for example in a non-candidate schema) becomes available=False
# plus a notice, never an app error and never a fabricated figure.
# -----------------------------------------------------------------------------
CANDIDATE_TABLES = {
    "footprint_gap": "MART_LEADGEN_MARKET_GAP_OPT15",
    "midmarket": "MART_LEADGEN_MIDMARKET_CROSSSELL_OPT15",
    "ai_mode": "MART_AI_MODE_DISCOVERY_OPT15",
}
CANDIDATE_SESSION_KEY = "_footprint_candidate_tracks"


@dataclass
class CandidateTracks:
    """LEAD_GEN footprint gap, LEAD_GEN mid-market cross-sell and the AI-Mode lane.

    These are Tier-B candidate, non-sizing study layers. available[key] is True when
    the mart exists (even with zero rows, as the key-gated AI-Mode lane does); a
    missing mart yields an empty frame, available[key]=False and a notice.
    """
    footprint_gap: pd.DataFrame
    midmarket: pd.DataFrame
    ai_mode: pd.DataFrame
    available: dict[str, bool] = field(default_factory=dict)
    notices: list[str] = field(default_factory=list)


def load_candidate_tracks(run_query: Query, db: str, schema: str) -> CandidateTracks:
    """Read each candidate mart independently; never raise. A read failure (for
    example the mart is absent in a non-candidate schema) is recorded as unavailable
    so the dashboard keeps working and the tab explains the state instead of erroring."""
    location = target(db, schema)
    frames: dict[str, pd.DataFrame] = {}
    available: dict[str, bool] = {}
    notices: list[str] = []
    for key, table in CANDIDATE_TABLES.items():
        try:
            frames[key] = _read(run_query, location, table)
            available[key] = True
        except Exception as exc:  # absent or inaccessible mart must not break the app
            frames[key] = pd.DataFrame()
            available[key] = False
            notices.append(f"{table} not available in {location} ({type(exc).__name__}).")
    return CandidateTracks(
        frames["footprint_gap"], frames["midmarket"], frames["ai_mode"], available, notices,
    )


def session_tracks(
    state: MutableMapping[str, Any],
    loader: Callable[[], CandidateTracks],
    *,
    ttl_seconds: int,
    refresh: bool = False,
    now: float | None = None,
) -> CandidateTracks:
    """Per-session cache for the candidate tracks, mirroring session_bundle."""
    now = time.time() if now is None else now
    cached = state.get(CANDIDATE_SESSION_KEY)
    if not refresh and cached is not None and now - cached[0] < ttl_seconds:
        return cached[1]
    tracks = loader()
    state[CANDIDATE_SESSION_KEY] = (now, tracks)
    return tracks
