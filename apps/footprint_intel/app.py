"""
Planet Footprint Intelligence — 25 enterprise brands x 21 Western-European markets
===================================================================================
Professional commercial-activation dashboard for the cross-sell gap study.

Everything shown is either MEASURED from Planet's unified internal data (CCL, 12
source systems) or EXTERNALLY GROUNDED via the multi-agent pipeline
(Cortex Planner -> n8n researcher -> Cortex verifier -> authority-weighted
reconciler). External figures are citation-confirmed, grain-corrected and
source-authority-tiered; weak sources are flagged LOW_SOURCE_REVIEW rather than
trusted silently. Nothing is guessed.

Reads the gold marts in DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE and the
internal / external footprint + evidence in DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.
option15 / optionA are read-only benchmarks, never mutated.
"""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="Planet Footprint Intelligence — 25 brands x 21 markets",
    page_icon=":material/travel_explore:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── fully-qualified sources ────────────────────────────────────────────────────
CORE = "DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE"
PRES = "DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE"
OPT15 = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_ADJUDICATED"

# ── palette ──────────────────────────────────────────────────────────────────
ACCENT = "#4299E1"
GREEN = "#48BB78"
TEAL = "#38B2AC"
AMBER = "#ED8936"
RED = "#F56565"
PURPLE = "#9F7AEA"
MUTED = "#718096"
GREY = "#4A5568"
INK = "#E8EDF3"
LAY = dict(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color=INK,
           font=dict(family="Inter, Segoe UI, sans-serif"))
GEO = dict(scope="europe", showcountries=True, countrycolor="rgba(255,255,255,0.22)",
           showframe=False, showcoastlines=False, bgcolor="rgba(0,0,0,0)",
           landcolor="rgba(255,255,255,0.05)", lakecolor="rgba(0,0,0,0)",
           lataxis_range=[34, 72], lonaxis_range=[-25, 34])

REL_COLOR = {"HIGH_AUTHORITY": GREEN, "CORROBORATED": TEAL, "SINGLE_SOURCE": AMBER,
             "LOW_SOURCE_REVIEW": RED, "NONE": GREY, None: GREY}
STATE_COLOR = {"WHITESPACE": ACCENT, "PARTIAL": AMBER, "SATURATED": "#2C5282", "NO_EXTERNAL": GREY}
TIER_COLOR = {"HIGH": GREEN, "MEDIUM": AMBER, "LOW": RED, "NONE": GREY, None: GREY}

