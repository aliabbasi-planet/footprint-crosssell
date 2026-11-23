"""
Planet Footprint Gap Intelligence — 25 Group-A Brands
=====================================================
Multi-source adjudicated gap analysis across 21 Western European countries.
Data: FOOTPRINT_ADJUDICATED (AI Mode + Google Search + Google Maps + Planet internal).
"""
from __future__ import annotations

import altair as alt
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Footprint Gap Intelligence — 25 Brands",
    page_icon=":material/analytics:",
    layout="wide",
    initial_sidebar_state="expanded",
)

S = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15"

GROUP_A = [
    "MARRIOTT","IHG HOTELS","RADISSON","SCANDIC HOTELS","NH HOTEL GROUP",
    "STARBUCKS","BURGER KING","SSP","DOLCE & GABBANA","LUXOTTICA",
    "SUBDUED","SOHO HOUSE","WHITBREAD","FNAC","EUROPCAR",
    "MANDARIN ORIENTAL","ROSEWOOD HOTELS","KRISPY KREME","PRINTEMPS",
    "SELFRIDGES & CO","AMERICAN VINTAGE","ISABEL MARANT","APM MONACO",
    "CLERMONT HOTELS","GLH HOTELS",
]
EU21 = [
    "AUSTRIA","BELGIUM","CZECH REPUBLIC","DENMARK","FINLAND","FRANCE",
    "GERMANY","GREECE","ICELAND","IRELAND","ITALY","LUXEMBOURG","MONACO",
    "NETHERLANDS","NORWAY","POLAND","PORTUGAL","SPAIN","SWEDEN",
    "SWITZERLAND","UNITED KINGDOM",
]

# ── COLORS ──────────────────────────────────────────────────────────────────
COV_CLR = {"WHITESPACE": "#E53E3E", "DEPTH": "#3182CE", "NO_EXTERNAL": "#A0AEC0"}
SRC_CLR = {"AI_MODE": "#4299E1", "PLANET_ESTIMATE": "#ED8936",
           "GOOGLE_SEARCH": "#48BB78", "GOOGLE_MAPS": "#9F7AEA", "none": "#A0AEC0"}
GEO = dict(showframe=False, showcoastlines=True, coastlinecolor="#2D3748",
           bgcolor="rgba(0,0,0,0)", landcolor="#1B2332", oceancolor="#0E1117",
           showocean=True, projection_type="natural earth",
           scope="europe", center=dict(lat=54, lon=10))
LAY = dict(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
           font_color="#E8EDF3")


def _vertical(brand: str) -> str:
    hotels = {"MARRIOTT","IHG HOTELS","RADISSON","SCANDIC HOTELS","NH HOTEL GROUP",
              "SOHO HOUSE","WHITBREAD","MANDARIN ORIENTAL","ROSEWOOD HOTELS",
              "CLERMONT HOTELS","GLH HOTELS"}
    fnb = {"STARBUCKS","BURGER KING","SSP","KRISPY KREME"}
    travel = {"EUROPCAR"}
    if brand in hotels: return "Hotels"
    if brand in fnb: return "F&B / QSR"
    if brand in travel: return "Travel / Mobility"
    return "Luxury / Retail"


def fmt(n):
    if pd.isna(n) or n is None: return "—"
    n = float(n)
    if abs(n) >= 1e6: return f"{n/1e6:,.1f}M"
    if abs(n) >= 1e3: return f"{n/1e3:,.1f}K"
    return f"{n:,.0f}"


# ── DATA ────────────────────────────────────────────────────────────────────

@st.cache_data(ttl=600, show_spinner="Loading adjudicated footprint…")
def load_data() -> pd.DataFrame:
    brands_sql = ",".join(f"'{b}'" for b in GROUP_A)
    countries_sql = ",".join(f"'{c}'" for c in EU21)
    return st.connection("snowflake").query(f"""
        SELECT a.brand, a.country, a.adjudicated_store_count AS stores,
               a.source_winner AS source, a.confidence,
               COALESCE(a.planet_terminals, 0) AS planet_pts,
               COALESCE(a.planet_est_stores, 0) AS planet_est,
               COALESCE(a.gap, 0) AS gap,
               a.coverage_category AS coverage,
               a.source_url, a.adjudication_reasoning AS reasoning,
               r.iso2
        FROM {S}.FOOTPRINT_ADJUDICATED a
        LEFT JOIN {S}.DIM_COUNTRY_REGION r
            ON a.country = UPPER(TRIM(r.country_canonical))
        WHERE a.brand IN ({brands_sql})
          AND a.country IN ({countries_sql})
          AND (a.adjudicated_store_count IS NULL OR a.adjudicated_store_count < 50000)
        ORDER BY a.brand, a.country
    """)


@st.cache_data(ttl=600, show_spinner="Loading brand metadata…")
def load_brands() -> pd.DataFrame:
    return st.connection("snowflake").query(f"""
        SELECT UPPER(TRIM(brand)) AS brand, location_type, domain, priority_country
        FROM {S}.BENCHMARK_BRANDS
    """)


@st.cache_data(ttl=600, show_spinner="Loading revenue-weighted opportunity model…")
def load_opp_brand() -> pd.DataFrame:
    return st.connection("snowflake").query(
        f"SELECT * FROM {S}.FOOTPRINT_OPPORTUNITY_BRAND ORDER BY opportunity_rank")


@st.cache_data(ttl=600, show_spinner="Loading opportunity cells…")
def load_opp_value() -> pd.DataFrame:
    return st.connection("snowflake").query(f"SELECT * FROM {S}.FOOTPRINT_OPPORTUNITY_VALUE")


@st.cache_data(ttl=600, show_spinner="Loading full brand × country grid…")
def load_opp_grid() -> pd.DataFrame:
    return st.connection("snowflake").query(f"SELECT * FROM {S}.FOOTPRINT_OPPORTUNITY_GRID")


df_all = load_data()
df_brands = load_brands()
opp_brand = load_opp_brand()
opp_value = load_opp_value()
opp_grid = load_opp_grid()

# add vertical
df_all["vertical"] = df_all["BRAND"].apply(_vertical)

# brand metadata lookup
brand_meta = df_brands.set_index("BRAND").to_dict("index")

