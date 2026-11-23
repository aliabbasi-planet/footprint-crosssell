"""
Planet Footprint Cross-Sell Intelligence Dashboard  v2
======================================================
Combines ALL data sources: Option A (verified), AI Mode (estimated),
Planet internal footprint (actual payment points).

Tabs: Overview | World Map | Store Counts | Revenue | AI Insights | Next Action
"""
from __future__ import annotations

import altair as alt
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Planet footprint intelligence",
    page_icon=":material/analytics:",
    layout="wide",
    initial_sidebar_state="expanded",
)

S = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15"
PAL = dict(blue="#29B5E8", orange="#FF8B00", green="#36B37E", purple="#6554C0",
           red="#DE350B", teal="#00A3BF", yellow="#FFAB00", cyan="#79E2F2", slate="#64748B")
CONT_CLR = {"EUROPE": PAL["blue"], "ASIA PACIFIC": PAL["orange"], "NORTH AMERICA": PAL["green"],
            "LATAM & CARIBBEAN": PAL["purple"], "MIDDLE EAST & AFRICA": PAL["red"], "Other": PAL["slate"]}
COV_CLR = {"WHITESPACE": PAL["red"], "WIN_BACK": PAL["yellow"], "DEPTH": PAL["green"], "NO_EXTERNAL": PAL["slate"]}


# ── data loading ────────────────────────────────────────────────────────────
@st.cache_data(ttl=600, show_spinner="Loading brand × country master…")
def load_master() -> pd.DataFrame:
    return st.connection("snowflake").query(f"""
        WITH opta AS (
            SELECT UPPER(TRIM(merchant)) AS brand, UPPER(TRIM(country)) AS ckey,
                   value_number AS units, 'Option A' AS src, source_url, source_tier
            FROM {S}.INT_EXTERNAL_EVIDENCE
            WHERE metric='COUNTRY_UNITS' AND is_selected AND value_number IS NOT NULL
        ),
        ai AS (
            SELECT UPPER(TRIM(merchant)) AS brand, UPPER(TRIM(geo_name)) AS ckey,
                   value_number AS units, 'AI Mode' AS src, source_url, NULL AS source_tier
            FROM {S}.LANDING_AI_MODE_FACT
            WHERE fact_type='FOOTPRINT_COUNT' AND count_basis='TOTAL'
              AND geo_grain='COUNTRY' AND value_number IS NOT NULL
            QUALIFY ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(merchant)), UPPER(TRIM(geo_name))
                ORDER BY confidence DESC NULLS LAST, retrieval_timestamp DESC) = 1
        ),
        ext AS (
            SELECT brand, ckey, units, src, source_url, source_tier FROM opta
            UNION ALL
            SELECT brand, ckey, units, src, source_url, source_tier FROM ai
              WHERE NOT EXISTS (SELECT 1 FROM opta WHERE opta.brand=ai.brand AND opta.ckey=ai.ckey)
        ),
        planet AS (
            SELECT UPPER(TRIM(merchant)) AS brand, UPPER(TRIM(country)) AS ckey,
                   internal_stores AS pts, former_stores AS former
            FROM {S}.INT_INTERNAL_FOOTPRINT
        ),
        combined AS (
            SELECT COALESCE(e.brand, p.brand) AS brand,
                   COALESCE(e.ckey, p.ckey)   AS country_key,
                   e.units AS external_units, e.src AS data_source, e.source_url, e.source_tier,
                   COALESCE(p.pts, 0)    AS planet_points,
                   COALESCE(p.former, 0) AS former_points
            FROM ext e FULL OUTER JOIN planet p ON e.brand=p.brand AND e.ckey=p.ckey
        )
        SELECT c.*,
               CASE WHEN c.external_units IS NOT NULL AND c.planet_points = 0 AND c.former_points = 0 THEN 'WHITESPACE'
                    WHEN c.external_units IS NOT NULL AND c.former_points > 0 AND c.planet_points = 0 THEN 'WIN_BACK'
                    WHEN c.planet_points > 0 THEN 'DEPTH'
                    ELSE 'NO_EXTERNAL' END AS coverage,
               GREATEST(COALESCE(c.external_units,0) - c.planet_points, 0) AS gap,
               r.region AS continent, r.iso2
        FROM combined c
        LEFT JOIN {S}.DIM_COUNTRY_REGION r ON c.country_key = UPPER(TRIM(r.country_canonical))
        ORDER BY c.brand, c.country_key
    """)


