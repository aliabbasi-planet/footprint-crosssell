"""
Footprint cross-sell steering dashboard (contract footprint-v2.0)
=================================================================
Reads <FOOTPRINT_DB>.<FOOTPRINT_SCHEMA> (default DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT):

    MART_RUN_CONTEXT          probed first; pins one snapshot_id / policy_version
    MART_STEERING_SUMMARY     one row per PoC merchant (all nine)
    MART_VALUE_LEDGER         one row per economic opportunity x scenario
    MART_EVIDENCE_READINESS   merchant x gate status, reason and next action

Without a v2 run context the app falls back to the legacy marts, labelled
illustrative/unvalidated. Observed revenue, qualified scenario values,
illustrative sensitivity and withheld/unknown opportunity are shown apart and
never added together; unknown values render as a status, never as zero.
The optional "Ask the analyst" tab calls a configured Cortex Agent; the
dashboard works without it.
"""
from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

APP_DIR = str(Path(__file__).resolve().parent)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from lib import context as ui  # noqa: E402
from lib import data  # noqa: E402
from lib import metrics as m  # noqa: E402

try:
    from lib import agent_client
except Exception as exc:  # chat is optional; the dashboard must keep working
    agent_client = None
    AGENT_IMPORT_ERROR: str | None = type(exc).__name__
else:
    AGENT_IMPORT_ERROR = None

st.set_page_config(
    page_title="Footprint cross-sell steering",
    page_icon=":material/public:",
    layout="wide",
    initial_sidebar_state="expanded",
)

LOG = logging.getLogger("footprint_app")
DB = os.getenv("FOOTPRINT_DB", "DEV_PRESENTATION_AAB")
SCHEMA = os.getenv("FOOTPRINT_SCHEMA", "CROSSSELL_FOOTPRINT")
DATA_TTL_SECONDS = 600
CAPTURE_LABEL = {scenario: label for label, scenario in m.ILLUSTRATIVE_SCENARIOS.items()}
col = data.column
LEGACY_WARNING = (
    "Legacy marts: v2 run context is missing or inaccessible. Every value is ILLUSTRATIVE_LEGACY_UNVALIDATED "
    "(not a forecast, floor or minimum). Legacy count ratios are hidden because they are not set "
    "coverage, and internal counts are payment points (source UIDs), not stores."
)
ILLUSTRATIVE_WARNING = (
    "ILLUSTRATIVE_LEGACY_UNVALIDATED: the old whitespace method (published units minus payment "
    "points, valued at legacy revenue per reporting UID, times a fixed capture). Not a forecast, "
    "floor or minimum, and never added to observed or qualified values."
)
METHOD = """
- **Four separate outputs.** *Observed revenue* is Planet revenue attributed to exactly one
  merchant in the common reference window (not reconciled to Finance; currency unverified,
  assumed EUR). *Qualified scenario* (`qualified_v1`) = eligible additional site-products x
  comparable annual net revenue per site-product x approved capture fraction, and only when
  every mandatory gate passes. *Illustrative sensitivity* is the legacy 10/25/100% method.
  *Withheld/unknown* rows carry NULL values and their exact reasons, never zero.
- **Realised per-point economics (reliable).** Revenue per active payment point and per
  reporting UID are actual, annualised over the observed window. They are a realised unit rate
  at payment-point (source-UID) grain, never a per-store figure, and the Expansion planner sizes
  added *payment points* x an explicit capture - never external store counts. p50/p90 describe
  the current cohort spread, not a forecast interval.
- **First-year value** needs approved rollout cohorts. It is shown apart from the annual
  run-rate and never added to it.
- **Grain.** Internal counts are payment points (source UIDs), not physical sites. Global
  country coverage % exists only for a complete, dated, admissible country list; otherwise its
  status is shown. *Observed-list coverage* is a separate, reliable subset ratio over the
  countries a source names (served INTERSECT list / list), never above 100, carrying its country
  count and admissibility so a sparse secondary list is never read as complete coverage.
- **No double counting.** Totals use one snapshot, policy and scenario with one row per
  economic opportunity. Operators reference opportunities and never add value. Shared-UID
  revenue residuals are disclosed per merchant and are not additive.
- **Share of wallet** stays NOT_AVAILABLE until a compatible wallet denominator exists.
"""