# ── SIDEBAR ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### :material/analytics: Gap Intelligence")
    st.caption("25 Group-A brands | 21 EU countries")
    st.divider()

    if st.button(":material/refresh: Clear cache & reload data", use_container_width=True,
                 help="Force a fresh pull from Snowflake — bypasses the 10-minute data cache."):
        st.cache_data.clear()
        st.rerun()

    all_brands = sorted(df_all["BRAND"].unique().tolist())
    all_countries = sorted(df_all["COUNTRY"].unique().tolist())

    sel_countries = st.multiselect(
        "Countries", all_countries, default=all_countries,
        help="Filter by country — shows only brands present in selected countries")
    sel_brands = st.multiselect(
        "Brands", all_brands, default=all_brands,
        help="Filter by brand — shows only countries where selected brands operate")

    cov_options = sorted(df_all["COVERAGE"].dropna().unique().tolist())
    sel_cov = st.multiselect("Coverage type", cov_options, default=cov_options)

    src_options = sorted(df_all["SOURCE"].dropna().unique().tolist())
    sel_src = st.multiselect("Data source", src_options, default=src_options)

    st.divider()
    st.caption(
        ":material/info: **Planet data = payment terminals.** "
        "External = store locations. Gap is directional, not exact."
    )

# apply filters
mask = (
    df_all["BRAND"].isin(sel_brands) &
    df_all["COUNTRY"].isin(sel_countries) &
    df_all["COVERAGE"].isin(sel_cov) &
    df_all["SOURCE"].fillna("none").isin(sel_src + (["none"] if "none" not in sel_src else []))
)
df = df_all[mask].copy()

# aggregations
brand_agg = df.groupby("BRAND").agg(
    countries=("COUNTRY", "nunique"),
    total_stores=("STORES", lambda x: x.dropna().sum()),
    total_planet=("PLANET_PTS", "sum"),
    total_gap=("GAP", "sum"),
    ws=("COVERAGE", lambda x: (x == "WHITESPACE").sum()),
    depth=("COVERAGE", lambda x: (x == "DEPTH").sum()),
    avg_conf=("CONFIDENCE", "mean"),
).reset_index()
brand_agg["vertical"] = brand_agg["BRAND"].apply(_vertical)

# Gap-weighted data confidence per brand:
# pairs with larger gaps carry more weight in the confidence score
# so a brand with a big gap backed by low-confidence data scores lower
gap_conf = df[df["GAP"] > 0].copy()
if not gap_conf.empty:
    gap_conf["w"] = gap_conf["GAP"] * gap_conf["CONFIDENCE"].fillna(0)
    gc_agg = gap_conf.groupby("BRAND").agg(
        wc=("w", "sum"), tg=("GAP", "sum"),
        src_mix=("SOURCE", lambda x: x.nunique()),
        has_maps=("SOURCE", lambda x: (x == "GOOGLE_MAPS").sum()),
        has_wiki=("SOURCE", lambda x: (x == "GOOGLE_SEARCH").sum()),
    ).reset_index()
    gc_agg["data_confidence"] = np.where(gc_agg["tg"] > 0, gc_agg["wc"] / gc_agg["tg"], 0)
    # bonus: multiple independent sources increase trust
    gc_agg["data_confidence"] = (gc_agg["data_confidence"] * (1 + 0.05 * gc_agg["src_mix"])).clip(0, 1)
    brand_agg = brand_agg.merge(gc_agg[["BRAND", "data_confidence"]], on="BRAND", how="left")
    brand_agg["data_confidence"] = brand_agg["data_confidence"].fillna(0).round(2)
else:
    brand_agg["data_confidence"] = 0.0

country_agg = df.groupby("COUNTRY").agg(
    brands=("BRAND", "nunique"),
    total_stores=("STORES", lambda x: x.dropna().sum()),
    total_planet=("PLANET_PTS", "sum"),
    total_gap=("GAP", "sum"),
    ws=("COVERAGE", lambda x: (x == "WHITESPACE").sum()),
    depth=("COVERAGE", lambda x: (x == "DEPTH").sum()),
).reset_index()
country_agg = country_agg.merge(
    df[["COUNTRY", "ISO2"]].drop_duplicates(), on="COUNTRY", how="left")


# ── HEADER ──────────────────────────────────────────────────────────────────
st.markdown("# :material/analytics: Footprint Gap Intelligence")
st.caption("Multi-source adjudicated analysis — 25 Group-A brands across 21 Western European countries")

# ── TABS ────────────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs([
    ":material/dashboard: Summary",
    ":material/grid_on: Gap Heatmap",
    ":material/public: Country View",
    ":material/storefront: Brand Deep-Dive",
    ":material/verified: Data Quality",
    ":material/rocket_launch: Priority & Action",
    ":material/picture_as_pdf: Report Generator",
])


# ═══════════════════════════════════════════════════════════════════════════
# TAB 1 — EXECUTIVE SUMMARY
# ═══════════════════════════════════════════════════════════════════════════
with tab1:
    n_brands = df["BRAND"].nunique()
    n_countries = df["COUNTRY"].nunique()
    total_stores = int(df["STORES"].dropna().sum())
    total_planet = int(df["PLANET_PTS"].sum())
    total_gap = int(df["GAP"].sum())
    n_ws = int((df["COVERAGE"] == "WHITESPACE").sum())

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Brands", f"{n_brands}")
    c2.metric("Countries", f"{n_countries}")
    c3.metric("External stores", fmt(total_stores))
    c4.metric("Planet terminals", fmt(total_planet))
    c5.metric("Total gap", fmt(total_gap))
    c6.metric("Whitespace pairs", f"{n_ws}")

    st.divider()
    cl, cr = st.columns(2)

    with cl:
        st.markdown("##### Coverage distribution")
        cov = df.groupby("COVERAGE").size().reset_index(name="n")
        if not cov.empty:
            st.altair_chart(
                alt.Chart(cov).mark_arc(innerRadius=60, outerRadius=120).encode(
                    theta="n:Q",
                    color=alt.Color("COVERAGE:N", scale=alt.Scale(
                        domain=list(COV_CLR.keys()), range=list(COV_CLR.values())),
                        legend=alt.Legend(title=None, orient="bottom")),
                    tooltip=["COVERAGE", "n"],
                ).properties(height=300), use_container_width=True)

    with cr:
        st.markdown("##### Data source distribution")
        src = df["SOURCE"].fillna("none").value_counts().reset_index()
        src.columns = ["Source", "Count"]
        if not src.empty:
            st.altair_chart(
                alt.Chart(src).mark_arc(innerRadius=60, outerRadius=120).encode(
                    theta="Count:Q",
                    color=alt.Color("Source:N", scale=alt.Scale(
                        domain=list(SRC_CLR.keys()), range=list(SRC_CLR.values())),
                        legend=alt.Legend(title=None, orient="bottom")),
                    tooltip=["Source", "Count"],
                ).properties(height=300), use_container_width=True)

    st.divider()
    st.markdown("##### Brand overview")
    if not brand_agg.empty:
        ba = brand_agg.sort_values("total_gap", ascending=False)
        disp = ba[["BRAND","vertical","countries","total_stores","total_planet",
                    "total_gap","ws","depth","avg_conf"]].copy()
        disp.columns = ["Brand","Vertical","Countries","Ext. stores","Planet pts",
                        "Gap","Whitespace","Depth","Avg confidence"]
        st.dataframe(disp, column_config={
            "Ext. stores": st.column_config.NumberColumn(format="%,.0f"),
            "Planet pts": st.column_config.NumberColumn(format="%,.0f"),
            "Gap": st.column_config.NumberColumn(format="%,.0f"),
            "Avg confidence": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f"),
        }, hide_index=True, height=600, use_container_width=True)