@st.cache_data(ttl=600, show_spinner="Loading firmographics…")
def load_firmo() -> pd.DataFrame:
    return st.connection("snowflake").query(f"""
        SELECT brand, hq_country, website_or_domain AS domain, operating_model,
               ai_revenue_value AS rev_value, ai_revenue_currency AS rev_ccy,
               revenue_eur_hint_millions AS rev_eur, revenue_band,
               store_count_hint, primary_vertical, primary_source
        FROM {S}.VW_BRAND_FIRMOGRAPHICS
    """)


@st.cache_data(ttl=600, show_spinner="Loading AI facts…")
def load_ai_facts() -> pd.DataFrame:
    return st.connection("snowflake").query(f"""
        SELECT {S}.FP_CANON_BRAND(merchant) AS brand,
               fact_type, geo_grain, geo_name, count_basis,
               value_number, value_text, currency, as_of_year,
               product_family, provider, source_url, confidence
        FROM {S}.LANDING_AI_MODE_FACT
        WHERE ai_run_id = (SELECT MAX(ai_run_id) FROM {S}.LANDING_AI_MODE_FACT WHERE ai_run_id LIKE 'ai-202611%')
        ORDER BY brand, fact_type
    """)


@st.cache_data(ttl=600, show_spinner="Loading global AI totals…")
def load_global_totals() -> pd.DataFrame:
    return st.connection("snowflake").query(f"""
        SELECT UPPER(TRIM(merchant)) AS brand, value_number AS global_units, source_url
        FROM {S}.LANDING_AI_MODE_FACT
        WHERE fact_type='FOOTPRINT_COUNT' AND count_basis='TOTAL'
          AND geo_grain IN ('GLOBAL','CITY') AND value_number IS NOT NULL
        QUALIFY ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(merchant))
            ORDER BY value_number DESC, confidence DESC NULLS LAST) = 1
    """)


# ── load ────────────────────────────────────────────────────────────────────
df_master = load_master()
df_firmo = load_firmo()
df_facts = load_ai_facts()
df_global = load_global_totals()

ALL_BRANDS = sorted(df_master["BRAND"].dropna().unique().tolist())
ALL_CONTS = sorted(df_master["CONTINENT"].dropna().unique().tolist())
firmo_map = df_firmo.set_index("BRAND").to_dict("index") if not df_firmo.empty else {}

# ── sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### :material/filter_alt: Filters")
    sel_cont = st.multiselect("Continent", ALL_CONTS, default=ALL_CONTS)
    sel_cov = st.multiselect("Coverage", list(COV_CLR.keys()), default=list(COV_CLR.keys()))
    sel_src = st.multiselect("Data source", ["Option A", "AI Mode"], default=["Option A", "AI Mode"])
    sel_search = st.text_input("Search brand", placeholder="e.g. Starbucks")
    sel_show_internal_only = st.toggle("Show Planet-only rows (no external count)", value=False)
    st.divider()
    st.caption(
        ":material/warning: **Planet internal = payment points (terminals), not physical stores.** "
        "External counts from Option A (verified) or AI Mode (estimated). "
        "Gap = external − Planet points (directional, different units)."
    )

# ── filter ──────────────────────────────────────────────────────────────────
m = df_master["CONTINENT"].isin(sel_cont)
m &= df_master["COVERAGE"].isin(sel_cov)
if not sel_show_internal_only:
    m &= df_master["COVERAGE"] != "NO_EXTERNAL"
if sel_src:
    has_src = df_master["DATA_SOURCE"].isin(sel_src) | df_master["DATA_SOURCE"].isna()
    m &= has_src
if sel_search:
    m &= df_master["BRAND"].str.contains(sel_search, case=False, na=False)
df = df_master[m].copy()