# -----------------------------------------------------------------------------
# Snowflake access: Snowpark session when hosted, Python connector locally.
# -----------------------------------------------------------------------------
def active_session():
    try:
        from snowflake.snowpark.context import get_active_session

        return get_active_session()
    except Exception:
        return None


def run_query(sql: str) -> pd.DataFrame:
    """Uncached read; results are cached per session in st.session_state, not across users."""
    session = active_session()
    if session is not None:
        return session.sql(sql).to_pandas()
    cursor = st.connection("snowflake").raw_connection.cursor()
    try:
        cursor.execute(sql)
        return cursor.fetch_pandas_all()
    finally:
        cursor.close()


def agent_connection():
    """Resolved by the agent client only when a question is actually asked."""
    return active_session() or st.connection("snowflake").raw_connection


HOSTED = active_session() is not None or os.path.exists("/snowflake/session/token")


# -----------------------------------------------------------------------------
# UI helpers
# -----------------------------------------------------------------------------
def kpi(container, label: str, value: str, help: str | None = None) -> None:
    with container.container(border=True):
        st.metric(label, value, help=help)


def download(frame: pd.DataFrame, label: str, filename: str, key: str, context: dict) -> None:
    st.download_button(
        f":material/download: {label}",
        m.export_csv(frame, context),
        file_name=filename,
        mime="text/csv",
        key=key,
    )


def first_value(frame: pd.DataFrame, name: str):
    return next((value for value in col(frame, name) if not m.is_missing(value)), None)


def options(frame: pd.DataFrame, name: str) -> list[str]:
    return sorted(col(frame, name).dropna().astype(str).unique())


def gate_counts(row: pd.Series) -> str:
    counts = [row.get("gates_passed"), row.get("gates_failed"), row.get("gates_unknown")]
    if any(m.is_missing(value) for value in counts):
        return "Not evaluated"
    return " / ".join(str(int(value)) for value in counts)


def agent_setup(bundle: data.Bundle):
    """(client, reason) - reason is None only when chat may be used."""
    if agent_client is None:
        return None, f"Chat is unavailable: the agent client could not be loaded ({AGENT_IMPORT_ERROR})."
    if bundle.mode != "v2":
        return None, "Chat needs the v2 marts and a pinned snapshot; it is disabled for legacy marts."
    config = agent_client.AgentConfig.from_mapping(os.environ, runtime="hosted" if HOSTED else "local")
    client = agent_client.CortexAgentClient(
        config, agent_connection,
        result_validator=m.card_validator([bundle.ledger, bundle.summary, bundle.readiness]),
    )
    return client, client.unavailable_reason


def render_answer(answer) -> None:
    """Status, safe message, figure-masked prose; rows only for independently validated cards."""
    validated = answer.status.value == "VALIDATED"
    (st.success if validated else st.warning)(f"{answer.status.value}: {answer.safe_message}")
    if answer.show_narrative:
        st.caption("Agent narrative, not validated: figures are withheld here. Use validated result rows.")
        st.text(m.withhold_figures(answer.narrative))
    for card in answer.result_cards:
        confirmed = getattr(card, "independently_validated", False) is True
        with st.container(border=True):
            st.text(f"{getattr(card, 'check', 'UNVERIFIED')} | {card.tool_name or card.tool_type} | "
                    f"query ID {card.query_id or 'n/a'} | scope {card.scope_status}")
            if confirmed:
                st.dataframe(pd.DataFrame(list(card.rows), columns=list(card.columns)), hide_index=True)
            else:
                reasons = [*card.scope_details, *(f"missing {name}" for name in card.missing_contract_columns)]
                st.text("Rows withheld: " + ("; ".join(reasons) or
                        "values were not independently re-derived from the dashboard ledger."))
            if card.sql:
                with st.expander("SQL"):
                    st.code(card.sql, language="sql")
    for warning in answer.warnings:
        st.text(f"Warning {warning.code}: {warning.message}")
    if answer.query_ids:
        st.text("Query IDs: " + ", ".join(answer.query_ids))