# ═══════════════════════════════════════════════════════════════════════════
# TAB 2 — GAP HEATMAP
# ═══════════════════════════════════════════════════════════════════════════
with tab2:
    st.markdown("##### Brand x Country gap heatmap")
    st.caption("Blue = small gap (Planet well-covered) | Red = large gap (opportunity)")

    heat_df = df[df["GAP"].notna()].copy()
    if not heat_df.empty:
        # pivot for heatmap
        st.altair_chart(
            alt.Chart(heat_df).mark_rect(cornerRadius=2).encode(
                x=alt.X("COUNTRY:N", title=None, sort=EU21,
                         axis=alt.Axis(labelAngle=-45, labelFontSize=10)),
                y=alt.Y("BRAND:N", title=None,
                         sort=alt.EncodingSortField(field="GAP", op="sum", order="descending")),
                color=alt.Color("GAP:Q",
                    scale=alt.Scale(scheme="blueorange", domainMid=0),
                    legend=alt.Legend(title="Gap", orient="right")),
                tooltip=["BRAND", "COUNTRY",
                         alt.Tooltip("STORES:Q", format=",", title="Ext. stores"),
                         alt.Tooltip("PLANET_PTS:Q", format=",", title="Planet pts"),
                         alt.Tooltip("GAP:Q", format=",", title="Gap"),
                         "COVERAGE", "SOURCE"],
            ).properties(height=700, width=800), use_container_width=True)

    st.divider()
    st.markdown("##### Gap by brand (stacked by coverage)")
    if not df.empty:
        stk = df[df["GAP"] > 0].copy()
        if not stk.empty:
            st.altair_chart(
                alt.Chart(stk).mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3).encode(
                    x=alt.X("sum(GAP):Q", title="Total gap"),
                    y=alt.Y("BRAND:N", title=None,
                             sort=alt.EncodingSortField(field="GAP", op="sum", order="descending")),
                    color=alt.Color("COVERAGE:N", scale=alt.Scale(
                        domain=list(COV_CLR.keys()), range=list(COV_CLR.values())),
                        legend=alt.Legend(title="Coverage", orient="right")),
                    tooltip=["BRAND", "COVERAGE", alt.Tooltip("sum(GAP):Q", format=",")],
                ).properties(height=600), use_container_width=True)


# ═══════════════════════════════════════════════════════════════════════════
# TAB 3 — COUNTRY VIEW
# ═══════════════════════════════════════════════════════════════════════════
with tab3:
    st.markdown("##### European gap overview — filter by brand or country")

    # Map-level filters
    mc1, mc2 = st.columns(2)
    with mc1:
        map_brand = st.selectbox("Filter map by brand",
                                  ["All brands"] + sorted(df["BRAND"].unique().tolist()),
                                  key="map_brand_filter")
    with mc2:
        map_country = st.selectbox("Highlight country",
                                    ["All countries"] + sorted(df["COUNTRY"].unique().tolist()),
                                    key="map_country_filter")

    # build map data based on filters
    map_src = df.copy()
    if map_brand != "All brands":
        map_src = map_src[map_src["BRAND"] == map_brand]

    map_agg = (
        map_src[map_src["ISO2"].notna()]
        .groupby(["COUNTRY", "ISO2"])
        .agg(total_stores=("STORES", lambda x: x.dropna().sum()),
             total_planet=("PLANET_PTS", "sum"),
             total_gap=("GAP", "sum"),
             brands=("BRAND", "nunique"))
        .reset_index()
    )

    if not map_agg.empty:
        map_title = f"{'All brands' if map_brand == 'All brands' else map_brand} — gap by country"
        fig = px.choropleth(
            map_agg, locations="COUNTRY", locationmode="country names",
            color="total_gap", hover_name="COUNTRY",
            hover_data={"total_stores": ":,", "total_planet": ":,",
                        "total_gap": ":,", "brands": True, "COUNTRY": False},
            color_continuous_scale="YlOrRd",
            labels={"total_gap": "Gap", "total_stores": "Ext. stores",
                     "total_planet": "Planet pts", "brands": "Brands"},
        )

        # highlight selected country with a border
        geo_opts = dict(GEO)
        if map_country != "All countries":
            geo_opts["center"] = None  # let plotly auto-center
            map_title = f"{map_title} — focus: {map_country}"

        fig.update_layout(
            geo=geo_opts, **LAY, height=500,
            margin=dict(l=0, r=0, t=30, b=0),
            title=dict(text=map_title, font=dict(size=14, color="#E8EDF3")),
            coloraxis_colorbar=dict(title="Gap", thickness=15, len=0.7,
                                    x=1.02, outlinewidth=0, tickformat=","),
        )
        st.plotly_chart(fig, use_container_width=True)

        # country summary table below map
        st.markdown("##### Country gap ranking")
        map_disp = map_agg.sort_values("total_gap", ascending=False)
        st.dataframe(
            map_disp.rename(columns={
                "COUNTRY": "Country", "total_stores": "Ext. stores",
                "total_planet": "Planet pts", "total_gap": "Gap", "brands": "Brands"}),
            column_config={
                "Ext. stores": st.column_config.NumberColumn(format="%,.0f"),
                "Planet pts": st.column_config.NumberColumn(format="%,.0f"),
                "Gap": st.column_config.NumberColumn(format="%,.0f"),
            }, hide_index=True, height=400, use_container_width=True)

    st.divider()

    # Detailed country drill-down
    sel_country = map_country if map_country != "All countries" else st.selectbox(
        "Select a country for detail", sorted(df["COUNTRY"].unique().tolist()),
        key="country_view_sel")

    cdata = df[df["COUNTRY"] == sel_country].sort_values("GAP", ascending=False)
    if not cdata.empty:
        st.markdown(f"#### {sel_country}")
        kc1, kc2, kc3, kc4 = st.columns(4)
        kc1.metric("Brands present", f"{cdata['BRAND'].nunique()}")
        kc2.metric("Total ext. stores", fmt(cdata["STORES"].dropna().sum()))
        kc3.metric("Planet terminals", fmt(cdata["PLANET_PTS"].sum()))
        kc4.metric("Total gap", fmt(cdata["GAP"].sum()))

        st.divider()
        st.markdown(f"##### Brands in {sel_country}")
        st.altair_chart(
            alt.Chart(cdata).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
                x=alt.X("GAP:Q", title="Gap (stores)"),
                y=alt.Y("BRAND:N", sort="-x", title=None),
                color=alt.Color("COVERAGE:N", scale=alt.Scale(
                    domain=list(COV_CLR.keys()), range=list(COV_CLR.values())),
                    legend=alt.Legend(title="Coverage", orient="right")),
                tooltip=["BRAND",
                         alt.Tooltip("STORES:Q", format=",", title="Ext. stores"),
                         alt.Tooltip("PLANET_PTS:Q", format=",", title="Planet pts"),
                         alt.Tooltip("GAP:Q", format=","), "COVERAGE", "SOURCE"],
            ).properties(height=max(len(cdata) * 28, 200)), use_container_width=True)

        st.divider()
        st.dataframe(
            cdata[["BRAND","STORES","PLANET_PTS","GAP","COVERAGE","SOURCE",
                   "CONFIDENCE","SOURCE_URL"]].rename(columns={
                "BRAND":"Brand","STORES":"Ext. stores","PLANET_PTS":"Planet pts",
                "GAP":"Gap","COVERAGE":"Coverage","SOURCE":"Source",
                "CONFIDENCE":"Conf.","SOURCE_URL":"Evidence"}),
            column_config={
                "Ext. stores": st.column_config.NumberColumn(format="%,.0f"),
                "Planet pts": st.column_config.NumberColumn(format="%,.0f"),
                "Gap": st.column_config.NumberColumn(format="%,.0f"),
                "Conf.": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f"),
                "Evidence": st.column_config.LinkColumn(display_text="Link", width="small"),
            }, hide_index=True, use_container_width=True)
    else:
        st.info("No data for this country with current filters.", icon=":material/info:")


