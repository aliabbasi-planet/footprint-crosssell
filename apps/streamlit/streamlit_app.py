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

import altair as alt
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
- **Scale economics (observed).** *Processed volume (GMV)* is the payment volume Planet runs for a merchant;
  *Planet fee revenue* is the slice Planet earns on it; the *take rate* = fee / GMV is a real observed ratio
  (not an assumption). GMV and fee stay unreconciled/assumed-EUR and are never added to qualified or
  illustrative values. The GMV->fee planner sizes added *payment points* x observed GMV per point x your
  capture = added GMV, x the take rate = added fee.
- **Insights narrative (LLM framing, not figures).** The Insights tab explanation is written by a Snowflake
  Cortex model from each merchant's own observed figures and names the evidence source; it adds wording only.
  Every number it mentions is one of the observed facts shown beside it, and the exact fact block passed to
  the model is displayed for audit. If the model is unavailable, a deterministic fallback built from the same
  facts is shown instead and labelled as such.
"""

CANDIDATE_BANNER = (
    "Tier-B candidate track - non-sizing. Source: third-party / AI compilation (SerpAPI "
    "Google + AI ICP via AI_WORKSPACE.LEAD_GEN). Every row is qualifies_for_sizing=false / "
    "qualification_status=WITHHELD. These are counts and signals - a where-to-hunt map - kept "
    "entirely separate from the Option A sizing marts and never added to them."
)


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


DEFAULT_AGENT_NAME = "AGENT_FOOTPRINT_ANALYST"
DEFAULT_AGENT_VERSION = "VERSION$2"


def agent_env() -> dict[str, str]:
    """Environment for the agent config, defaulting the FQN/version to the agent
    deployed alongside the marts we load so chat works out of the box. An explicit
    FOOTPRINT_AGENT_FQN still overrides, and the forbidden-FQN guard still applies."""
    env = dict(os.environ)
    env.setdefault("FOOTPRINT_AGENT_FQN", f"{DB}.{SCHEMA}.{DEFAULT_AGENT_NAME}")
    env.setdefault("FOOTPRINT_AGENT_VERSION", DEFAULT_AGENT_VERSION)
    return env


def agent_setup(bundle: data.Bundle):
    """(client, reason) - reason is None only when chat may be used."""
    if agent_client is None:
        return None, f"Chat is unavailable: the agent client could not be loaded ({AGENT_IMPORT_ERROR})."
    if bundle.mode != "v2":
        return None, "Chat needs the v2 marts and a pinned snapshot; it is disabled for legacy marts."
    config = agent_client.AgentConfig.from_mapping(agent_env(), runtime="hosted" if HOSTED else "local")
    client = agent_client.CortexAgentClient(
        config, agent_connection,
        result_validator=m.card_validator([bundle.ledger, bundle.summary, bundle.readiness]),
    )
    return client, client.unavailable_reason


def render_answer(answer) -> None:
    """Show the agent's narrative answer and its scope-matched, read-only result
    rows, clearly badged as agent-generated and NOT independently re-derived. Rows
    are still withheld for writes, scope mismatches and truncated results. The
    generating SQL is always shown so the figures are reproducible."""
    validated = answer.status.value == "VALIDATED"
    (st.success if validated else st.info)(f"{answer.status.value}: {answer.safe_message}")
    prose = (getattr(answer, "narrative_raw", "") or answer.narrative or "").strip()
    if prose:
        st.caption(
            "Agent-generated answer. The figures are the agent's own query output (shown with its SQL "
            "below), not independently re-derived against the dashboard ledger - cross-check on the "
            "Steering summary / Insights tabs for sign-off."
        )
        st.markdown(prose)
    for card in answer.result_cards:
        confirmed = getattr(card, "independently_validated", False) is True
        read_only = getattr(card, "read_only_sql", False) is True
        truncated = getattr(card, "truncated", False) is True
        scope_mismatch = card.scope_status == agent_client.SCOPE_MISMATCH
        showable = bool(card.rows) and read_only and not truncated and not scope_mismatch
        badge = ("INDEPENDENTLY_VALIDATED" if confirmed
                 else "AGENT_COMPUTED_NOT_RE-DERIVED" if showable
                 else "WITHHELD")
        with st.container(border=True):
            st.text(f"{badge} | {card.tool_name or card.tool_type} | "
                    f"query ID {card.query_id or 'n/a'} | scope {card.scope_status}")
            if confirmed or showable:
                st.dataframe(pd.DataFrame(list(card.rows), columns=list(card.columns)), hide_index=True)
                if not confirmed:
                    st.caption("Shown as returned by the agent's read-only, scope-matched query; figures "
                               "are the agent's output, not re-derived from the dashboard ledger.")
            else:
                reasons = [*card.scope_details, *(f"missing {name}" for name in card.missing_contract_columns)]
                if not read_only:
                    reasons.append("query is not read-only")
                if scope_mismatch:
                    reasons.append("result scope does not match the pinned dashboard scope")
                if truncated:
                    reasons.append("result was truncated")
                st.text("Rows withheld: " + ("; ".join(reasons) or "no rows were returned."))
            if card.sql:
                with st.expander("SQL to reproduce", expanded=True):
                    st.code(card.sql, language="sql")
    for warning in answer.warnings:
        st.text(f"Warning {warning.code}: {warning.message}")
    if answer.query_ids:
        st.text("Query IDs: " + ", ".join(answer.query_ids))


# -----------------------------------------------------------------------------
# Candidate study tracks (Tier B, non-sizing): rendered apart from the v2 marts.
# -----------------------------------------------------------------------------
MIDMARKET_DETAIL_CAP = 2000


def _candidate_unavailable(tracks: data.CandidateTracks, table_label: str) -> None:
    st.info(
        f"{table_label} is not available in {DB}.{SCHEMA}. This Tier-B candidate track populates "
        "only in the OPT15 candidate schema - set FOOTPRINT_SCHEMA=CROSSSELL_FOOTPRINT_OPT15 and "
        "build the candidate marts.",
        icon=":material/info:",
    )
    for notice in tracks.notices:
        if table_label in notice:
            st.caption(notice)


def _candidate_export_context(export_context: dict, track: str, basis: str | None = None) -> dict:
    """Export header for a candidate CSV: no v2 snapshot/scenario, explicit non-sizing."""
    context = {
        "track": track,
        "tier": "B_CANDIDATE_NON_SIZING",
        "qualification": "WITHHELD",
        "exported_at_utc": export_context.get("exported_at_utc"),
    }
    if basis:
        context["basis"] = basis
    return context


def render_footprint_gap(tracks: data.CandidateTracks, export_context: dict) -> None:
    st.subheader("Footprint market gap - LEAD_GEN surveyed universe")
    st.caption(
        "A separate, count-based 'where to hunt' map over the sister team's surveyed universe "
        "(SerpAPI Google + AI ICP via AI_WORKSPACE.LEAD_GEN), reconciled to Planet client names. "
        "It is a prospect census, not a dense store footprint, and is independent of the sidebar "
        "PoC filters and of the Option A sizing."
    )
    if not tracks.available.get("footprint_gap"):
        _candidate_unavailable(tracks, "MART_LEADGEN_MARKET_GAP_OPT15")
        return
    gap = tracks.footprint_gap
    st.warning(CANDIDATE_BANNER, icon=":material/science:")
    if gap.empty:
        st.info("The footprint-gap mart has no rows yet.")
        return
    fc = st.columns(2)
    countries = fc[0].multiselect("Country", options(gap, "country"), key="fp_country",
                                  placeholder="All countries")
    verticals = fc[1].multiselect("Vertical", options(gap, "vertical"), key="fp_vertical",
                                  placeholder="All verticals")
    view = gap.copy()
    if countries:
        view = view[view["country"].astype(str).isin(countries)]
    if verticals:
        view = view[view["vertical"].astype(str).isin(verticals)]
    view = view.reset_index(drop=True)
    k = st.columns(5)
    kpi(k[0], "Surveyed places", m.fmt_count(m.null_safe_sum(col(view, "surveyed_places"))),
        help="Places observed in the LEAD_GEN survey. A prospect-census count, not a dense store footprint.")
    kpi(k[1], "Uncovered (net-new)", m.fmt_count(m.null_safe_sum(col(view, "uncovered_places"))),
        help="Surveyed places confirmed with no Planet relationship. A count, non-sizing: no value is implied.")
    kpi(k[2], "ICP-qualified uncovered", m.fmt_count(m.null_safe_sum(col(view, "icp_qualified_uncovered"))),
        help="Uncovered places whose AI ICP score clears the sister team's qualification threshold.")
    kpi(k[3], "Reachable uncovered", m.fmt_count(m.null_safe_sum(col(view, "reachable_uncovered"))),
        help="Uncovered places that also carry a contact signal in the surveyed data.")
    kpi(k[4], "Country x vertical cells", m.fmt_count(len(view)))
    s = st.columns(3)
    kpi(s[0], "Tax-free signal places", m.fmt_count(m.null_safe_sum(col(view, "taxfree_signal_places"))))
    kpi(s[1], "Payments signal places", m.fmt_count(m.null_safe_sum(col(view, "payments_signal_places"))))
    kpi(s[2], "Competitor-provider places", m.fmt_count(m.null_safe_sum(col(view, "competitor_provider_places"))))
    top = (view.assign(cell=view["country"].astype(str) + " \u00b7 " + view["vertical"].astype(str))
           .sort_values("uncovered_places", ascending=False).head(12))
    if not top.empty:
        chart = alt.Chart(top).mark_bar().encode(
            x=alt.X("uncovered_places:Q", title="Uncovered places (count, non-sizing)"),
            y=alt.Y("cell:N", sort="-x", title=None),
            tooltip=["cell", "uncovered_places", "icp_qualified_uncovered", "reachable_uncovered"],
        ).properties(height=360, width="container")
        st.altair_chart(chart)
    table = pd.DataFrame({
        "Country": col(view, "country"),
        "Vertical": col(view, "vertical"),
        "Surveyed": col(view, "surveyed_places").map(m.fmt_count),
        "Uncovered (net-new)": col(view, "uncovered_places").map(m.fmt_count),
        "ICP-qualified": col(view, "icp_qualified_uncovered").map(m.fmt_count),
        "Reachable": col(view, "reachable_uncovered").map(m.fmt_count),
        "Existing-client": col(view, "existing_client_places").map(m.fmt_count),
        "Review-client": col(view, "review_client_places").map(m.fmt_count),
        "Tax-free sig": col(view, "taxfree_signal_places").map(m.fmt_count),
        "Payments sig": col(view, "payments_signal_places").map(m.fmt_count),
        "Competitor prov": col(view, "competitor_provider_places").map(m.fmt_count),
        "Penetration %": col(view, "surveyed_penetration_pct").map(lambda v: m.fmt_pct(v, "n/a", digits=1)),
        "Sizing": col(view, "qualification_status"),
    })
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption(
        f"Source: {first_value(gap, 'source_name') or 'n/a'} \u00b7 basis: "
        f"{first_value(gap, 'market_gap_basis') or 'n/a'}"
    )
    download(view, "Download footprint gap (CSV)", "leadgen_footprint_gap.csv", "dl_fp_gap",
             _candidate_export_context(export_context, "leadgen_footprint_gap_non_sizing",
                                       first_value(gap, "market_gap_basis")))


def render_midmarket(tracks: data.CandidateTracks, export_context: dict) -> None:
    st.subheader("Mid-market cross-sell - LEAD_GEN eligible product gaps")
    st.caption(
        "Eligibility-gated cross-sell over the LEAD_GEN surveyed brands: one row per brand x country "
        "x eligible product family, with the AI/third-party wedge and the go-to-market motion. "
        "Independent of the sidebar PoC filters and never blended with the sizing marts."
    )
    if not tracks.available.get("midmarket"):
        _candidate_unavailable(tracks, "MART_LEADGEN_MIDMARKET_CROSSSELL_OPT15")
        return
    mm = tracks.midmarket
    st.warning(CANDIDATE_BANNER, icon=":material/science:")
    if mm.empty:
        st.info("The mid-market cross-sell mart has no rows yet.")
        return
    st.markdown("**Wedge x motion (rows / distinct brands)**")
    pivot = (mm.groupby(["crosssell_wedge", "motion"])
             .agg(rows=("brand_key", "size"), brands=("brand_key", "nunique"))
             .reset_index().sort_values("rows", ascending=False))
    st.dataframe(pivot.rename(columns={
        "crosssell_wedge": "Wedge", "motion": "Motion", "rows": "Rows", "brands": "Brands"}),
        hide_index=True, width="stretch")
    f = st.columns(3)
    wedges = f[0].multiselect("Wedge", options(mm, "crosssell_wedge"), key="mm_wedge", placeholder="All wedges")
    motions = f[1].multiselect("Motion", options(mm, "motion"), key="mm_motion", placeholder="All motions")
    families = f[2].multiselect("Product family", options(mm, "product_family"), key="mm_family",
                                placeholder="All families")
    g = st.columns(3)
    countries = g[0].multiselect("Country", options(mm, "country"), key="mm_country", placeholder="All countries")
    verticals = g[1].multiselect("Vertical", options(mm, "vertical"), key="mm_vertical", placeholder="All verticals")
    signalled_only = g[2].toggle("Signalled only", key="mm_signalled",
                                 help="Exclude ELIGIBLE_NO_SIGNAL rows (keep tax-free / payments / competitor signals).")
    view = mm.copy()
    for column, chosen in (("crosssell_wedge", wedges), ("motion", motions), ("product_family", families),
                           ("country", countries), ("vertical", verticals)):
        if chosen:
            view = view[view[column].astype(str).isin(chosen)]
    if signalled_only:
        view = view[view["crosssell_wedge"].astype(str) != "ELIGIBLE_NO_SIGNAL"]
    view = view.reset_index(drop=True)
    k = st.columns(4)
    kpi(k[0], "Rows in view", m.fmt_count(len(view)))
    kpi(k[1], "Distinct brands", m.fmt_count(col(view, "brand_key").nunique()))
    signalled = view[col(view, "crosssell_wedge").astype(str) != "ELIGIBLE_NO_SIGNAL"]
    kpi(k[2], "Signalled rows", m.fmt_count(len(signalled)),
        help="Rows carrying a tax-free, payments or competitor-provider signal.")
    displace = view[col(view, "crosssell_wedge").astype(str) == "DISPLACE_COMPETITOR_PROVIDER"]
    kpi(k[3], "Competitor-displacement leads", m.fmt_count(len(displace)),
        help="A named competitor provider appears in the surveyed rationale - the sharpest leads.")
    if not displace.empty:
        st.markdown("**Competitor-displacement leads (named competitor in rationale)**")
        st.dataframe(pd.DataFrame({
            "Brand": col(displace, "prospect_name"),
            "Country": col(displace, "country"),
            "Product": col(displace, "product_family"),
            "Competitor": col(displace, "competitor_provider"),
            "Motion": col(displace, "motion"),
            "ICP": col(displace, "icp_score").map(m.fmt_count),
        }), hide_index=True, width="stretch")
    st.markdown("**Opportunities in view**")
    shown = view.head(MIDMARKET_DETAIL_CAP)
    st.dataframe(pd.DataFrame({
        "Brand": col(shown, "prospect_name"),
        "Country": col(shown, "country"),
        "Vertical": col(shown, "vertical"),
        "Product family": col(shown, "product_family"),
        "Wedge": col(shown, "crosssell_wedge"),
        "Motion": col(shown, "motion"),
        "Competitor": col(shown, "competitor_provider"),
        "Tax-free sig": col(shown, "taxfree_signal"),
        "Payments sig": col(shown, "payments_signal"),
        "ICP": col(shown, "icp_score").map(m.fmt_count),
        "Revenue basis": col(shown, "revenue_basis"),
        "Sizing": ["non-sizing (WITHHELD)"] * len(shown),
    }), hide_index=True, width="stretch")
    if len(view) > MIDMARKET_DETAIL_CAP:
        st.caption(
            f"Showing the first {MIDMARKET_DETAIL_CAP:,} of {len(view):,} rows. Narrow with the filters "
            "above, or download the full filtered set below."
        )
    with st.expander("Explainability (per opportunity)", icon=":material/fact_check:"):
        if view.empty:
            st.caption("No rows in view.")
        else:
            labels = (view["prospect_name"].astype(str) + " \u00b7 " + view["country"].astype(str)
                      + " \u00b7 " + col(view, "product_family").astype(str)).tolist()
            choice = st.selectbox("Opportunity", range(len(view)), format_func=labels.__getitem__, key="mm_explain")
            row = view.iloc[choice].to_dict()
            parsed = m.parse_json_dict(row.get("explainability"))
            if parsed is not None:
                st.json(parsed)
            else:
                st.text(str(row.get("explainability") or "No explainability recorded."))
            st.caption(f"Source: {row.get('source_name') or 'n/a'} \u00b7 revenue basis: "
                       f"{row.get('revenue_basis') or 'n/a'}")
    download(view, "Download mid-market cross-sell (CSV)", "leadgen_midmarket_crosssell.csv", "dl_mm",
             _candidate_export_context(export_context, "leadgen_midmarket_crosssell_non_sizing"))


def render_ai_mode(tracks: data.CandidateTracks, export_context: dict) -> None:
    st.subheader("AI-Mode discovery - merchant-seeded footprint lane")
    if not tracks.available.get("ai_mode"):
        _candidate_unavailable(tracks, "MART_AI_MODE_DISCOVERY_OPT15")
        return
    ai = tracks.ai_mode
    st.warning(CANDIDATE_BANNER, icon=":material/science:")
    if ai.empty:
        st.info(
            "Built but not yet run - 0 rows. This lane asks Google AI Mode (via SerpAPI) a "
            "merchant-seeded footprint question per PoC merchant x country, then compares the cited "
            "count to Planet's internal payment points and to Option A. It needs the SERPAPI key "
            "before it can run (add it via secrets, then run the ai-mode ingestion and rebuild). "
            "Until then nothing is shown here - no figure is fabricated.",
            icon=":material/key_off:",
        )
        st.caption(
            "When populated it will show, per merchant x country: AI-cited units, internal payment "
            "points, the uncovered gap, how the AI count compares to Option A (ai_vs_option_a), the "
            "citation URL and as-of, and eligible cross-sell wedges - all REQUIRES_REVIEW / non-sizing."
        )
        return
    st.dataframe(pd.DataFrame({
        "Merchant": col(ai, "merchant"),
        "Country": col(ai, "country"),
        "AI units": col(ai, "ai_units").map(m.fmt_count),
        "Internal points": col(ai, "internal_payment_points").map(m.fmt_count),
        "Uncovered gap": col(ai, "ai_uncovered_gap").map(m.fmt_count),
        "AI vs Option A": col(ai, "ai_vs_option_a"),
        "Source": col(ai, "footprint_source_url"),
        "As of": col(ai, "footprint_as_of"),
        "Sizing": col(ai, "qualification_status"),
    }), hide_index=True, width="stretch",
        column_config={"Source": st.column_config.LinkColumn("Source", display_text="open")})
    st.caption(
        f"Source kind: {first_value(ai, 'source_kind') or 'n/a'} \u00b7 review: "
        f"{first_value(ai, 'review_state') or 'n/a'}. AI synthesis is REQUIRES_REVIEW - it can never "
        "outrank Option A and is never used for sizing."
    )
    download(ai, "Download AI-Mode discovery (CSV)", "ai_mode_discovery.csv", "dl_aimode",
             _candidate_export_context(export_context, "ai_mode_discovery_non_sizing"))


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

# Candidate study tracks load independently and never block the v2 dashboard.
tracks = data.session_tracks(
    st.session_state,
    lambda: data.load_candidate_tracks(run_query, DB, SCHEMA),
    ttl_seconds=DATA_TTL_SECONDS,
    refresh=refresh,
)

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

(tab_summary, tab_opps, tab_insights, tab_evidence, tab_chat,
 tab_fp_gap, tab_midmarket, tab_aimode) = st.tabs([
    ":material/dashboard: Steering summary",
    ":material/target: Opportunities",
    ":material/lightbulb: Insights & narrative",
    ":material/fact_check: Evidence & method",
    ":material/forum: Ask the analyst",
    ":material/travel_explore: Footprint gap (LEAD_GEN)",
    ":material/handshake: Mid-market cross-sell (LEAD_GEN)",
    ":material/smart_toy: AI-Mode discovery",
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
    econ = m.portfolio_economics(merchant_view)
    headline = m.summary_headline(merchant_view)
    partial = headline["status"] == "QUALIFIED_PARTIAL"
    c1, c2, c3, c4 = st.columns(4)
    kpi(c1, "Processed volume (GMV, TTM)", m.fmt_eur_compact(econ["gmv_ttm"], "Not observed"),
        help="Total payment volume Planet processed for the merchants in view over the trailing 12-month "
             "common window. Currency unverified (assumed EUR), not reconciled to Finance.")
    kpi(c2, "Planet fee revenue (TTM)", m.fmt_eur_compact(econ["fee_ttm"], "Not observed"),
        help="Planet's own fee revenue in the same window - the slice Planet earns on that GMV. Assumed EUR, "
             "unreconciled, never added to opportunity values.")
    kpi(c3, "Planet fee revenue (lifetime)", m.fmt_eur_compact(econ["fee_lifetime"], "Not observed"),
        help="Full observed Planet fee history, not truncated to the 12-month window.")
    kpi(c4, "Blended take rate (observed)", m.fmt_pct(econ["blended_take_rate_pct"], "Not observed"),
        help="Total fee divided by total GMV across the view - a real observed ratio, not an assumption.")
    r1, r2, r3, r4 = st.columns(4)
    kpi(r1, "Active payment points in view", m.fmt_count(econ["active_payment_points"]),
        help="Source UIDs with activity, not physical stores or hotels.")
    kpi(r2, "Transactions (TTM)", m.fmt_count(econ["transactions_ttm"]),
        help="Count of transactions Planet processed in the window.")
    kpi(r3, "Merchants in view", m.fmt_count(len(merchant_view)))
    kpi(r4, "Finance-grade run-rate" + (" (partial)" if partial else ""),
        m.fmt_eur(headline["annual"], "Pending sign-off"),
        help="A separate, conservative figure: sum of qualified_v1 opportunities whose every mandatory gate "
             "passed. Shown apart from observed GMV/fee and never added to them. 'Pending sign-off' means no "
             "opportunity has cleared all gates yet - it is not zero. Details below.")
    statuses = col(merchant_view, "observed_revenue_status").fillna("UNKNOWN").value_counts()
    st.caption(
        f"Observed window {first_value(merchant_view, 'observed_revenue_window_start') or 'n/a'} to "
        f"{first_value(merchant_view, 'observed_revenue_window_end') or 'n/a'}. GMV and Planet fee are observed "
        f"(assumed EUR, unreconciled to Finance); the take rate (fee/GMV) is a real ratio. Revenue status: "
        + ", ".join(f"{status} x{count}" for status, count in statuses.items())
        + ". Share of wallet: not available (no compatible wallet denominator)."
    )
    with st.expander("Finance-grade qualified total (pending sign-off)", icon=":material/gavel:"):
        st.caption(
            "This is the conservative Finance view, kept deliberately separate from the observed GMV/fee above. "
            "A value qualifies only when every mandatory evidence gate passes."
        )
        q1, q2 = st.columns(2)
        kpi(q1, "Qualified annual run-rate" + (" (partial)" if partial else ""),
            m.fmt_eur(headline["annual"], m.NO_SUPPORTED_TOTAL),
            help="Sum of qualified_v1 opportunities whose every mandatory gate passed. Not a floor or minimum.")
        kpi(q2, "Qualified first-year", m.fmt_eur(headline["first_year"], "Not modelled"),
            help="Needs approved rollout cohorts. Kept apart from the annual run-rate, never added to it.")
        if partial:
            st.caption(
                f"Partial subtotal. Included: {', '.join(headline['included'])}. No supported value: "
                f"{', '.join(headline['excluded']) or 'none'}. Not a full nine-merchant total, floor or minimum."
            )
        else:
            st.caption(
                "No qualified opportunity has cleared every mandatory gate yet, so there is no signed-off total. "
                "The observed GMV and fee above are the real book Planet already processes for these merchants."
            )
    table = pd.DataFrame({
        "Merchant": col(merchant_view, "merchant"),
        "Scope": col(merchant_view, "merchant_scope_status"),
        "Payment points (source UIDs, not stores)": col(merchant_view, "active_payment_points"),
        "Served countries": col(merchant_view, "served_countries"),
        "Observed revenue": col(merchant_view, "observed_revenue_ttm_eur").map(lambda v: m.fmt_eur(v, "Not observed")),
        "Observed status": col(merchant_view, "observed_revenue_status"),
        "Processed volume (GMV, TTM)": col(merchant_view, "observed_gmv_ttm_eur").map(
            lambda v: m.fmt_eur_compact(v, "Not observed")),
        "Take rate (observed)": col(merchant_view, "observed_take_rate_pct").map(
            lambda v: m.fmt_pct(v, "Not observed")),
        "Fee (lifetime)": col(merchant_view, "observed_fee_lifetime_eur").map(
            lambda v: m.fmt_eur_compact(v, "Not observed")),
        "GMV / active point (annualised)": col(merchant_view, "observed_annual_gmv_per_active_point_eur").map(
            lambda v: m.fmt_eur_compact(v, "Not observed")),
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
    with st.expander("Expansion planner (GMV -> Planet fee)", icon=":material/calculate:"):
        st.caption(
            "Size a hypothetical expansion in PAYMENT POINTS (source UIDs), not stores, in the terms that "
            "matter: added processed volume (GMV) and the Planet fee it earns. The chain is transparent - "
            "added points x this merchant's observed GMV per active point x your capture = added GMV; "
            "x the observed take rate = added Planet fee. Every figure is actual data except the two inputs "
            "you set. A sensitivity, not a forecast, floor or Finance-approved total."
        )
        planner_opts = m.apply_filters(summary, {"merchant": filters["merchant"]})[0]
        planner_choices = options(planner_opts, "merchant")
        if not planner_choices:
            st.info("No merchant in view to plan.")
        else:
            who = st.selectbox("Merchant", planner_choices, key="planner_merchant")
            prow = planner_opts[planner_opts["merchant"].astype(str) == who].iloc[0]
            gmv_per_point = prow.get("observed_annual_gmv_per_active_point_eur")
            take_rate = prow.get("observed_take_rate_pct")
            rate_status = prow.get("observed_take_rate_status")
            if m.is_missing(gmv_per_point):
                st.info(f"No observed GMV per point for {who} ({rate_status or 'NOT_OBSERVED'}); nothing to size.")
            else:
                pcol, ccol = st.columns(2)
                added_points = pcol.number_input("Additional comparable payment points", min_value=0,
                                                 value=100, step=10, key="planner_points")
                capture_pct = ccol.slider("Capture of the observed GMV per point (%)", 0, 100, 100,
                                          key="planner_capture")
                plan = m.gmv_fee_plan(added_points, gmv_per_point, take_rate, capture_pct / 100)
                b1, b2, b3, b4 = st.columns(4)
                kpi(b1, "GMV / active point (annualised)", m.fmt_eur_compact(gmv_per_point, "Not observed"))
                kpi(b2, "Take rate (observed)", m.fmt_pct(take_rate, "Not observed"))
                kpi(b3, "Added processed volume (GMV)",
                    "Not computable" if plan is None else m.fmt_eur_compact(plan["added_gmv"]))
                kpi(b4, "Added Planet fee revenue",
                    "Take rate not observed" if (plan is None or plan["added_fee"] is None)
                    else m.fmt_eur_compact(plan["added_fee"]))
                st.caption(
                    f"{who}: {m.fmt_count(prow.get('active_payment_points'))} active points today processing "
                    f"{m.fmt_eur_compact(prow.get('observed_gmv_ttm_eur'), 'not observed')} GMV for "
                    f"{m.fmt_eur_compact(prow.get('observed_revenue_ttm_eur'), 'not observed')} in Planet fees "
                    f"(TTM window). Added GMV = {m.fmt_eur_compact(gmv_per_point)} / point "
                    f"\u00d7 {m.fmt_count(added_points)} points \u00d7 {capture_pct}% capture; added fee = added "
                    f"GMV \u00d7 {m.fmt_pct(take_rate, 'n/a')} take rate. Rate support: {rate_status}. Currency "
                    f"assumed EUR, unreconciled; not a forecast."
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
# Insights & narrative: ranked gaps with grounded, Cortex-written explanations.
# -----------------------------------------------------------------------------
with tab_insights:
    insights = bundle.insights
    if insights is None or insights.empty:
        st.info(
            "Opportunity insights need the v2 marts (MART_OPPORTUNITY_INSIGHTS). They are not available in "
            "legacy mode; build the footprint_v2 candidate marts to populate them."
        )
    else:
        insights = m.apply_filters(insights, {"merchant": filters["merchant"]})[0].sort_values("opportunity_rank")
        st.caption(
            "Ranked by observed processed volume (GMV, TTM) - the biggest existing relationships are the "
            "biggest cross-sell prizes. Each explanation is written by a Cortex LLM from the merchant's own "
            "observed figures and names its evidence; it adds framing only, and every number also appears in "
            "the facts beside it. GMV and fee are assumed EUR, unreconciled; the take rate is a real ratio."
        )
        for _, row in insights.iterrows():
            unserved = row.get("listed_unserved_in_observed_list")
            named_unserved = (m.fmt_count(unserved) if not m.is_missing(unserved) else "No admissible list")
            with st.container(border=True):
                st.markdown(
                    f"**#{m.fmt_count(row.get('opportunity_rank'))} - {row.get('merchant')}**  ·  "
                    f"{row.get('vertical') or 'n/a'}  ·  gap: "
                    f"{str(row.get('gap_specificity')).replace('_', ' ').lower()}"
                )
                k1, k2, k3, k4, k5 = st.columns(5)
                kpi(k1, "GMV (TTM)", m.fmt_eur_compact(row.get("observed_gmv_ttm_eur"), "Not observed"))
                kpi(k2, "Planet fee (TTM)", m.fmt_eur_compact(row.get("observed_fee_ttm_eur"), "Not observed"))
                kpi(k3, "Take rate", m.fmt_pct(row.get("observed_take_rate_pct"), "Not observed"))
                kpi(k4, "Served countries", m.fmt_count(row.get("served_countries")))
                kpi(k5, "Named unserved", named_unserved)
                status = str(row.get("ai_narrative_status"))
                label = ("Cortex-written (grounded in the facts below)" if status == "AI_GENERATED"
                         else "Deterministic fallback (LLM output unavailable; built from the same facts)")
                st.markdown(f"_{label}:_")
                st.write(row.get("opportunity_narrative"))
                with st.expander("Evidence this explanation is grounded on", icon=":material/fact_check:"):
                    st.caption("The exact fact block passed to the model - every claim above traces here.")
                    st.text(str(row.get("grounding_facts") or ""))
                    facts = pd.DataFrame({
                        "Fact": [
                            "Processed volume (GMV, TTM)", "Planet fee (TTM)", "Take rate (observed)",
                            "Planet fee (lifetime)", "Transactions (TTM)", "Active payment points",
                            "Served countries", "Source country list", "Listed unserved (named)",
                            "Operator leads (warm)", "Snapshot / policy",
                        ],
                        "Value": [
                            m.fmt_eur_compact(row.get("observed_gmv_ttm_eur"), "Not observed"),
                            m.fmt_eur_compact(row.get("observed_fee_ttm_eur"), "Not observed"),
                            m.fmt_pct(row.get("observed_take_rate_pct"), "Not observed"),
                            m.fmt_eur_compact(row.get("observed_fee_lifetime_eur"), "Not observed"),
                            m.fmt_count(row.get("observed_transactions_ttm")),
                            m.fmt_count(row.get("active_payment_points")),
                            m.fmt_count(row.get("served_countries")),
                            m.observed_list_coverage_text(None, row.get("observed_list_country_count"),
                                                          row.get("observed_list_admissibility")),
                            (row.get("listed_unserved_observed_countries")
                             if not m.is_missing(row.get("listed_unserved_observed_countries"))
                             else "No admissible list"),
                            f"{m.fmt_count(row.get('operator_lead_count'))} "
                            f"({m.fmt_count(row.get('warm_operator_count'))} warm)",
                            f"{row.get('snapshot_id')} / {row.get('policy_version')}",
                        ],
                    })
                    st.dataframe(facts, hide_index=True, width="stretch")
                    src = row.get("brand_source_url")
                    if not m.is_missing(src):
                        st.markdown(
                            f"Brand source: [{src}]({src}) (as of {row.get('brand_as_of_period') or 'n/a'}, "
                            f"{str(row.get('brand_countries_admissibility') or 'n/a')})"
                        )
        download(insights, "Download insights (CSV)", "opportunity_insights.csv", "dl_insights", export_context)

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
    if unavailable is None and client is not None:
        st.caption(
            f"Agent: {client.config.fqn} ({client.config.version or 'default version'}). Override with the "
            "FOOTPRINT_AGENT_FQN environment variable. Answers are scope-checked; figures appear only in "
            "independently validated result cards."
        )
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

# -----------------------------------------------------------------------------
# Candidate study tracks (Tier B, non-sizing). Separate from the v2 sizing marts
# above: these are counts/signals over the LEAD_GEN surveyed universe plus the
# merchant-seeded AI-Mode lane. They use their own in-tab controls.
# -----------------------------------------------------------------------------
with tab_fp_gap:
    render_footprint_gap(tracks, export_context)

with tab_midmarket:
    render_midmarket(tracks, export_context)

with tab_aimode:
    render_ai_mode(tracks, export_context)