# -----------------------------------------------------------------------------
# Load (per session, TTL, explicit refresh)
# -----------------------------------------------------------------------------
with st.sidebar:
    st.header("Footprint cross-sell")
    refresh = st.button(":material/refresh: Refresh data", key="refresh_data", width="stretch")

try:
    bundle, loaded_at = data.session_bundle(
        st.session_state,
        lambda: data.load_bundle(run_query, DB, SCHEMA),
        ttl_seconds=DATA_TTL_SECONDS,
        refresh=refresh,
    )
except data.InvalidTarget as exc:
    st.error(str(exc))
    st.stop()
except Exception as exc:
    LOG.warning("Footprint mart load failed (%s)", type(exc).__name__)
    st.error(
        f"Could not load the footprint marts from {DB}.{SCHEMA} ({type(exc).__name__}). Check the "
        "Snowflake connection, role and target schema. The server log records the error type only."
    )
    st.stop()

summary, ledger, readiness, run = bundle.summary, bundle.ledger, bundle.readiness, bundle.run
snapshot_id, policy_id = run.get("snapshot_id"), run.get("policy_version")

# -----------------------------------------------------------------------------
# Filters: one set for every tab; reset touches filter keys only.
# -----------------------------------------------------------------------------
with st.sidebar:
    st.multiselect("Merchant", options(summary, "merchant"), key=ui.FILTER_KEYS["merchant"],
                   placeholder="All merchants")
    st.multiselect("Country", options(ledger, "country"), key=ui.FILTER_KEYS["country"],
                   placeholder="All countries")
    st.multiselect("Region", options(ledger, "region"), key=ui.FILTER_KEYS["region"],
                   placeholder="All regions")
    st.toggle("Show illustrative legacy scenario", key=ui.ILLUSTRATIVE_KEY,
              help="Old 10/25/100% whitespace method. Illustrative and unvalidated.")
    if st.session_state.get(ui.ILLUSTRATIVE_KEY):
        st.radio("Illustrative capture", list(m.ILLUSTRATIVE_SCENARIOS), index=1, key=ui.CAPTURE_KEY)
    st.button(":material/filter_alt_off: Reset filters", key="reset_filters", width="stretch",
              on_click=ui.reset_filters, args=(st.session_state,))
    st.caption(
        f"{bundle.mode.upper()} marts in {DB}.{SCHEMA}. Loaded {datetime.fromtimestamp(loaded_at):%H:%M:%S} "
        f"and kept for this session for {DATA_TTL_SECONDS // 60} minutes."
    )

filters = ui.current_filters(st.session_state)
scenario_id = ui.active_scenario(st.session_state)
illustrative_on = scenario_id != m.QUALIFIED_SCENARIO
context_text = ui.describe(snapshot_id, scenario_id, policy_id, filters)
export_context = {
    "app_mode": bundle.mode,
    "contract_version": run.get("contract_version"),
    "snapshot_id": snapshot_id,
    "policy_version": policy_id,
    "scenario_id": scenario_id,
    "filters": context_text,
    "exported_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
}
ui.ensure_chat(st.session_state)
chat_cleared = ui.sync_chat_context(st.session_state, ui.fingerprint(snapshot_id, scenario_id, policy_id, filters))
merchant_view, _ = m.apply_filters(summary, {"merchant": filters["merchant"]})