# brand summary from filtered data
brand_agg = df.groupby("BRAND").agg(
    countries=("COUNTRY_KEY", "nunique"),
    total_ext=("EXTERNAL_UNITS", "sum"),
    total_planet=("PLANET_POINTS", "sum"),
    total_gap=("GAP", "sum"),
    ws_countries=("COVERAGE", lambda x: (x == "WHITESPACE").sum()),
    depth_countries=("COVERAGE", lambda x: (x == "DEPTH").sum()),
).reset_index()
brand_agg = brand_agg.merge(
    df_firmo[["BRAND", "REV_EUR", "REV_CCY", "DOMAIN", "OPERATING_MODEL"]],
    on="BRAND", how="left",
)
# add global totals for brands without country data
brand_agg = brand_agg.merge(df_global[["BRAND", "GLOBAL_UNITS"]], on="BRAND", how="left")
brand_agg["display_units"] = np.where(
    brand_agg["total_ext"] > 0, brand_agg["total_ext"], brand_agg["GLOBAL_UNITS"]
)

def fmt(n):
    if pd.isna(n) or n is None: return "—"
    if abs(n) >= 1e6: return f"{n/1e6:,.1f}M"
    if abs(n) >= 1e3: return f"{n/1e3:,.1f}K"
    return f"{n:,.0f}"

# ── header ──────────────────────────────────────────────────────────────────
st.markdown("# :material/analytics: Planet footprint cross-sell intelligence")
st.caption("Combined analysis: Option A (verified) + AI Mode (estimated) + Planet internal data.")

# ── tabs ────────────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    ":material/dashboard: Overview",
    ":material/public: World map",
    ":material/storefront: Store counts",
    ":material/payments: Revenue",
    ":material/neurology: AI insights",
    ":material/rocket_launch: Next action",
])


# ═══════════════════════════════════════════════════════════════════════════
# TAB 1 — EXECUTIVE OVERVIEW
# ═══════════════════════════════════════════════════════════════════════════
with tab1:
    n_brands = df["BRAND"].nunique()
    n_countries = df["COUNTRY_KEY"].nunique()
    total_planet = int(df["PLANET_POINTS"].sum())
    total_ext = int(df["EXTERNAL_UNITS"].dropna().sum())
    total_gap = int(df["GAP"].sum())
    n_ws = int((df["COVERAGE"] == "WHITESPACE").sum())
    rev_total = df_firmo["REV_EUR"].dropna().sum()

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Brands", f"{n_brands:,}")
    c2.metric("Countries", f"{n_countries:,}")
    c3.metric("Planet points", fmt(total_planet), help="Active payment points (terminals)")
    c4.metric("External units", fmt(total_ext), help="Option A + AI Mode store counts")
    c5.metric("Est. gap", fmt(total_gap), delta=f"{n_ws} whitespace markets")
    c6.metric("Revenue (EUR)", f"€{fmt(rev_total)}", help="Sum of enterprise brand revenue")

    st.divider()
    cl, cr = st.columns(2)

    with cl:
        st.markdown("##### Coverage state")
        cov = df.groupby("COVERAGE").size().reset_index(name="n")
        if not cov.empty:
            st.altair_chart(
                alt.Chart(cov).mark_arc(innerRadius=55, outerRadius=110).encode(
                    theta="n:Q",
                    color=alt.Color("COVERAGE:N", scale=alt.Scale(
                        domain=list(COV_CLR.keys()), range=list(COV_CLR.values())),
                        legend=alt.Legend(title=None, orient="bottom")),
                    tooltip=["COVERAGE", "n"],
                ).properties(height=280)
            )

    with cr:
        st.markdown("##### Data source mix")
        src = df[df["DATA_SOURCE"].notna()].groupby("DATA_SOURCE").size().reset_index(name="n")
        planet_only = int((df["DATA_SOURCE"].isna() & (df["PLANET_POINTS"] > 0)).sum())
        if planet_only > 0:
            src = pd.concat([src, pd.DataFrame([{"DATA_SOURCE": "Planet internal only", "n": planet_only}])])
        if not src.empty:
            st.altair_chart(
                alt.Chart(src).mark_arc(innerRadius=55, outerRadius=110).encode(
                    theta="n:Q",
                    color=alt.Color("DATA_SOURCE:N", scale=alt.Scale(
                        domain=["Option A", "AI Mode", "Planet internal only"],
                        range=[PAL["green"], PAL["yellow"], PAL["blue"]]),
                        legend=alt.Legend(title=None, orient="bottom")),
                    tooltip=["DATA_SOURCE", "n"],
                ).properties(height=280)
            )

    st.markdown("##### Top 10 brands by estimated gap")
    top10 = brand_agg.nlargest(10, "total_gap")[["BRAND", "total_gap", "total_ext", "total_planet", "REV_EUR"]]
    if not top10.empty:
        st.altair_chart(
            alt.Chart(top10).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
                x=alt.X("total_gap:Q", title="Estimated gap (external − Planet points)"),
                y=alt.Y("BRAND:N", sort="-x", title=None),
                color=alt.value(PAL["red"]),
                tooltip=["BRAND", alt.Tooltip("total_gap:Q", format=","),
                         alt.Tooltip("total_ext:Q", format=",", title="External"),
                         alt.Tooltip("total_planet:Q", format=",", title="Planet pts"),
                         alt.Tooltip("REV_EUR:Q", format=",.0f", title="Rev EUR M")],
            ).properties(height=350)
        )