# ═══════════════════════════════════════════════════════════════════════════
# TAB 4 — BRAND DEEP-DIVE
# ═══════════════════════════════════════════════════════════════════════════
with tab4:
    st.markdown("##### Where does this brand operate — and where are the gaps?")
    bc1, bc2 = st.columns(2)
    with bc1:
        sel_brand = st.selectbox("Select brand", sorted(df["BRAND"].unique().tolist()),
                                  key="brand_deep_sel")
    with bc2:
        brand_country_opts = ["All countries"] + sorted(
            df[df["BRAND"] == sel_brand]["COUNTRY"].unique().tolist()) if sel_brand else ["All countries"]
        sel_brand_country = st.selectbox("Filter by country",
                                          brand_country_opts, key="brand_country_filter")

    bdata = df[df["BRAND"] == sel_brand].sort_values("GAP", ascending=False)
    if sel_brand_country != "All countries":
        bdata = bdata[bdata["COUNTRY"] == sel_brand_country]
    meta = brand_meta.get(sel_brand, {})

    with st.container(border=True):
        mc = st.columns(5)
        mc[0].metric("Domain", str(meta.get("DOMAIN", "—")))
        mc[1].metric("Location type", str(meta.get("LOCATION_TYPE", "—")))
        mc[2].metric("Priority market", str(meta.get("PRIORITY_COUNTRY", "—")))
        mc[3].metric("Vertical", _vertical(sel_brand))
        mc[4].metric("Countries", f"{bdata['COUNTRY'].nunique()}")

    if not bdata.empty:
        b_stores = bdata["STORES"].dropna().sum()
        b_planet = bdata["PLANET_PTS"].sum()
        cov_pct = (b_planet / b_stores * 100) if b_stores > 0 else 0

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Total ext. stores", fmt(b_stores))
        k2.metric("Planet terminals", fmt(b_planet))
        k3.metric("Total gap", fmt(bdata["GAP"].sum()))
        k4.metric("Coverage ratio", f"{cov_pct:.0f}%")

        st.divider()
        cl, cr = st.columns([2, 1])

        with cl:
            st.markdown("##### Country breakdown")
            st.altair_chart(
                alt.Chart(bdata).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
                    x=alt.X("GAP:Q", title="Gap"),
                    y=alt.Y("COUNTRY:N", sort="-x", title=None),
                    color=alt.Color("COVERAGE:N", scale=alt.Scale(
                        domain=list(COV_CLR.keys()), range=list(COV_CLR.values())),
                        legend=alt.Legend(title=None, orient="bottom")),
                    tooltip=["COUNTRY",
                             alt.Tooltip("STORES:Q", format=",", title="Ext. stores"),
                             alt.Tooltip("PLANET_PTS:Q", format=","),
                             alt.Tooltip("GAP:Q", format=","), "COVERAGE"],
                ).properties(height=max(len(bdata) * 28, 200)), use_container_width=True)

        with cr:
            st.markdown("##### Coverage split")
            bcov = bdata.groupby("COVERAGE").size().reset_index(name="n")
            if not bcov.empty:
                st.altair_chart(
                    alt.Chart(bcov).mark_arc(innerRadius=45, outerRadius=90).encode(
                        theta="n:Q",
                        color=alt.Color("COVERAGE:N", scale=alt.Scale(
                            domain=list(COV_CLR.keys()), range=list(COV_CLR.values())),
                            legend=alt.Legend(title=None, orient="bottom")),
                        tooltip=["COVERAGE", "n"],
                    ).properties(height=250), use_container_width=True)

        # brand map
        bmap = bdata[bdata["ISO2"].notna()].copy()
        if not bmap.empty:
            st.markdown("##### Footprint map")
            fig_b = px.choropleth(
                bmap, locations="COUNTRY", locationmode="country names",
                color="GAP", hover_name="COUNTRY",
                hover_data={"STORES": ":,", "PLANET_PTS": ":,", "GAP": ":,",
                            "COUNTRY": False, "ISO2": False},
                color_continuous_scale="YlOrRd",
                labels={"GAP": "Gap", "STORES": "Ext. stores", "PLANET_PTS": "Planet pts"},
            )
            fig_b.update_layout(
                geo=GEO, **LAY, height=450,
                margin=dict(l=0, r=0, t=10, b=0),
                coloraxis_colorbar=dict(title="Gap", thickness=12, len=0.6,
                                         x=1.02, outlinewidth=0),
            )
            st.plotly_chart(fig_b, use_container_width=True)

        st.divider()
        st.dataframe(
            bdata[["COUNTRY","STORES","PLANET_PTS","PLANET_EST","GAP","COVERAGE",
                   "SOURCE","CONFIDENCE","SOURCE_URL"]].rename(columns={
                "COUNTRY":"Country","STORES":"Ext. stores","PLANET_PTS":"Planet pts",
                "PLANET_EST":"Planet est. stores","GAP":"Gap","COVERAGE":"Coverage",
                "SOURCE":"Source","CONFIDENCE":"Conf.","SOURCE_URL":"Evidence"}),
            column_config={
                "Ext. stores": st.column_config.NumberColumn(format="%,.0f"),
                "Planet pts": st.column_config.NumberColumn(format="%,.0f"),
                "Planet est. stores": st.column_config.NumberColumn(format="%,.0f"),
                "Gap": st.column_config.NumberColumn(format="%,.0f"),
                "Conf.": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f"),
                "Evidence": st.column_config.LinkColumn(display_text="Link", width="small"),
            }, hide_index=True, use_container_width=True)
    else:
        st.info("No data for this brand with current filters.", icon=":material/info:")