st.title("Footprint cross-sell steering")
st.caption(f"Context: {context_text}")
if bundle.mode == "legacy":
    st.warning(LEGACY_WARNING, icon=":material/warning:")
for notice in bundle.notices:
    st.caption(notice)

tab_summary, tab_opps, tab_evidence, tab_chat = st.tabs([
    ":material/dashboard: Steering summary",
    ":material/target: Opportunities",
    ":material/fact_check: Evidence & method",
    ":material/forum: Ask the analyst",
])

# -----------------------------------------------------------------------------
# Steering summary: all nine merchant rows unless the merchant filter narrows them.
# -----------------------------------------------------------------------------
with tab_summary:
    if filters["country"] or filters["region"]:
        st.info(
            "These merchant rows are portfolio-global: country and region filters do not change them. "
            "Filtered monetary facts are on the Opportunities tab, computed from the value ledger.",
            icon=":material/public:",
        )
    headline = m.summary_headline(merchant_view)
    partial = headline["status"] == "QUALIFIED_PARTIAL"
    c1, c2, c3, c4 = st.columns(4)
    kpi(c1, "Merchants in view", m.fmt_count(len(merchant_view)))
    kpi(c2, "Observed revenue (unreconciled)",
        m.fmt_eur(m.null_safe_sum(col(merchant_view, "observed_revenue_ttm_eur")), "Not observed"),
        help="Revenue attributed to exactly one merchant in the common window. Currency unverified "
             "(assumed EUR), not reconciled to Finance, never added to opportunity values.")
    kpi(c3, "Qualified annual run-rate" + (" (partial)" if partial else ""),
        m.fmt_eur(headline["annual"], m.NO_SUPPORTED_TOTAL),
        help="Sum of qualified_v1 opportunities whose every mandatory gate passed. Not a floor or minimum.")
    kpi(c4, "Qualified first-year", m.fmt_eur(headline["first_year"], "Not modelled"),
        help="Needs approved rollout cohorts. Kept apart from the annual run-rate, never added to it.")
    r1, r2, r3 = st.columns(3)
    rate_active = m.blended_rate(col(merchant_view, "observed_revenue_ttm_eur"),
                                 col(merchant_view, "active_payment_points"))
    rate_uid = m.blended_rate(col(merchant_view, "observed_revenue_ttm_eur"),
                              col(merchant_view, "reporting_uids"))
    kpi(r1, "Revenue / active payment point (annualised)", m.fmt_eur(rate_active, "Not observed"),
        help="Portfolio realised revenue divided by active payment points (source UIDs, not stores). "
             "Assumed EUR, unreconciled. A realised unit rate, not a forecast or a per-store figure.")
    kpi(r2, "Revenue / reporting UID (annualised)", m.fmt_eur(rate_uid, "Not observed"),
        help="Realised revenue divided by the payment points that actually reported revenue - an upper "
             "reference for a point that is actively transacting.")
    kpi(r3, "Active payment points in view",
        m.fmt_count(m.null_safe_sum(col(merchant_view, "active_payment_points"))),
        help="Source UIDs with activity, not physical stores or hotels.")
    statuses = col(merchant_view, "observed_revenue_status").fillna("UNKNOWN").value_counts()
    st.caption(
        f"Observed window {first_value(merchant_view, 'observed_revenue_window_start') or 'n/a'} to "
        f"{first_value(merchant_view, 'observed_revenue_window_end') or 'n/a'}; currency "
        f"{first_value(merchant_view, 'currency_status') or 'UNVERIFIED'}; "
        + ", ".join(f"{status} x{count}" for status, count in statuses.items())
        + ". Share of wallet: not available (no compatible wallet denominator)."
    )
    if partial:
        st.caption(
            f"Partial subtotal. Included: {', '.join(headline['included'])}. No supported value: "
            f"{', '.join(headline['excluded']) or 'none'}. Not a full nine-merchant total, floor or minimum."
        )
    table = pd.DataFrame({
        "Merchant": col(merchant_view, "merchant"),
        "Scope": col(merchant_view, "merchant_scope_status"),
        "Payment points (source UIDs, not stores)": col(merchant_view, "active_payment_points"),
        "Served countries": col(merchant_view, "served_countries"),
        "Observed revenue": col(merchant_view, "observed_revenue_ttm_eur").map(lambda v: m.fmt_eur(v, "Not observed")),
        "Observed status": col(merchant_view, "observed_revenue_status"),
        "Revenue / active point": col(merchant_view, "observed_annual_rate_per_active_point_eur").map(
            lambda v: m.fmt_eur(v, "Not observed")),
        "Revenue / reporting UID": col(merchant_view, "observed_annual_rate_per_reporting_uid_eur").map(
            lambda v: m.fmt_eur(v, "Not observed")),
        "Rate support": col(merchant_view, "observed_rate_status"),
        "Data through": col(merchant_view, "revenue_data_through"),
        "Shared-UID residual (not additive)": col(merchant_view, "shared_uid_revenue_residual_eur").map(
            lambda v: m.fmt_eur(v, "None disclosed")),
        "Published units": col(merchant_view, "brand_total_units").map(m.fmt_count),
        "Published unit type": col(merchant_view, "brand_unit_type"),
        "Published units qualifier": col(merchant_view, "brand_units_qualifier"),
        "Published units evidence": col(merchant_view, "brand_units_admissibility"),
        "Country coverage (gated, complete list)": [m.coverage_text(p, s) for p, s in zip(
            col(merchant_view, "country_coverage_pct"), col(merchant_view, "country_coverage_status"))],
        "Observed-list coverage": [m.observed_list_coverage_text(p, c, a) for p, c, a in zip(
            col(merchant_view, "observed_list_coverage_pct"),
            col(merchant_view, "observed_list_country_count"),
            col(merchant_view, "observed_list_admissibility"))],
        "Listed-unserved (named)": col(merchant_view, "listed_unserved_observed_countries"),
        "Qualified annual": col(merchant_view, "qualified_annual_value_eur").map(
            lambda v: m.fmt_eur(v, m.NO_SUPPORTED_TOTAL)),
        "Qualified first-year": col(merchant_view, "qualified_first_year_value_eur").map(
            lambda v: m.fmt_eur(v, "Not modelled")),
        "Qualified status": col(merchant_view, "qualified_status"),
        "Gates pass / fail / unknown": [gate_counts(row) for _, row in merchant_view.iterrows()],
        "Top blocker": col(merchant_view, "top_blocker_gate"),
        "Next action": col(merchant_view, "next_action"),
    })
    st.dataframe(table, hide_index=True, width="stretch")
    download(merchant_view, "Download steering summary (CSV)", "steering_summary.csv", "dl_summary",
             {**export_context, "summary_scope": "merchant filter only; country/region filters not applicable"})
    if illustrative_on:
        with st.container(border=True):
            label = CAPTURE_LABEL[scenario_id]
            st.subheader(f"Illustrative legacy scenario: {label}")
            st.warning(ILLUSTRATIVE_WARNING, icon=":material/science:")
            values = col(merchant_view, m.SUMMARY_ILLUSTRATIVE_COLUMNS[scenario_id])
            kpi(st, f"Illustrative annual value, all merchants in view ({label})",
                m.fmt_eur(m.null_safe_sum(values), "Not computable"))
            st.dataframe(pd.DataFrame({
                "Merchant": col(merchant_view, "merchant"),
                "Illustrative annual value": values.map(lambda v: m.fmt_eur(v, "Not computable")),
            }), hide_index=True, width="stretch")