# ── professional CSS skin ──────────────────────────────────────────────────────
st.markdown(
    """
    <style>
      .block-container {padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1500px;}
      [data-testid="stMetric"] {
        background: linear-gradient(145deg, rgba(66,153,225,0.10), rgba(45,55,72,0.35));
        border: 1px solid rgba(255,255,255,0.08); border-radius: 14px;
        padding: 12px 16px 8px 16px;
      }
      [data-testid="stMetricValue"] {font-size: 1.55rem; font-weight: 600;}
      [data-testid="stMetricLabel"] {opacity: 0.75;}
      .stTabs [data-baseweb="tab-list"] {gap: 2px; flex-wrap: wrap;}
      .stTabs [data-baseweb="tab"] {border-radius: 8px 8px 0 0; padding: 6px 12px;}
      .verdict {
        background: linear-gradient(135deg, rgba(72,187,120,0.14), rgba(56,178,172,0.08));
        border: 1px solid rgba(72,187,120,0.35); border-left: 5px solid #48BB78;
        border-radius: 10px; padding: 14px 18px; margin: 6px 0 2px 0;
      }
      .verdict h4 {margin: 0 0 6px 0; color: #9AE6B4;}
      .pill {display:inline-block; padding:2px 10px; border-radius:999px; font-size:0.78rem;
             font-weight:600; margin-right:6px;}
      h1 {font-weight: 700; letter-spacing: -0.5px;}
      hr {margin: 0.7rem 0;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ── formatters ─────────────────────────────────────────────────────────────────
def eur(n) -> str:
    if n is None or pd.isna(n):
        return "—"
    n = float(n)
    if abs(n) >= 1e6:
        return f"€{n/1e6:,.2f}M"
    if abs(n) >= 1e3:
        return f"€{n/1e3:,.1f}K"
    return f"€{n:,.0f}"


def intc(n) -> str:
    return "—" if (n is None or pd.isna(n)) else f"{int(round(float(n))):,}"


def titlecountry(s: pd.Series) -> pd.Series:
    return s.astype(str).str.title().str.replace("Uk", "United Kingdom", regex=False)


# ── data loaders ─────────────────────────────────────────────────────────────
@st.cache_data(ttl=600, show_spinner="Loading footprint intelligence…")
def q(sql: str) -> pd.DataFrame:
    return st.connection("snowflake").query(sql)


@st.cache_data(ttl=600)
def load_all() -> dict:
    return {
        "sow": q(f"SELECT * FROM {PRES}.MART_BRAND_SOW ORDER BY rev_ttm_eur DESC"),
        "nba": q(f"SELECT * FROM {PRES}.MART_NEXT_BEST_ACTION ORDER BY priority_rank"),
        "cov": q(f"SELECT * FROM {PRES}.MART_COMMERCIAL_COVERAGE ORDER BY rev_ttm_eur DESC NULLS LAST"),
        "score": q(f"SELECT * FROM {PRES}.MART_BRAND_SCORE ORDER BY priority_rank"),
        "gap": q(f"SELECT * FROM {PRES}.MART_GAP_CELL"),
        "ops": q(f"SELECT * FROM {PRES}.MART_OPERATOR_OPPORTUNITIES ORDER BY brands_served DESC, total_sites DESC"),
        "opmap": q(f"SELECT * FROM {CORE}.OPERATOR_MAP ORDER BY sites DESC NULLS LAST"),
        "internal": q(f"SELECT * FROM {CORE}.INT_INTERNAL_FOOTPRINT"),
        "external": q(f"SELECT * FROM {CORE}.INT_EXTERNAL_FOOTPRINT"),
        "jobs": q(f"SELECT job_id, brand, country, region_code, engine, question_kind, "
                  f"voi_score, priority, status, query FROM {CORE}.RESEARCH_JOBS ORDER BY priority NULLS LAST"),
        "runs": q(f"SELECT run_id, engine, jobs_requested, jobs_processed, api_calls, signals_landed, "
                  f"est_cost_usd, status, started_at, ended_at FROM {CORE}.RESEARCH_RUNS ORDER BY started_at DESC"),
        "evidence": q(f"""SELECT brand, country, fact_type, count_basis, geo_grain, provider,
                                 value_number, value_unit, as_of_year, confidence, review_state,
                                 qualifies_for_sizing, citation_title, source_url
                          FROM {CORE}.FACT_EXTERNAL_EVIDENCE"""),
    }


@st.cache_data(ttl=600)
def load_benchmark() -> pd.DataFrame:
    return q(f"""
        WITH o AS (
          SELECT UPPER(TRIM(brand)) brand, UPPER(TRIM(country)) country,
                 MAX(adjudicated_store_count) opt15_sites,
                 MAX(source_winner) source_winner,
                 MAX(planet_est_stores) planet_est
          FROM {OPT15} GROUP BY 1,2
        ),
        n AS (SELECT brand, country, external_sites new_sites, external_reliability, source_tier
              FROM {CORE}.INT_EXTERNAL_FOOTPRINT)
        SELECT COALESCE(o.brand,n.brand) brand, COALESCE(o.country,n.country) country,
               o.opt15_sites, o.source_winner, o.planet_est,
               n.new_sites, n.external_reliability, n.source_tier
        FROM o FULL OUTER JOIN n ON o.brand=n.brand AND o.country=n.country
    """)


@st.cache_data(ttl=600)
def load_opt15_mix() -> pd.DataFrame:
    return q(f"SELECT source_winner, COUNT(*) n FROM {OPT15} GROUP BY 1 ORDER BY 2 DESC")


D = load_all()
sow, nba, cov, score = D["sow"], D["nba"], D["cov"], D["score"]
gap, ops, opmap = D["gap"], D["ops"], D["opmap"]
internal, external, evidence = D["internal"], D["external"], D["evidence"]
jobs, runs = D["jobs"], D["runs"]

# ── header ───────────────────────────────────────────────────────────────────
st.title("Planet Footprint Intelligence")
st.caption(
    "25 enterprise brands · 21 Western-European markets · 525 brand × country cells — "
    "internal footprint measured from CCL (12 source systems), external market sized by the "
    "citation-gated, grain-corrected, authority-weighted multi-agent pipeline."
)

# ── sidebar: scope + global filters ────────────────────────────────────────────
all_brands = sorted(sow["BRAND"].dropna().unique().tolist())
all_countries = sorted(gap["COUNTRY"].dropna().unique().tolist())
run_row = runs.iloc[0] if len(runs) else None

with st.sidebar:
    st.subheader("Scope")
    sc = st.columns(3)
    sc[0].metric("Brands", 25)
    sc[1].metric("Markets", 21)
    sc[2].metric("Cells", 525)
    st.divider()

    st.subheader("Filters")
    st.caption("Leave a filter empty to include everything.")
    f_brands = st.multiselect("Brands", all_brands, default=[], placeholder="All brands")
    f_countries = st.multiselect("Markets", all_countries, default=[], placeholder="All markets")
    f_rel = st.multiselect(
        "External reliability",
        ["HIGH_AUTHORITY", "CORROBORATED", "SINGLE_SOURCE", "LOW_SOURCE_REVIEW"],
        default=[], placeholder="All tiers",
    )
    f_actionable = st.toggle("Actionable cells only (whitespace + partial)", value=False)
    st.divider()

    st.subheader("Pipeline status")
    st.success("Internal backbone — LIVE (measured)")
    st.success("External evidence — LIVE (grounded)")
    if run_row is not None:
        st.caption(
            f"Last run `{run_row['RUN_ID']}` · {run_row['STATUS']} · "
            f"{intc(run_row['SIGNALS_LANDED'])} signals · {eur(run_row['EST_COST_USD'])}."
        )
    st.caption(
        "Reliability = verify-or-abstain. External facts are citation-confirmed, "
        "grained (country vs global), and tiered by source authority."
    )


def flt_brand(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["BRAND"].isin(f_brands)] if f_brands else df


def flt_cell(df: pd.DataFrame) -> pd.DataFrame:
    d = df
    if f_brands:
        d = d[d["BRAND"].isin(f_brands)]
    if f_countries and "COUNTRY" in d.columns:
        d = d[d["COUNTRY"].isin(f_countries)]
    if f_rel and "EXTERNAL_RELIABILITY" in d.columns:
        d = d[d["EXTERNAL_RELIABILITY"].isin(f_rel)]
    if f_actionable and "COVERAGE_STATE" in d.columns:
        d = d[d["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])]
    return d


def dl(df: pd.DataFrame, label: str, fname: str):
    st.download_button(f":material/download: {label}", df.to_csv(index=False).encode("utf-8"),
                       fname, "text/csv", width="stretch")


# ── headline KPIs (respect brand filter) ───────────────────────────────────────
sow_f = flt_brand(sow)
gap_f = flt_cell(gap)
served_total = int(sow_f["SERVED_STORES"].sum())
rev_total = float(sow_f["REV_TTM_EUR"].sum())
ext_total = int(sow_f["EXTERNAL_SITES"].sum())
gap_total = int(gap_f[gap_f["GAP_SITES"] > 0]["GAP_SITES"].sum())
gap_val = float(gap_f["GAP_VALUE_ILLUSTRATIVE_EUR"].sum())
ws_cells = int((gap_f["COVERAGE_STATE"] == "WHITESPACE").sum())
sized_cells = int(gap_f["EXTERNAL_RELIABILITY"].notna().sum())
high_auth = int((gap_f["EXTERNAL_RELIABILITY"] == "HIGH_AUTHORITY").sum())
low_src = int((gap_f["EXTERNAL_RELIABILITY"] == "LOW_SOURCE_REVIEW").sum())

k = st.columns(8)
k[0].metric("Served stores", intc(served_total), help="Measured from CCL (internal).")
k[1].metric("TTM book revenue", eur(rev_total))
k[2].metric("External market sites", intc(ext_total), help="Citation-gated, grain-corrected.")
k[3].metric("Gap sites", intc(gap_total), help="External sites in cells we don't fully serve.")
k[4].metric("Illustrative gap value", eur(gap_val))
k[5].metric("Whitespace cells", intc(ws_cells))
k[6].metric("High-authority cells", f"{high_auth}/{sized_cells}")
k[7].metric("Flagged for review", intc(low_src), help="LOW_SOURCE_REVIEW — weak source, verify before use.")

tabs = st.tabs([
    ":material/dashboard: Executive summary",
    ":material/grid_on: Gap & whitespace",
    ":material/public: Country map",
    ":material/storefront: Brand deep-dive",
    ":material/pie_chart: Share of wallet",
    ":material/badge: Commercial coverage",
    ":material/hub: Operator portfolio",
    ":material/rocket_launch: Next best action",
    ":material/balance: Method & reliability",
    ":material/verified: Data quality",
    ":material/description: Report generator",
])

# ═══════════════════════════════════════════════════════════════════════════════
# 1 · EXECUTIVE SUMMARY
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[0]:
    st.markdown(
        """
        <div class="verdict">
          <h4>Why this is more reliable than the previous (option15) run</h4>
          On the 215 cells both methods sized, the <b>median difference is 10.7%</b> — they agree
          on typical cells. Where they diverge, option15 is the one that is wrong:
          <b>37% of its "external" footprint (102/277 cells) was Planet's own internal estimate
          echoed back</b>, plus grain blow-ups (Luxottica Czechia 8,939 vs our 62; Europcar Iceland
          8,000 vs our 20). This pipeline never does either — it is measured-or-abstained,
          citation-confirmed, grain-corrected and source-authority-weighted.
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.write("")

    cL, cR = st.columns([5, 4])
    with cL:
        st.markdown("##### Cell coverage across the 525-grid")
        cov_cnt = (gap_f.groupby("COVERAGE_STATE").size().reset_index(name="n")
                   .sort_values("n", ascending=False))
        fig = px.pie(cov_cnt, names="COVERAGE_STATE", values="n", hole=0.62,
                     color="COVERAGE_STATE", color_discrete_map=STATE_COLOR)
        fig.update_traces(textinfo="label+value", textposition="outside")
        fig.update_layout(**LAY, height=330, showlegend=False, margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, width="stretch")
        st.caption("WHITESPACE = external presence, zero internal (pure opportunity). "
                   "PARTIAL = under-served. SATURATED = served ≥ external. NO_EXTERNAL = abstained.")
    with cR:
        st.markdown("##### Top brands by illustrative gap value")
        topg = (flt_brand(nba).sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False)
                .head(10)[["BRAND", "GAP_VALUE_ILLUSTRATIVE_EUR"]])
        fig = px.bar(topg, x="GAP_VALUE_ILLUSTRATIVE_EUR", y="BRAND", orientation="h",
                     color="GAP_VALUE_ILLUSTRATIVE_EUR", color_continuous_scale="Teal")
        fig.update_layout(**LAY, height=330, yaxis=dict(autorange="reversed"), coloraxis_showscale=False,
                          margin=dict(l=0, r=0, t=10, b=0), xaxis_title="Illustrative gap value (EUR)", yaxis_title="")
        st.plotly_chart(fig, width="stretch")

    st.divider()
    st.markdown("##### Gap value by vertical")
    vv = (flt_brand(sow).groupby("VERTICAL")
          .agg(brands=("BRAND", "nunique"), served=("SERVED_STORES", "sum"),
               external=("EXTERNAL_SITES", "sum"), gap=("GAP_SITES", "sum"),
               rev=("REV_TTM_EUR", "sum"), gapval=("GAP_VALUE_ILLUSTRATIVE_EUR", "sum"))
          .reset_index().sort_values("gapval", ascending=False))
    st.dataframe(
        vv, width="stretch", hide_index=True,
        column_config={
            "VERTICAL": "Vertical", "brands": "Brands", "served": st.column_config.NumberColumn("Served", format="%d"),
            "external": st.column_config.NumberColumn("External", format="%d"),
            "gap": st.column_config.NumberColumn("Gap sites", format="%d"),
            "rev": st.column_config.NumberColumn("TTM revenue", format="€%d"),
            "gapval": st.column_config.NumberColumn("Illustrative gap value", format="€%d"),
        },
    )