# ═══════════════════════════════════════════════════════════════════════════
# TAB 5 — DATA QUALITY
# ═══════════════════════════════════════════════════════════════════════════
with tab5:
    st.markdown("##### Data source & confidence analysis")
    st.caption("How the adjudication AI picked the best number for each brand x country pair.")

    # source per brand stacked bar
    if not df.empty:
        src_brand = df.groupby(["BRAND", "SOURCE"]).size().reset_index(name="n")
        st.altair_chart(
            alt.Chart(src_brand).mark_bar().encode(
                x=alt.X("n:Q", title="Brand x Country pairs"),
                y=alt.Y("BRAND:N", title=None,
                         sort=alt.EncodingSortField(field="n", op="sum", order="descending")),
                color=alt.Color("SOURCE:N", scale=alt.Scale(
                    domain=list(SRC_CLR.keys()), range=list(SRC_CLR.values())),
                    legend=alt.Legend(title="Source", orient="right")),
                tooltip=["BRAND", "SOURCE", "n"],
            ).properties(height=600), use_container_width=True)

    st.divider()

    # confidence distribution
    cl5, cr5 = st.columns(2)
    with cl5:
        st.markdown("##### Confidence distribution")
        conf_df = df[df["CONFIDENCE"].notna()].copy()
        if not conf_df.empty:
            st.altair_chart(
                alt.Chart(conf_df).mark_bar(cornerRadiusTopRight=3, cornerRadiusTopLeft=3).encode(
                    x=alt.X("CONFIDENCE:Q", bin=alt.Bin(step=0.1), title="Confidence"),
                    y=alt.Y("count()", title="Count"),
                    color=alt.value("#4299E1"),
                    tooltip=[alt.Tooltip("CONFIDENCE:Q", bin=alt.Bin(step=0.1)), "count()"],
                ).properties(height=300), use_container_width=True)

    with cr5:
        st.markdown("##### Source summary")
        src_summary = df["SOURCE"].fillna("none").value_counts().reset_index()
        src_summary.columns = ["Source", "Pairs"]
        src_summary["Description"] = src_summary["Source"].map({
            "AI_MODE": "Google AI Mode synthesis (Tier 3)",
            "PLANET_ESTIMATE": "Planet terminals / est. ratio",
            "GOOGLE_SEARCH": "Google web search (Wikipedia, etc.)",
            "GOOGLE_MAPS": "Google Maps pin count",
            "none": "All sources rejected",
        })
        st.dataframe(src_summary, hide_index=True, use_container_width=True)

    st.divider()
    st.markdown("##### Adjudication reasoning (sample)")
    reason_df = df[df["REASONING"].notna() & (df["REASONING"] != "")][
        ["BRAND","COUNTRY","STORES","SOURCE","CONFIDENCE","REASONING"]
    ].head(30).rename(columns={
        "BRAND":"Brand","COUNTRY":"Country","STORES":"Count",
        "SOURCE":"Source","CONFIDENCE":"Conf.","REASONING":"AI reasoning"})
    st.dataframe(reason_df, column_config={
        "Count": st.column_config.NumberColumn(format="%,.0f"),
        "Conf.": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f"),
    }, hide_index=True, height=500, use_container_width=True)

    with st.expander(":material/warning: Known limitations"):
        st.markdown("""
- **Planet data = payment terminals**, not stores. A hotel may have 3-10 terminals. Gap is directional.
- **PLANET_ESTIMATE** pairs use a rough conversion ratio (hotels /1.5, retail /5, F&B /3). These are estimates, not verified counts.
- **Europcar Iceland & Sweden** — all external sources rejected (fleet sizes, not branch counts). Shown as null.
- **SSP** operates under client brand names (Upper Crust, etc.) — Google Maps can't find "SSP" locations.
- **Luxottica** operates 10+ sub-brands — only Sunglass Hut was searched on Google Maps.
""")