# -----------------------------------------------------------------------------
# Opportunities: the value ledger, one scenario, every filter applied.
# -----------------------------------------------------------------------------
with tab_opps:
    try:
        opps, duplicates = m.scenario_view(ledger, scenario_id, filters)
    except ValueError as exc:
        st.error(str(exc))
        opps, duplicates = ledger.iloc[0:0], 0
    if duplicates:
        st.warning(f"{duplicates} duplicate ledger row(s) for the same economic opportunity were ignored.")
    head = m.scenario_headline(opps, scenario_id)
    c1, c2, c3 = st.columns(3)
    if illustrative_on:
        kpi(c1, f"Illustrative annual value ({CAPTURE_LABEL[scenario_id]})",
            m.fmt_eur(head["annual"], "No opportunities in view" if opps.empty else "Not computable"),
            help="Legacy method, unvalidated. Not a forecast, floor or minimum.")
        kpi(c2, "Opportunities in view", m.fmt_count(len(opps)))
        kpi(c3, "With an illustrative value", f"{head['counted']} of {head['total']}")
        st.warning(ILLUSTRATIVE_WARNING, icon=":material/science:")
    else:
        partial = head["status"] == "QUALIFIED_PARTIAL"
        kpi(c1, "Qualified annual run-rate (filtered)" + (" (partial)" if partial else ""),
            m.fmt_eur(head["annual"], m.NO_SUPPORTED_TOTAL),
            help="QUALIFIED qualified_v1 rows only; withheld rows contribute nothing and are not zero.")
        kpi(c2, "Qualified first-year (filtered)", m.fmt_eur(head["first_year"], "Not modelled"))
        kpi(c3, "Qualified / withheld opportunities", f"{head['counted']} / {head['total'] - head['counted']}")
        if partial:
            st.caption(
                f"Partial subtotal for {', '.join(head['included'])}. Withheld: {', '.join(head['excluded'])}. "
                "Not a full total, floor or minimum."
            )
    with st.expander("Expansion planner (realised per-point economics)", icon=":material/calculate:"):
        st.caption(
            "Size a hypothetical expansion in PAYMENT POINTS (source UIDs), not stores, from this merchant's "
            "own realised revenue per point. Every figure is actual data except the two inputs you set. "
            "This is a transparent sensitivity, not a forecast, floor or Finance-approved total."
        )
        planner_opts = m.apply_filters(summary, {"merchant": filters["merchant"]})[0]
        planner_choices = options(planner_opts, "merchant")
        if not planner_choices:
            st.info("No merchant in view to plan.")
        else:
            who = st.selectbox("Merchant", planner_choices, key="planner_merchant")
            prow = planner_opts[planner_opts["merchant"].astype(str) == who].iloc[0]
            rate_active = prow.get("observed_annual_rate_per_active_point_eur")
            rate_uid = prow.get("observed_annual_rate_per_reporting_uid_eur")
            rate_status = prow.get("observed_rate_status")
            if m.is_missing(rate_active):
                st.info(f"No observed per-point rate for {who} ({rate_status or 'NOT_OBSERVED'}); nothing to size.")
            else:
                pcol, ccol = st.columns(2)
                added_points = pcol.number_input("Additional comparable payment points", min_value=0,
                                                 value=100, step=10, key="planner_points")
                capture_pct = ccol.slider("Capture of the realised rate (%)", 0, 100, 100, key="planner_capture")
                band = m.expansion_band(rate_active, rate_uid, added_points, capture_pct / 100)
                b1, b2, b3 = st.columns(3)
                kpi(b1, "Per active point (annualised)", m.fmt_eur(rate_active, "Not observed"))
                kpi(b2, "Per reporting UID (annualised)", m.fmt_eur(rate_uid, "Not observed"))
                kpi(b3, "Indicative added revenue (band)",
                    "Not computable" if band is None else f"{m.fmt_eur(band['low'])} \u2013 {m.fmt_eur(band['high'])}")
                st.caption(
                    f"{who}: {m.fmt_count(prow.get('active_payment_points'))} active points today earning "
                    f"{m.fmt_eur(prow.get('observed_revenue_ttm_eur'), 'not observed')} (window). Per-point "
                    f"dispersion p50 {m.fmt_eur(prow.get('observed_annual_uid_p50_eur'))}, "
                    f"p90 {m.fmt_eur(prow.get('observed_annual_uid_p90_eur'))}. Band = realised rate "
                    f"\u00d7 {m.fmt_count(added_points)} points \u00d7 {capture_pct}% capture; the low bound uses "
                    f"the per-active-point rate, the high bound the per-reporting-UID rate. Rate support: "
                    f"{rate_status}. Currency assumed EUR, unreconciled; not a forecast."
                )
    if opps.empty:
        st.info("No ledger opportunities match the current filters.")
    else:
        shown = opps.assign(annual_value=opps["annual_run_rate_value_eur"].map(
            lambda v: m.fmt_eur(v, "Not computable" if illustrative_on else "Withheld")))
        columns = [
            "merchant", "country", "region", "opportunity_type", "output_class", "annual_value", "value_status",
            "qualification_status", "withheld_reasons", "capture_basis", "units_basis", "benchmark_basis",
            "first_year_status", "operator_count", "source_url", "source_as_of_period", "source_admissibility",
        ]
        st.dataframe(
            shown[[name for name in columns if name in shown.columns]], hide_index=True, width="stretch",
            column_config={
                "annual_value": st.column_config.TextColumn("Annual value"),
                "operator_count": st.column_config.NumberColumn("Operators (reference only)"),
                "source_url": st.column_config.LinkColumn("Source", display_text="open"),
            },
        )
        with st.expander("How calculated", icon=":material/calculate:"):
            labels = (opps["merchant"].astype(str) + " \u00b7 " + opps["country"].astype(str) + " \u00b7 "
                      + col(opps, "opportunity_type").astype(str)).tolist()
            choice = st.selectbox("Opportunity", range(len(opps)), format_func=labels.__getitem__)
            st.dataframe(m.explain_row(opps.iloc[choice].to_dict()), hide_index=True, width="stretch")
            st.caption(f"Run {run.get('invocation_id') or 'n/a'}, built {run.get('built_at') or 'n/a'}.")
        download(opps, "Download opportunities (CSV)", "value_ledger_view.csv", "dl_ledger", export_context)
    if bundle.mode == "legacy" and not bundle.operators.empty:
        with st.expander("Operator leads (legacy reference only)"):
            st.caption("Operators reference country opportunities; their values are not an extra revenue "
                       "stream and are neither shown nor summed.")
            operators = bundle.operators.drop(columns=[c for c in bundle.operators.columns if c.endswith("_eur")])
            st.dataframe(m.apply_filters(operators, filters)[0], hide_index=True, width="stretch")