# ═══════════════════════════════════════════════════════════════════════════
# TAB 2 — WORLD MAP
# ═══════════════════════════════════════════════════════════════════════════
with tab2:
    st.markdown("##### Coverage gap by country")
    map_brand = st.selectbox(
        "Filter by brand (or show all)", ["All brands"] + ALL_BRANDS,
        help="Select a brand to see its specific country gaps",
    )

    map_df = df.copy()
    if map_brand != "All brands":
        map_df = map_df[map_df["BRAND"] == map_brand]

    map_agg = (
        map_df[map_df["ISO2"].notna()]
        .groupby(["COUNTRY_KEY", "ISO2"])
        .agg(external=("EXTERNAL_UNITS", "sum"), planet=("PLANET_POINTS", "sum"),
             gap=("GAP", "sum"), brands=("BRAND", "nunique"))
        .reset_index()
    )
    map_agg["label"] = map_agg.apply(
        lambda r: f"{r['COUNTRY_KEY']}: {int(r['gap']):,} gap ({int(r['brands'])} brands)", axis=1
    )

    if not map_agg.empty:
        fig = px.choropleth(
            map_agg,
            locations="COUNTRY_KEY",
            locationmode="country names",
            color="gap",
            hover_name="COUNTRY_KEY",
            hover_data={"external": ":,", "planet": ":,", "gap": ":,", "brands": True},
            color_continuous_scale=["#36B37E", "#FFAB00", "#FF8B00", "#DE350B"],
            labels={"gap": "Gap (units)", "external": "External units", "planet": "Planet points"},
            title=f"{'All brands' if map_brand == 'All brands' else map_brand} — gap by country",
        )
        fig.update_layout(
            geo=dict(showframe=False, showcoastlines=True, coastlinecolor="#2D3748",
                     bgcolor="rgba(0,0,0,0)", landcolor="#1B2332", oceancolor="#0E1117",
                     showocean=True, projection_type="natural earth"),
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            font_color="#E8EDF3", height=550, margin=dict(l=0, r=0, t=40, b=0),
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No country-level data for selected filters.", icon=":material/info:")

    # planet coverage map
    if st.toggle("Show Planet coverage overlay", value=False):
        planet_map = (
            df[df["ISO2"].notna() & (df["PLANET_POINTS"] > 0)]
            .groupby(["COUNTRY_KEY", "ISO2"])
            .agg(planet=("PLANET_POINTS", "sum"), brands=("BRAND", "nunique"))
            .reset_index()
        )
        if not planet_map.empty:
            fig2 = px.choropleth(
                planet_map, locations="COUNTRY_KEY", locationmode="country names",
                color="planet", hover_name="COUNTRY_KEY",
                hover_data={"planet": ":,", "brands": True},
                color_continuous_scale=["#1B2332", "#29B5E8", "#36B37E"],
                labels={"planet": "Planet points"},
                title="Planet active payment points by country",
            )
            fig2.update_layout(
                geo=dict(showframe=False, showcoastlines=True, coastlinecolor="#2D3748",
                         bgcolor="rgba(0,0,0,0)", landcolor="#1B2332", oceancolor="#0E1117",
                         showocean=True, projection_type="natural earth"),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font_color="#E8EDF3", height=450, margin=dict(l=0, r=0, t=40, b=0),
            )
            st.plotly_chart(fig2, use_container_width=True)


# ═══════════════════════════════════════════════════════════════════════════
# TAB 3 — STORE COUNTS
# ═══════════════════════════════════════════════════════════════════════════
with tab3:
    st.markdown("##### Store count analysis — all sources combined")
    level = st.segmented_control("View", ["By continent", "By country", "Brand detail"], default="By continent")

    if level == "By continent":
        ca = df[df["CONTINENT"].notna()].groupby("CONTINENT").agg(
            brands=("BRAND", "nunique"), external=("EXTERNAL_UNITS", "sum"),
            planet=("PLANET_POINTS", "sum"), gap=("GAP", "sum"), countries=("COUNTRY_KEY", "nunique"),
        ).reset_index().sort_values("gap", ascending=False)

        cl, cr = st.columns(2)
        with cl:
            st.altair_chart(alt.Chart(ca).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
                x=alt.X("gap:Q", title="Gap"), y=alt.Y("CONTINENT:N", sort="-x", title=None),
                color=alt.Color("CONTINENT:N", scale=alt.Scale(domain=list(CONT_CLR.keys()), range=list(CONT_CLR.values())), legend=None),
                tooltip=["CONTINENT", alt.Tooltip("external:Q", format=","), alt.Tooltip("planet:Q", format=","), alt.Tooltip("gap:Q", format=","), "brands"],
            ).properties(height=280))
        with cr:
            st.altair_chart(alt.Chart(ca).mark_arc(innerRadius=50, outerRadius=100).encode(
                theta="gap:Q", color=alt.Color("CONTINENT:N", scale=alt.Scale(domain=list(CONT_CLR.keys()), range=list(CONT_CLR.values())), legend=alt.Legend(title=None, orient="bottom")),
                tooltip=["CONTINENT", alt.Tooltip("gap:Q", format=",")],
            ).properties(height=280))
        st.dataframe(ca.rename(columns={"CONTINENT": "Continent", "brands": "Brands", "external": "External", "planet": "Planet pts", "gap": "Gap", "countries": "Countries"}),
                     column_config={"External": st.column_config.NumberColumn(format="%,.0f"), "Planet pts": st.column_config.NumberColumn(format="%,.0f"), "Gap": st.column_config.NumberColumn(format="%,.0f")}, hide_index=True)

    elif level == "By country":
        ctry = df.groupby(["COUNTRY_KEY", "CONTINENT"]).agg(brands=("BRAND", "nunique"), external=("EXTERNAL_UNITS", "sum"), planet=("PLANET_POINTS", "sum"), gap=("GAP", "sum")).reset_index().sort_values("gap", ascending=False)
        st.altair_chart(alt.Chart(ctry.head(20)).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
            x=alt.X("gap:Q", title="Gap"), y=alt.Y("COUNTRY_KEY:N", sort="-x", title=None),
            color=alt.Color("CONTINENT:N", scale=alt.Scale(domain=list(CONT_CLR.keys()), range=list(CONT_CLR.values())), legend=alt.Legend(title="Continent", orient="right")),
            tooltip=["COUNTRY_KEY", "CONTINENT", alt.Tooltip("external:Q", format=","), alt.Tooltip("planet:Q", format=","), alt.Tooltip("gap:Q", format=","), "brands"],
        ).properties(height=500))
        st.dataframe(ctry.rename(columns={"COUNTRY_KEY": "Country", "CONTINENT": "Continent", "brands": "Brands", "external": "External", "planet": "Planet pts", "gap": "Gap"}),
                     column_config={"External": st.column_config.NumberColumn(format="%,.0f"), "Planet pts": st.column_config.NumberColumn(format="%,.0f"), "Gap": st.column_config.NumberColumn(format="%,.0f")}, hide_index=True, height=400)

    else:  # Brand detail
        sel_b = st.selectbox("Select brand", ALL_BRANDS, index=0)
        bdata = df[df["BRAND"] == sel_b].sort_values("GAP", ascending=False)
        fi = firmo_map.get(sel_b, {})

        with st.container(border=True):
            mc = st.columns(4)
            mc[0].metric("Domain", fi.get("DOMAIN", "—"))
            mc[1].metric("Revenue", f"€{fi.get('REV_EUR', 0):,.0f}M" if fi.get("REV_EUR") else "—")
            mc[2].metric("Countries", f"{len(bdata):,}")
            mc[3].metric("Operating model", str(fi.get("OPERATING_MODEL", "—"))[:40])

        if not bdata.empty:
            st.dataframe(
                bdata[["COUNTRY_KEY", "EXTERNAL_UNITS", "DATA_SOURCE", "PLANET_POINTS", "FORMER_POINTS", "GAP", "COVERAGE", "CONTINENT", "SOURCE_URL"]]
                .rename(columns={"COUNTRY_KEY": "Country", "EXTERNAL_UNITS": "External (stores)", "DATA_SOURCE": "Source",
                                 "PLANET_POINTS": "Planet points", "FORMER_POINTS": "Former", "GAP": "Gap", "COVERAGE": "Status", "CONTINENT": "Continent", "SOURCE_URL": "Evidence"}),
                column_config={
                    "External (stores)": st.column_config.NumberColumn(format="%,.0f"),
                    "Planet points": st.column_config.NumberColumn(format="%,.0f"),
                    "Gap": st.column_config.NumberColumn(format="%,.0f"),
                    "Evidence": st.column_config.LinkColumn(display_text="Link", width="small"),
                }, hide_index=True, height=400,
            )
        else:
            gt = df_global[df_global["BRAND"] == sel_b]
            if not gt.empty:
                st.info(f"No country-level data. Global AI estimate: **{int(gt.iloc[0]['GLOBAL_UNITS']):,}** total locations.", icon=":material/info:")
            else:
                st.info("No store count data available for this brand.", icon=":material/info:")

    st.download_button(":material/download: Export data", df.to_csv(index=False).encode("utf-8"), "planet_store_counts.csv", "text/csv")