# ═══════════════════════════════════════════════════════════════════════════
# TAB 6 — PRIORITY & ACTION
# ═══════════════════════════════════════════════════════════════════════════
with tab6:
    st.markdown("##### Revenue-weighted opportunity — all 25 enterprise brands")
    st.caption("Ranked by **priority-market opportunity** = priority-country unserved sites × Planet's own "
               "revenue per served store (illustrative, non-sizing). **Opportunity (prio)** reconciles as "
               "priority gap × €/store. All figures use only the 21 in-scope Western-European markets (not global). "
               "**SIZED** = backed by reliable external + revenue; **REQUIRES_REVIEW** = external footprint "
               "implausible or undercounted (opportunity withheld). "
               ":material/touch_app: **Click a brand row** to see the exact countries its opportunity is built from. "
               "Revenue is our realised CCL economics (TTM to Mar-2025).")

    ob = opp_brand.copy()
    sized_mask = ob["OPPORTUNITY_STATUS"] == "SIZED_OPPORTUNITY"
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(":material/euro: Our revenue (TTM)", "€" + fmt(ob["REV_TTM_EUR"].sum()))
    k2.metric(":material/trending_up: Sized opp (all mkts)", "€" + fmt(ob.loc[sized_mask, "OPPORTUNITY_VALUE_EUR"].sum()))
    k3.metric(":material/check_circle: Sized brands", f"{int(sized_mask.sum())}")
    k4.metric(":material/fact_check: Needs review", f"{int((~sized_mask).sum())}")

    st.divider()
    st.markdown("##### Reliable opportunity map")
    st.caption("Unserved sites by country, counting only external footprints that pass the reliability gate "
               "(AI hallucinations and undercounted cells excluded).")
    cmap = (opp_value.groupby("COUNTRY", as_index=False)
            .agg(gap=("GAP_STORES_SIZED", "sum"), rev=("REV_TTM_EUR", "sum")))
    cmap = cmap[cmap["gap"] > 0]
    if not cmap.empty:
        fig_p = px.choropleth(cmap, locations="COUNTRY", locationmode="country names",
            color="gap", hover_name="COUNTRY",
            hover_data={"gap": ":,", "rev": ":,.0f", "COUNTRY": False},
            color_continuous_scale="YlOrRd", labels={"gap": "Unserved"})
        fig_p.update_layout(geo=GEO, **LAY, height=450, margin=dict(l=0, r=0, t=10, b=0),
            coloraxis_colorbar=dict(title="Unserved", thickness=15, len=0.7, x=1.02, tickformat=",", outlinewidth=0))
        st.plotly_chart(fig_p, use_container_width=True)

    st.divider()
    st.markdown("##### Brand ranking")
    st.caption("**Reliability** (0–100, glass-box) = coverage reliability 40% + source confidence 25% + "
               "economic-basis robustness 20% + corroboration 15%. Tiers: High ≥65 · Medium ≥45 · Low <45.")
    disp = ob.reset_index(drop=True).copy()
    disp["PRIORITY_COUNTRY"] = disp["PRIORITY_COUNTRY"].astype(str).str.title()
    disp["Rev TTM"] = disp["REV_TTM_EUR"].apply(lambda v: "€" + fmt(v))
    disp["Opportunity (prio)"] = [("€" + fmt(v)) if s else "—"
                                  for v, s in zip(disp["PM_EV"], sized_mask)]
    disp["€/store"] = disp["REV_PER_STORE_EUR"].apply(lambda v: "€" + fmt(v))
    disp["Priority gap"] = [f"{int(g):,}" if s else "—"
                            for g, s in zip(disp["PM_GAP"].fillna(0), sized_mask)]
    disp["Penetration"] = disp["PENETRATION_PCT"].apply(lambda v: f"{v:.0f}%" if pd.notna(v) else "—")
    show = disp[["OPPORTUNITY_RANK", "BRAND", "OPPORTUNITY_STATUS", "RELIABILITY_SCORE", "RELIABILITY_TIER",
                 "PRIORITY_COUNTRY", "Rev TTM", "SERVED_STORES", "Priority gap", "€/store",
                 "Opportunity (prio)", "Penetration", "REVIEW_COUNTRIES"]].rename(columns={
        "OPPORTUNITY_RANK": "#", "BRAND": "Brand", "OPPORTUNITY_STATUS": "Status",
        "RELIABILITY_SCORE": "Reliability", "RELIABILITY_TIER": "Tier",
        "PRIORITY_COUNTRY": "Priority market", "SERVED_STORES": "Served", "REVIEW_COUNTRIES": "Review mkts"})
    event = st.dataframe(show, column_config={
        "Served": st.column_config.NumberColumn(format="%,.0f"),
        "Review mkts": st.column_config.NumberColumn(format="%d"),
        "Reliability": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
    }, hide_index=True, height=720, use_container_width=True,
       on_select="rerun", selection_mode="single-row", key="rank_tbl")

    # ── Per-brand country build-up (how the opportunity is calculated) ──
    sel_rows = []
    try:
        sel_rows = list(event.selection["rows"])
    except Exception:
        try:
            sel_rows = list(event.selection.rows)
        except Exception:
            sel_rows = []
    if sel_rows:
        row = disp.iloc[sel_rows[0]]
        bsel = row["BRAND"]
        allmkts = row["OPPORTUNITY_VALUE_EUR"]
        bd = opp_grid[opp_grid["BRAND"] == bsel].copy()
        bd["_evsort"] = bd["EV_ILLUSTRATIVE_EUR"].fillna(-1)
        bd = bd.sort_values(["_evsort", "GAP_STORES_RAW"], ascending=False)
        rel_ct = int((bd["EXTERNAL_QUALITY"] == "RELIABLE").sum())
        st.markdown(f"###### :material/south: {bsel} — opportunity by country (all 21 markets, how it is calculated)")
        st.caption(f"All-markets opportunity for **{bsel}** = **€{fmt(allmkts) if pd.notna(allmkts) else '0'}**, "
                   f"summed over the **{rel_ct} reliable market(s)** below only (rows marked RELIABLE). Markets flagged "
                   f"UNDERCOUNTED_LOW / IMPLAUSIBLE_HIGH, with no external (NO_EXTERNAL), or where the brand is absent "
                   f"(NO_DATA) are shown for transparency but **excluded** from sizing. All 21 Western-European markets "
                   f"are listed; €/store = €{fmt(row['REV_PER_STORE_EUR'])} (brand-level).")
        bshow = pd.DataFrame({
            "Country": bd["COUNTRY"].str.title(),
            "Served": bd["SERVED_STORES"],
            "External": bd["EXTERNAL_STORES"],
            "Quality": bd["EXTERNAL_QUALITY"],
            "Gap (reliable)": bd["GAP_STORES_SIZED"],
            "Opportunity €": [("€" + fmt(v)) if pd.notna(v) else "—" for v in bd["EV_ILLUSTRATIVE_EUR"]],
        })
        st.dataframe(bshow, column_config={
            "Served": st.column_config.NumberColumn(format="%,.0f"),
            "External": st.column_config.NumberColumn(format="%,.0f"),
            "Gap (reliable)": st.column_config.NumberColumn(format="%,.0f"),
        }, hide_index=True, use_container_width=True)
    else:
        st.caption(":material/touch_app: Click any brand row above to reveal the per-country build-up of its opportunity.")

    st.download_button(":material/download: Export brand ranking",
                       show.to_csv(index=False).encode("utf-8"),
                       "footprint_opportunity_ranking.csv", "text/csv")

    st.divider()
    st.markdown("##### All brand × country opportunities — rated by revenue opportunity")
    st.caption("The **full 525-cell grid** — every one of the 25 brands across all 21 Western-European markets — "
               "ranked by illustrative revenue opportunity (reliable gap × €/store). Markets that are flagged for "
               "review, have no gap, or where the brand has **no data / no presence** (`NO_DATA`) carry no sized "
               "opportunity (blank). Click any column header to re-sort; export the full grid below.")
    allc = opp_grid.copy()
    allc["_ev"] = allc["EV_ILLUSTRATIVE_EUR"].fillna(-1)
    allc = allc.sort_values(["_ev", "REV_TTM_EUR"], ascending=False)
    grid = pd.DataFrame({
        "Brand": allc["BRAND"].values,
        "Country": allc["COUNTRY"].str.title().values,
        "Served": allc["SERVED_STORES"].values,
        "External": allc["EXTERNAL_STORES"].values,
        "Quality": allc["EXTERNAL_QUALITY"].values,
        "Gap": allc["GAP_STORES_SIZED"].values,
        "€/store": allc["BRAND_REV_PER_STORE_EUR"].values,
        "Rev TTM (€)": allc["REV_TTM_EUR"].values,
        "Opportunity (€)": allc["EV_ILLUSTRATIVE_EUR"].values,
    })
    st.dataframe(grid, column_config={
        "Served": st.column_config.NumberColumn(format="%,.0f"),
        "External": st.column_config.NumberColumn(format="%,.0f"),
        "Gap": st.column_config.NumberColumn(format="%,.0f"),
        "€/store": st.column_config.NumberColumn(format="%,.0f"),
        "Rev TTM (€)": st.column_config.NumberColumn(format="%,.0f"),
        "Opportunity (€)": st.column_config.NumberColumn(format="%,.0f"),
    }, hide_index=True, height=560, use_container_width=True)
    st.download_button(":material/download: Export all brand × country opportunities",
                       grid.to_csv(index=False).encode("utf-8"),
                       "footprint_all_brand_country_opportunities.csv", "text/csv")

    st.divider()
    st.markdown("##### Country drill-down (raw adjudicated external — not reliability-gated)")
    st.caption("Secondary exploration of the raw AI-adjudicated external counts. The ranking above and the "
               "PDF report apply the reliability gate; a few raw cells (e.g. Europcar/Iceland, Luxottica/Czech) "
               "are known AI outliers and are excluded there.")
    action_country = st.selectbox("Drill into a country",
        sorted(df["COUNTRY"].unique().tolist()),
        key="action_country_filter")

    if action_country == "All countries (brand-level summary)":
        # ── BRAND-LEVEL ACTION TABLE ──
        scored = brand_agg[brand_agg["total_gap"] > 0].copy()
        if not scored.empty and len(scored) > 1:
            scored["r_gap"] = scored["total_gap"].rank(pct=True)
            scored["r_ws"] = scored["ws"].rank(pct=True)
            scored["r_countries"] = scored["countries"].rank(pct=True)
            scored["score"] = ((scored["r_gap"]*0.5 + scored["r_ws"]*0.3 + scored["r_countries"]*0.2)*100).round(1)
            scored["urgency"] = pd.cut(scored["score"], bins=[0, 33, 66, 100],
                                        labels=["Monitor", "Pursue", "Act now"])
            scored = scored.sort_values("score", ascending=False)

            c1, c2, c3 = st.columns(3)
            c1.metric(":material/priority_high: Act now",
                      f"{(scored['urgency']=='Act now').sum()} brands")
            c2.metric(":material/trending_up: Pursue",
                      f"{(scored['urgency']=='Pursue').sum()} brands")
            c3.metric(":material/schedule: Monitor",
                      f"{(scored['urgency']=='Monitor').sum()} brands")

            st.divider()

            # priority map
            st.markdown("##### Gap concentration map")
            if not country_agg.empty:
                fig_p = px.choropleth(
                    country_agg[country_agg["ISO2"].notna()],
                    locations="COUNTRY", locationmode="country names",
                    color="total_gap", hover_name="COUNTRY",
                    hover_data={"total_gap": ":,", "brands": True, "COUNTRY": False},
                    color_continuous_scale="YlOrRd",
                    labels={"total_gap": "Gap", "brands": "Brands"},
                )
                fig_p.update_layout(
                    geo=GEO, **LAY, height=450,
                    margin=dict(l=0, r=0, t=10, b=0),
                    coloraxis_colorbar=dict(title="Gap", thickness=15, len=0.7,
                                             x=1.02, tickformat=",", outlinewidth=0),
                )
                st.plotly_chart(fig_p, use_container_width=True)

            st.divider()
            st.markdown("##### Brand-level action table")
            st.caption("**Opportunity Score** = gap size (50%) + whitespace markets (30%) + country breadth (20%). "
                       "**Data Confidence** = gap-weighted avg. confidence from source adjudication (+5% bonus per independent source type).")
            action = scored[["BRAND","score","data_confidence","urgency","total_gap","ws","depth",
                             "countries","vertical"]].rename(columns={
                "BRAND":"Brand","score":"Opp. Score","data_confidence":"Data Confidence",
                "urgency":"Urgency","total_gap":"Gap",
                "ws":"Whitespace","depth":"Depth","countries":"Countries","vertical":"Vertical"})
            st.dataframe(action, column_config={
                "Opp. Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
                "Data Confidence": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f"),
                "Gap": st.column_config.NumberColumn(format="%,.0f"),
            }, hide_index=True, height=600, use_container_width=True)

            st.download_button(":material/download: Export brand priorities",
                               action.to_csv(index=False).encode("utf-8"),
                               "gap_priorities_brands.csv", "text/csv")
        else:
            st.info("Need at least 2 brands with gap data for ranking.", icon=":material/info:")

    else:
        # ── COUNTRY-LEVEL ACTION TABLE ──
        cdf = df[(df["COUNTRY"] == action_country) & (df["GAP"] > 0)].copy()
        if not cdf.empty and len(cdf) > 1:
            cdf["r_gap"] = cdf["GAP"].rank(pct=True)
            cdf["r_stores"] = cdf["STORES"].rank(pct=True, na_option="bottom")
            cdf["score"] = ((cdf["r_gap"]*0.6 + cdf["r_stores"]*0.4)*100).round(1)
            cdf["urgency"] = pd.cut(cdf["score"], bins=[0, 33, 66, 100],
                                     labels=["Monitor", "Pursue", "Act now"])
            cdf = cdf.sort_values("score", ascending=False)

            st.markdown(f"#### {action_country} — brand priorities")

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Brands with gap", f"{len(cdf)}")
            c2.metric("Total gap", fmt(cdf["GAP"].sum()))
            c3.metric(":material/priority_high: Act now",
                      f"{(cdf['urgency']=='Act now').sum()}")
            c4.metric(":material/trending_up: Pursue",
                      f"{(cdf['urgency']=='Pursue').sum()}")

            st.divider()
            st.markdown(f"##### Which brands to prioritize in {action_country}")
            st.caption("**Opp. Score** = gap size (60%) + ext. store count (40%). "
                       "**Data Confidence** = adjudication confidence from the source that produced this number.")
            st.altair_chart(
                alt.Chart(cdf).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
                    x=alt.X("GAP:Q", title="Gap (stores)"),
                    y=alt.Y("BRAND:N", sort="-x", title=None),
                    color=alt.Color("COVERAGE:N", scale=alt.Scale(
                        domain=list(COV_CLR.keys()), range=list(COV_CLR.values())),
                        legend=alt.Legend(title="Coverage", orient="right")),
                    tooltip=["BRAND",
                             alt.Tooltip("STORES:Q", format=",", title="Ext. stores"),
                             alt.Tooltip("PLANET_PTS:Q", format=",", title="Planet pts"),
                             alt.Tooltip("GAP:Q", format=","), "COVERAGE", "SOURCE"],
                ).properties(height=max(len(cdf)*28, 200)), use_container_width=True)

            st.divider()
            action_c = cdf[["BRAND","score","CONFIDENCE","urgency","STORES","PLANET_PTS","GAP",
                             "COVERAGE","SOURCE"]].rename(columns={
                "BRAND":"Brand","score":"Opp. Score","CONFIDENCE":"Data Confidence",
                "urgency":"Urgency","STORES":"Ext. stores",
                "PLANET_PTS":"Planet pts","GAP":"Gap","COVERAGE":"Coverage",
                "SOURCE":"Source"})
            st.dataframe(action_c, column_config={
                "Opp. Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
                "Data Confidence": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f"),
                "Ext. stores": st.column_config.NumberColumn(format="%,.0f"),
                "Planet pts": st.column_config.NumberColumn(format="%,.0f"),
                "Gap": st.column_config.NumberColumn(format="%,.0f"),
            }, hide_index=True, height=600, use_container_width=True)

            st.download_button(":material/download: Export country priorities",
                               action_c.to_csv(index=False).encode("utf-8"),
                               f"gap_priorities_{action_country.lower().replace(' ','_')}.csv", "text/csv")
        elif not cdf.empty:
            st.info(f"Only 1 brand with gap in {action_country}.", icon=":material/info:")
        else:
            st.info(f"No gaps found in {action_country} with current filters.", icon=":material/info:")

    with st.expander(":material/help: Methodology — Scoring"):
        st.markdown("""
**Two independent scores per row:**

| Score | What it measures | How it's calculated |
|---|---|---|
| **Opp. Score** | How large and actionable is the opportunity? | Brand-level: gap size (50%) + whitespace markets (30%) + country breadth (20%). Country-level: gap size (60%) + ext. store count (40%). Both are percentile ranks (0-100). |
| **Data Confidence** | How reliable are the numbers behind the gap? | Brand-level: gap-weighted average of per-pair adjudication confidence, with +5% bonus per independent source type used. Country-level: the confidence score from the winning source for that specific brand x country pair. |

**How to read them together:**

| Opp. Score | Data Confidence | Interpretation |
|---|---|---|
| High | High | **Act now** — large, verified opportunity |
| High | Low | **Validate first** — looks promising but numbers are from Planet estimates or low-confidence AI Mode |
| Low | High | **Monitor** — small but reliable opportunity |
| Low | Low | **Park** — small and uncertain |

**Confidence sources** (from adjudication):
- Google Maps pin count: **0.85** — actual verified locations
- AI Mode with Wikipedia citation: **0.80** — published, citable number
- Google Search (other sources): **0.60** — found in organic results
- Planet terminal estimate: **0.50** — directional only (terminals are not stores)

**Urgency bands:** Top third = "Act now" | Middle third = "Pursue" | Bottom third = "Monitor"
""")