# -----------------------------------------------------------------------------
# Evidence & method: gates, citations, run context, deterministic method notes.
# -----------------------------------------------------------------------------
with tab_evidence:
    st.subheader("Evidence gates")
    gates = m.apply_filters(readiness, {"merchant": filters["merchant"]})[0] if not readiness.empty else readiness
    if gates.empty:
        st.info("Evidence gates are not available here. Build the footprint_v2 candidate marts to evaluate them.")
    else:
        gates = gates.sort_values(["merchant", "gate_order"])
        order = gates.drop_duplicates("gate_id").sort_values("gate_order")["gate_id"].tolist()
        matrix = gates.pivot_table(index="merchant", columns="gate_id", values="gate_status", aggfunc="first")
        st.dataframe(matrix.reindex(columns=order), width="stretch")
        st.caption("Every mandatory gate must PASS before a value qualifies. UNKNOWN means no evidence or approval "
                   "yet, never a pass. COUNTRY_LIST_COMPLETENESS gates global coverage only; WALLET_DENOMINATOR "
                   "gates share of wallet only.")
        detail = ["merchant", "gate_id", "gate_name", "gate_kind", "is_mandatory_for_qualification", "gate_status",
                  "status_reason", "evidence_ref", "reviewer_role", "reviewed_at", "owner_role", "blocks",
                  "next_action"]
        st.dataframe(gates[[name for name in detail if name in gates.columns]], hide_index=True, width="stretch")
        download(gates, "Download evidence gates (CSV)", "evidence_readiness.csv", "dl_gates", export_context)
    st.subheader("Citations")
    st.dataframe(pd.DataFrame({
        "merchant": col(merchant_view, "merchant"),
        "brand source": col(merchant_view, "brand_source_url"),
        "as of": col(merchant_view, "brand_as_of_period"),
        "units admissibility": col(merchant_view, "brand_units_admissibility"),
        "units qualifier": col(merchant_view, "brand_units_qualifier"),
        "unit type": col(merchant_view, "brand_unit_type"),
        "countries admissibility": col(merchant_view, "brand_countries_admissibility"),
        "country list": col(merchant_view, "country_list_status"),
    }), hide_index=True, width="stretch",
        column_config={"brand source": st.column_config.LinkColumn("Brand source", display_text="open")})
    country_sources = m.apply_filters(ledger, filters)[0]
    country_sources = country_sources[[name for name in (
        "merchant", "country", "source_url", "source_as_of_period", "source_admissibility",
    ) if name in country_sources.columns]].dropna(subset=["source_url"]).drop_duplicates()
    st.dataframe(country_sources, hide_index=True, width="stretch",
                 column_config={"source_url": st.column_config.LinkColumn("Country source", display_text="open")})
    st.subheader("Method")
    st.markdown(METHOD)
    with st.expander("Run context", icon=":material/info:"):
        st.dataframe(pd.DataFrame({"field": list(run), "value": [str(value) for value in run.values()]}),
                     hide_index=True, width="stretch")