# ═══════════════════════════════════════════════════════════════════════════
# TAB 4 — REVENUE
# ═══════════════════════════════════════════════════════════════════════════
with tab4:
    st.markdown("##### Revenue analysis (EUR-normalised)")
    rev = df_firmo[df_firmo["REV_EUR"].notna() & (df_firmo["REV_EUR"] > 0)].copy()

    if not rev.empty:
        # merge continent
        rev = rev.merge(
            df.groupby("BRAND")["CONTINENT"].agg(lambda x: x.value_counts().index[0] if len(x) > 0 else "Other").reset_index().rename(columns={"CONTINENT": "cont"}),
            on="BRAND", how="left",
        )
        rev["cont"] = rev["cont"].fillna("Other")

        cl, cr = st.columns(2)
        with cl:
            st.markdown("###### Revenue by continent")
            rc = rev.groupby("cont")["REV_EUR"].sum().reset_index().sort_values("REV_EUR", ascending=False)
            st.altair_chart(alt.Chart(rc).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
                x=alt.X("REV_EUR:Q", title="EUR M"), y=alt.Y("cont:N", sort="-x", title=None),
                color=alt.Color("cont:N", scale=alt.Scale(domain=list(CONT_CLR.keys()), range=list(CONT_CLR.values())), legend=None),
                tooltip=["cont", alt.Tooltip("REV_EUR:Q", format=",.0f")],
            ).properties(height=250))
        with cr:
            st.markdown("###### Revenue share")
            st.altair_chart(alt.Chart(rc).mark_arc(innerRadius=50, outerRadius=100).encode(
                theta="REV_EUR:Q", color=alt.Color("cont:N", scale=alt.Scale(domain=list(CONT_CLR.keys()), range=list(CONT_CLR.values())), legend=alt.Legend(title=None, orient="bottom")),
                tooltip=["cont", alt.Tooltip("REV_EUR:Q", format=",.0f")],
            ).properties(height=250))

        st.divider()
        st.markdown("###### Top 15 by revenue")
        top_rev = rev.nlargest(15, "REV_EUR")
        st.altair_chart(alt.Chart(top_rev).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
            x=alt.X("REV_EUR:Q", title="Revenue (EUR M)"), y=alt.Y("BRAND:N", sort="-x", title=None),
            color=alt.Color("cont:N", scale=alt.Scale(domain=list(CONT_CLR.keys()), range=list(CONT_CLR.values())), legend=alt.Legend(title="Continent", orient="right")),
            tooltip=["BRAND", alt.Tooltip("REV_EUR:Q", format=",.0f"), "REV_CCY", "cont"],
        ).properties(height=400))

        st.divider()
        st.markdown("###### Opportunity matrix: revenue vs gap")
        scatter_src = brand_agg[(brand_agg["REV_EUR"].notna()) & (brand_agg["REV_EUR"] > 0) & (brand_agg["total_gap"] > 0)].copy()
        if not scatter_src.empty:
            scatter_src = scatter_src.merge(rev[["BRAND", "cont"]].drop_duplicates(), on="BRAND", how="left")
            st.altair_chart(
                alt.Chart(scatter_src).mark_circle(opacity=0.7).encode(
                    x=alt.X("REV_EUR:Q", scale=alt.Scale(type="log"), title="Revenue EUR M (log)"),
                    y=alt.Y("total_gap:Q", scale=alt.Scale(type="log"), title="Gap (log)"),
                    size=alt.Size("countries:Q", scale=alt.Scale(range=[40, 500]), legend=alt.Legend(title="Countries")),
                    color=alt.Color("cont:N", scale=alt.Scale(domain=list(CONT_CLR.keys()), range=list(CONT_CLR.values())), legend=alt.Legend(title="Continent")),
                    tooltip=["BRAND", alt.Tooltip("REV_EUR:Q", format=",.0f"), alt.Tooltip("total_gap:Q", format=","), "countries", "cont"],
                ).properties(height=420).interactive()
            )
            st.caption(":material/target: Top-right = high revenue + large gap — prime targets.")
    else:
        st.info("No revenue data for selected filters.", icon=":material/info:")


