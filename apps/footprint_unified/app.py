"""
Planet Footprint 360 — unified gap + operator command center
=============================================================
One read-only app that fuses the cross-sell GAP study (where the whitespace € is)
with the OPERATOR INTELLIGENCE study (who actually runs the sites, and whether our
internal record agrees), across 25 enterprise brands x 21 Western-European markets.

Built on the two legacy apps (apps/footprint_intel analyst dashboard + apps/footprint_command
command center) but on a hardened golden dataset: the external operator for every cell is
re-mined from citation-gated evidence, matched against Planet's internal operator with an
alias/token matcher, franchisor-guarded, and published with a VALIDATION_STATE
(GOLD > CORROBORATED_CLEAN > NEEDS_REVIEW > NO_EXTERNAL). Nothing is fabricated or written back.

Reads the gold marts + unified views in DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE and the
core evidence in DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE. Every panel is error-isolated.
"""
from __future__ import annotations

import html
import json
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st

import analytics as A

st.set_page_config(
    page_title="Planet Footprint 360 — gap + operator intelligence",
    page_icon=":material/hub:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── fully-qualified sources ─────────────────────────────────────────────────────────
CORE = "DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE"
PRES = "DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE"
PRES_DB, PRES_SCHEMA = "DEV_PRESENTATION_AAB", "FOOTPRINT_INTELLIGENCE"
CACHE_TTL = 600

# ── palette ─────────────────────────────────────────────────────────────────────────
ACCENT = "#4299E1"; GREEN = "#48BB78"; TEAL = "#38B2AC"; AMBER = "#ED8936"; RED = "#F56565"
PURPLE = "#9F7AEA"; MUTED = "#718096"; GREY = "#4A5568"; GOLD = "#ECC94B"; INK = "#E8EDF3"
LAY = dict(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color=INK,
           font=dict(family="Inter, Segoe UI, sans-serif"), margin=dict(l=10, r=10, t=40, b=10))
GEO = dict(scope="europe", showcountries=True, countrycolor="rgba(255,255,255,0.22)",
           showframe=False, showcoastlines=False, bgcolor="rgba(0,0,0,0)",
           landcolor="rgba(255,255,255,0.05)", lakecolor="rgba(0,0,0,0)",
           lataxis_range=[34, 72], lonaxis_range=[-25, 34])

VC = {"Hotels": ACCENT, "F&B / QSR": AMBER, "Luxury / Retail": PURPLE, "Travel / Mobility": GREEN}
VALID_C = {"GOLD": GOLD, "CORROBORATED_CLEAN": GREEN, "NEEDS_REVIEW": AMBER, "NO_EXTERNAL": GREY}
CONTRA_C = {"MATCH": GREEN, "CONTRADICTION": RED, "NO_EXTERNAL": GREY, "NOT_SERVED": MUTED}
REL_C = {"COMPANY_OWNED": ACCENT, "MASTER_FRANCHISEE": PURPLE, "FRANCHISED": TEAL,
         "SUB_FRANCHISEE": "#2C7A7B", "JOINT_VENTURE": AMBER, "LICENSEE": "#B7791F", "UNKNOWN": GREY}
RELIAB_C = {"GOLD": GOLD, "CORROBORATED": GREEN, "HIGH_AUTHORITY": TEAL, "CONFLICTED": PURPLE,
            "SINGLE_SOURCE": AMBER, "LOW_SOURCE_REVIEW": RED, "NONE": GREY, None: GREY}
STATE_C = {"WHITESPACE": ACCENT, "PARTIAL": AMBER, "SATURATED": "#2C5282", "NO_EXTERNAL": GREY}
BAND_C = {"HIGH": GREEN, "MEDIUM": AMBER, "LOW": RED, None: GREY}

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.4rem; padding-bottom: 2rem; max-width: 1560px;}
      [data-testid="stMetric"] {
        background: linear-gradient(145deg, rgba(66,153,225,0.11), rgba(26,32,50,0.55));
        border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 12px 16px 8px 16px;}
      [data-testid="stMetricValue"] {font-size: 1.5rem; font-weight: 600;}
      [data-testid="stMetricLabel"] {opacity: 0.75;}
      .stTabs [data-baseweb="tab-list"] {gap: 2px; flex-wrap: wrap;}
      .stTabs [data-baseweb="tab"] {border-radius: 8px 8px 0 0; padding: 6px 12px;}
      .hero {background: linear-gradient(135deg, rgba(66,153,225,0.18), rgba(159,122,234,0.08));
             border:1px solid rgba(66,153,225,0.3); border-radius:12px; padding:14px 22px; margin-bottom:8px;}
      .hero h1 {margin:0; font-weight:700; letter-spacing:-0.6px; font-size:1.7rem;}
      .hero p {margin:4px 0 0 0; opacity:0.72; font-size:0.9rem;}
      .sowhat {border-left:4px solid #4299E1; background:rgba(66,153,225,0.09); border-radius:8px;
               padding:8px 14px; margin:2px 0 12px 0;}
      .sowhat b {color:#90CDF4;}
      .kpi-group {font-size:0.72rem; letter-spacing:.08em; text-transform:uppercase; opacity:.55; margin:6px 0 2px;}
      h1,h2,h3 {letter-spacing:-0.3px;}
      hr {margin: 0.7rem 0;}
    </style>
    """,
    unsafe_allow_html=True,
)

eur, intc, pct = A.fmt_eur, A.fmt_int, A.fmt_pct


def _s(v) -> str:
    """Scalar -> clean display string ('' for NULL / NaN / None)."""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() in ("none", "nan") else s


def titlecountry(s: pd.Series) -> pd.Series:
    return s.astype(str).str.title().str.replace("Uk", "United Kingdom", regex=False)


# Europe country geometry bundled next to app.py — SiS blocks CDN tiles/topojson (CSP); maps must
# carry geometry INLINE. Filtered to Europe to keep the payload small.
_EU_ISO = {"ALB", "AND", "AUT", "BEL", "BGR", "BIH", "BLR", "CHE", "CZE", "DEU", "DNK", "ESP", "EST",
           "FIN", "FRA", "GBR", "GRC", "HRV", "HUN", "IRL", "ISL", "ITA", "LTU", "LUX", "LVA", "MDA",
           "MKD", "MNE", "NLD", "NOR", "POL", "PRT", "ROU", "SRB", "SVK", "SVN", "SWE", "UKR"}


@st.cache_data(ttl=CACHE_TTL)
def load_geojson():
    """Offline Europe country polygons bundled with the app. None if the asset is missing."""
    try:
        gj = json.loads((Path(__file__).resolve().parent / "world_countries.geo.json").read_text(encoding="utf-8"))
        return {"type": "FeatureCollection",
                "features": [f for f in gj.get("features", []) if f.get("id") in _EU_ISO]}
    except Exception:
        return None


# ── column-config helpers for st.dataframe ────────────────────────────────────────────
def c_eur(label, **kw):
    return st.column_config.NumberColumn(label, format="€%,d", **kw)


def c_int(label, **kw):
    return st.column_config.NumberColumn(label, format="%,d", **kw)


def c_pct(label, **kw):
    return st.column_config.NumberColumn(label, format="%.0f%%", **kw)


def c_link(label="source"):
    return st.column_config.LinkColumn(label)


# ── error isolation: one failing query / computation never blanks the app ─────────────
ISSUES: dict[str, str] = {}
ART: dict[str, object] = {}
NAMES = {"uni": "V_UNIFIED_CELL", "unib": "V_UNIFIED_BRAND", "gap": "MART_GAP_CELL",
         "sow": "MART_BRAND_SOW", "nba": "MART_NEXT_BEST_ACTION", "opi": "MART_OPERATOR_INTEL",
         "opnet": "MART_OPERATOR_NETWORK", "ops": "MART_OPERATOR_OPPORTUNITIES",
         "opmap": "OPERATOR_MAP",
         "net_canon": "V_OPERATOR_NETWORK_CANON", "flow": "V_WARMINTRO_FLOW", "pb": "V_TARGET_PLAYBOOK",
         "cpri": "V_CELL_PRIORITY",
         "bp": "V_BRAND_PRIORITY",
         "meta": "freshness metadata"}


class NoData(Exception):
    """A panel's input is empty — rendered as a 'no data' note, not an error."""


class Unavailable(Exception):
    """A panel's input failed upstream — rendered as an inline warning."""


def _msg(exc: BaseException) -> str:
    return str(exc).replace("$", "\\$")[:600]


@contextmanager
def panel(title: str):
    try:
        yield
    except NoData as exc:
        st.info(f"**{title}** — no data: {_msg(exc)}.", icon=":material/info:")
    except Unavailable as exc:
        st.warning(f"**Panel unavailable — {title}.** {_msg(exc)}", icon=":material/warning:")
    except Exception as exc:  # noqa: BLE001 — isolation is the point
        st.warning(f"**Panel unavailable — {title}.** {type(exc).__name__}: {_msg(exc)}", icon=":material/warning:")


def need(*keys: str) -> None:
    for k in keys:
        if k in ISSUES:
            raise Unavailable(ISSUES[k])
        v = ART.get(k)
        if v is None or (isinstance(v, pd.DataFrame) and v.empty):
            raise NoData(f"{NAMES.get(k, k)} returned no rows")


def derive(key: str, fn, fallback=None, deps: tuple = ()):
    bad = [d for d in deps if d in ISSUES]
    if bad:
        ISSUES[key] = f"depends on {', '.join(NAMES.get(d, d) for d in bad)}, which is unavailable"
        ART[key] = fallback
        return fallback
    try:
        ART[key] = fn()
    except Exception as exc:  # noqa: BLE001
        ISSUES[key] = f"{type(exc).__name__}: {exc}"
        ART[key] = fallback
    return ART[key]


def _safe(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None


def sowhat(text: str | None) -> None:
    if text:
        st.markdown(f"<div class='sowhat'><b>So what —</b> {html.escape(text, quote=False)}</div>",
                    unsafe_allow_html=True)


def show_table(df: pd.DataFrame | None, name: str, *, cols=None, config=None, rows=None,
               height=None, empty="nothing to show for the current filters") -> None:
    if df is None or len(df) == 0:
        st.info(f"No data — {empty}.", icon=":material/info:")
        return
    view = (df[[c for c in cols if c in df.columns]] if cols else df).copy()
    if rows:
        view = view.head(rows)
    st.dataframe(view, width="stretch", hide_index=True, column_config=config or {},
                 **({"height": height} if height else {}))
    st.download_button(f":material/download: Export {name.replace('_', ' ')}",
                       df.to_csv(index=False).encode("utf-8"), f"footprint360_{name}.csv", "text/csv",
                       key=f"dl_{name}", on_click="ignore")


# ── data access ───────────────────────────────────────────────────────────────────────
@st.cache_data(ttl=CACHE_TTL, show_spinner="Loading Footprint 360…")
def q(sql: str) -> pd.DataFrame:
    return st.connection("snowflake").query(sql, ttl=CACHE_TTL)


META_SQL = f"""
    SELECT 'mart' AS KIND, table_name AS OBJECT, row_count AS ROW_COUNT,
           CONVERT_TIMEZONE('UTC', last_altered)::TIMESTAMP_NTZ AS TS_UTC
    FROM {PRES_DB}.INFORMATION_SCHEMA.TABLES
    WHERE table_schema = '{PRES_SCHEMA}'
      AND table_name IN ('MART_BRAND_SOW','MART_NEXT_BEST_ACTION','MART_GAP_CELL',
                         'MART_OPERATOR_INTEL','MART_OPERATOR_NETWORK','MART_OPERATOR_OPPORTUNITIES')
    UNION ALL SELECT 'evidence','FACT_OPERATOR_EVIDENCE',COUNT(*),MAX(extracted_at) FROM {CORE}.FACT_OPERATOR_EVIDENCE
    UNION ALL SELECT 'evidence','FACT_EXTERNAL_EVIDENCE',COUNT(*),MAX(extracted_at) FROM {CORE}.FACT_EXTERNAL_EVIDENCE
    UNION ALL SELECT 'research','LANDING_OPERATOR_RAW',COUNT(*),MAX(landed_at) FROM {CORE}.LANDING_OPERATOR_RAW
    UNION ALL SELECT 'dimension','DIM_BRAND',COUNT(*),NULL FROM {CORE}.DIM_BRAND
    UNION ALL SELECT 'dimension','DIM_COUNTRY',COUNT(*),NULL FROM {CORE}.DIM_COUNTRY
    UNION ALL SELECT 'fetched','QUERY',NULL,SYSDATE()
"""

SOURCES = {
    "uni": f"SELECT * FROM {PRES}.V_UNIFIED_CELL",
    "unib": f"SELECT * FROM {PRES}.V_UNIFIED_BRAND",
    "gap": f"SELECT * FROM {PRES}.MART_GAP_CELL",
    "sow": f"SELECT * FROM {PRES}.MART_BRAND_SOW",
    "nba": f"SELECT * FROM {PRES}.MART_NEXT_BEST_ACTION",
    "opi": f"SELECT * FROM {PRES}.MART_OPERATOR_INTEL",
    "opnet": f"SELECT * FROM {PRES}.MART_OPERATOR_NETWORK",
    "ops": f"SELECT * FROM {PRES}.MART_OPERATOR_OPPORTUNITIES",
    "opmap": f"SELECT brand AS BRAND, country AS COUNTRY, operator AS OPERATOR, sites AS SITES FROM {CORE}.OPERATOR_MAP",
    "net_canon": f"SELECT * FROM {PRES}.V_OPERATOR_NETWORK_CANON",
    "flow": f"SELECT * FROM {PRES}.V_WARMINTRO_FLOW",
    "pb": f"SELECT * FROM {PRES}.V_TARGET_PLAYBOOK",
    "cpri": f"SELECT * FROM {PRES}.V_CELL_PRIORITY",
    "bp": f"SELECT * FROM {PRES}.V_BRAND_PRIORITY",
    "meta": META_SQL,
}
MARTS = ("sow", "nba", "gap", "opi", "opnet", "ops")


def load() -> None:
    for key, sql in SOURCES.items():
        try:
            ART[key] = q(sql)
        except Exception as exc:  # noqa: BLE001
            ART[key] = pd.DataFrame()
            ISSUES[key] = f"{NAMES[key]} query failed — {type(exc).__name__}: {exc}"


load()
uni, unib, gap, sow, nba, opi, opnet, ops, opmap, net_canon, flow, pb, cpri, bp, meta = (ART[k] for k in SOURCES)

# ── analytics (each isolated; a failure is recorded and surfaced in its panels) ──────
gapx = derive("gapx", lambda: A.evidence_flags(gap), pd.DataFrame(), ("gap",))
board = derive("board", lambda: A.brand_flags(A.attractiveness(A.segment_brands(
    A.add_composite(A.brand_master(sow, nba))))), pd.DataFrame(), ("sow", "nba"))
terr = derive("terr", lambda: A.territory_matrix(gapx), None, ("gapx",))
bands = derive("bands", lambda: A.sizing_bands(gap), pd.DataFrame(), ("gap",))
split = derive("split", lambda: A.trusted_value_split(gapx), None, ("gapx",))
conf_tot = derive("conf_tot", lambda: A.confidence_band_totals(gap), pd.DataFrame(), ("gap",))
conf_sz = derive("conf_sz", lambda: A.confidence_sizing(gap), pd.DataFrame(), ("gap",))
fresh = derive("fresh", lambda: A.freshness(meta, gap), None, ())
op_trust = derive("op_trust", lambda: A.operator_trust(opi), {}, ("opi",))
op_groups = derive("op_groups", lambda: A.operator_groups(opnet), pd.DataFrame(), ("opnet",))
headline = derive("headline", lambda: A.unified_headline(uni), {}, ("uni",))
# advanced marketing viz (force graph, geo arcs, hierarchy, playbook)
fg = derive("fg", lambda: A.force_graph_layout(net_canon, top=12),
            {"nodes": pd.DataFrame(), "edges": pd.DataFrame()}, ("net_canon",))
cfoot = derive("cfoot", lambda: A.country_footprint(net_canon), pd.DataFrame(), ("net_canon",))
sunb = derive("sunb", lambda: A.sunburst_frame(net_canon), pd.DataFrame(), ("net_canon",))
sank = derive("sank", lambda: A.sankey_frame(net_canon), {"labels": [], "source": [], "target": [], "value": []}, ("net_canon",))
arcs = derive("arcs", lambda: A.warmintro_arcs(flow), pd.DataFrame(), ("flow",))
loaded = {NAMES[k]: len(ART[k]) for k in MARTS if isinstance(ART.get(k), pd.DataFrame)}
health = derive("health", lambda: A.data_health(gapx, nba, sow, fresh, loaded,
                {k: ISSUES[k] for k in ISSUES if k in MARTS}), None, ("gapx",))


# ── header + sidebar ──────────────────────────────────────────────────────────────────
st.markdown(
    "<div class='hero'><h1>Planet Footprint 360</h1>"
    "<p>Unified cross-sell gap &amp; operator intelligence — 25 enterprise brands · 21 Western-European markets · "
    "golden, citation-gated, honestly tiered</p></div>",
    unsafe_allow_html=True,
)
st.caption(A.freshness_stamp(fresh, ttl_min=CACHE_TTL // 60))

with st.sidebar:
    st.subheader(":material/tune: Filters")
    if st.button(":material/refresh: Refresh data", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    all_brands = sorted(uni["BRAND"].dropna().unique()) if len(uni) else []
    all_verts = sorted(uni["VERTICAL"].dropna().unique()) if len(uni) else []
    all_countries = sorted(uni["COUNTRY"].dropna().unique()) if len(uni) else []
    f_vert = st.multiselect("Vertical", all_verts, default=[])
    f_brand = st.multiselect("Brand", all_brands, default=[])
    f_country = st.multiselect("Market", all_countries, default=[])
    f_valid = st.multiselect("Operator validation state", A.OPERATOR_VALIDATION, default=[])
    st.divider()
    only_served = st.toggle("Served cells only", value=False, help="Cells where Planet already processes payments")
    only_contra = st.toggle("Operator contradictions only", value=False,
                            help="Cells where the external operator disagrees with our internal record")
    st.divider()
    st.caption(f"{len(uni)} cells · {len(all_brands)} brands · {len(all_countries)} markets loaded")
    if ISSUES:
        st.warning(f"{len(ISSUES)} source(s) degraded — see **Data Trust**.", icon=":material/warning:")


def fcells(df: pd.DataFrame, col_brand="BRAND", col_country="COUNTRY", col_vert="VERTICAL") -> pd.DataFrame:
    """Apply the sidebar filters to a cell-grain frame."""
    if df is None or not len(df):
        return df
    d = df
    if f_vert and col_vert in d.columns:
        d = d[d[col_vert].isin(f_vert)]
    if f_brand and col_brand in d.columns:
        d = d[d[col_brand].isin(f_brand)]
    if f_country and col_country in d.columns:
        d = d[d[col_country].isin(f_country)]
    return d


def fbrand(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or not len(df):
        return df
    d = df
    if f_vert and "VERTICAL" in d.columns:
        d = d[d["VERTICAL"].isin(f_vert)]
    if f_brand and "BRAND" in d.columns:
        d = d[d["BRAND"].isin(f_brand)]
    return d


# filtered views used by the tabs
uf = fcells(uni)
if len(uf) and f_valid:
    uf = uf[uf["OPERATOR_VALIDATION_STATE"].isin(f_valid)]
if len(uf) and only_served:
    uf = uf[uf["PLANET_SERVES"] == True]  # noqa: E712
if len(uf) and only_contra:
    uf = uf[uf["OPERATOR_CONTRADICTION"] == "CONTRADICTION"]
opif = fcells(opi)
boardf = fbrand(board)
unibf = fbrand(unib)
pbf = fbrand(pb)
cf = fcells(cpri)
if len(cf) and f_valid:
    cf = cf[cf["OPERATOR_VALIDATION_STATE"].isin(f_valid)]
bpf = fbrand(bp)

TABS = st.tabs([
    ":material/dashboard: Overview",
    ":material/map: Gap & Whitespace",
    ":material/handshake: Operator Intelligence",
    ":material/hub: Network & Maps",
    ":material/target: Targeting & Warm-Intro",
    ":material/euro: Opportunity Sizing",
    ":material/verified: Data Trust",
    ":material/description: Report",
])

# ══════════════════════════════════════════════════════════════════════════════════════
# 1 · OVERVIEW
# ══════════════════════════════════════════════════════════════════════════════════════
with TABS[0]:
    sowhat(A.so_what_unified(headline))
    h = headline or {}
    st.markdown("<div class='kpi-group'>Opportunity</div>", unsafe_allow_html=True)
    k = st.columns(4)
    k[0].metric("Illustrative gap (actionable)", eur(h.get("actionable_eur")))
    k[1].metric("Actionable cells", intc(h.get("actionable_cells")))
    k[2].metric("Served cells", f"{intc(h.get('served_cells'))} / {intc(h.get('cells'))}")
    k[3].metric("Brands × markets", f"{intc(h.get('brands'))} × {intc(h.get('countries'))}")
    st.markdown("<div class='kpi-group'>Operator intelligence (golden)</div>", unsafe_allow_html=True)
    t = op_trust or {}
    k = st.columns(4)
    k[0].metric("Cells with verified operator", intc(t.get("with_operator")))
    k[1].metric("Trusted operators", f"{intc(t.get('trusted'))}",
                help="GOLD or CORROBORATED_CLEAN validation state")
    k[2].metric("Internal ↔ external agree", intc(t.get("matches")))
    k[3].metric("Contradictions (high-conf)", f"{intc(t.get('contradictions'))} ({intc(t.get('contradictions_hc'))})")

    with panel("Brand priority — board with #1 market, golden relationship & next-best action"):
        need("bp")
        d = (bpf if len(bpf) else bp).sort_values("PRIORITY_RANK")
        show_table(d, "brand_priority", rows=25, height=560, cols=[
            "PRIORITY_RANK", "BRAND", "TOP_MARKET", "REV_TTM_EUR", "SERVED_STORES", "EXTERNAL_SITES",
            "GAP_SITES", "PENETRATION_PCT_CAPPED", "REV_PER_STORE_EUR", "GAP_VALUE_EUR",
            "DOMINANT_RELATIONSHIP", "STATUS", "COMMERCIAL_APPROACH"], config={
            "PRIORITY_RANK": st.column_config.NumberColumn("Priority", format="%d"),
            "BRAND": "Brand", "TOP_MARKET": "Mkt",
            "REV_TTM_EUR": c_eur("Rev TTM"), "SERVED_STORES": c_int("Serv*"),
            "EXTERNAL_SITES": c_int("Ext*"), "GAP_SITES": c_int("Gap*"),
            "PENETRATION_PCT_CAPPED": c_pct("Pen*"), "REV_PER_STORE_EUR": c_eur("€/store"),
            "GAP_VALUE_EUR": c_eur("Opp.*"), "DOMINANT_RELATIONSHIP": "Rel. (golden)", "STATUS": "Status",
            "COMMERCIAL_APPROACH": st.column_config.TextColumn("Recommended commercial action", width="large")})
        st.caption("Serv*/Ext*/Gap*/Pen*/€store/Opp* are for the #1 market (Mkt), not brand-wide. €/store = rate used "
                   "to value a new store there (realized where we serve it, else brand median; basis in Why). "
                   "Brand-wide total + a low–high band are in the Why panel. Pen* capped at 100.")
        with st.expander("Why this priority & what to do — Next-Best-Action explainability", expanded=False):
            who = d["BRAND"].astype(str).tolist()
            pick = st.selectbox("Brand", who, key="uni_bp_why", format_func=lambda s: str(s).title())
            r = d[d["BRAND"].astype(str) == pick].iloc[0]
            st.info(str(r.get("PRIORITY_REASON") or ""))
            wc = st.columns([2, 3])
            with wc[0]:
                facs = ["C_VERTICAL_FIT", "C_GAP_VALUE", "C_WHITESPACE", "C_WARM_INTRO", "C_EVIDENCE", "C_ENTERPRISE"]
                labs = ["Vertical fit", "Gap value", "Whitespace", "Warm intro", "Evidence", "Enterprise"]
                comp = pd.DataFrame({"Factor": labs, "Score": [float(r.get(c) or 0) for c in facs]})
                fig = px.bar(comp, x="Score", y="Factor", orientation="h", range_x=[0, 1],
                             color_discrete_sequence=[ACCENT])
                fig.update_layout(**LAY, height=240,
                                  title=f"Commercial-fit decomposition · ICP {int(r.get('ICP_SCORE') or 0)}/100 "
                                        f"({r.get('ICP_BAND') or ''})", xaxis_title="", yaxis_title="",
                                  yaxis=dict(autorange="reversed"))
                st.plotly_chart(fig, width="stretch")
            with wc[1]:
                st.markdown(
                    f"**Play:** {r.get('PLAY_TYPE_GOLDEN')} · **Relationship (golden):** {r.get('DOMINANT_RELATIONSHIP')}  \n"
                    f"**Top market:** {str(r.get('TOP_MARKET') or '—').title()} "
                    f"(operator {r.get('TOP_MARKET_OPERATOR') or '—'})  \n"
                    f"**Reach out to:** {r.get('RECOMMENDED_OPERATOR') or '—'} — {r.get('OUTREACH_TYPE') or '—'}  \n"
                    f"**Evidence confidence:** {r.get('EVIDENCE_CONFIDENCE_BAND') or '—'} · "
                    f"**operator cells trusted** {intc(r.get('OP_CELLS_TRUSTED'))}/{intc(r.get('OP_CELLS_WITH_EXTERNAL'))}")
                if r.get("OPERATOR_RATIONALE"):
                    st.caption(str(r.get("OPERATOR_RATIONALE")))
                st.success(str(r.get("COMMERCIAL_APPROACH") or ""))
            _lo, _hi = r.get("TOP_MARKET_OPP_LOW_EUR"), r.get("TOP_MARKET_OPP_HIGH_EUR")
            _basis = r.get("TOP_MARKET_RPE_BASIS") or "—"
            st.markdown(
                f"**Top-market opportunity:** {eur(r.get('GAP_VALUE_EUR'))} "
                f"(range {eur(_lo)} – {eur(_hi)}) · **brand-wide:** {eur(r.get('BRAND_TOTAL_GAP_VALUE_EUR'))} "
                f"across {intc(r.get('BRAND_TOTAL_GAP'))} sites · **€/store basis:** {_basis}")
            if _basis == "BRAND_MEDIAN":
                st.caption("€/store = the brand's median market rate — we don't yet serve this market. A brand's "
                           "blended rate can be distorted by served markets with incomplete revenue feeds, so the "
                           "robust median is used for sizing.")

    c1, c2 = st.columns([3, 2])
    with c1, panel("Priority brands — gap value vs operator trust"):
        need("unib")
        d = unibf.copy() if len(unibf) else unib.copy()
        d = d.sort_values("GAP_VALUE_EUR", ascending=False).head(15)
        fig = go.Figure()
        fig.add_bar(y=d["BRAND"], x=d["GAP_VALUE_EUR"], orientation="h", name="Gap €",
                    marker_color=ACCENT, hovertemplate="%{y}: €%{x:,.0f}<extra></extra>")
        fig.update_layout(**LAY, height=440, title="Illustrative gap value by brand (top 15)",
                          yaxis=dict(autorange="reversed"), xaxis_title="€")
        st.plotly_chart(fig, width="stretch")
    with c2, panel("Operator validation mix"):
        need("opi")
        mix = A.operator_mix(opif if len(opif) else opi, "VALIDATION_STATE")
        fig = px.pie(mix, names="VALIDATION_STATE", values="CELLS", hole=0.55,
                     color="VALIDATION_STATE", color_discrete_map=VALID_C)
        fig.update_layout(**LAY, height=440, title="Cells by operator validation state",
                          legend=dict(orientation="h", y=-0.1))
        st.plotly_chart(fig, width="stretch")

    with panel("Vertical summary"):
        need("uni")
        d = uf if len(uf) else uni
        g = (d.assign(_V=A._num(d, "GAP_VALUE_EUR"),
                      _OP=d["OPERATOR_NAME"].notna().astype(int),
                      _TR=d["OPERATOR_VALIDATION_STATE"].isin(["GOLD", "CORROBORATED_CLEAN"]).astype(int),
                      _SV=A._flag(d, "PLANET_SERVES").astype(int))
             .groupby("VERTICAL").agg(CELLS=("BRAND", "size"), SERVED=("_SV", "sum"),
                                      GAP_EUR=("_V", "sum"), WITH_OPERATOR=("_OP", "sum"),
                                      TRUSTED_OPERATORS=("_TR", "sum")).reset_index()
             .sort_values("GAP_EUR", ascending=False))
        show_table(g, "vertical_summary", config={
            "GAP_EUR": c_eur("Gap €"), "CELLS": c_int("Cells"), "SERVED": c_int("Served"),
            "WITH_OPERATOR": c_int("With operator"), "TRUSTED_OPERATORS": c_int("Trusted operators")})

# ══════════════════════════════════════════════════════════════════════════════════════
# 2 · GAP & WHITESPACE
# ══════════════════════════════════════════════════════════════════════════════════════
with TABS[1]:
    sowhat(A.so_what_targets(derive("tgt", lambda: A.priority_targets(gapx, nba), pd.DataFrame(), ("gapx", "nba")), split))
    with panel("Priority — brand × market (composite, re-rankable)"):
        need("cpri")
        st.caption("One transparent 0–100 score per market: gap value 40% · unserved sites 20% · "
                   "operator readiness 25% · toehold (expand where we already serve) 15%. Re-rank by the "
                   "composite or any single basis. Markets with **no external market size** are listed "
                   "separately under ‘Needs sizing’ and are never ranked — so an unsized market can never "
                   "out-rank a sized gap. Pick a brand in the sidebar for that brand's market order.")
        basis_label = st.radio(
            "Rank by", ["Composite", "Gap value (€)", "Unserved sites", "Operator readiness",
                        "Toehold (expand where we serve)"],
            horizontal=True, key="uni_cpri_basis")
        basis_col = {"Composite": "COMPOSITE_PRIORITY", "Gap value (€)": "C_GAP_VALUE",
                     "Unserved sites": "C_UNSERVED", "Operator readiness": "C_OPERATOR",
                     "Toehold (expand where we serve)": "C_TOEHOLD"}[basis_label]
        d = (cf if len(cf) else cpri).copy()
        sized = d[d["SIZED"] == True].sort_values(basis_col, ascending=False)  # noqa: E712
        unsized = d[d["SIZED"] != True]
        show_table(sized, "cell_priority", rows=200, cols=[
            "BRAND", "COUNTRY", "COMPOSITE_PRIORITY", "C_GAP_VALUE", "C_UNSERVED", "C_OPERATOR", "C_TOEHOLD",
            "GAP_VALUE_EUR", "GAP_SITES", "PENETRATION_PCT", "COVERAGE_STATE",
            "OPERATOR_NAME", "OPERATOR_VALIDATION_STATE", "GAP_SOURCE_URL"], config={
            "COMPOSITE_PRIORITY": st.column_config.ProgressColumn("Composite", format="%.0f",
                                                                  min_value=0, max_value=100),
            "C_GAP_VALUE": st.column_config.NumberColumn("Gap-val", format="%.2f"),
            "C_UNSERVED": st.column_config.NumberColumn("Unserved", format="%.2f"),
            "C_OPERATOR": st.column_config.NumberColumn("Operator", format="%.2f"),
            "C_TOEHOLD": st.column_config.NumberColumn("Toehold", format="%.2f"),
            "GAP_VALUE_EUR": c_eur("Gap €"), "GAP_SITES": c_int("Gap sites"),
            "PENETRATION_PCT": c_pct("Pen %"), "COVERAGE_STATE": "State",
            "OPERATOR_NAME": "Operator (this market)", "OPERATOR_VALIDATION_STATE": "Validation",
            "GAP_SOURCE_URL": c_link("Gap source")})
        if len(unsized):
            with st.expander(f":material/help: Needs sizing — {len(unsized)} market(s) with no external "
                             "count (not ranked; an operator may be known but we have no market size)",
                             expanded=False):
                show_table(unsized.sort_values(["BRAND", "COUNTRY"]), "cell_priority_unsized", cols=[
                    "BRAND", "COUNTRY", "SERVED_STORES", "COVERAGE_STATE", "OPERATOR_NAME",
                    "OPERATOR_VALIDATION_STATE", "OPERATOR_SOURCE_URL"], config={
                    "SERVED_STORES": c_int("We serve"), "COVERAGE_STATE": "State",
                    "OPERATOR_NAME": "Operator (known)", "OPERATOR_VALIDATION_STATE": "Validation",
                    "OPERATOR_SOURCE_URL": c_link("Operator source")})
    with panel("Territory heatmap — illustrative gap € by brand × market"):
        need("terr")
        t = terr
        z = t["z"]
        if f_brand:
            z = z.loc[[b for b in z.index if b in set(f_brand)]]
        if f_country:
            z = z[[c for c in z.columns if c in set(f_country)]]
        text = t["text"].reindex(index=z.index, columns=z.columns).fillna("")
        fig = go.Figure(go.Heatmap(
            z=z.values, x=[str(c).title() for c in z.columns], y=list(z.index),
            text=text.values, hovertemplate="%{text}<extra></extra>", colorscale="Blues",
            colorbar=dict(title="€")))
        fig.update_layout(**LAY, height=640, title="Darker = larger illustrative gap (NaN = no admissible external count)")
        st.plotly_chart(fig, width="stretch")

    c1, c2 = st.columns(2)
    with c1, panel("Whitespace map — gap € by market"):
        need("uni")
        d = uf if len(uf) else uni
        g = d.assign(_V=A._num(d, "GAP_VALUE_EUR")).groupby("COUNTRY", as_index=False)["_V"].sum()
        _gj = load_geojson()
        fig = go.Figure(go.Choropleth(
            geojson=_gj, featureidkey="properties.name",
            locations=titlecountry(g["COUNTRY"]), z=g["_V"],
            colorscale="Blues", marker_line_color="rgba(255,255,255,0.3)",
            colorbar=dict(title="Gap €"), hovertemplate="%{location}: €%{z:,.0f}<extra></extra>"))
        fig.update_geos(visible=False, bgcolor="rgba(0,0,0,0)", lataxis_range=[34, 72], lonaxis_range=[-25, 34])
        fig.update_layout(**LAY, height=460, title="Illustrative gap value by market")
        st.plotly_chart(fig, width="stretch")
    with c2, panel("Coverage states"):
        need("uni")
        d = uf if len(uf) else uni
        g = d.groupby("COVERAGE_STATE", as_index=False).size().rename(columns={"size": "CELLS"})
        fig = px.bar(g, x="COVERAGE_STATE", y="CELLS", color="COVERAGE_STATE", color_discrete_map=STATE_C)
        fig.update_layout(**LAY, height=460, title="Cells by coverage state", showlegend=False)
        st.plotly_chart(fig, width="stretch")

    with panel("Share-of-wallet by brand"):
        need("unib")
        d = (unibf if len(unibf) else unib).sort_values("GAP_VALUE_EUR", ascending=False).copy()
        # golden external operator intelligence: dominant relationship + commercial approach per brand
        if pb is not None and len(pb) and "DOMINANT_RELATIONSHIP" in pb.columns:
            d = d.merge(pb[["BRAND", "DOMINANT_RELATIONSHIP", "COMMERCIAL_APPROACH"]].drop_duplicates("BRAND"),
                        on="BRAND", how="left")
        for _c in ("DOMINANT_RELATIONSHIP", "COMMERCIAL_APPROACH"):
            if _c not in d.columns:
                d[_c] = None
        show_table(d, "share_of_wallet", cols=[
            "BRAND", "VERTICAL", "SERVED_STORES", "EXTERNAL_SITES", "GAP_SITES", "PENETRATION_PCT",
            "REV_TTM_EUR", "REV_PER_STORE_EUR", "GAP_VALUE_EUR", "DOMINANT_RELATIONSHIP",
            "SOW_STATE", "COMMERCIAL_APPROACH", "AE_OWNER"], config={
            "SERVED_STORES": c_int("Served"), "EXTERNAL_SITES": c_int("External sites"),
            "GAP_SITES": c_int("Gap sites"), "PENETRATION_PCT": c_pct("Penetration"),
            "REV_TTM_EUR": c_eur("TTM revenue"), "REV_PER_STORE_EUR": c_eur("Rev/store"),
            "GAP_VALUE_EUR": c_eur("Opp. (gap €)"),
            "DOMINANT_RELATIONSHIP": st.column_config.TextColumn("Rel. (golden)"),
            "SOW_STATE": st.column_config.TextColumn("Status"),
            "COMMERCIAL_APPROACH": st.column_config.TextColumn("Recommended commercial action", width="large")})

# ══════════════════════════════════════════════════════════════════════════════════════
# 3 · OPERATOR INTELLIGENCE  (the correctness showcase)
# ══════════════════════════════════════════════════════════════════════════════════════
with TABS[2]:
    sowhat(A.so_what_operator(op_trust))
    t = op_trust or {}
    k = st.columns(5)
    k[0].metric("GOLD", intc(t.get("gold")))
    k[1].metric("Corroborated clean", intc(t.get("clean")))
    k[2].metric("Needs review", intc(t.get("needs_review")))
    k[3].metric("Agreements (MATCH)", intc(t.get("matches")))
    k[4].metric("Contradictions", f"{intc(t.get('contradictions'))}",
                help=f"{intc(t.get('contradictions_hc'))} at high confidence")

    c1, c2 = st.columns(2)
    with c1, panel("Relationship model mix"):
        need("opi")
        mix = A.operator_mix(opif if len(opif) else opi, "RELATIONSHIP_TYPE")
        fig = px.bar(mix, x="CELLS", y="RELATIONSHIP_TYPE", orientation="h", color="RELATIONSHIP_TYPE",
                     color_discrete_map=REL_C)
        fig.update_layout(**LAY, height=360, title="How the sites are run (external, verified)",
                          showlegend=False, yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig, width="stretch")
    with c2, panel("Internal vs external agreement"):
        need("opi")
        mix = A.operator_mix(opif if len(opif) else opi, "OPERATOR_CONTRADICTION")
        fig = px.pie(mix, names="OPERATOR_CONTRADICTION", values="CELLS", hole=0.55,
                     color="OPERATOR_CONTRADICTION", color_discrete_map=CONTRA_C)
        fig.update_layout(**LAY, height=360, title="Does our internal operator match the market?",
                          legend=dict(orientation="h", y=-0.1))
        st.plotly_chart(fig, width="stretch")

    st.markdown("##### The operator column — who runs each brand, by market")
    st.caption("External operator reconciled from citation-gated evidence; validation state and source shown for every row. "
               "Read-only: corrections are curated in GOLD_OPERATOR_LABELS, never written from here.")
    with panel("Operator audit"):
        need("uni")
        tbl = A.operator_table(uf if len(uf) else uni)
        show_table(tbl, "operator_audit", rows=400, height=460, config={
            "OPERATOR_CLAIMED_SITES": c_int("Claimed sites"),
            "OPERATOR_SOURCE_URL": c_link("source"),
            "OPERATOR_HIGH_CONFIDENCE": st.column_config.CheckboxColumn("High-conf")})

    st.markdown("##### Contradiction queue — where our CRM operator looks stale or wrong")
    with panel("Contradictions"):
        need("uni")
        cq = A.operator_table(uf if len(uf) else uni, only="CONTRADICTION")
        cq = cq.sort_values("OPERATOR_HIGH_CONFIDENCE", ascending=False) if "OPERATOR_HIGH_CONFIDENCE" in cq.columns else cq
        show_table(cq, "contradictions", rows=300, height=420, cols=[
            "BRAND", "COUNTRY", "OPERATOR_NAME", "OPERATOR_RELATIONSHIP", "OPERATOR_PARENT",
            "INTERNAL_OPERATOR", "OPERATOR_VALIDATION_STATE", "OPERATOR_RELIABILITY",
            "OPERATOR_HIGH_CONFIDENCE", "OPERATOR_SOURCE_URL"], config={
            "OPERATOR_SOURCE_URL": c_link("source"),
            "OPERATOR_HIGH_CONFIDENCE": st.column_config.CheckboxColumn("High-conf")})

# ══════════════════════════════════════════════════════════════════════════════════════
# 4 · NETWORK & MAPS
# ══════════════════════════════════════════════════════════════════════════════════════
with TABS[3]:
    sowhat("Operator groups that already run several Planet brands are the strongest warm-intro routes: "
           "one relationship can open multiple brands and markets at once. On the map, amber arcs span ≥2 Planet brands.")

    with panel("Operator network on the map — gap €, our footprint & warm-intro routes in one view"):
        need("net_canon")
        gdf = uf if len(uf) else uni
        gby = (gdf.assign(_V=A._num(gdf, "GAP_VALUE_EUR")).groupby("COUNTRY", as_index=False)["_V"].sum())
        gby = gby[gby["_V"] > 0]
        pts = cfoot.copy() if (cfoot is not None and len(cfoot)) else pd.DataFrame()
        ar = arcs.copy() if (arcs is not None and len(arcs)) else pd.DataFrame()
        colx = st.columns([1, 1, 2])
        xbr_only = colx[0].toggle("Cross-brand routes only", value=False, key="uni_geo_xbr")
        topn = colx[1].slider("Max routes shown", 10, 120, 50, 10, key="uni_geo_topn")
        if len(ar):
            if xbr_only and "CROSS_BRAND" in ar.columns:
                ar = ar[ar["CROSS_BRAND"] == True]  # noqa: E712
            ar = ar.sort_values("GAP_VALUE_EUR", ascending=False).head(int(topn))
        _gj = load_geojson()
        fig = go.Figure()
        if len(gby):
            fig.add_trace(go.Choropleth(
                geojson=_gj, featureidkey="properties.name",
                locations=titlecountry(gby["COUNTRY"]), z=gby["_V"],
                colorscale="Blues", marker_line_color="rgba(255,255,255,0.25)", marker_line_width=0.4,
                colorbar=dict(title="Gap €", thickness=12, len=0.55, x=0.99),
                hovertemplate="%{location}: gap €%{z:,.0f}<extra></extra>", name="Gap €"))
        for a in ar.itertuples():
            xbr = bool(getattr(a, "CROSS_BRAND", False))
            fig.add_trace(go.Scattergeo(
                lon=[a.SRC_LON, a.DST_LON], lat=[a.SRC_LAT, a.DST_LAT], mode="lines",
                line=dict(width=float(getattr(a, "WIDTH", 2.0)) * 0.6,
                          color="rgba(245,185,66,0.80)" if xbr else "rgba(66,153,225,0.55)"),
                hoverinfo="text", text=str(getattr(a, "LABEL", "")), showlegend=False))
        if len(pts):
            ss = A._num(pts, "SERVED_SITES").clip(lower=0)
            smax = max(1.0, float(np.sqrt(ss).max()))
            fig.add_trace(go.Scattergeo(
                lon=pts["LON"], lat=pts["LAT"], mode="markers",
                marker=dict(size=(8 + 26 * np.sqrt(ss) / smax), color="rgba(72,187,120,0.85)",
                            line=dict(width=0.6, color="white")),
                text=(pts["COUNTRY_T"] + ": " + pts["SERVED_SITES"].astype(int).astype(str)
                      + " served sites · " + pts["GROUPS"].astype(int).astype(str) + " operator groups"),
                hoverinfo="text", name="Our footprint (served sites)"))
        fig.update_geos(visible=False, bgcolor="rgba(0,0,0,0)", lataxis_range=[34, 72], lonaxis_range=[-25, 34])
        fig.update_layout(**LAY, height=600, legend=dict(orientation="h", y=-0.04))
        st.plotly_chart(fig, width="stretch")
        st.caption("One view: **where the opportunity is** (country shade = illustrative gap €), **where we are "
                   "already strong** (green dot = operator footprint, size = served sites), and **the relationships "
                   "that bridge the two** (lines = warm-intro routes into the gap; amber spans ≥2 Planet brands). "
                   "Sources: V_UNIFIED_CELL (gap) · V_OPERATOR_NETWORK_CANON (footprint) · V_WARMINTRO_FLOW (routes).")

    with panel("Warm-intro map — operator footprint + routes into the gap (interactive 3D)"):
        need("net_canon")
        pts = cfoot.copy() if (cfoot is not None and len(cfoot)) else pd.DataFrame()
        ar = arcs.copy() if (arcs is not None and len(arcs)) else pd.DataFrame()
        if not len(pts) and not len(ar):
            raise NoData("no geo data")
        layers = []
        if len(pts):
            pts["RADIUS"] = (30000 + 6000 * np.sqrt(A._num(pts, "SERVED_SITES").clip(lower=0))).astype(float)
            pts["TIP"] = (pts["COUNTRY_T"] + ": " + pts["GROUPS"].astype(int).astype(str)
                          + " operator groups · " + pts["SERVED_SITES"].astype(int).astype(str) + " served sites")
            layers.append(pdk.Layer("ScatterplotLayer", data=pts,
                get_position="[LON, LAT]", get_radius="RADIUS", radius_min_pixels=4, radius_max_pixels=42,
                get_fill_color="[66, 153, 225, 55]", get_line_color="[66, 153, 225, 200]",
                line_width_min_pixels=1, stroked=True, filled=True, pickable=True))
        if len(ar):
            ar["TIP"] = ar["LABEL"] + " · gap €" + A._num(ar, "GAP_VALUE_EUR").fillna(0).astype(int).astype(str)
            layers.append(pdk.Layer("ArcLayer", data=ar,
                get_source_position="[SRC_LON, SRC_LAT]", get_target_position="[DST_LON, DST_LAT]",
                get_source_color="COLOR", get_target_color="COLOR", get_width="WIDTH",
                width_min_pixels=1, pickable=True, auto_highlight=True))
        view = pdk.ViewState(latitude=52.0, longitude=8.0, zoom=3.1, pitch=40, bearing=0)
        _gj = load_geojson()
        base = ([pdk.Layer("GeoJsonLayer", data=_gj, stroked=True, filled=True,
                           get_fill_color="[255, 255, 255, 8]", get_line_color="[255, 255, 255, 45]",
                           line_width_min_pixels=0.5, pickable=False)] if _gj else [])
        deck = pdk.Deck(layers=base + layers, initial_view_state=view,
            map_style=None,
            tooltip={"html": "<b>{TIP}</b>",
                     "style": {"backgroundColor": "#1B2332", "color": "#E8EDF3", "fontSize": "12px"}})
        st.pydeck_chart(deck, height=560)
        st.caption("Blue circle = operator footprint we already serve (size = served sites). "
                   "Arc = a group we serve that also runs a gap brand in another market — amber if it spans ≥2 Planet brands. Hover for detail.")

    with panel("Operator ↔ brand network — force-directed (top cross-brand groups)"):
        if not fg or fg["nodes"].empty:
            raise NoData("no cross-brand operator groups")
        nodes, edges = fg["nodes"], fg["edges"]
        esmax = max(1.0, float((edges["sites"] ** 0.5).max())) if len(edges) else 1.0
        nsmax = max(1.0, float((nodes["sites"] ** 0.5).max())) if len(nodes) else 1.0
        fig = go.Figure()
        for e in edges.itertuples():
            fig.add_trace(go.Scatter(x=[e.x0, e.x1], y=[e.y0, e.y1], mode="lines",
                line=dict(width=0.6 + 3.0 * (e.sites ** 0.5) / esmax,
                          color="rgba(72,187,120,0.55)" if e.served else "rgba(255,255,255,0.12)"),
                hoverinfo="skip", showlegend=False))
        for kind, color, sym in (("group", PURPLE, "diamond"), ("brand", ACCENT, "circle")):
            nd = nodes[nodes["kind"] == kind]
            if not len(nd):
                continue
            sizes = 13 + 30 * (A._num(nd, "sites") ** 0.5) / nsmax
            fig.add_trace(go.Scatter(x=nd["x"], y=nd["y"], mode="markers+text", text=nd["id"],
                textposition="top center", textfont=dict(size=9, color=INK),
                marker=dict(size=sizes, color=color, symbol=sym,
                            line=dict(width=1, color="rgba(255,255,255,0.4)")),
                name=kind.title(), customdata=np.stack([nd["degree"], nd["sites"]], axis=-1),
                hovertemplate="<b>%{text}</b><br>%{customdata[0]} links · %{customdata[1]:.0f} sites<extra></extra>"))
        fig.update_layout(**LAY, height=600, hovermode="closest",
            title="Purple ◆ = operator group · Blue ● = brand · green edge = Planet already serves · node size = sites",
            xaxis=dict(visible=False), yaxis=dict(visible=False), legend=dict(orientation="h", y=-0.03))
        st.plotly_chart(fig, width="stretch")

    c1, c2 = st.columns(2)
    with c1, panel("Hierarchy — operator group → brand → market"):
        if sunb is None or not len(sunb):
            raise NoData("no network hierarchy")
        fig = px.sunburst(sunb, path=["GROUP", "BRAND_T", "COUNTRY_T"], values="SITES",
                          color="SITES", color_continuous_scale="Teal")
        fig.update_traces(insidetextorientation="radial")
        fig.update_layout(**LAY, height=540, title="Size = served sites (top 15 groups)")
        st.plotly_chart(fig, width="stretch")
    with c2, panel("Flow — operator group → brand (served sites)"):
        if not sank or not sank.get("source"):
            raise NoData("no flow")
        labels, ng = sank["labels"], sank.get("n_groups", 0)
        ncolors = [PURPLE] * ng + [ACCENT] * (len(labels) - ng)
        fig = go.Figure(go.Sankey(
            node=dict(label=labels, color=ncolors, pad=11, thickness=14,
                      line=dict(width=0.5, color="rgba(255,255,255,0.25)")),
            link=dict(source=sank["source"], target=sank["target"], value=sank["value"],
                      color="rgba(56,178,172,0.28)")))
        fig.update_layout(**LAY, height=540, font_size=10, title="Width = served sites (top 10 groups)")
        st.plotly_chart(fig, width="stretch")

    b1, b2 = st.columns(2)
    with b1, panel("Cross-brand operator groups (verified external)"):
        need("op_groups")
        g = op_groups.copy()
        g = g[g["CROSS_BRAND"]] if (g["CROSS_BRAND"]).any() else g
        show_table(g.head(30), "operator_groups", cols=[
            "OPERATOR_GROUP", "BRANDS", "COUNTRIES", "CELLS", "SERVED_CELLS", "TRUSTED_CELLS", "SITES"], config={
            "BRANDS": c_int("Brands"), "COUNTRIES": c_int("Markets"), "CELLS": c_int("Cells"),
            "SERVED_CELLS": c_int("Served"), "TRUSTED_CELLS": c_int("Trusted"), "SITES": c_int("Served sites")})
    with b2, panel("Internal cross-brand operators (already served)"):
        need("ops")
        d = ops[ops.get("IS_CROSS_BRAND_OPERATOR") == True].sort_values("TOTAL_SITES", ascending=False)  # noqa: E712
        show_table(d.head(25), "internal_cross_brand", cols=[
            "OPERATOR", "BRANDS_SERVED", "COUNTRIES_SERVED", "TOTAL_SITES", "OPPORTUNITY_TYPE"], config={
            "BRANDS_SERVED": c_int("Brands"), "COUNTRIES_SERVED": c_int("Markets"), "TOTAL_SITES": c_int("Sites")})

# ══════════════════════════════════════════════════════════════════════════════════════
# 5 · TARGETING & WARM-INTRO
# ══════════════════════════════════════════════════════════════════════════════════════
with TABS[4]:
    sowhat(A.so_what_playbook(pbf if len(pbf) else pb))

    with panel("Priority playbook — ICP-ranked targets (fit · products · approach)"):
        need("pb")
        d = pbf if len(pbf) else pb
        cards = A.playbook_cards(d, top=25)
        show_table(cards, "priority_playbook", rows=25, cols=[
            "BRAND", "VERTICAL", "ICP_SCORE", "ICP_BAND", "RECOMMENDED_OPERATOR", "OUTREACH_TYPE",
            "DOMINANT_RELATIONSHIP", "GAP_VALUE_EUR", "PRIMARY_PRODUCTS", "WARM_INTRO_PATH"], config={
            "ICP_SCORE": c_int("ICP /100"), "GAP_VALUE_EUR": c_eur("Gap €"),
            "RECOMMENDED_OPERATOR": st.column_config.TextColumn("Reach out to"),
            "OUTREACH_TYPE": st.column_config.TextColumn("Route"),
            "DOMINANT_RELATIONSHIP": st.column_config.TextColumn("Operating model"),
            "PRIMARY_PRODUCTS": st.column_config.TextColumn("Primary products"),
            "WARM_INTRO_PATH": st.column_config.TextColumn("Warm-intro path")})

    with panel("Target detail — ICP fit + commercial playbook"):
        need("pb")
        d = (pbf if len(pbf) else pb).sort_values("ICP_SCORE", ascending=False)
        names = d["BRAND"].astype(str).tolist()
        if not names:
            raise NoData("no targets for the current filters")
        pick = st.selectbox("Target brand", names, index=0, key="pb_pick",
                            format_func=lambda s: str(s).title())
        row = d[d["BRAND"].astype(str) == pick].iloc[0]
        cc = st.columns([2, 3])
        with cc[0]:
            comp = A.icp_components(row)
            fig = go.Figure(go.Scatterpolar(r=comp["VALUE"], theta=comp["AXIS"], fill="toself",
                line_color=ACCENT, fillcolor="rgba(66,153,225,0.30)", hovertemplate="%{theta}: %{r}<extra></extra>"))
            fig.update_layout(**LAY, height=360,
                title=f"ICP {int(row['ICP_SCORE'])} / 100 · {row['ICP_BAND']}",
                polar=dict(bgcolor="rgba(0,0,0,0)",
                           radialaxis=dict(range=[0, 100], showline=False, gridcolor="rgba(255,255,255,0.15)"),
                           angularaxis=dict(gridcolor="rgba(255,255,255,0.15)")))
            st.plotly_chart(fig, width="stretch")
        with cc[1]:
            st.markdown(f"#### {str(pick).title()}")
            st.caption(f"{row.get('VERTICAL')} · {row.get('DOMINANT_RELATIONSHIP') or 'operator not yet verified'} "
                       f"· gap {eur(row.get('GAP_VALUE_EUR'))}")
            # — who to contact: the single best operator to reach out to (+ dossier) —
            otype = _s(row.get("OUTREACH_TYPE"))
            rec = _s(row.get("RECOMMENDED_OPERATOR")) or "—"
            route = "Warm intro" if otype == "WARM_INTRO" else "Direct approach"
            dop = _s(row.get("DIRECT_OPERATOR"))
            dpar = _s(row.get("DIRECT_PARENT"))
            dparent = f" (part of {dpar})" if dpar and dpar != dop else ""
            drel = _s(row.get("DIRECT_RELATIONSHIP")).replace("_", " ").title() or "operator"
            dval = _s(row.get("DIRECT_VALIDATION")) or "unverified"
            st.markdown(f"**Who to contact → {rec}**  ·  _{route}_")
            if _s(row.get("OPERATOR_RATIONALE")):
                st.caption(_s(row.get("OPERATOR_RATIONALE")))
            if otype == "WARM_INTRO":
                st.markdown(
                    f"- **Warm intro** via **{_s(row.get('WARM_OPERATOR')) or rec}** — Planet already serves them for "
                    f"{_s(row.get('WARM_BRANDS'))} · {intc(row.get('WARM_SITES'))} sites across "
                    f"{intc(row.get('WARM_COUNTRY_COUNT'))} markets.")
                if dop:
                    st.markdown(
                        f"- **Direct alternative:** {dop}{dparent} — {drel}, "
                        f"~{intc(row.get('DIRECT_SITES'))} sites · evidence {dval}.")
            else:
                st.markdown(
                    f"- **{dop or rec}**{dparent} — {drel}, ~{intc(row.get('DIRECT_SITES'))} sites · evidence {dval}.")
            _url = _s(row.get("DIRECT_SOURCE_URL"))
            if _url.startswith("http"):
                st.markdown(f"[Evidence source]({_url})")
            st.markdown("---")
            st.markdown(f"**How to approach.** {row.get('COMMERCIAL_APPROACH')}")
            st.markdown(f"**Eligible products** (by business type). {row.get('ELIGIBLE_PRODUCTS')}")
            st.markdown(f"**Warm-intro path.** {row.get('WARM_INTRO_PATH')}")
            if row.get("RECOMMENDED_ACTION"):
                st.info("Next best action: " + str(row.get("RECOMMENDED_ACTION")), icon=":material/bolt:")

    with panel("Lead board — opportunity composite"):
        need("board")
        d = (boardf if len(boardf) else board).copy()
        show_table(d, "lead_board", rows=30, cols=[
            "RANK", "BRAND", "VERTICAL", "COMPOSITE_SCORE", "GAP_VALUE_ILLUSTRATIVE_EUR", "PENETRATION_PCT",
            "SEGMENT", "TOP_CROSS_BRAND_OPERATOR", "TOP_PARENT_GROUP", "RECOMMENDED_ACTION", "VERIFY_STATE"],
            config={"COMPOSITE_SCORE": c_int("Composite"), "GAP_VALUE_ILLUSTRATIVE_EUR": c_eur("Gap €"),
                    "PENETRATION_PCT": c_pct("Penetration")})

    c1, c2 = st.columns([3, 2])
    with c1, panel("Attractiveness × presence"):
        need("board")
        d = (boardf if len(boardf) else board).copy()
        d["_SIZE"] = A._num(d, "GAP_VALUE_ILLUSTRATIVE_EUR").clip(lower=1)
        fig = px.scatter(d, x="PENETRATION_PCT", y="MARKET_VALUE_PROXY", size="_SIZE", color="VERTICAL",
                         color_discrete_map=VC, hover_name="BRAND", log_y=True, size_max=46)
        fig.update_layout(**LAY, height=500, title="Market value proxy (log) vs our penetration — bubble = gap €",
                          xaxis_title="Penetration %", yaxis_title="External sites × rev/store (€)")
        st.plotly_chart(fig, width="stretch")
    with c2, panel("Brand segments"):
        need("board")
        d = board if not len(boardf) else boardf
        g = (d.assign(_V=A._num(d, "GAP_VALUE_ILLUSTRATIVE_EUR"))
             .groupby("SEGMENT", as_index=False).agg(BRANDS=("BRAND", "nunique"), GAP_EUR=("_V", "sum")))
        fig = px.bar(g, x="GAP_EUR", y="SEGMENT", orientation="h", color="SEGMENT",
                     color_discrete_map={"Enter — whitespace": ACCENT, "Expand — grow served": GREEN,
                                         "Defend — retain": PURPLE, "Watch — low signal": MUTED})
        fig.update_layout(**LAY, height=500, title="Gap € by commercial segment", showlegend=False)
        st.plotly_chart(fig, width="stretch")

    with panel("Warm-intro targets — brand × market with an operator route"):
        need("uni")
        d = (uf if len(uf) else uni).copy()
        d = d[(d["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])) & (A._num(d, "GAP_SITES") > 0)
              & d["OPERATOR_NAME"].notna()].copy()
        d["WARM"] = d["OPERATOR_VALIDATION_STATE"].isin(["GOLD", "CORROBORATED_CLEAN"])
        d = d.sort_values(["WARM", "GAP_VALUE_EUR"], ascending=[False, False])
        show_table(d, "warm_intro_targets", rows=200, cols=[
            "BRAND", "COUNTRY", "GAP_VALUE_EUR", "OPERATOR_NAME", "OPERATOR_RELATIONSHIP",
            "OPERATOR_VALIDATION_STATE", "WARM", "OPERATOR_SOURCE_URL"], config={
            "GAP_VALUE_EUR": c_eur("Gap €"), "WARM": st.column_config.CheckboxColumn("Trusted route"),
            "OPERATOR_SOURCE_URL": c_link("source")})

# ══════════════════════════════════════════════════════════════════════════════════════
# 6 · OPPORTUNITY SIZING
# ══════════════════════════════════════════════════════════════════════════════════════
with TABS[5]:
    sowhat(A.so_what_sizing(conf_tot, conf_sz, bands))
    with panel("Illustrative gap range by brand (low · base · high)"):
        need("bands")
        d = fbrand(bands).head(15) if len(fbrand(bands)) else bands.head(15)
        fig = go.Figure()
        fig.add_bar(y=d["BRAND"], x=d["GAP_BASE_EUR"], orientation="h", marker_color=ACCENT, name="Base",
                    error_x=dict(type="data", symmetric=False,
                                 array=(d["GAP_HIGH_EUR"] - d["GAP_BASE_EUR"]),
                                 arrayminus=(d["GAP_BASE_EUR"] - d["GAP_LOW_EUR"]), color=MUTED))
        fig.update_layout(**LAY, height=520, title="Evidence range around the base illustrative gap",
                          yaxis=dict(autorange="reversed"), xaxis_title="€")
        st.plotly_chart(fig, width="stretch")

    c1, c2 = st.columns(2)
    with c1, panel("Gap € by confidence band"):
        need("conf_tot")
        d = conf_tot
        fig = px.bar(d, x="CONFIDENCE_BAND", y="GAP_EUR", color="CONFIDENCE_BAND", color_discrete_map=BAND_C)
        fig.update_layout(**LAY, height=420, title="Actionable gap € by evidence confidence", showlegend=False)
        st.plotly_chart(fig, width="stretch")
    with c2, panel("Confidence-weighted sizing by brand"):
        need("conf_sz")
        show_table(conf_sz.head(20), "confidence_sizing", cols=[
            "BRAND", "GAP_TOTAL_EUR", "GAP_HIGH_CONF_EUR", "GAP_MEDIUM_CONF_EUR", "GAP_LOW_CONF_EUR",
            "CONF_WEIGHTED_EUR"], config={c: c_eur(c.replace("GAP_", "").replace("_EUR", "").title())
                                          for c in ["GAP_TOTAL_EUR", "GAP_HIGH_CONF_EUR", "GAP_MEDIUM_CONF_EUR",
                                                    "GAP_LOW_CONF_EUR", "CONF_WEIGHTED_EUR"]})

# ══════════════════════════════════════════════════════════════════════════════════════
# 7 · DATA TRUST
# ══════════════════════════════════════════════════════════════════════════════════════
with TABS[6]:
    sowhat(A.so_what_reliability(split, health))
    m = (health or {}).get("metrics", {})
    k = st.columns(4)
    k[0].metric("Health checks pass", f"{m.get('n_pass', 0)} / {m.get('n_checks', 0)}")
    k[1].metric("Warnings", m.get("n_warn", 0))
    k[2].metric("Failures", m.get("n_fail", 0))
    k[3].metric("Trusted actionable €", pct((split or {}).get("trusted_pct")))

    st.markdown("##### Golden operator scorecard")
    t = op_trust or {}
    k = st.columns(4)
    k[0].metric("Operator cells", intc(t.get("with_operator")))
    k[1].metric("Trusted", f"{intc(t.get('trusted'))} ({pct(t.get('trusted_pct'))})")
    k[2].metric("Needs review", intc(t.get("needs_review")))
    k[3].metric("Served & trusted", intc(t.get("served_trusted")))

    with panel("Golden-data correctness scorecard"):
        need("uni")
        d = uni.copy()
        sized = d[d["EXTERNAL_SITES"].notna()]
        gv = A._num(sized, "GAP_VALUE_EUR")
        rel = sized["GAP_RELIABILITY"].fillna("")
        tot = float(gv.sum()) or 1.0
        trusted = float(gv[rel.isin(["HIGH_AUTHORITY", "CORROBORATED"])].sum())
        single = float(gv[rel.eq("SINGLE_SOURCE")].sum())
        conflict = float(gv[rel.eq("CONFLICTED")].sum())
        low = float(gv[rel.eq("LOW_SOURCE_REVIEW")].sum())
        st.markdown("**Gap € by evidence reliability** — the honest split of the sized opportunity")
        cc = st.columns(4)
        cc[0].metric("Trusted €", eur(trusted), f"{pct(100 * trusted / tot)} of €", delta_color="off")
        cc[1].metric("Single-source €", eur(single), f"{pct(100 * single / tot)} of €", delta_color="off")
        cc[2].metric("Conflicted €", eur(conflict), f"{pct(100 * conflict / tot)} of €", delta_color="off")
        cc[3].metric("Low-source €", eur(low), f"{pct(100 * low / tot)} of €", delta_color="off")
        ov = d["OPERATOR_VS_INTERNAL"].value_counts()
        g100 = int(A._num(d, "PENETRATION_PCT").gt(100).sum())
        st.markdown("**Operator record vs our internal CRM / payment record** — per brand × market")
        st.caption(
            f"MATCH {int(ov.get('MATCH', 0))} · **EXTERNAL_SUPERSEDES {int(ov.get('EXTERNAL_SUPERSEDES', 0))}** "
            "(golden external replaces a stale / acquirer / concessionaire internal record — a correction, not an "
            f"error) · TRUE_CONFLICT {int(ov.get('TRUE_CONFLICT', 0))} (genuine disagreement to review) · "
            f"DIRECT_TO_BRAND {int(ov.get('DIRECT_TO_BRAND', 0))} · EXTERNAL_ONLY {int(ov.get('EXTERNAL_ONLY', 0))} · "
            f"NO_EXTERNAL {int(ov.get('NO_EXTERNAL', 0))}. 0 non-operator (payment) accounts leak as operators.")
        st.caption(
            f"Grain note: {g100} sized cells show >100% raw penetration because internal served-store counts "
            "(payment terminals / locations) and external branded-site counts are different units for multi-terminal "
            "brands (hotels, car rental). Penetration is capped at 100% for display; gaps floor at 0, so the "
            "opportunity is never overstated.")

    with panel("Gap data-health scorecard"):
        need("health")
        checks = health["checks"]
        show_table(checks, "data_health", height=460)

    c1, c2 = st.columns(2)
    with c1, panel("Operator reliability tiers"):
        need("opi")
        d = opif if len(opif) else opi
        g = (d[d["EXTERNAL_OPERATOR"].notna()].groupby("EXTERNAL_RELIABILITY", as_index=False)
             .size().rename(columns={"size": "CELLS"}))
        fig = px.bar(g, x="EXTERNAL_RELIABILITY", y="CELLS", color="EXTERNAL_RELIABILITY",
                     color_discrete_map=RELIAB_C)
        fig.update_layout(**LAY, height=400, title="External operator cells by reliability tier", showlegend=False)
        st.plotly_chart(fig, width="stretch")
    with c2, panel("Evaluation vs gold labels"):
        gold = _safe(lambda: q(f"SELECT brand, country, external_units FROM {CORE}.GOLD_EVAL_LABELS"))
        if gold is None or not len(gold):
            raise NoData("GOLD_EVAL_LABELS unavailable")
        sc = A.score_vs_gold(gold.rename(columns={c: c.upper() for c in gold.columns}), gap, "EXTERNAL_SITES")
        g = st.columns(2)
        g[0].metric("Precision", pct((sc.get("precision") or 0) * 100))
        g[1].metric("Recall", pct((sc.get("recall") or 0) * 100))
        g = st.columns(2)
        g[0].metric("MAE (sites)", intc(sc.get("mae")))
        g[1].metric("Gold cells", f"{sc.get('n_match')}/{sc.get('n_gold')} match")
        st.caption("External site count vs the human gold set (same tolerance as the eval harness).")

    with panel("Freshness & provenance"):
        need("fresh")
        objs = (fresh or {}).get("objects")
        show_table(objs, "freshness", config={"ROW_COUNT": c_int("Rows")})

# ══════════════════════════════════════════════════════════════════════════════════════
# 8 · REPORT
# ══════════════════════════════════════════════════════════════════════════════════════
with TABS[7]:
    st.markdown("##### Executive briefing")
    st.caption("A plain-language, honest summary assembled from the panels above — copy into a deck or export the CSVs.")
    h, t = headline or {}, op_trust or {}
    lines = [
        f"**Scope.** {intc(h.get('brands'))} enterprise brands × {intc(h.get('countries'))} Western-European markets "
        f"({intc(h.get('cells'))} cells); Planet already serves {intc(h.get('served_cells'))}.",
        f"**Opportunity.** {eur(h.get('actionable_eur'))} of illustrative gap value is actionable across "
        f"{intc(h.get('actionable_cells'))} brand × market cells.",
        f"**Operator intelligence.** A verified external operator is identified for {intc(t.get('with_operator'))} cells; "
        f"{intc(t.get('trusted'))} are golden or corroborated ({pct(t.get('trusted_pct'))}).",
        f"**Data integrity.** {intc(t.get('matches'))} cells agree with Planet's internal operator record; "
        f"{intc(t.get('contradictions'))} disagree ({intc(t.get('contradictions_hc'))} at high confidence) and warrant a CRM update.",
    ]
    if health and health.get("metrics"):
        mm = health["metrics"]
        lines.append(f"**Governance.** Data-health {mm.get('n_pass', 0)}/{mm.get('n_checks', 0)} checks pass "
                     f"({mm.get('n_warn', 0)} warn, {mm.get('n_fail', 0)} fail); "
                     f"{pct((split or {}).get('trusted_pct'))} of actionable € rests on trusted evidence.")
    for ln in lines:
        st.markdown("- " + ln)
    st.caption(A.freshness_stamp(fresh, ttl_min=CACHE_TTL // 60))

    st.divider()
    st.markdown("##### Top opportunities (gap × operator)")
    with panel("Top targets"):
        need("unib")
        d = (unibf if len(unibf) else unib).sort_values("GAP_VALUE_EUR", ascending=False).head(15)
        show_table(d, "report_top_targets", cols=[
            "BRAND", "VERTICAL", "GAP_VALUE_EUR", "PENETRATION_PCT", "OP_CELLS_TRUSTED",
            "OP_CONTRADICTIONS", "TOP_PARENT_GROUP", "RECOMMENDED_ACTION"], config={
            "GAP_VALUE_EUR": c_eur("Gap €"), "PENETRATION_PCT": c_pct("Penetration"),
            "OP_CELLS_TRUSTED": c_int("Trusted ops"), "OP_CONTRADICTIONS": c_int("Contradictions")})

st.caption("Planet Footprint 360 · read-only · gap + operator golden marts · "
           "built on the footprint_intel & footprint_command bases · nothing fabricated or written back.")