# -----------------------------------------------------------------------------
# Ask the analyst: optional Cortex Agent chat pinned to the dashboard context.
# -----------------------------------------------------------------------------
with tab_chat:
    client, unavailable = agent_setup(bundle)
    st.caption(f"Pinned context: {context_text}")
    if chat_cleared:
        st.info("The dashboard context changed, so the earlier conversation was cleared to avoid mixing scopes.")
    if unavailable:
        st.info(unavailable, icon=":material/chat_error:")
    st.button(":material/delete_sweep: Clear chat", key="clear_chat", on_click=ui.clear_chat,
              args=(st.session_state,))
    history = st.container()
    question = st.chat_input("Ask about the current scope", key="chat_question", disabled=unavailable is not None)
    with history:
        for message in st.session_state[ui.CHAT_MESSAGES]:
            with st.chat_message(message["role"]):
                if message["role"] == "user":
                    st.text(message["content"])
                else:
                    render_answer(message["answer"])
        if question and unavailable is None:
            with st.chat_message("user"):
                st.text(question)
            with st.chat_message("assistant"):
                try:
                    pinned = agent_client.AnalysisContext(
                        snapshot_id=str(snapshot_id), scenario_id=scenario_id, policy_version=str(policy_id),
                        filters={key: values for key, values in filters.items() if values},
                    )
                    with st.spinner("Asking the Cortex Agent..."):
                        answer = client.ask(question, context=pinned, history=list(st.session_state[ui.CHAT_TURNS]))
                except Exception as exc:
                    LOG.warning("Agent request failed before an answer (%s)", type(exc).__name__)
                    st.warning(f"The question was not answered ({type(exc).__name__}). No figures are shown.")
                else:
                    render_answer(answer)
                    st.session_state[ui.CHAT_MESSAGES] = [
                        *st.session_state[ui.CHAT_MESSAGES],
                        {"role": "user", "content": question},
                        {"role": "assistant", "answer": answer},
                    ]
                    st.session_state[ui.CHAT_TURNS] = [*st.session_state[ui.CHAT_TURNS], answer.to_turn()]