# ═══════════════════════════════════════════════════════════════════════════
# TAB 5 — AI INSIGHTS
# ═══════════════════════════════════════════════════════════════════════════
with tab5:
    st.markdown("##### AI Mode extracted intelligence")
    st.caption("Every fact extracted from Google AI Mode answers — with source URL citations.")

    ai_brand = st.selectbox("Select brand", ["All"] + sorted(df_facts["BRAND"].unique().tolist()), key="ai_brand")
    ai_type = st.multiselect("Fact type", sorted(df_facts["FACT_TYPE"].unique().tolist()), default=sorted(df_facts["FACT_TYPE"].unique().tolist()))

    af = df_facts[df_facts["FACT_TYPE"].isin(ai_type)]
    if ai_brand != "All":
        af = af[af["BRAND"] == ai_brand]

    if not af.empty:
        # summary cards
        ft_counts = af["FACT_TYPE"].value_counts()
        cols = st.columns(min(len(ft_counts), 6))
        for i, (ft, cnt) in enumerate(ft_counts.items()):
            cols[i % len(cols)].metric(ft.replace("_", " ").title(), f"{cnt:,}")

        st.divider()
        st.dataframe(
            af[["BRAND", "FACT_TYPE", "GEO_GRAIN", "GEO_NAME", "VALUE_NUMBER", "VALUE_TEXT",
                "CURRENCY", "PRODUCT_FAMILY", "PROVIDER", "AS_OF_YEAR", "SOURCE_URL", "CONFIDENCE"]]
            .rename(columns={"BRAND": "Brand", "FACT_TYPE": "Type", "GEO_GRAIN": "Grain",
                             "GEO_NAME": "Geo", "VALUE_NUMBER": "Number", "VALUE_TEXT": "Text",
                             "CURRENCY": "CCY", "PRODUCT_FAMILY": "Product", "PROVIDER": "Provider",
                             "AS_OF_YEAR": "Year", "SOURCE_URL": "Source", "CONFIDENCE": "Conf."}),
            column_config={
                "Number": st.column_config.NumberColumn(format="%,.1f"),
                "Source": st.column_config.LinkColumn(display_text="Link", width="small"),
                "Conf.": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.1f"),
            }, hide_index=True, height=500,
        )
        st.download_button(":material/download: Export AI facts", af.to_csv(index=False).encode("utf-8"), "planet_ai_facts.csv", "text/csv")
    else:
        st.info("No AI facts for selected filters.", icon=":material/info:")