# ═══════════════════════════════════════════════════════════════════════════
# TAB 7 — REPORT GENERATOR
# ═══════════════════════════════════════════════════════════════════════════
with tab7:
    st.markdown("##### PDF Report Generator")
    st.caption("Generate a professional multi-page PDF report with embedded charts, maps, "
               "heatmaps, and data tables. Encrypted and digitally signed.")

    rc1, rc2 = st.columns(2)
    with rc1:
        report_to = st.text_input("Report addressed to",
                                   placeholder="e.g. John Smith, VP Commercial")
        report_to_title = st.text_input("Addressee title",
                                         placeholder="e.g. Vice President, Commercial Strategy")
    with rc2:
        report_date = st.date_input("Report date")
        report_title = st.text_input("Report title",
                                      value="Footprint Cross-Sell Gap Intelligence — Western Europe")

    pdf_password = st.text_input("PDF encryption password (optional)",
                                  type="password",
                                  placeholder="Leave blank for no encryption")

    st.info("Continuous-flow PDF: executive KPI band, honest method note, a **revenue-weighted "
            "commercial-action table covering all 25 brands** (ranked by opportunity value = unserved "
            "sites × our revenue/served-store), data-quality donuts, a reliability-gated Europe map with "
            "the country ranking stacked below, opportunity-vs-revenue bar charts, a brand×country "
            "heatmap, an explicit data-quality section (rejected AI outliers, operator resolution), the "
            "fully-qualified Snowflake source tables, and a SHA-256 e-signature block.")

    if st.button(":material/picture_as_pdf: Generate PDF Report", type="primary", use_container_width=True):
        with st.spinner("Rendering the revenue-weighted opportunity report into PDF..."):
            import importlib
            import pdf_report
            importlib.reload(pdf_report)          # always pick up latest pdf_report.py on disk
            from pdf_report import generate_pdf

            pdf_bytes = generate_pdf(
                opp_brand=opp_brand,
                opp_value=opp_value,
                report_title=report_title,
                report_date=report_date,
                addressed_to=report_to,
                addressed_title=report_to_title,
                password=pdf_password,
            )

            st.success(f"PDF report generated ({len(pdf_bytes) / 1024:.0f} KB). Click download below.")
            st.download_button(
                ":material/download: Download PDF Report",
                pdf_bytes,
                f"footprint_gap_report_{report_date.strftime('%Y%m%d')}.pdf",
                "application/pdf",
                use_container_width=True,
            )