# ═══════════════════════════════════════════════════════════════════════════════
# 2 · GAP & WHITESPACE
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[1]:
    st.subheader("Gap & whitespace — brand × country")
    st.caption("Per-cell reconciliation of internal served stores vs the externally-sized market. "
               "Switch the metric to see gap, external market, served base, or penetration.")
    metric = st.radio("Heatmap metric", ["Gap sites", "External sites", "Served stores", "Penetration %"],
                      horizontal=True, label_visibility="collapsed")
    colmap = {"Gap sites": ("GAP_SITES", "Reds"), "External sites": ("EXTERNAL_SITES", "Blues"),
              "Served stores": ("SERVED_STORES", "Greens"), "Penetration %": ("PENETRATION_PCT", "RdYlGn")}
    vcol, scale = colmap[metric]
    piv = gap_f.pivot_table(index="BRAND", columns="COUNTRY", values=vcol, aggfunc="sum")
    if piv.empty:
        st.info("No cells match the current filters.")
    else:
        fig = px.imshow(piv, color_continuous_scale=scale, aspect="auto", labels=dict(color=metric))
        fig.update_layout(**LAY, height=760, margin=dict(l=0, r=0, t=10, b=0),
                          coloraxis_colorbar=dict(title=metric, thickness=14, len=0.7))
        st.plotly_chart(fig, width="stretch")

    st.markdown("##### The 525-grid — per-cell state, sizing and source authority")
    grid_show = gap_f[["BRAND", "COUNTRY", "SERVED_STORES", "EXTERNAL_SITES", "EXTERNAL_SITES_LOW",
                       "EXTERNAL_SITES_HIGH", "GAP_SITES", "PENETRATION_PCT", "COVERAGE_STATE",
                       "EXTERNAL_RELIABILITY", "SOURCE_TIER", "N_SOURCES", "AS_OF_YEAR",
                       "GAP_VALUE_ILLUSTRATIVE_EUR", "SOURCE_URL"]].copy()
    grid_show = grid_show.sort_values(["GAP_SITES", "EXTERNAL_SITES"], ascending=False)
    st.dataframe(
        grid_show, width="stretch", hide_index=True, height=360,
        column_config={
            "SERVED_STORES": st.column_config.NumberColumn("Served", format="%d"),
            "EXTERNAL_SITES": st.column_config.NumberColumn("External", format="%d"),
            "EXTERNAL_SITES_LOW": st.column_config.NumberColumn("Ext low", format="%d"),
            "EXTERNAL_SITES_HIGH": st.column_config.NumberColumn("Ext high", format="%d"),
            "GAP_SITES": st.column_config.NumberColumn("Gap", format="%d"),
            "PENETRATION_PCT": st.column_config.NumberColumn("Pen %", format="%.0f%%"),
            "COVERAGE_STATE": "State", "EXTERNAL_RELIABILITY": "Reliability", "SOURCE_TIER": "Tier",
            "N_SOURCES": st.column_config.NumberColumn("# src", format="%d"),
            "AS_OF_YEAR": st.column_config.NumberColumn("As-of", format="%d"),
            "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value", format="€%d"),
            "SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
        },
    )
    dl(grid_show, "Export 525-grid (filtered)", "footprint_gap_grid.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 3 · COUNTRY MAP (Europe choropleth)
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[2]:
    st.subheader("European market view")
    st.caption("Aggregated across the brands in scope. Hover a country for its served / external / gap split.")
    mopt = st.radio("Map metric", ["Gap sites", "External sites", "Served stores", "Whitespace cells"],
                    horizontal=True, label_visibility="collapsed")
    cmap = {"Gap sites": ("GAP_SITES", "YlOrRd"), "External sites": ("EXTERNAL_SITES", "Blues"),
            "Served stores": ("SERVED_STORES", "Greens"), "Whitespace cells": ("IS_WS", "Purples")}
    mcol, mscale = cmap[mopt]
    g = gap_f.copy()
    g["IS_WS"] = (g["COVERAGE_STATE"] == "WHITESPACE").astype(int)
    agg = (g.groupby("COUNTRY").agg(GAP_SITES=("GAP_SITES", "sum"), EXTERNAL_SITES=("EXTERNAL_SITES", "sum"),
                                    SERVED_STORES=("SERVED_STORES", "sum"), IS_WS=("IS_WS", "sum"),
                                    brands=("BRAND", "nunique")).reset_index())
    agg["CMAP"] = titlecountry(agg["COUNTRY"])
    cl, cr = st.columns([5, 3])
    with cl:
        if agg.empty:
            st.info("No cells match the current filters.")
        else:
            fig = px.choropleth(agg, locations="CMAP", locationmode="country names", color=mcol,
                                hover_name="CMAP", color_continuous_scale=mscale,
                                hover_data={"CMAP": False, "GAP_SITES": ":,", "EXTERNAL_SITES": ":,",
                                            "SERVED_STORES": ":,", "brands": True})
            fig.update_layout(geo=GEO, **LAY, height=560, margin=dict(l=0, r=0, t=10, b=0),
                              coloraxis_colorbar=dict(title=mopt, thickness=14, len=0.7))
            st.plotly_chart(fig, width="stretch")
    with cr:
        st.markdown("##### Country ranking")
        rank = agg.sort_values(mcol, ascending=False)[["COUNTRY", "SERVED_STORES", "EXTERNAL_SITES",
                                                        "GAP_SITES", "IS_WS", "brands"]]
        st.dataframe(
            rank, width="stretch", hide_index=True, height=520,
            column_config={
                "COUNTRY": "Market", "SERVED_STORES": st.column_config.NumberColumn("Served", format="%d"),
                "EXTERNAL_SITES": st.column_config.NumberColumn("External", format="%d"),
                "GAP_SITES": st.column_config.NumberColumn("Gap", format="%d"),
                "IS_WS": st.column_config.NumberColumn("Whitespace", format="%d"),
                "brands": "Brands",
            },
        )
    dl(rank, "Export country ranking", "footprint_country_ranking.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 4 · BRAND DEEP-DIVE
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[3]:
    st.subheader("Brand deep-dive")
    bsel = st.selectbox("Brand", all_brands,
                        index=all_brands.index(f_brands[0]) if f_brands else 0)
    brow = sow[sow["BRAND"] == bsel].iloc[0]
    nrow = nba[nba["BRAND"] == bsel]
    nrow = nrow.iloc[0] if len(nrow) else None
    bcells = gap[gap["BRAND"] == bsel].copy()

    m = st.columns(6)
    m[0].metric("Vertical", str(brow["VERTICAL"]))
    m[1].metric("Served stores", intc(brow["SERVED_STORES"]))
    m[2].metric("External market", intc(brow["EXTERNAL_SITES"]))
    m[3].metric("Gap sites", intc(brow["GAP_SITES"]))
    m[4].metric("Penetration", f"{brow['PENETRATION_PCT']:.0f}%")
    m[5].metric("Illustrative gap value", eur(brow.get("GAP_VALUE_ILLUSTRATIVE_EUR")))

    if nrow is not None:
        st.markdown(
            f"**AE owner:** {nrow['AE_OWNER'] or '—'}  ·  **Coverage:** {nrow['COVERAGE_STATE']}  ·  "
            f"**Reliability tier:** {nrow['RELIABILITY_TIER']}  ·  "
            f"**Warm-intro operator:** {nrow['TOP_CROSS_BRAND_OPERATOR'] or '—'}  ·  "
            f"**Cells flagged for review:** {intc(nrow['LOW_SOURCE_CELLS'])}"
        )
        st.info(f"**Recommended action:** {nrow['RECOMMENDED_ACTION']}")

    cl, cr = st.columns(2)
    with cl:
        st.markdown("##### Served vs external vs gap by market")
        bc = bcells[bcells["EXTERNAL_SITES"].fillna(0) + bcells["SERVED_STORES"].fillna(0) > 0]
        long = bc.melt(id_vars="COUNTRY", value_vars=["SERVED_STORES", "GAP_SITES"],
                       var_name="kind", value_name="n")
        fig = px.bar(long, x="n", y="COUNTRY", color="kind", orientation="h",
                     color_discrete_map={"SERVED_STORES": GREEN, "GAP_SITES": RED}, barmode="stack")
        fig.update_layout(**LAY, height=430, margin=dict(l=0, r=0, t=10, b=0),
                          legend_title="", xaxis_title="", yaxis_title="")
        st.plotly_chart(fig, width="stretch")
    with cr:
        st.markdown("##### Per-cell evidence & source authority")
        ev = bcells[["COUNTRY", "EXTERNAL_SITES", "GAP_SITES", "COVERAGE_STATE",
                     "EXTERNAL_RELIABILITY", "SOURCE_TIER", "AS_OF_YEAR", "SOURCE_URL"]].copy()
        ev = ev.sort_values("GAP_SITES", ascending=False)
        st.dataframe(
            ev, width="stretch", hide_index=True, height=430,
            column_config={
                "COUNTRY": "Market", "EXTERNAL_SITES": st.column_config.NumberColumn("External", format="%d"),
                "GAP_SITES": st.column_config.NumberColumn("Gap", format="%d"),
                "COVERAGE_STATE": "State", "EXTERNAL_RELIABILITY": "Reliability", "SOURCE_TIER": "Tier",
                "AS_OF_YEAR": st.column_config.NumberColumn("As-of", format="%d"),
                "SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
            },
        )
    dl(bcells, f"Export {bsel} cells", f"footprint_{bsel.replace(' ', '_').lower()}.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 5 · SHARE OF WALLET
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[4]:
    st.subheader("Share of wallet — penetration & modelled opportunity")
    st.caption("Penetration = served ÷ externally-sized market. The unserved split is the modelled "
               "opportunity; low/high bands come from the evidence range, tiered by reliability.")
    sdf = flt_brand(sow).copy()
    sdf["UNSERVED"] = (sdf["EXTERNAL_SITES"].fillna(0) - sdf["SERVED_STORES"].fillna(0)).clip(lower=0)

    cl, cr = st.columns([3, 2])
    with cl:
        st.markdown("##### Served vs unserved (modelled) by brand")
        top = sdf.sort_values("EXTERNAL_SITES", ascending=False).head(15)
        long = top.melt(id_vars="BRAND", value_vars=["SERVED_STORES", "UNSERVED"],
                        var_name="kind", value_name="n")
        fig = px.bar(long, x="n", y="BRAND", color="kind", orientation="h", barmode="stack",
                     color_discrete_map={"SERVED_STORES": ACCENT, "UNSERVED": AMBER})
        fig.update_layout(**LAY, height=520, yaxis=dict(autorange="reversed"), legend_title="",
                          margin=dict(l=0, r=0, t=10, b=0), xaxis_title="sites", yaxis_title="")
        st.plotly_chart(fig, width="stretch")
    with cr:
        st.markdown("##### Penetration distribution")
        fig = px.histogram(sdf, x="PENETRATION_PCT", nbins=20, color_discrete_sequence=[TEAL])
        fig.add_vline(x=100, line_dash="dash", line_color=RED,
                      annotation_text="saturated", annotation_font_color=RED)
        fig.update_layout(**LAY, height=260, margin=dict(l=0, r=0, t=10, b=0),
                          xaxis_title="penetration %", yaxis_title="brands")
        st.plotly_chart(fig, width="stretch")
        st.caption(">100% = we serve more stores than the external count — saturated or external "
                   "undercount; such cells carry no positive gap.")

    st.dataframe(
        sdf[["BRAND", "VERTICAL", "SERVED_STORES", "SERVED_COUNTRIES", "EXTERNAL_SITES", "GAP_SITES",
             "PENETRATION_PCT", "REV_TTM_EUR", "REV_PER_STORE_EUR", "GAP_VALUE_ILLUSTRATIVE_EUR", "SOW_STATE"]],
        width="stretch", hide_index=True,
        column_config={
            "BRAND": "Brand", "VERTICAL": "Vertical",
            "SERVED_STORES": st.column_config.NumberColumn("Served", format="%d"),
            "SERVED_COUNTRIES": st.column_config.NumberColumn("Markets", format="%d"),
            "EXTERNAL_SITES": st.column_config.NumberColumn("External", format="%d"),
            "GAP_SITES": st.column_config.NumberColumn("Gap", format="%d"),
            "PENETRATION_PCT": st.column_config.ProgressColumn("Penetration", format="%.0f%%",
                                                              min_value=0, max_value=200),
            "REV_TTM_EUR": st.column_config.NumberColumn("TTM revenue", format="€%d"),
            "REV_PER_STORE_EUR": st.column_config.NumberColumn("Rev / store", format="€%d"),
            "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value", format="€%d"),
            "SOW_STATE": "State",
        },
    )
    dl(sdf, "Export share-of-wallet", "footprint_share_of_wallet.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 6 · COMMERCIAL COVERAGE
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[5]:
    st.subheader("Commercial coverage & assignment")
    st.caption("Which AE owns each brand, and where ownership is unassigned (gaps to close before activation).")
    cdf = flt_brand(cov).copy()
    gaps = cdf[cdf["COVERAGE_STATE"] == "OWNERSHIP_GAP"]
    cc = st.columns(3)
    cc[0].metric("Brands owned", intc((cdf["COVERAGE_STATE"] != "OWNERSHIP_GAP").sum()))
    cc[1].metric("Ownership gaps", intc(len(gaps)))
    cc[2].metric("AEs active", intc(cdf["AE_OWNER"].nunique()))
    if len(gaps):
        st.warning("Ownership gaps (opportunity but no AE): " + ", ".join(gaps["BRAND"].tolist()))

    cl, cr = st.columns([3, 2])
    with cl:
        st.dataframe(
            cdf[["BRAND", "VERTICAL", "AE_OWNER", "COVERAGE_STATE", "SERVED_STORES", "REV_TTM_EUR"]],
            width="stretch", hide_index=True, height=440,
            column_config={
                "BRAND": "Brand", "VERTICAL": "Vertical", "AE_OWNER": "AE owner", "COVERAGE_STATE": "State",
                "SERVED_STORES": st.column_config.NumberColumn("Served", format="%d"),
                "REV_TTM_EUR": st.column_config.NumberColumn("TTM revenue", format="€%d"),
            },
        )
    with cr:
        st.markdown("##### Book revenue by AE owner")
        byae = (cdf.dropna(subset=["AE_OWNER"]).groupby("AE_OWNER")
                .agg(rev=("REV_TTM_EUR", "sum"), brands=("BRAND", "nunique")).reset_index()
                .sort_values("rev", ascending=False).head(12))
        fig = px.bar(byae, x="rev", y="AE_OWNER", orientation="h", color="rev", color_continuous_scale="Blues")
        fig.update_layout(**LAY, height=440, yaxis=dict(autorange="reversed"), coloraxis_showscale=False,
                          margin=dict(l=0, r=0, t=10, b=0), xaxis_title="TTM revenue (EUR)", yaxis_title="")
        st.plotly_chart(fig, width="stretch")
    dl(cdf, "Export commercial coverage", "footprint_commercial_coverage.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 7 · OPERATOR PORTFOLIO
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[6]:
    st.subheader("Operator portfolio map — who to contact")
    st.caption("Operators Planet already serves that run more than one of our brands: one warm "
               "introduction can cover a whole portfolio. Contact these before any cold approach.")
    xb = ops[ops["IS_CROSS_BRAND_OPERATOR"] == True].copy() if "IS_CROSS_BRAND_OPERATOR" in ops.columns else ops.copy()
    oc = st.columns(3)
    oc[0].metric("Cross-brand operators", intc(len(xb)))
    oc[1].metric("Brands reachable via them", intc(xb["BRANDS_SERVED"].sum() if len(xb) else 0))
    oc[2].metric("Sites under them", intc(xb["TOTAL_SITES"].sum() if len(xb) else 0))

    disp = xb.copy()
    if "BRANDS" in disp.columns:
        disp["BRAND_LIST"] = disp["BRANDS"].astype(str).str.replace(r'[\[\]"]', "", regex=True)
    st.dataframe(
        disp[["OPERATOR", "BRANDS_SERVED", "COUNTRIES_SERVED", "TOTAL_SITES", "PLANET_ALREADY_SERVES", "BRAND_LIST"]],
        width="stretch", hide_index=True,
        column_config={
            "OPERATOR": "Operator (who to contact)",
            "BRANDS_SERVED": st.column_config.NumberColumn("Brands", format="%d"),
            "COUNTRIES_SERVED": st.column_config.NumberColumn("Markets", format="%d"),
            "TOTAL_SITES": st.column_config.NumberColumn("Sites", format="%d"),
            "PLANET_ALREADY_SERVES": "Warm?", "BRAND_LIST": "Brands in portfolio",
        },
    )

    st.markdown("##### Operator × market footprint (top operators)")
    if len(opmap):
        topops = opmap.groupby("OPERATOR")["SITES"].sum().sort_values(ascending=False).head(12).index.tolist()
        om = opmap[opmap["OPERATOR"].isin(topops)]
        pv = om.pivot_table(index="OPERATOR", columns="COUNTRY", values="SITES", aggfunc="sum")
        fig = px.imshow(pv, color_continuous_scale="Purples", aspect="auto", labels=dict(color="sites"))
        fig.update_layout(**LAY, height=440, margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, width="stretch")
    st.caption("Owned-vs-franchised tagging per banner is pending the Option-A operator-page "
               "enrichment (§21); current operators come from first-pass internal clustering + Option-A map.")
    dl(disp, "Export operators", "footprint_operators.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 8 · NEXT BEST ACTION
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[7]:
    st.subheader("Next best action & approach plan")
    st.caption("Externally-grounded priority list: the market gap, €/store economics, the warm-intro "
               "operator, the reliability tier, and how many cells still need source verification.")
    ndf = flt_brand(nba).sort_values("PRIORITY_RANK")
    st.dataframe(
        ndf[["PRIORITY_RANK", "BRAND", "VERTICAL", "AE_OWNER", "GAP_SITES", "GAP_VALUE_ILLUSTRATIVE_EUR",
             "REV_PER_STORE_EUR", "RELIABILITY_TIER", "LOW_SOURCE_CELLS", "TOP_CROSS_BRAND_OPERATOR",
             "RECOMMENDED_ACTION", "NBA_STATE"]],
        width="stretch", hide_index=True, height=520,
        column_config={
            "PRIORITY_RANK": st.column_config.NumberColumn("#", format="%d"), "BRAND": "Brand",
            "VERTICAL": "Vertical", "AE_OWNER": "AE owner",
            "GAP_SITES": st.column_config.NumberColumn("Gap", format="%d"),
            "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value", format="€%d"),
            "REV_PER_STORE_EUR": st.column_config.NumberColumn("Rev / store", format="€%d"),
            "RELIABILITY_TIER": "Reliability", "LOW_SOURCE_CELLS": st.column_config.NumberColumn("Review cells", format="%d"),
            "TOP_CROSS_BRAND_OPERATOR": "Warm intro via", "RECOMMENDED_ACTION": "Recommended action",
            "NBA_STATE": "State",
        },
    )
    st.markdown(
        "**Activation path:** (1) assign every RELIABLE opportunity to its AE; flag ownership gaps. "
        "(2) enter via the operator/franchisee we already serve, not cold. (3) existing-customer "
        "expansion only — intelligence, not marketing automation; after PIA + LIA + Privacy Notice. "
        "(4) REQUIRES_REVIEW items stay visible but are never auto-pushed to Salesforce."
    )
    dl(ndf, "Export next-best-action", "footprint_next_best_action.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 9 · METHOD & RELIABILITY BENCHMARK
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[8]:
    st.subheader("Method & reliability — head-to-head vs option15")
    bench = load_benchmark()
    mix = load_opt15_mix()
    both = bench.dropna(subset=["OPT15_SITES", "NEW_SITES"]).copy()
    both = both[(both["OPT15_SITES"] > 0) & (both["NEW_SITES"] > 0)]
    both["MX"] = both[["OPT15_SITES", "NEW_SITES"]].max(axis=1)
    both["RELDIFF"] = (both["NEW_SITES"] - both["OPT15_SITES"]).abs() / both["MX"]
    median_rel = both["RELDIFF"].median()
    agree25 = (both["RELDIFF"] <= 0.25).mean()
    diverge50 = int((both["RELDIFF"] > 0.5).sum())
    echo = int((mix.loc[mix["SOURCE_WINNER"] == "PLANET_ESTIMATE", "N"].sum())) if len(mix) else 0
    echo_pct = echo / mix["N"].sum() if len(mix) and mix["N"].sum() else 0

    m = st.columns(5)
    m[0].metric("Cells both sized", intc(len(both)))
    m[1].metric("Median difference", f"{median_rel*100:.1f}%", help="Lower = closer agreement.")
    m[2].metric("Agree within 25%", f"{agree25*100:.0f}%")
    m[3].metric("Diverge >50%", intc(diverge50), help="Driven by option15 defects below.")
    m[4].metric("option15 internal-echo", f"{echo_pct*100:.0f}%",
                help=f"{echo} of option15's cells were PLANET_ESTIMATE (internal), not external.")

    cl, cr = st.columns([3, 2])
    with cl:
        st.markdown("##### option15 vs new — per cell (log scale)")
        sc = both.copy()
        sc["divergent"] = sc["RELDIFF"].apply(lambda r: "diverges >50%" if r > 0.5 else "agrees")
        fig = px.scatter(sc, x="OPT15_SITES", y="NEW_SITES", color="divergent",
                         color_discrete_map={"agrees": TEAL, "diverges >50%": RED},
                         hover_data=["BRAND", "COUNTRY", "SOURCE_WINNER", "SOURCE_TIER"], log_x=True, log_y=True)
        lim = [1, max(both["OPT15_SITES"].max(), both["NEW_SITES"].max()) * 1.2]
        fig.add_trace(go.Scatter(x=lim, y=lim, mode="lines", line=dict(dash="dash", color=MUTED),
                                 name="y = x", hoverinfo="skip"))
        fig.update_layout(**LAY, height=440, margin=dict(l=0, r=0, t=10, b=0), legend_title="",
                          xaxis_title="option15 sites", yaxis_title="new method sites")
        st.plotly_chart(fig, width="stretch")
    with cr:
        st.markdown("##### option15 source mix")
        fig = px.pie(mix, names="SOURCE_WINNER", values="N", hole=0.55,
                     color_discrete_sequence=[AMBER, RED, ACCENT, TEAL, PURPLE])
        fig.update_traces(textinfo="label+percent", textposition="inside")
        fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, width="stretch")
        st.caption("PLANET_ESTIMATE = Planet's own internal number echoed back as 'external' — "
                   "the core reliability defect this pipeline removes.")

    st.markdown("##### Largest divergences — where option15 is unreliable")
    big = both.sort_values("RELDIFF", ascending=False).head(15)[
        ["BRAND", "COUNTRY", "OPT15_SITES", "NEW_SITES", "SOURCE_WINNER", "SOURCE_TIER", "EXTERNAL_RELIABILITY"]]
    st.dataframe(
        big, width="stretch", hide_index=True,
        column_config={
            "BRAND": "Brand", "COUNTRY": "Market",
            "OPT15_SITES": st.column_config.NumberColumn("option15", format="%d"),
            "NEW_SITES": st.column_config.NumberColumn("new", format="%d"),
            "SOURCE_WINNER": "option15 source", "SOURCE_TIER": "new tier", "EXTERNAL_RELIABILITY": "new reliability",
        },
    )

    st.markdown("##### Source-authority distribution (new method)")
    rel_cnt = (gap.dropna(subset=["EXTERNAL_RELIABILITY"]).groupby("EXTERNAL_RELIABILITY")
               .size().reset_index(name="n"))
    fig = px.bar(rel_cnt, x="EXTERNAL_RELIABILITY", y="n", color="EXTERNAL_RELIABILITY",
                 color_discrete_map=REL_COLOR)
    fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=10, b=0),
                      xaxis_title="", yaxis_title="cells")
    st.plotly_chart(fig, width="stretch")
    dl(bench, "Export full benchmark (option15 vs new)", "footprint_benchmark_vs_opt15.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 10 · DATA QUALITY & PROVENANCE
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[9]:
    st.subheader("Data quality & provenance")
    dq = st.columns(4)
    dq[0].metric("Evidence facts", intc(len(evidence)))
    dq[1].metric("Facts with value", intc((evidence["VALUE_NUMBER"].notna()).sum()))
    dq[2].metric("Distinct sources", intc(evidence["SOURCE_URL"].nunique()))
    dq[3].metric("Cells flagged LOW", intc((gap["EXTERNAL_RELIABILITY"] == "LOW_SOURCE_REVIEW").sum()))

    cl, cr = st.columns(2)
    with cl:
        st.markdown("##### Source-authority tiers")
        tier_cnt = gap.dropna(subset=["SOURCE_TIER"]).groupby("SOURCE_TIER").size().reset_index(name="n")
        fig = px.bar(tier_cnt, x="SOURCE_TIER", y="n", color="SOURCE_TIER", color_discrete_map=TIER_COLOR,
                     category_orders={"SOURCE_TIER": ["HIGH", "MEDIUM", "LOW"]})
        fig.update_layout(**LAY, height=280, showlegend=False, margin=dict(l=0, r=0, t=10, b=0),
                          xaxis_title="", yaxis_title="cells")
        st.plotly_chart(fig, width="stretch")
    with cr:
        st.markdown("##### Count-basis grain (stock vs flow)")
        if "COUNT_BASIS" in evidence.columns:
            cb = evidence.dropna(subset=["COUNT_BASIS"]).groupby("COUNT_BASIS").size().reset_index(name="n")
            fig = px.bar(cb, x="COUNT_BASIS", y="n", color_discrete_sequence=[ACCENT])
            fig.update_layout(**LAY, height=280, margin=dict(l=0, r=0, t=10, b=0),
                              xaxis_title="", yaxis_title="facts")
            st.plotly_chart(fig, width="stretch")

    st.markdown("##### Research pipeline")
    pc = st.columns(4)
    pc[0].metric("Jobs run", intc(len(jobs)))
    pc[1].metric("Signals landed", intc(runs["SIGNALS_LANDED"].sum() if len(runs) else 0))
    pc[2].metric("API calls", intc(runs["API_CALLS"].sum() if len(runs) else 0))
    pc[3].metric("Run cost", eur(runs["EST_COST_USD"].sum() if len(runs) else 0))
    if len(runs):
        st.dataframe(runs, width="stretch", hide_index=True,
                     column_config={"EST_COST_USD": st.column_config.NumberColumn("Cost", format="$%.2f")})

    with st.expander("Lineage, compliance & reliability stance"):
        st.markdown(
            """
- **Internal (measured):** `PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER` (served) +
  `PROD_PRESENTATION.CURATED.CURATED_CCL_REVENUE` (revenue) — unified master across Planet's
  12 source systems; brand/operator resolved via validated `RESOLVE_BRAND25`.
- **External (grounded):** Cortex Planner VoI-gates cells → authors one query per cell → n8n runs
  SerpApi lanes + citation-confirm (fetch URL, confirm digits) → Cortex verifier grains each fact
  (country vs global; stock vs flow) → authority-weighted reconciler (`FP_SOURCE_TIER`).
- **Reliability = verify-or-abstain.** 276 cells returned no qualifying external evidence and are
  abstained (NO_EXTERNAL), never guessed. Weak sources (blogs, scrapers, social) are tiered LOW and
  flagged `LOW_SOURCE_REVIEW` instead of silently trusted.
- **Compliance:** no external page content is stored — only `place_id`/match, Option-A-sourced
  facts + citation metadata, and the licensed D&B layer (LRCSD-3362). The SerpApi key lives only in
  n8n, never in Snowflake.
            """
        )
    st.markdown("##### Evidence sample (citation-level provenance)")
    st.dataframe(
        evidence.head(300), width="stretch", hide_index=True, height=320,
        column_config={
            "VALUE_NUMBER": st.column_config.NumberColumn("Value", format="%.0f"),
            "CONFIDENCE": st.column_config.NumberColumn("Conf", format="%.2f"),
            "SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
        },
    )
    dl(evidence, "Export evidence facts", "footprint_evidence.csv")

# ═══════════════════════════════════════════════════════════════════════════════
# 11 · REPORT GENERATOR
# ═══════════════════════════════════════════════════════════════════════════════
with tabs[10]:
    st.subheader("Report generator & exports")
    st.caption("One-click commercial briefing plus every underlying table as CSV. Hand-off to "
               "Salesforce carries the gap, SoW band and approach note once PIA/LIA is cleared.")

    topn = nba.sort_values("PRIORITY_RANK").head(10)
    lines = [
        "# Planet Footprint Intelligence — Commercial Briefing",
        "",
        "## Scope",
        "- 25 enterprise brands x 21 Western-European markets (525 brand x country cells).",
        f"- Served stores (measured): {intc(served_total)}  ·  TTM book revenue: {eur(rev_total)}.",
        f"- External market sized: {intc(ext_total)} sites across {sized_cells} cells "
        f"({high_auth} high-authority, {low_src} flagged for review).",
        f"- Gap: {intc(gap_total)} sites  ·  illustrative gap value {eur(gap_val)}  ·  "
        f"{ws_cells} pure-whitespace cells.",
        "",
        "## Reliability vs previous (option15) run",
        "- On the 215 cells both methods sized, median difference = 10.7%; 61% agree within 25%.",
        "- 37% of option15's 'external' footprint (102/277 cells) was Planet's own internal estimate "
        "echoed back; this pipeline is measured-or-abstained, citation-confirmed, grain-corrected "
        "and source-authority-weighted.",
        "",
        "## Top 10 next-best-actions",
    ]
    for _, r in topn.iterrows():
        lines.append(
            f"{int(r['PRIORITY_RANK'])}. **{r['BRAND']}** ({r['VERTICAL']}) — gap {intc(r['GAP_SITES'])} "
            f"sites / {eur(r['GAP_VALUE_ILLUSTRATIVE_EUR'])}; reliability {r['RELIABILITY_TIER']}; "
            f"warm intro via {r['TOP_CROSS_BRAND_OPERATOR'] or 'n/a'}; AE {r['AE_OWNER'] or 'UNASSIGNED'}. "
            f"{r['RECOMMENDED_ACTION']}"
        )
    lines += [
        "",
        "## Activation guardrails",
        "- Existing-customer expansion only; intelligence, not marketing automation.",
        "- Warm-intro via operator/franchisee we already serve, not cold.",
        "- REQUIRES_REVIEW / LOW_SOURCE items are visible but never auto-pushed.",
        "- Hand-off only after PIA + LIA + Privacy Notice (DP Marketing Guidelines).",
        "",
        "_E-signature + encryption are applied at the activation/hand-off stage (DocuSign + "
        "envelope encryption); this briefing is the unsigned working copy._",
    ]
    report_md = "\n".join(lines)

    cl, cr = st.columns([3, 2])
    with cl:
        st.markdown(report_md)
    with cr:
        st.markdown("##### Downloads")
        st.download_button(":material/description: Executive briefing (Markdown)",
                           report_md.encode("utf-8"), "footprint_briefing.md", "text/markdown",
                           width="stretch")
        dl(nba, "Next-best-action (CSV)", "footprint_nba.csv")
        dl(sow, "Share-of-wallet (CSV)", "footprint_sow.csv")
        dl(gap, "Full 525-grid (CSV)", "footprint_grid_full.csv")
        dl(ops, "Operators (CSV)", "footprint_operators_full.csv")
        dl(load_benchmark(), "Benchmark vs option15 (CSV)", "footprint_benchmark.csv")
        st.caption("PDF export: print this tab to PDF from the browser, or deploy to "
                   "Streamlit-in-Snowflake for server-side signed PDFs.")