# ═══════════════════════════════════════════════════════════════════════════
# TAB 6 — NEXT BEST ACTION
# ═══════════════════════════════════════════════════════════════════════════
with tab6:
    st.markdown("##### Prioritised next best action")

    scored = brand_agg[brand_agg["total_gap"] > 0].copy()
    if not scored.empty and len(scored) > 1:
        scored["r_gap"] = scored["total_gap"].rank(pct=True)
        scored["r_rev"] = scored["REV_EUR"].rank(pct=True, na_option="bottom")
        scored["r_ws"] = scored["ws_countries"].rank(pct=True)
        scored["score"] = ((scored["r_gap"] + scored["r_rev"] + scored["r_ws"]) / 3 * 100).round(1)
        scored["urgency"] = pd.cut(scored["score"], bins=[0, 33, 66, 100], labels=["Monitor", "Pursue", "Act now"])

        def action(r):
            if r["ws_countries"] > 0 and (r.get("REV_EUR") or 0) > 500:
                return "High-value whitespace — new market entry"
            if r["ws_countries"] > 0:
                return "Whitespace available — validate with Places"
            if r["depth_countries"] > 0:
                return "Upsell — deepen existing coverage"
            return "Needs enrichment"
        scored["action"] = scored.apply(action, axis=1)
        scored = scored.sort_values("score", ascending=False)

        c1, c2, c3 = st.columns(3)
        act = int((scored["urgency"] == "Act now").sum())
        pur = int((scored["urgency"] == "Pursue").sum())
        mon = int((scored["urgency"] == "Monitor").sum())
        c1.metric(":material/priority_high: Act now", f"{act} brands")
        c2.metric(":material/trending_up: Pursue", f"{pur} brands")
        c3.metric(":material/schedule: Monitor", f"{mon} brands")

        st.divider()

        # Priority MAP
        st.markdown("###### Priority map — where to act first")
        nba_brand = st.selectbox("Focus brand", ["All (aggregate)"] + scored["BRAND"].tolist(), key="nba_brand")

        if nba_brand == "All (aggregate)":
            nba_map = df[df["ISO2"].notna() & (df["GAP"] > 0)].groupby(["COUNTRY_KEY", "ISO2"]).agg(gap=("GAP", "sum"), brands=("BRAND", "nunique")).reset_index()
        else:
            nba_map = df[(df["BRAND"] == nba_brand) & df["ISO2"].notna() & (df["GAP"] > 0)].groupby(["COUNTRY_KEY", "ISO2"]).agg(gap=("GAP", "sum")).reset_index()
            nba_map["brands"] = 1

        if not nba_map.empty:
            fig_nba = px.choropleth(
                nba_map, locations="COUNTRY_KEY", locationmode="country names",
                color="gap", hover_name="COUNTRY_KEY",
                hover_data={"gap": ":,", "brands": True},
                color_continuous_scale=["#FFAB00", "#FF8B00", "#DE350B"],
                labels={"gap": "Gap", "brands": "Brands"},
                title=f"Priority: {nba_brand}",
            )
            fig_nba.update_layout(
                geo=dict(showframe=False, showcoastlines=True, coastlinecolor="#2D3748",
                         bgcolor="rgba(0,0,0,0)", landcolor="#1B2332", oceancolor="#0E1117",
                         showocean=True, projection_type="natural earth"),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font_color="#E8EDF3", height=450, margin=dict(l=0, r=0, t=40, b=0),
            )
            st.plotly_chart(fig_nba, use_container_width=True)

        st.divider()
        st.markdown("###### Top 25 priority targets")
        top25 = scored.head(25)[["BRAND", "score", "total_gap", "REV_EUR", "ws_countries", "countries", "DOMAIN", "action"]].rename(columns={
            "BRAND": "Brand", "score": "Score", "total_gap": "Gap", "REV_EUR": "Revenue EUR M",
            "ws_countries": "WS countries", "countries": "Countries", "DOMAIN": "Domain", "action": "Action"})
        st.dataframe(top25, column_config={
            "Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
            "Revenue EUR M": st.column_config.NumberColumn(format="€%.0f M"),
            "Gap": st.column_config.NumberColumn(format="%,.0f"),
        }, hide_index=True, height=600)
        st.download_button(":material/download: Export priorities", top25.to_csv(index=False).encode("utf-8"), "planet_priorities.csv", "text/csv")

    else:
        st.info("No gap data available for scoring.", icon=":material/info:")

    with st.expander(":material/help: Methodology"):
        st.markdown("""
**Score** = average percentile of: gap size, revenue, whitespace country count (0–100).

**Key caveat:** Planet internal data counts **payment points (terminals)**, not physical stores.
External data counts **stores/outlets**. A single store may have 3–10 terminals.
Gap = external stores − Planet points is therefore **directional** — the true store-level
gap is smaller. This is intentional: it identifies WHERE the opportunity exists, not the
exact number. Validate with the Google Places lane for store-level precision.

**Data sources:**
- :green[Option A] — verified counts from brand disclosures, Wikipedia, annual reports
- :orange[AI Mode] — estimated from Google AI Mode synthesis of public information
- :blue[Planet internal] — actual payment points from Planet CCL system
        """)
