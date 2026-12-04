"""
Planet Footprint Command Center — executive commercial-activation app
=====================================================================
The advanced, director-facing companion to the analyst dashboard
(apps/footprint_intel). Adds a commercial / marketing data-science layer:
an opportunity composite score, k-means brand segmentation, an
attractiveness x presence matrix, confidence-banded sizing, an operator
warm-intro network, a territory heatmap, AE ownership gaps, a coverage
roadmap, and an in-app generator for an advanced PDF report with a real
digital signature.

Read-only over the gold marts. Nothing fabricated: measured internal data +
citation-gated, authority-tiered external evidence, with honest confidence
tiers throughout. Data-reliability layer: every panel is error-isolated (a
failing query becomes an inline warning, an empty result a 'no data' note),
a 'data as of' stamp + manual refresh sit under the header, decision tables
carry evidence status / confidence / 'needs verification' with source domain
and as-of year, and a data-health scorecard checks freshness, corroboration
coverage and grain / null / row-count sanity.
"""
from __future__ import annotations

import datetime as dt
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
from lib import config
from lib.connection import execute_write, fetch_uncached
from lib.connection import query as _sf_query

st.set_page_config(
    page_title="Planet Footprint Command Center",
    page_icon=":material/insights:",
    layout="wide",
    initial_sidebar_state="expanded",
)

CORE = config.CORE
PRES = config.PRES
OPT15 = config.OPT15
PRES_DB, PRES_SCHEMA = PRES.split(".")

NAVY = "#1A365D"; ACCENT = "#3182CE"; GREEN = "#2F855A"; TEAL = "#319795"
AMBER = "#B7791F"; RED = "#C53030"; PURPLE = "#805AD5"; MUTED = "#718096"; INK = "#E8EDF3"
ORANGE = "#DD6B20"
LAY = dict(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color=INK,
           font=dict(family="Inter, Segoe UI, sans-serif"))
VC = {"Hotels": ACCENT, "F&B / QSR": ORANGE, "Luxury / Retail": PURPLE, "Travel / Mobility": GREEN}
SEG_C = {"Enter — whitespace": ACCENT, "Expand — grow served": GREEN,
         "Defend — retain": PURPLE, "Watch — low signal": MUTED}

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.5rem; max-width: 1560px;}
      [data-testid="stMetric"] {
        background: linear-gradient(145deg, rgba(49,130,206,0.12), rgba(26,54,93,0.30));
        border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 12px 16px 8px;
      }
      [data-testid="stMetricValue"] {font-size: 1.5rem; font-weight: 600;}
      [data-testid="stMetricLabel"] {opacity: 0.75;}
      .stTabs [data-baseweb="tab-list"] {gap: 2px; flex-wrap: wrap;}
      .hero {background: linear-gradient(135deg, rgba(49,130,206,0.16), rgba(128,90,218,0.08));
             border:1px solid rgba(49,130,206,0.3); border-radius:12px; padding:14px 20px; margin-bottom:6px;}
      .hero h1 {margin:0; font-weight:700; letter-spacing:-0.5px;}
      .kpi-group {font-size:0.72rem; letter-spacing:.08em; text-transform:uppercase; opacity:.6; margin:4px 0 2px;}
      .sowhat {border-left:3px solid #3182CE; background:rgba(49,130,206,0.10); border-radius:8px;
               padding:8px 14px; margin:2px 0 10px 0;}
      .sowhat b {color:#90CDF4;}
      h1,h2,h3 {letter-spacing:-0.3px;}
    </style>
    """,
    unsafe_allow_html=True,
)

# One formatting rule set for KPIs, tables, captions and 'so what' lines (analytics owns it).
eur, intc, pct = A.fmt_eur, A.fmt_int, A.fmt_pct

CACHE_TTL = 600
VERDICTS = ["GOOD", "BAD", "PURSUING", "WON", "LOST"]
OP_ACTIONS = ["CONFIRM", "REJECT", "REPLACE"]
REL_LABELS = ["COMPANY_OWNED", "FRANCHISED", "MASTER_FRANCHISEE", "SUB_FRANCHISEE", "JOINT_VENTURE", "LICENSEE"]
REL_C = {"HIGH_AUTHORITY": GREEN, "CORROBORATED": TEAL, "CONFLICTED": PURPLE, "SINGLE_SOURCE": AMBER,
         "LOW_SOURCE_REVIEW": RED}
BAND_C = {"HIGH": GREEN, "MEDIUM": AMBER, "LOW": RED}
PLAY_C = {"DIRECT_TO_BRAND": ACCENT, "OPERATOR_PLAY": PURPLE, "DIRECT_AND_OPERATOR": TEAL, "UNKNOWN": MUTED}
# Gold eval labels: bundled next to the app (so it ships to Streamlit-in-Snowflake),
# falling back to the version-controlled copy in the Python package for a local run.
GOLD_CSV = Path(__file__).resolve().parent / "gold_labels.csv"
if not GOLD_CSV.exists():
    GOLD_CSV = Path(__file__).resolve().parents[2] / "src" / "footprint" / "eval" / "gold_labels.csv"

# PAdES digital signature needs pyhanko, which is NOT in the Snowflake Anaconda channel. Detect it
# once so the deployed (Streamlit-in-Snowflake) app offers only protection modes it can honour; the
# local app keeps full signing. (sign_pdf itself also degrades to an unsigned PDF if this is wrong.)
try:
    import pyhanko  # noqa: F401
    import pyhanko_certvalidator  # noqa: F401

    _PYHANKO_OK = True
except Exception:
    _PYHANKO_OK = False


# Europe country geometry bundled next to app.py. SiS blocks CDN map tiles/topojson (CSP), so maps
# must carry their geometry INLINE. Filtered to Europe to keep the payload small.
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


def titlecountry(s: pd.Series) -> pd.Series:
    return s.astype(str).str.title().str.replace("Uk", "United Kingdom", regex=False)


def deck_choropleth(vmap: dict, *, base_rgb=(49, 130, 206), label="value",
                    fmt=lambda v: f"{v:,.0f}", lat=54.0, lon=10.0, zoom=2.9):
    """High-contrast Europe choropleth (SiS-safe pydeck GeoJsonLayer).

    Colours each country by the QUANTILE rank of its value (not value/max), so one dominant
    country can't wash the rest to one faint shade; low→light, high→saturated base_rgb.
    Countries absent from vmap render as distinct no-data grey. vmap keys are title-cased names.
    """
    gj = load_geojson()
    if gj is None:
        return None
    vals = sorted(float(v) for v in vmap.values() if v is not None and not pd.isna(v))
    n = len(vals)

    def _q(v):
        if n <= 1:
            return 1.0
        import bisect
        return bisect.bisect_right(vals, float(v)) / n

    feats = []
    for f in gj["features"]:
        nm = (f.get("properties") or {}).get("name")
        v = vmap.get(nm)
        if v is None or pd.isna(v):
            fill, tip = [128, 134, 142, 22], f"{nm}: no data in view"
        else:
            inten = 0.22 + 0.78 * _q(v)
            r = int(255 - (255 - base_rgb[0]) * inten)
            g = int(255 - (255 - base_rgb[1]) * inten)
            b = int(255 - (255 - base_rgb[2]) * inten)
            fill, tip = [r, g, b, 225], f"{nm}: {fmt(v)} {label}"
        feats.append({"type": "Feature", "geometry": f["geometry"],
                      "properties": {"name": nm, "fill": fill, "tip": tip}})
    layer = pdk.Layer("GeoJsonLayer", data={"type": "FeatureCollection", "features": feats},
                      stroked=True, filled=True, get_fill_color="properties.fill",
                      get_line_color="[255, 255, 255, 60]", line_width_min_pixels=0.5,
                      pickable=True, auto_highlight=True)
    return pdk.Deck(layers=[layer], map_style=None,
                    initial_view_state=pdk.ViewState(latitude=lat, longitude=lon, zoom=zoom, pitch=0),
                    tooltip={"html": "<b>{tip}</b>",
                             "style": {"backgroundColor": "#1A202C", "color": "#E8EDF3", "fontSize": "12px"}})


# Read-only coloured tags (st.dataframe MultiselectColumn); colours follow the option order.
TAGS = {"band": (A.CONFIDENCE_BANDS, [GREEN, AMBER, RED]),
        "status": (A.EVIDENCE_STATUS, [TEAL, ACCENT, PURPLE]),
        "verify": (A.VERIFY_STATES, [ORANGE, GREEN, MUTED]),
        "health": (A.HEALTH_STATES, [GREEN, AMBER, RED])}


def _s(v) -> str:
    """Scalar -> clean display string ('' for NULL / NaN / None)."""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() in ("none", "nan") else s


def c_eur(label: str, **kw):
    return st.column_config.NumberColumn(label, format="€%.0f", **kw)


def c_int(label: str, **kw):
    return st.column_config.NumberColumn(label, format="%.0f", **kw)


def c_pct(label: str, **kw):
    return st.column_config.NumberColumn(label, format="%.0f%%", **kw)


def c_tag(label: str, kind: str, help: str | None = None):
    opts, colors = TAGS[kind]
    return st.column_config.MultiselectColumn(label, options=opts, color=colors, help=help)


# ── error isolation: one failing query / computation never blanks the app ─────────────
ISSUES: dict[str, str] = {}     # artifact -> error text for this run (loads + derivations)
ART: dict[str, object] = {}     # artifact -> value, read by need()
NAMES = {"sow": "MART_BRAND_SOW", "nba": "MART_NEXT_BEST_ACTION", "cov": "MART_COMMERCIAL_COVERAGE",
         "gap": "MART_GAP_CELL", "ops": "MART_OPERATOR_OPPORTUNITIES", "opmap": "OPERATOR_MAP",
         "meta": "freshness metadata", "gapx": "gap cells", "board": "lead board", "tgt": "priority targets",
         "terr": "territory matrix", "bands": "sizing bands", "split": "reliability split",
         "health": "data health", "xb_ops": "cross-brand operators", "roadmap": "coverage roadmap"}


class NoData(Exception):
    """A panel's input is empty — rendered as a 'no data' note, not an error."""


class Unavailable(Exception):
    """A panel's input failed upstream — rendered as an inline warning."""


def _msg(exc: BaseException) -> str:
    return str(exc).replace("$", "\\$")[:600]


@contextmanager
def panel(title: str):
    """Isolate a panel: an empty input becomes a 'no data' note and any failure an inline warning
    (prefixed 'Panel unavailable' so tests can find it). st.stop()/st.rerun() are BaseExceptions and
    pass through untouched."""
    try:
        yield
    except NoData as exc:
        st.info(f"**{title}** — no data: {_msg(exc)}.", icon=":material/info:")
    except Unavailable as exc:
        st.warning(f"**Panel unavailable — {title}.** {_msg(exc)}", icon=":material/warning:")
    except Exception as exc:  # noqa: BLE001 — isolation is the point
        st.warning(f"**Panel unavailable — {title}.** {type(exc).__name__}: {_msg(exc)}", icon=":material/warning:")


def need(*keys: str) -> None:
    """Gate a panel on its inputs: failed upstream -> Unavailable; empty / missing -> NoData."""
    for k in keys:
        if k in ISSUES:
            raise Unavailable(ISSUES[k])
        v = ART.get(k)
        if v is None or (isinstance(v, pd.DataFrame) and v.empty):
            raise NoData(f"{NAMES.get(k, k)} returned no rows")


def derive(key: str, fn, fallback=None, deps: tuple = ()):
    """Compute an analytics artifact in isolation; skipped (root cause recorded) when an input failed."""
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
    except Exception:  # noqa: BLE001 — a KPI shows '—' rather than failing the header
        return None


def show_table(df: pd.DataFrame | None, name: str, *, cols: list[str] | None = None, config: dict | None = None,
               tags: tuple = (), rows: int | None = None, height: int | None = None, label: str | None = None,
               fname: str | None = None, empty: str = "nothing to show for the current data") -> None:
    """Every table: a 'no data' note when empty, coloured evidence tags, and a CSV export of the full frame."""
    if df is None or len(df) == 0:
        st.info(f"No data — {empty}.", icon=":material/info:")
        return
    view = (df[[c for c in cols if c in df.columns]] if cols else df).copy()
    if rows:
        view = view.head(rows)
    for c in tags:
        if c in view.columns:
            view[c] = view[c].map(lambda v: [str(v)] if isinstance(v, str) and v else [])
    st.dataframe(view, width="stretch", hide_index=True, column_config=config or {},
                 **({"height": height} if height else {}))
    st.download_button(label or f":material/download: Export {name.replace('_', ' ')}",
                       df.to_csv(index=False).encode("utf-8"), fname or f"command_{name}.csv", "text/csv",
                       key=f"dl_{name}", on_click="ignore")


def so_what(fn) -> None:
    """One plain-language implication at the top of a tab (isolated like any panel)."""
    with panel("So what"):
        text = fn()
        if text:
            st.markdown(f"<div class='sowhat'><b>So what —</b> {html.escape(text, quote=False)}</div>",
                        unsafe_allow_html=True)


# ── data access ────────────────────────────────────────────────────────────────────
@st.cache_data(ttl=CACHE_TTL, show_spinner="Loading command center…")
def q(sql: str) -> pd.DataFrame:
    # Cached at this layer (ttl) so a refreshed mart shows up on the next load.
    return _sf_query(sql)


# Build times are INFORMATION_SCHEMA LAST_ALTERED (09 rebuilds the marts with CREATE OR REPLACE);
# evidence / research freshness come from their own timestamps; SYSDATE() stamps the fetch (UTC).
META_SQL = f"""
    SELECT 'mart' AS KIND, table_name AS OBJECT, row_count AS ROW_COUNT,
           CONVERT_TIMEZONE('UTC', last_altered)::TIMESTAMP_NTZ AS TS_UTC
    FROM {PRES_DB}.INFORMATION_SCHEMA.TABLES
    WHERE table_schema = '{PRES_SCHEMA}'
      AND table_name IN ('MART_BRAND_SOW', 'MART_NEXT_BEST_ACTION', 'MART_COMMERCIAL_COVERAGE',
                         'MART_GAP_CELL', 'MART_OPERATOR_OPPORTUNITIES')
    UNION ALL
    SELECT 'evidence', 'FACT_EXTERNAL_EVIDENCE', COUNT(*), MAX(extracted_at) FROM {CORE}.FACT_EXTERNAL_EVIDENCE
    UNION ALL
    SELECT 'research', 'RESEARCH_RUNS', COUNT(*), MAX(ended_at) FROM {CORE}.RESEARCH_RUNS
    UNION ALL
    SELECT 'dimension', 'DIM_BRAND', COUNT(*), NULL FROM {CORE}.DIM_BRAND
    UNION ALL
    SELECT 'dimension', 'DIM_COUNTRY', COUNT(*), NULL FROM {CORE}.DIM_COUNTRY
    UNION ALL
    SELECT 'fetched', 'QUERY', NULL, SYSDATE()
"""

SOURCES = {
    "sow": f"SELECT * FROM {PRES}.MART_BRAND_SOW",
    "nba": f"SELECT * FROM {PRES}.MART_NEXT_BEST_ACTION",
    "cov": f"SELECT * FROM {PRES}.MART_COMMERCIAL_COVERAGE",
    "gap": f"SELECT * FROM {PRES}.MART_GAP_CELL",
    "ops": f"SELECT * FROM {PRES}.MART_OPERATOR_OPPORTUNITIES",
    "opmap": f"SELECT * FROM {CORE}.OPERATOR_MAP",
    "meta": META_SQL,
}
MARTS = ("sow", "nba", "cov", "gap", "ops")


def load() -> None:
    """Each source loads on its own (q() caches successes only, so a failed load retries next run):
    one failing query degrades just the panels that need it."""
    for key, sql in SOURCES.items():
        try:
            ART[key] = q(sql)
        except Exception as exc:  # noqa: BLE001
            ART[key] = pd.DataFrame()
            ISSUES[key] = f"{NAMES[key]} query failed — {type(exc).__name__}: {exc}"


def refresh_data() -> None:
    """Drop every cached read (q() and the bench/gold loaders) before the rerun reloads, so a
    just-written verdict or review is visible without restarting the app."""
    st.cache_data.clear()


@st.cache_data(ttl=CACHE_TTL)
def load_bench() -> dict | None:
    """Live option15-vs-new comparison; None (explicit 'unavailable' state) if it cannot be read."""
    try:
        r = q(f"""
            WITH o AS (SELECT UPPER(TRIM(brand)) b, UPPER(TRIM(country)) c,
                              MAX(adjudicated_store_count) oe
                       FROM {OPT15} WHERE adjudicated_store_count>0 GROUP BY 1,2),
                 n AS (SELECT brand b, country c, external_sites ne
                       FROM {CORE}.INT_EXTERNAL_FOOTPRINT WHERE external_sites > 0)
            SELECT o.b BRAND, o.c COUNTRY, o.oe OPT15, n.ne NEW
            FROM o JOIN n ON o.b=n.b AND o.c=n.c""")
        e = q(f"SELECT COUNT_IF(source_winner='PLANET_ESTIMATE') ECHO, COUNT(*) N FROM {OPT15}")
    except Exception:
        return None
    if r.empty:
        return None
    hi, lo = r[["OPT15", "NEW"]].max(axis=1), r[["OPT15", "NEW"]].min(axis=1)
    worst = r.assign(RATIO=hi / lo).sort_values("RATIO", ascending=False).head(2)
    n_all = int(e["N"].iloc[0]) if len(e) else 0
    return {"both": int(len(r)), "median_pct": float(100 * ((r["NEW"] - r["OPT15"]).abs() / hi).median()),
            "echo_pct": (100.0 * int(e["ECHO"].iloc[0]) / n_all) if n_all else 0.0,
            "worst": "; ".join(f"{w.BRAND.title()} {w.COUNTRY.title()} {intc(w.OPT15)} vs our {intc(w.NEW)}"
                               for w in worst.itertuples())}


@st.cache_data(ttl=CACHE_TTL)
def load_gold() -> tuple[pd.DataFrame | None, str]:
    """Gold labels: GOLD_EVAL_LABELS (14) if built, else the seed CSV the eval harness also reads."""
    try:
        g = q(f"SELECT brand, country, external_units FROM {CORE}.GOLD_EVAL_LABELS")
        if len(g):
            return g, "GOLD_EVAL_LABELS"
    except Exception:
        pass
    if GOLD_CSV.exists():
        g = pd.read_csv(GOLD_CSV)
        g.columns = [c.upper() for c in g.columns]
        return g, "seed gold_labels.csv"
    return None, "unavailable"


def load_feedback() -> pd.DataFrame | None:
    """Deliberately uncached (plain cursor, no st.cache_data) so a new verdict shows on the next rerun."""
    try:
        return fetch_uncached(f"SELECT brand, verdict, ae_owner, note, created_at FROM {CORE}.AE_FEEDBACK "
                              "ORDER BY created_at DESC LIMIT 50")
    except Exception:
        return None


def write_feedback(brand: str, verdict: str, ae_owner: str, note: str, nba_ref: str) -> None:
    """Separate, uncached write path with BOUND parameters — never string-formatted SQL, never q()."""
    if verdict not in VERDICTS:
        raise ValueError(f"verdict must be one of {VERDICTS}")
    # qmark placeholders bound by the connection layer; never string-formatted.
    execute_write(
        f"INSERT INTO {CORE}.AE_FEEDBACK (brand, country, nba_ref, ae_owner, verdict, note) "
        "VALUES (?, NULL, ?, ?, ?, ?)",
        (brand, nba_ref[:500], (ae_owner or "").strip() or None, verdict, (note or "").strip() or None),
    )
    refresh_data()  # clear the cached reads so the verdict is visible without a restart


def write_operator_review(brand: str, country: str, candidate: str, action: str,
                          replacement: str, relationship: str, parent: str,
                          reviewer: str, note: str) -> None:
    """R2 Internal-Planet-Knowledge write path — append-only, BOUND params, never string-formatted SQL.
    CONFIRM keeps the candidate; REPLACE swaps in the reviewer's operator; REJECT drops the candidate.
    SP_OP_RECONCILE re-reads OPERATOR_REVIEW on the next refresh and republishes as VERIFIED_INTERNAL."""
    if action not in OP_ACTIONS:
        raise ValueError(f"action must be one of {OP_ACTIONS}")
    execute_write(
        f"INSERT INTO {CORE}.OPERATOR_REVIEW "
        "(brand, country, candidate, action, replacement, relationship, parent_group, reviewer, note) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (brand, country, (candidate or "").strip() or None, action,
         (replacement or "").strip() or None, (relationship or "").strip() or None,
         (parent or "").strip() or None, (reviewer or "").strip() or None,
         (note or "").strip() or None),
    )
    refresh_data()


def load_operator_reviews() -> pd.DataFrame | None:
    """Uncached read of the latest review actions so a new one shows on the next rerun."""
    try:
        return fetch_uncached(f"SELECT brand, country, candidate, action, replacement, relationship, "
                              f"reviewer, note, created_at FROM {CORE}.OPERATOR_REVIEW "
                              "ORDER BY created_at DESC LIMIT 50")
    except Exception:
        return None


load()
sow, nba, cov, gap, ops, opmap, meta = (ART[k] for k in SOURCES)
bench = _safe(load_bench)
gold, gold_src = _safe(load_gold) or (None, "unavailable")
opi = _safe(lambda: q(f"SELECT * FROM {PRES}.MART_OPERATOR_INTEL"))
op_trust = A.operator_trust(opi) if (opi is not None and len(opi)) else {}
# advanced marketing network / geo / playbook sources (08_playbook views)
net_canon = _safe(lambda: q(f"SELECT * FROM {PRES}.V_OPERATOR_NETWORK_CANON"))
flow = _safe(lambda: q(f"SELECT * FROM {PRES}.V_WARMINTRO_FLOW"))
pb = _safe(lambda: q(f"SELECT * FROM {PRES}.V_TARGET_PLAYBOOK"))
cpri = _safe(lambda: q(f"SELECT * FROM {PRES}.V_CELL_PRIORITY"))
nr = _safe(lambda: q(f"SELECT * FROM {PRES}.V_EXTERNAL_NEEDS_REVIEW ORDER BY priority_rank"))
bp = _safe(lambda: q(f"SELECT * FROM {PRES}.V_BRAND_PRIORITY"))
ocand = _safe(lambda: q(f"SELECT * FROM {PRES}.V_OPERATOR_CANDIDATES"))

# ── global filters (sidebar) — applied BEFORE every derivation so all 9 tabs respect them ──
_all_brands = sorted(sow["BRAND"].dropna().astype(str).unique().tolist()) if sow is not None and "BRAND" in sow.columns else []
_all_countries = sorted(gap["COUNTRY"].dropna().astype(str).unique().tolist()) if gap is not None and "COUNTRY" in gap.columns else []
_all_verticals = sorted(gap["VERTICAL"].dropna().astype(str).unique().tolist()) if gap is not None and "VERTICAL" in gap.columns else []
_OPVAL_STATES = ["GOLD", "VERIFIED_INTERNAL", "CORROBORATED_CLEAN", "NEEDS_REVIEW", "NO_EXTERNAL"]
# Accounts worth footprint analysis: a researched external footprint OR we already serve them.
_footprint_brands = set()
if gap is not None and "EXTERNAL_SITES" in gap.columns:
    _footprint_brands |= set(gap.loc[gap["EXTERNAL_SITES"].notna(), "BRAND"].dropna().astype(str))
if sow is not None and "SERVED_STORES" in sow.columns:
    _footprint_brands |= set(sow.loc[pd.to_numeric(sow["SERVED_STORES"], errors="coerce").fillna(0) > 0,
                                     "BRAND"].dropna().astype(str))

with st.sidebar:
    st.subheader("Scope")
    _sc = st.columns(3)
    _sc[0].metric("Brands", f"{len(_all_brands):,}")
    _sc[1].metric("Markets", f"{len(_all_countries):,}")
    _sc[2].metric("Cells", f"{(len(gap) if gap is not None else 0):,}")
    st.divider()
    st.subheader("Filters")
    st.caption("Leave a filter empty to include everything.")
    f_brands = st.multiselect("Brands", _all_brands, default=[], placeholder="All brands")
    f_countries = st.multiselect("Markets", _all_countries, default=[], placeholder="All markets")
    f_verticals = st.multiselect("Vertical", _all_verticals, default=[], placeholder="All verticals")
    f_rel = st.multiselect("External reliability", A.REL_TIERS, default=[], placeholder="All tiers")
    f_opval = st.multiselect("Operator validation", _OPVAL_STATES, default=[], placeholder="All states")
    f_actionable = st.toggle("Actionable cells only (whitespace + partial)", value=False)
    f_footprint = st.toggle(
        "Footprint accounts only", value=False,
        help="Show only accounts with a researched external footprint or that Planet already serves "
             f"({len(_footprint_brands)} of {len(_all_brands)}); hides single-site / service accounts "
             "(a parking garage, a city) that have no external footprint to size. Nothing is deleted — just hidden.")
    st.divider()
    st.subheader("Served basis")
    served_basis = st.radio(
        "Drives the KPIs, maps and single-metric views",
        ["All sources (multisource)", "Single source (3C)"],
        help="All sources = distinct store addresses across every CCL acquiring source (our footprint truth). "
             "Single source (3C) = distinct 3C UIDs at the last completed month, mirroring the commercial "
             "headline count. Tables show both side by side; this toggle only re-bases the single-metric views.",
        key="served_basis")
    st.divider()


def flt_brand(df):
    """Brand-grain frames: filter by brand + vertical (the dimensions a brand rollup carries)."""
    if df is None:
        return df
    d = df
    if f_brands and "BRAND" in d.columns:
        d = d[d["BRAND"].isin(f_brands)]
    if f_footprint and "BRAND" in d.columns:
        d = d[d["BRAND"].astype(str).isin(_footprint_brands)]
    if f_verticals and "VERTICAL" in d.columns:
        d = d[d["VERTICAL"].isin(f_verticals)]
    return d


def flt_cell(df):
    """Cell-grain frames: full brand + market + vertical + reliability + operator-validation + actionable."""
    if df is None:
        return df
    d = df
    if f_brands and "BRAND" in d.columns:
        d = d[d["BRAND"].isin(f_brands)]
    if f_footprint and "BRAND" in d.columns:
        d = d[d["BRAND"].astype(str).isin(_footprint_brands)]
    if f_countries and "COUNTRY" in d.columns:
        d = d[d["COUNTRY"].isin(f_countries)]
    if f_verticals and "VERTICAL" in d.columns:
        d = d[d["VERTICAL"].isin(f_verticals)]
    if f_rel and "EXTERNAL_RELIABILITY" in d.columns:
        d = d[d["EXTERNAL_RELIABILITY"].isin(f_rel)]
    if f_opval:
        for _vc in ("OPERATOR_VALIDATION_STATE", "VALIDATION_STATE"):
            if _vc in d.columns:
                d = d[d[_vc].isin(f_opval)]
                break
    if f_actionable and "COVERAGE_STATE" in d.columns:
        d = d[d["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])]
    return d


if f_brands or f_countries or f_verticals or f_rel or f_opval or f_actionable or f_footprint:
    sow, bp, cov, nba = flt_brand(sow), flt_brand(bp), flt_brand(cov), flt_brand(nba)
    gap, cpri, ocand, opi = flt_cell(gap), flt_cell(cpri), flt_cell(ocand), flt_cell(opi)
    op_trust = A.operator_trust(opi) if (opi is not None and len(opi)) else {}

# ── analytics (each artifact isolated; a failure is recorded, shown in its panels + data health) ──
gapx = derive("gapx", lambda: A.evidence_flags(gap), pd.DataFrame(), ("gap",))
board = derive("board", lambda: A.brand_flags(A.attractiveness(A.segment_brands(A.add_composite(
    A.brand_master(sow, nba))))), pd.DataFrame(), ("sow", "nba"))
bands = derive("bands", lambda: A.sizing_bands(gap), pd.DataFrame(), ("gap",))
split = derive("split", lambda: A.trusted_value_split(gap), {}, ("gap",))
split_legacy = derive("split_legacy", lambda: A.trusted_value_split(gap, "LEGACY_TIER")
                      if "LEGACY_TIER" in gap.columns else None, None, ("gap",))
conf_sizing = derive("conf_sizing", lambda: A.confidence_sizing(gap), pd.DataFrame(), ("gap",))
conf_totals = derive("conf_totals", lambda: A.confidence_band_totals(gap), pd.DataFrame(), ("gap",))
plays = derive("plays", lambda: A.play_split(nba), pd.DataFrame(), ("nba",))
fb_sum = derive("fb_sum", lambda: A.feedback_summary(nba),
                {"available": False, "with_feedback": 0, "moved": 0, "verdicts": {}}, ("nba",))
evalm = derive("evalm", lambda: A.score_vs_gold(gold, gap) if gold is not None and len(gold) else None,
               None, ("gap",))
roadmap = derive("roadmap", lambda: A.coverage_roadmap(gap), pd.DataFrame(), ("gap",))
ae_gaps = derive("ae_gaps", lambda: cov[cov["COVERAGE_STATE"] == "OWNERSHIP_GAP"].copy()
                 if "COVERAGE_STATE" in cov else cov.iloc[0:0], pd.DataFrame(), ("cov",))
xb_ops = derive("xb_ops", lambda: (ops[ops["IS_CROSS_BRAND_OPERATOR"] == True]  # noqa: E712
                                   if "IS_CROSS_BRAND_OPERATOR" in ops else ops)
                .sort_values(["BRANDS_SERVED", "TOTAL_SITES"], ascending=False), pd.DataFrame(), ("ops",))
tgt = derive("tgt", lambda: A.priority_targets(gapx, nba), pd.DataFrame(), ("gapx",))
terr = derive("terr", lambda: A.territory_matrix(gapx), None, ("gapx",))
fresh = derive("fresh", lambda: A.freshness(None if "meta" in ISSUES else meta, None if "gap" in ISSUES else gap))
health = derive("health", lambda: A.data_health(
    gapx, nba, sow, fresh=None if "meta" in ISSUES else fresh,
    loaded={NAMES[k]: len(ART[k]) for k in MARTS if k not in ISSUES},
    load_issues={NAMES[k]: v for k, v in ISSUES.items() if k in MARTS or k == "opmap"}))
hm = (health or {}).get("metrics", {})

# Served-basis toggle: active served/gap columns for the KPIs + single-metric views; tables show both.
_SINGLE = str(served_basis).startswith("Single")


def abcol(df, single_name, multi_name):
    """Active column for the chosen served basis, with a safe multisource fallback."""
    return single_name if (_SINGLE and df is not None and single_name in df.columns) else multi_name


SERVED_COL = abcol(sow, "SERVED_SINGLESOURCE", "SERVED_STORES")
GAPSITES_COL = abcol(gap, "GAP_SITES_SINGLESOURCE", "GAP_SITES")
GAPVAL_COL = abcol(sow, "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE", "GAP_VALUE_ILLUSTRATIVE_EUR")
_bt = "3C" if _SINGLE else "all-src"
kpis = {
    "rev": _safe(lambda: float(sow["REV_TTM_EUR"].sum())), "served": _safe(lambda: int(sow[SERVED_COL].sum())),
    "ext": _safe(lambda: int(sow["EXTERNAL_SITES"].sum())),
    "gap": _safe(lambda: int(gap[gap[GAPSITES_COL] > 0][GAPSITES_COL].sum())),
    "gapval": _safe(lambda: float(sow[GAPVAL_COL].sum())),
    "brands": _safe(lambda: int(sow["BRAND"].nunique()) or None),
    "markets": _safe(lambda: int(gap["COUNTRY"].nunique()) or None),
}

# ── header ───────────────────────────────────────────────────────────────────
_fp = (gap.loc[gap["EXTERNAL_SITES"].notna(), "BRAND"].nunique()
       if (gap is not None and "EXTERNAL_SITES" in gap.columns and len(gap)) else 0)
scope = (f"{kpis['brands']} enterprise brands · {kpis['markets']} Western-European markets · {len(gap):,} brand × country cells"
         f" · {_fp} with a researched external footprint (rest are single-site / service accounts)"
         if kpis["brands"] and kpis["markets"] else "enterprise brands × Western-European markets")
st.markdown(
    "<div class='hero'><h1>Planet Footprint Command Center</h1>"
    f"<div style='opacity:.9;margin-top:4px;font-size:1.05rem'><b>{scope}</b></div>"
    "<div style='opacity:.7;margin-top:2px'>Commercial activation intelligence · measured internal footprint "
    "+ citation-gated, authority-tiered external evidence (SerpApi)</div></div>",
    unsafe_allow_html=True,
)

fl, fr = st.columns([6, 1], vertical_alignment="center")
with fl:
    with panel("Data freshness"):
        st.caption(":material/schedule: " + A.freshness_stamp(fresh, CACHE_TTL // 60))
fr.button(":material/refresh: Refresh data", on_click=refresh_data, width="stretch",
          help="Clear the 10-minute query cache and reload every mart from Snowflake (e.g. after SP_FI_REFRESH).")
failed = [NAMES[k] for k in SOURCES if k in ISSUES]
if failed:
    st.warning(f"**{len(failed)} data source(s) failed to load** ({', '.join(failed)}). Affected panels show an "
               "inline warning; everything else is live. Details: Coverage & reliability → Data health.",
               icon=":material/warning:")

st.markdown("<div class='kpi-group'>Commercial</div>", unsafe_allow_html=True)
k = st.columns(5)
k[0].metric("TTM book revenue", eur(kpis["rev"]))
k[1].metric(f"Served stores ({_bt})", intc(kpis["served"]), help=f"Basis: {served_basis}.")
k[2].metric("External market", intc(kpis["ext"]))
k[3].metric(f"Gap sites ({_bt})", intc(kpis["gap"]))
k[4].metric(f"Illustrative gap value ({_bt})", eur(kpis["gapval"]))
st.caption(f":material/info: Served basis: **{served_basis}** — drives these commercial KPIs, the maps and "
           "single-metric views; decision tables show the all-sources and 3C single-source columns side by side.")
st.markdown("<div class='kpi-group'>Evidence & reliability</div>", unsafe_allow_html=True)
k = st.columns(5)
k[0].metric("Gap value trusted", pct(split.get("trusted_pct")),
            help="High-authority or strictly corroborated (≥2 independent domains agreeing). "
                 "CONFLICTED and low-source cells count as review.")
k[1].metric("Actionable leads", intc(split.get("actionable_cells")))
k[2].metric("Conflicted cells", intc(hm.get("conflicted_cells")),
            f"{eur(split.get('conflicted'))} actionable" if split else None, delta_color="off", delta_arrow="off",
            help="≥2 independent sources disagree. The authority winner is published but routed to review.")
k[3].metric("Needs verification", f"{intc(hm.get('verify_actionable_cells'))}/{intc(hm.get('actionable_cells'))}"
            if hm else "—", f"{eur(hm.get('verify_actionable_eur'))} of actionable" if hm else None,
            delta_color="off", delta_arrow="off",
            help="Actionable cells that are CONFLICTED, LOW confidence, citation-check abstained or low-authority. "
                 "Flagged, never dropped.")
k[4].metric("Warm-intro brands", f"{int(board['WARM_INTRO'].sum())}/{len(board)}"
            if "WARM_INTRO" in board.columns else "—")

tabs = st.tabs([
    ":material/speed: Command center",
    ":material/scatter_plot: Segmentation",
    ":material/handshake: Targeting & warm-intro",
    ":material/straighten: Opportunity sizing",
    ":material/verified: Coverage & reliability",
    ":material/verified_user: Operator intelligence",
    ":material/draw: Report studio",
    ":material/table_view: Priority matrix",
    ":material/rate_review: Operator review",
    ":material/table_chart: Analyst workbench",
])

# ═══ 1 · COMMAND CENTER ═════════════════════════════════════════════════════════
with tabs[0]:
    so_what(lambda: A.so_what_board(board))
    with panel("Prioritised lead board"):
        need("board")
        st.subheader("Prioritised lead board — opportunity composite")
        st.caption("Transparent 0–100 blend: gap value 40% · internal-coverage reliability 20% · unserved headroom "
                   "15% · warm-intro 15% · multi-market reach 10%. A glass-box priority, not a trained probability. "
                   "Evidence confidence (source authority + independent corroboration), conflicted cells and the "
                   "'needs verification' check are shown up front, not blended.")
        lb = board.copy()
        # golden external operator intelligence: dominant relationship per brand
        if pb is not None and len(pb) and "DOMINANT_RELATIONSHIP" in pb.columns:
            lb = lb.merge(pb[["BRAND", "DOMINANT_RELATIONSHIP"]].drop_duplicates("BRAND"), on="BRAND", how="left")
        if "DOMINANT_RELATIONSHIP" not in lb.columns:
            lb["DOMINANT_RELATIONSHIP"] = None
        show_table(lb, "lead_board", height=430, label=":material/download: Export lead board",
                   fname="command_lead_board.csv", tags=("EVIDENCE_CONFIDENCE_BAND", "VERIFY_STATE"),
                   cols=["RANK", "BRAND", "VERTICAL", "SEGMENT", "COMPOSITE_SCORE", "GAP_VALUE_ILLUSTRATIVE_EUR",
                         "EVIDENCE_CONFIDENCE_BAND", "CONFLICTED_CELLS", "VERIFY_STATE", "VERIFY_REASON",
                         "PENETRATION_PCT", "RELIABILITY_TIER", "DOMINANT_RELATIONSHIP", "PLAY_TYPE",
                         "TOP_CROSS_BRAND_OPERATOR", "FEEDBACK_VERDICT", "RECOMMENDED_ACTION"],
                   config={
                       "RANK": st.column_config.NumberColumn("#", format="%d"), "BRAND": "Brand",
                       "VERTICAL": "Vertical", "SEGMENT": "Segment",
                       "COMPOSITE_SCORE": st.column_config.ProgressColumn("Composite", format="%.0f", min_value=0,
                                                                          max_value=100),
                       "GAP_VALUE_ILLUSTRATIVE_EUR": c_eur("Gap value"),
                       "EVIDENCE_CONFIDENCE_BAND": c_tag("Evidence", "band",
                                                         "Gap-€-weighted confidence of the brand's sized cells "
                                                         "(HIGH ≥ 0.75, MEDIUM ≥ 0.50)."),
                       "CONFLICTED_CELLS": c_int("Conflicted", help="Cells where ≥2 independent sources disagree."),
                       "VERIFY_STATE": c_tag("Check", "verify", "NEEDS VERIFICATION = LOW evidence confidence or "
                                                                "any CONFLICTED cell; NO EVIDENCE = nothing sized."),
                       "VERIFY_REASON": "Why", "PENETRATION_PCT": c_pct("Pen %"),
                       "RELIABILITY_TIER": "Internal reliability",
                       "DOMINANT_RELATIONSHIP": "Rel. (golden)", "PLAY_TYPE": "Play",
                       "TOP_CROSS_BRAND_OPERATOR": "Warm intro via", "FEEDBACK_VERDICT": "AE verdict",
                       "RECOMMENDED_ACTION": "Recommended action",
                   })

    with panel("Brand priority — the board (with #1 market, golden relationship & next-best action)"):
        if bp is None or not len(bp):
            st.info("No data — V_BRAND_PRIORITY unavailable (run sql/operator_intel/08_playbook.sql).",
                    icon=":material/info:")
        else:
            d = bp.sort_values("PRIORITY_RANK")
            show_table(d, "brand_priority", rows=200, height=560,
                       label=":material/download: Export brand priority", fname="command_brand_priority.csv",
                       cols=["PRIORITY_RANK", "BRAND", "TOP_MARKET", "REV_TTM_EUR", "SERVED_STORES",
                             "EXTERNAL_SITES", "GAP_SITES", "PENETRATION_PCT_CAPPED", "REV_PER_STORE_EUR",
                             "GAP_VALUE_EUR", "DOMINANT_RELATIONSHIP", "STATUS", "COMMERCIAL_APPROACH"],
                       config={
                           "PRIORITY_RANK": st.column_config.NumberColumn("Priority", format="%d"),
                           "BRAND": "Brand", "TOP_MARKET": "Mkt", "REV_TTM_EUR": c_eur("Rev TTM"),
                           "SERVED_STORES": c_int("Serv*"), "EXTERNAL_SITES": c_int("Ext*"),
                           "GAP_SITES": c_int("Gap*"), "PENETRATION_PCT_CAPPED": c_pct("Pen*"),
                           "REV_PER_STORE_EUR": c_eur("€/store"), "GAP_VALUE_EUR": c_eur("Opp.*"),
                           "DOMINANT_RELATIONSHIP": "Rel. (golden)", "STATUS": "Status",
                           "COMMERCIAL_APPROACH": st.column_config.TextColumn("Recommended commercial action",
                                                                              width="large")})
            st.caption("Serv*/Ext*/Gap*/Pen*/€store/Opp* are for the #1 market (Mkt), not brand-wide. €/store = rate "
                       "used to value a new store there (realized where we serve it, else brand median; basis in Why). "
                       "Brand-wide total + a low–high band are in the Why panel. Pen* capped at 100. "
                       "Source: V_BRAND_PRIORITY.")
            with st.expander("Why this priority & next-best action — explainability", expanded=False):
                pick = st.selectbox("Brand", d["BRAND"].astype(str).tolist(), key="cmd_bp_why",
                                    format_func=lambda s: str(s).title())
                r = d[d["BRAND"].astype(str) == pick].iloc[0]
                st.info(str(r.get("PRIORITY_REASON") or ""))
                st.markdown(
                    f"**Play:** {r.get('PLAY_TYPE_GOLDEN')} · **Relationship (golden):** "
                    f"{r.get('DOMINANT_RELATIONSHIP')} · **ICP fit:** {int(r.get('ICP_SCORE') or 0)}/100 "
                    f"({r.get('ICP_BAND') or ''})  \n"
                    f"**Top market:** {str(r.get('TOP_MARKET') or '—').title()} · **Reach out to:** "
                    f"{r.get('RECOMMENDED_OPERATOR') or '—'} ({r.get('OUTREACH_TYPE') or '—'}) · "
                    f"**Evidence:** {r.get('EVIDENCE_CONFIDENCE_BAND') or '—'}")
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
                st.success(str(r.get("COMMERCIAL_APPROACH") or ""))

    with panel("Priority — brand × market (composite · re-rankable)"):
        st.subheader("Priority — brand × market (the commercial market-priority ranking)")
        st.caption("Transparent 0–100 blend per brand × market: gap value 40% · unserved sites 20% · "
                   "operator readiness 25% · toehold (expand where we already serve) 15%. Re-rank by the "
                   "composite or any single basis. Markets with no external market size are excluded and never "
                   "ranked here — they live in the Coverage roadmap research backlog. Source: V_CELL_PRIORITY.")
        if cpri is None or not len(cpri):
            st.info("No data — V_CELL_PRIORITY is unavailable (run sql/operator_intel/07_unified_views.sql).",
                    icon=":material/info:")
        else:
            cbasis = st.radio("Rank by", ["Composite", "Gap value (€)", "Unserved sites",
                                          "Operator readiness", "Toehold (expand where we serve)"],
                              horizontal=True, key="cmd_cpri_basis")
            ccol = {"Composite": "COMPOSITE_PRIORITY", "Gap value (€)": "C_GAP_VALUE",
                    "Unserved sites": "C_UNSERVED", "Operator readiness": "C_OPERATOR",
                    "Toehold (expand where we serve)": "C_TOEHOLD"}[cbasis]
            csized = cpri[cpri["SIZED"] == True].sort_values(ccol, ascending=False)  # noqa: E712
            show_table(csized, "cell_priority", rows=100, height=430,
                       cols=["BRAND", "COUNTRY", "COMPOSITE_PRIORITY", "C_GAP_VALUE", "C_UNSERVED",
                             "C_OPERATOR", "C_TOEHOLD", "GAP_VALUE_EUR", "GAP_SITES", "PENETRATION_PCT",
                             "COVERAGE_STATE", "OPERATOR_NAME", "OPERATOR_VALIDATION_STATE"],
                       config={"BRAND": "Brand", "COUNTRY": "Market",
                               "COMPOSITE_PRIORITY": st.column_config.ProgressColumn("Composite", format="%.0f",
                                                                                     min_value=0, max_value=100),
                               "C_GAP_VALUE": st.column_config.NumberColumn("Gap-val", format="%.2f"),
                               "C_UNSERVED": st.column_config.NumberColumn("Unserved", format="%.2f"),
                               "C_OPERATOR": st.column_config.NumberColumn("Operator", format="%.2f"),
                               "C_TOEHOLD": st.column_config.NumberColumn("Toehold", format="%.2f"),
                               "GAP_VALUE_EUR": c_eur("Gap €"), "GAP_SITES": c_int("Gap sites"),
                               "PENETRATION_PCT": c_pct("Pen %"), "COVERAGE_STATE": "State",
                               "OPERATOR_NAME": "Operator (this market)",
                               "OPERATOR_VALIDATION_STATE": "Validation"})
            st.caption(f"Top 25 of {int((cpri['SIZED'] == True).sum())} sized cells; "
                       f"{int((cpri['SIZED'] != True).sum())} unsized cells excluded "
                       "(they appear in the Coverage roadmap research backlog, not here).")

    with st.expander(":material/rate_review: AE feedback on a lead — re-ranks the board on the next refresh",
                     expanded=False):
        with panel("AE feedback"):
            need("board")
            if fb_sum["available"]:
                st.caption(f"{fb_sum['with_feedback']} brand(s) carry a verdict · {fb_sum['moved']} re-ranked "
                           "(FEEDBACK_RANK vs PRIORITY_RANK; BAD x0.5, LOST x0.3, GOOD x1.1, PURSUING/WON x1.2).")
            with st.form("cmd_ae_feedback", clear_on_submit=True):
                fc = st.columns([2, 1, 2])
                fb_brand = fc[0].selectbox("Brand", board["BRAND"].tolist())
                fb_verdict = fc[1].selectbox("Verdict", VERDICTS)
                fb_owner = fc[2].text_input("AE owner (your name)", max_chars=120)
                fb_note = st.text_area("Note (optional)", max_chars=1000)
                fb_go = st.form_submit_button(":material/send: Submit verdict")
            if fb_go:
                r0 = board.loc[board["BRAND"] == fb_brand].iloc[0]
                ref = f"composite_rank={int(r0['RANK'])} | {r0.get('RECOMMENDED_ACTION') or ''}"  # snapshot at submit
                try:
                    write_feedback(fb_brand, fb_verdict, fb_owner, fb_note, ref)
                    st.success(f"Saved {fb_verdict} for {fb_brand}. It re-ranks the lead board after the next "
                               "reconcile refresh (SP_FI_REFRESH).")
                except Exception as exc:  # a failed write is surfaced, never swallowed
                    st.error(f"Feedback not saved: {exc}")
            st.caption("Append-only row in AE_FEEDBACK (brand-level, country NULL) via a separate uncached cursor "
                       "with bound parameters. Locally it writes as your Snowflake user; the AE name is "
                       "self-declared.")
            fbh = load_feedback()
            if fbh is None:
                st.caption("AE_FEEDBACK is not available yet (build 11_feedback.sql).")
            else:
                show_table(fbh, "ae_feedback_log", height=200, empty="no AE feedback captured yet")

    with panel("Market attractiveness × our presence"):
        need("board")
        st.subheader("Market attractiveness × our presence")
        st.caption("Bubble = illustrative gap value. Top-left = attractive market, low presence → enter/expand.")
        b = board.copy()
        b["_SZ"] = pd.to_numeric(b["GAP_VALUE_ILLUSTRATIVE_EUR"], errors="coerce").fillna(0.0).clip(lower=0)
        fig = px.scatter(b, x="PENETRATION_PCT", y="MARKET_VALUE_PROXY",
                         size="_SZ", color="VERTICAL", color_discrete_map=VC,
                         hover_name="BRAND", size_max=46, log_y=True,
                         labels={"PENETRATION_PCT": "Our presence (penetration %)",
                                 "MARKET_VALUE_PROXY": "Market attractiveness (external sites × rev/store)"})
        med_pen = float(b["PENETRATION_PCT"].median())
        fig.add_vline(x=med_pen, line_dash="dash", line_color="rgba(255,255,255,0.3)")
        fig.update_layout(**LAY, height=470, margin=dict(l=0, r=0, t=10, b=0), legend_title="")
        st.plotly_chart(fig, width="stretch")

# ═══ 2 · SEGMENTATION ═══════════════════════════════════════════════════════════
with tabs[1]:
    so_what(lambda: A.so_what_segments(board))
    with panel("Brand segmentation"):
        need("board")
        st.subheader("Brand segmentation — k-means commercial archetypes")
        st.caption("Clustered on penetration, gap value, revenue/store, market reach and external footprint "
                   "(z-scored, scipy k-means). Four archetypes drive the play per brand.")
        cl, cr = st.columns([3, 2])
        with cl:
            bsc = board.copy()
            bsc["_SZ"] = pd.to_numeric(bsc["REV_PER_STORE_EUR"], errors="coerce").fillna(0.0).clip(lower=0)
            fig = px.scatter(bsc, x="PENETRATION_PCT", y="GAP_VALUE_ILLUSTRATIVE_EUR", color="SEGMENT",
                             color_discrete_map=SEG_C, hover_name="BRAND", size="_SZ", size_max=34,
                             labels={"PENETRATION_PCT": "Penetration %", "GAP_VALUE_ILLUSTRATIVE_EUR": "Gap value (€)"})
            fig.update_layout(**LAY, height=460, margin=dict(l=0, r=0, t=10, b=0), legend_title="",
                              yaxis_tickprefix="€", yaxis_tickformat="~s")
            st.plotly_chart(fig, width="stretch")
        with cr:
            summ = (board.groupby("SEGMENT")
                    .agg(brands=("BRAND", "nunique"), avg_pen=("PENETRATION_PCT", "mean"),
                         gap_value=("GAP_VALUE_ILLUSTRATIVE_EUR", "sum")).reset_index()
                    .sort_values("gap_value", ascending=False))
            show_table(summ, "segment_summary",
                       config={"SEGMENT": "Archetype", "brands": "Brands", "avg_pen": c_pct("Avg pen %"),
                               "gap_value": c_eur("Gap value")})
            st.markdown(
                "- **Enter — whitespace**: high value, low presence → land via operator warm-intro.\n"
                "- **Expand — grow served**: strong value where we already serve → widen within-brand.\n"
                "- **Defend — retain**: well-penetrated → protect and upsell.\n"
                "- **Watch — low signal**: small or low-confidence → corroborate before spend."
            )
        show_table(board, "segmentation", tags=("EVIDENCE_CONFIDENCE_BAND",),
                   cols=["BRAND", "SEGMENT", "COMPOSITE_SCORE", "PENETRATION_PCT", "EXTERNAL_SITES", "GAP_SITES",
                         "GAP_VALUE_ILLUSTRATIVE_EUR", "EVIDENCE_CONFIDENCE_BAND", "RELIABILITY_TIER"],
                   config={
                       "COMPOSITE_SCORE": st.column_config.NumberColumn("Composite", format="%.0f"),
                       "PENETRATION_PCT": c_pct("Pen %"), "EXTERNAL_SITES": c_int("External"),
                       "GAP_SITES": c_int("Gap"), "GAP_VALUE_ILLUSTRATIVE_EUR": c_eur("Gap value"),
                       "EVIDENCE_CONFIDENCE_BAND": c_tag("Evidence", "band"), "RELIABILITY_TIER": "Reliability",
                   })

# ═══ 3 · TARGETING & WARM-INTRO ═════════════════════════════════════════════════
with tabs[2]:
    so_what(lambda: A.so_what_targets(tgt, split))

    with panel("Priority playbook — ICP-ranked targets (fit · products · approach)"):
        if pb is None or not len(pb):
            raise NoData("V_TARGET_PLAYBOOK unavailable")
        cards = A.playbook_cards(pb, top=25)
        show_table(cards, "priority_playbook", rows=25,
                   label=":material/download: Export playbook", fname="command_priority_playbook.csv",
                   cols=["BRAND", "VERTICAL", "ICP_SCORE", "ICP_BAND", "RECOMMENDED_OPERATOR", "OUTREACH_TYPE",
                         "DOMINANT_RELATIONSHIP", "GAP_VALUE_EUR", "PRIMARY_PRODUCTS", "WARM_INTRO_PATH"],
                   config={"ICP_SCORE": c_int("ICP /100"), "GAP_VALUE_EUR": c_eur("Gap value"),
                           "RECOMMENDED_OPERATOR": "Reach out to", "OUTREACH_TYPE": "Route",
                           "DOMINANT_RELATIONSHIP": "Operating model", "PRIMARY_PRODUCTS": "Primary products",
                           "WARM_INTRO_PATH": "Warm-intro path"})
        st.caption("ICP = transparent weighted fit (vertical .25 · opportunity .25 · whitespace .15 · "
                   "warm-intro .15 · evidence .10 · enterprise .10). Eligible products map to the brand's business "
                   "type. Source: V_TARGET_PLAYBOOK.")

    with panel("Target playbook — how to approach · what to offer · who introduces"):
        if pb is None or not len(pb):
            raise NoData("V_TARGET_PLAYBOOK unavailable")
        d = pb.sort_values("ICP_SCORE", ascending=False)
        names = d["BRAND"].astype(str).tolist()
        pick = st.selectbox("Target brand", names, index=0, key="cmd_pb_pick",
                            format_func=lambda s: str(s).title())
        row = d[d["BRAND"].astype(str) == pick].iloc[0]
        cc = st.columns([2, 3])
        with cc[0]:
            comp = A.icp_components(row)
            fig = go.Figure(go.Scatterpolar(r=comp["VALUE"], theta=comp["AXIS"], fill="toself",
                line_color=ACCENT, fillcolor="rgba(49,130,206,0.30)", hovertemplate="%{theta}: %{r}<extra></extra>"))
            fig.update_layout(**LAY, height=360, title=f"ICP {int(row['ICP_SCORE'])} / 100 · {row['ICP_BAND']}",
                polar=dict(bgcolor="rgba(0,0,0,0)",
                           radialaxis=dict(range=[0, 100], showline=False, gridcolor="rgba(255,255,255,0.15)"),
                           angularaxis=dict(gridcolor="rgba(255,255,255,0.15)")))
            st.plotly_chart(fig, width="stretch")
        with cc[1]:
            st.markdown(f"#### {str(pick).title()}")
            st.caption(f"{row.get('VERTICAL')} · {row.get('DOMINANT_RELATIONSHIP') or 'operator not yet verified'} "
                       f"· gap {A.fmt_eur(row.get('GAP_VALUE_EUR'))}")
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
                    f"{_s(row.get('WARM_BRANDS'))} · {A.fmt_int(row.get('WARM_SITES'))} sites across "
                    f"{A.fmt_int(row.get('WARM_COUNTRY_COUNT'))} markets.")
                if dop:
                    st.markdown(
                        f"- **Direct alternative:** {dop}{dparent} — {drel}, "
                        f"~{A.fmt_int(row.get('DIRECT_SITES'))} sites · evidence {dval}.")
            else:
                st.markdown(
                    f"- **{dop or rec}**{dparent} — {drel}, ~{A.fmt_int(row.get('DIRECT_SITES'))} sites · evidence {dval}.")
            _url = _s(row.get("DIRECT_SOURCE_URL"))
            if _url.startswith("http"):
                st.markdown(f"[Evidence source]({_url})")
            st.markdown("---")
            st.markdown(f"**How to approach.** {row.get('COMMERCIAL_APPROACH')}")
            st.markdown(f"**Eligible products** (by business type). {row.get('ELIGIBLE_PRODUCTS')}")
            st.markdown(f"**Warm-intro path.** {row.get('WARM_INTRO_PATH')}")
            if row.get("RECOMMENDED_ACTION"):
                st.info("Next best action: " + str(row.get("RECOMMENDED_ACTION")), icon=":material/bolt:")

    with panel("Priority targets"):
        need("gapx", "tgt")
        st.subheader("Priority targets — brand × market")
        st.caption("Actionable cells (whitespace / partial with a real gap), ranked by illustrative value. Status, "
                   "confidence and the 'needs verification' check are read from the reconcile mart; source domain, "
                   "as-of year and link give the audit trail. Warm intro = the NBA's operator for the brand.")
        show_table(tgt, "priority_targets", rows=40, height=360, label=":material/download: Export priority targets",
                   fname="command_priority_targets.csv", tags=("EVIDENCE_STATUS", "CONFIDENCE_BAND", "VERIFY_STATE"),
                   cols=["BRAND", "COUNTRY", "GAP_SITES", "GAP_VALUE_ILLUSTRATIVE_EUR", "PENETRATION_PCT",
                         "EVIDENCE_STATUS", "CONFIDENCE_BAND", "VERIFY_STATE", "VERIFY_REASON",
                         "EXTERNAL_RELIABILITY", "SOURCE_TIER", "WARM_INTRO_VIA", "SOURCE_DOMAIN", "AS_OF_YEAR",
                         "SOURCE_URL"],
                   config={
                       "BRAND": "Brand", "COUNTRY": "Market", "GAP_SITES": c_int("Gap"),
                       "GAP_VALUE_ILLUSTRATIVE_EUR": c_eur("Gap value"), "PENETRATION_PCT": c_pct("Pen %"),
                       "EVIDENCE_STATUS": c_tag("Status", "status", "CORROBORATED = ≥2 independent domains agree; "
                                                                    "CONFLICTED = they disagree; REPORTED = one "
                                                                    "independent source (incl. official filings)."),
                       "CONFIDENCE_BAND": c_tag("Confidence", "band"),
                       "VERIFY_STATE": c_tag("Check", "verify", "NEEDS VERIFICATION = CONFLICTED, LOW confidence, "
                                                                "citation check abstained or low-authority source."),
                       "VERIFY_REASON": "Why", "EXTERNAL_RELIABILITY": "Reliability", "SOURCE_TIER": "Tier",
                       "WARM_INTRO_VIA": "Warm intro via", "SOURCE_DOMAIN": "Source", "AS_OF_YEAR": "As of",
                       "SOURCE_URL": st.column_config.LinkColumn("Link", display_text="open"),
                   })

    with panel("Territory heatmap"):
        need("gapx", "terr")
        st.subheader("Territory heatmap — actionable gap € by brand × market")
        st.caption("Darker = more illustrative gap €. Blank = no admissible external count yet (unknown, not 'no "
                   "gap'); 0 = sized, no gap. Orange rings = actionable cells that need verification before outreach.")
        z = terr["z"]
        fig = go.Figure(go.Heatmap(z=z.to_numpy(), x=list(z.columns), y=list(z.index),
                                   text=terr["text"].to_numpy(), hovertemplate="%{text}<extra></extra>",
                                   colorscale="Blues", colorbar=dict(title="€", thickness=10, tickformat="~s")))
        vy, vx = np.nonzero(terr["verify"].to_numpy())
        if len(vy):
            fig.add_trace(go.Scatter(x=[z.columns[i] for i in vx], y=[z.index[i] for i in vy], mode="markers",
                                     name="needs verification", hoverinfo="skip",
                                     marker=dict(symbol="circle-open", size=11, color=ORANGE, line=dict(width=2))))
        fig.update_layout(**LAY, height=max(420, 22 * len(z) + 140), margin=dict(l=0, r=0, t=26, b=0),
                          yaxis=dict(autorange="reversed"), xaxis=dict(tickangle=-40, side="top"),
                          legend=dict(orientation="h", y=-0.02, x=0))
        st.plotly_chart(fig, width="stretch")

    cl, cr = st.columns([3, 2])
    with cl:
        with panel("Operator warm-intro network"):
            need("ops", "opmap")
            st.subheader("Operator warm-intro network")
            st.caption("One operator we already serve → several of our brands. Left nodes = operators, "
                       "right nodes = brands; thicker reach = higher-leverage single introduction.")
            g = A.operator_graph(ops, opmap, top=10)
            edges, nodes = g["edges"], g["nodes"]
            if nodes.empty:
                raise NoData("no cross-brand operators in MART_OPERATOR_OPPORTUNITIES")
            fig = go.Figure()
            for _, e in edges.iterrows():
                fig.add_trace(go.Scatter(x=[e["x0"], e["x1"]], y=[e["y0"], e["y1"]], mode="lines",
                                         line=dict(color="rgba(49,130,206,0.35)", width=1.2),
                                         hoverinfo="skip", showlegend=False))
            for kind, col in [("operator", AMBER), ("brand", ACCENT)]:
                nd = nodes[nodes["kind"] == kind]
                fig.add_trace(go.Scatter(
                    x=nd["x"], y=nd["y"], mode="markers+text", text=nd["id"],
                    textposition="middle left" if kind == "operator" else "middle right",
                    textfont=dict(size=9, color=INK),
                    marker=dict(size=14, color=col, line=dict(color="white", width=1)),
                    hovertext=nd["id"], hoverinfo="text", showlegend=False))
            fig.update_layout(**LAY, height=430, margin=dict(l=0, r=0, t=10, b=0),
                              xaxis=dict(visible=False, range=[-0.35, 1.35]), yaxis=dict(visible=False))
            st.plotly_chart(fig, width="stretch")
    with cr:
        with panel("AE ownership gaps"):
            if "ae_gaps" in ISSUES:
                raise Unavailable(ISSUES["ae_gaps"])
            st.subheader("AE ownership gaps")
            if len(ae_gaps):
                st.warning(f"{len(ae_gaps)} brands have opportunity but no assigned AE — assign before activation.")
                show_table(ae_gaps, "ae_ownership_gaps", cols=["BRAND", "VERTICAL", "SERVED_STORES", "REV_TTM_EUR"],
                           config={"REV_TTM_EUR": c_eur("TTM revenue"), "SERVED_STORES": c_int("Served")})
            else:
                st.success("No ownership gaps — every opportunity brand has an AE owner.")
        with panel("Top warm-intro operators"):
            need("xb_ops")
            st.markdown("**Top warm-intro operators**")
            show_table(xb_ops, "warm_intro_operators", rows=8, cols=["OPERATOR", "BRANDS_SERVED", "TOTAL_SITES"],
                       config={"OPERATOR": "Operator", "BRANDS_SERVED": "Brands", "TOTAL_SITES": c_int("Sites")})

    with panel("Owned vs franchised"):
        if "plays" in ISSUES:
            raise Unavailable(ISSUES["plays"])
        st.subheader("Owned vs franchised — direct-to-brand vs operator play")
        if plays.empty:
            st.info("PLAY_TYPE / operating-model columns are not in MART_NEXT_BEST_ACTION yet — run the integrated "
                    "build (python -m footprint_intel build) to materialise the upgraded reconcile marts.")
        else:
            need("board")
            known = int(plays.loc[plays["PLAY_TYPE"] != "UNKNOWN", "BRANDS"].sum())
            st.caption(f"Operating model known for {known}/{int(plays['BRANDS'].sum())} brands — OWNED → sell direct "
                       "to brand HQ; FRANCHISED → work franchisees/operators; MIXED → both. UNKNOWN = no "
                       "operating-model evidence yet (not assumed owned); the research lane fills it over time.")
            pl, pr = st.columns([2, 3])
            with pl:
                fig = px.bar(plays, x="PLAY_TYPE", y="GAP_EUR", color="PLAY_TYPE", color_discrete_map=PLAY_C,
                             text="BRANDS", category_orders={"PLAY_TYPE": A.PLAY_TYPES})
                fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=6, b=0),
                                  xaxis_title="", yaxis_title="Gap value (€)", yaxis_tickprefix="€",
                                  yaxis_tickformat="~s")
                st.plotly_chart(fig, width="stretch")
                st.caption("Bar label = brands.")
            with pr:
                show_table(board.sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False), "operating_model_plays",
                           height=300, cols=["BRAND", "PLAY_TYPE", "OPERATING_MODEL", "TOP_PARENT_GROUP",
                                             "PARENT_GROUP_BRAND_COUNT", "TOP_CROSS_BRAND_OPERATOR",
                                             "GAP_VALUE_ILLUSTRATIVE_EUR"],
                           config={"PLAY_TYPE": "Play", "OPERATING_MODEL": "Model",
                                   "TOP_PARENT_GROUP": "Parent group (warm intro)",
                                   "PARENT_GROUP_BRAND_COUNT": c_int("Group brands"),
                                   "TOP_CROSS_BRAND_OPERATOR": "Top operator",
                                   "GAP_VALUE_ILLUSTRATIVE_EUR": c_eur("Gap value")})
            st.caption("Parent group = Salesforce ultimate-parent rollup of the operators we serve (the brand's own "
                       "group excluded) — one relationship that spans several of our brands. It reflects Planet's "
                       "account hierarchy, not legal ownership.")

# ═══ 4 · OPPORTUNITY SIZING ═════════════════════════════════════════════════════
with tabs[3]:
    so_what(lambda: A.so_what_sizing(conf_totals, conf_sizing, bands))
    with panel("Opportunity sizing range"):
        need("bands")
        st.subheader("Confidence-banded opportunity sizing")
        st.caption("Low / base / high illustrative gap value from the external evidence range — the honest "
                   "uncertainty around each brand's number.")
        bb = bands.head(15).iloc[::-1]
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=bb["GAP_BASE_EUR"], y=bb["BRAND"], mode="markers", marker=dict(color=ACCENT, size=9),
            error_x=dict(type="data", symmetric=False,
                         array=(bb["GAP_HIGH_EUR"] - bb["GAP_BASE_EUR"]).clip(lower=0),
                         arrayminus=(bb["GAP_BASE_EUR"] - bb["GAP_LOW_EUR"]).clip(lower=0),
                         color="rgba(144,205,244,0.8)", thickness=4, width=0),
            name="gap value"))
        fig.update_layout(**LAY, height=470, margin=dict(l=0, r=0, t=10, b=0), xaxis_tickprefix="€",
                          xaxis_tickformat="~s", xaxis_title="Illustrative gap value (€, low–base–high)",
                          yaxis_title="")
        st.plotly_chart(fig, width="stretch")
        st.download_button(":material/download: Export sizing bands", bands.to_csv(index=False).encode("utf-8"),
                           "command_sizing_bands.csv", "text/csv", key="dl_sizing_bands", on_click="ignore")

    cl, cr = st.columns(2)
    with cl:
        with panel("Gap value by vertical"):
            need("sow")
            st.markdown("##### Gap value by vertical")
            vv = (sow.groupby("VERTICAL")["GAP_VALUE_ILLUSTRATIVE_EUR"].sum().reset_index()
                  .sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False))
            fig = px.bar(vv, x="GAP_VALUE_ILLUSTRATIVE_EUR", y="VERTICAL", orientation="h", color="VERTICAL",
                         color_discrete_map=VC)
            fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=6, b=0),
                              yaxis=dict(autorange="reversed"), xaxis_title="", yaxis_title="",
                              xaxis_tickprefix="€", xaxis_tickformat="~s")
            st.plotly_chart(fig, width="stretch")
    with cr:
        with panel("Gap value by market"):
            need("gap")
            st.markdown("##### Gap value by market (top 12)")
            cc = (gap.groupby("COUNTRY")["GAP_VALUE_ILLUSTRATIVE_EUR"].sum().reset_index()
                  .sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False).head(12))
            fig = px.bar(cc, x="GAP_VALUE_ILLUSTRATIVE_EUR", y="COUNTRY", orientation="h",
                         color="GAP_VALUE_ILLUSTRATIVE_EUR", color_continuous_scale="Blues")
            fig.update_layout(**LAY, height=300, coloraxis_showscale=False, margin=dict(l=0, r=0, t=6, b=0),
                              yaxis=dict(autorange="reversed"), xaxis_title="", yaxis_title="",
                              xaxis_tickprefix="€", xaxis_tickformat="~s")
            st.plotly_chart(fig, width="stretch")

    with panel("Confidence-banded sizing"):
        if "conf_sizing" in ISSUES or "conf_totals" in ISSUES:
            raise Unavailable(ISSUES.get("conf_sizing") or ISSUES["conf_totals"])
        st.subheader("Confidence-banded sizing — how much of the gap rests on strong evidence")
        if conf_sizing.empty:
            st.info("confidence_score / confidence_band are not in MART_GAP_CELL yet — run the integrated build to "
                    "materialise the upgraded reconcile marts.")
        else:
            cb = st.columns(4)
            tot_c = float(conf_totals["GAP_EUR"].sum())
            for i, band in enumerate(A.CONFIDENCE_BANDS):
                row = conf_totals.loc[conf_totals["CONFIDENCE_BAND"] == band].iloc[0]
                cb[i].metric(f"{band.title()}-confidence gap", eur(row["GAP_EUR"]),
                             f"{row['SHARE_PCT']:.0f}% · {int(row['CELLS'])} cells", delta_color="off",
                             delta_arrow="off")
            cw = float(conf_sizing["CONF_WEIGHTED_EUR"].sum())
            cb[3].metric("Confidence-weighted gap", eur(cw), f"{pct(A.share_of(cw, tot_c))} of actionable",
                         delta_color="off", delta_arrow="off",
                         help="Σ gap € × confidence_score — a transparent haircut, not a probability.")
            top = conf_sizing.head(15).iloc[::-1]
            fig = go.Figure()
            for band, col in [("HIGH", BAND_C["HIGH"]), ("MEDIUM", BAND_C["MEDIUM"]), ("LOW", BAND_C["LOW"])]:
                fig.add_trace(go.Bar(y=top["BRAND"], x=top[f"GAP_{band}_CONF_EUR"], orientation="h",
                                     name=f"{band.title()} confidence", marker_color=col))
            fig.add_trace(go.Scatter(y=top["BRAND"], x=top["CONF_WEIGHTED_EUR"], mode="markers",
                                     name="confidence-weighted", marker=dict(symbol="diamond", size=9, color=INK)))
            fig.update_layout(**LAY, barmode="stack", height=470, margin=dict(l=0, r=0, t=10, b=0),
                              xaxis_title="Actionable illustrative gap value (€) by evidence confidence",
                              yaxis_title="", xaxis_tickprefix="€", xaxis_tickformat="~s",
                              legend=dict(orientation="h", y=1.04, x=0))
            st.plotly_chart(fig, width="stretch")
            st.caption("confidence_score (0–1, heuristic, uncalibrated) = 0.55 × source authority + 0.45 × "
                       "independent corroboration agreement, ×0.75 when n8n's citation check abstained. Bands: HIGH "
                       "≥ 0.75, MEDIUM ≥ 0.50, LOW below. Served-vs-external is deliberately not an input.")
            st.download_button(":material/download: Export confidence-banded sizing",
                               conf_sizing.to_csv(index=False).encode("utf-8"), "command_confidence_sizing.csv",
                               "text/csv", key="dl_confidence_sizing", on_click="ignore")

# ═══ 5 · COVERAGE & RELIABILITY ═════════════════════════════════════════════════
with tabs[4]:
    so_what(lambda: A.so_what_reliability(split, health))
    with panel("Data health"):
        need("health")
        st.subheader("Data health — can today's board be trusted?")
        f0 = fresh or {}
        hc = st.columns(5)
        hc[0].metric("Marts built", f"{A.fmt_age(f0.get('mart_age_h'))} ago" if f0.get("mart_age_h") is not None
                     else "—", f0["marts_built_at"].strftime("%d %b %H:%M UTC") if f0.get("marts_built_at") is not None
                     else None, delta_color="off", delta_arrow="off",
                     help="Latest INFORMATION_SCHEMA LAST_ALTERED of the five marts. 'Refresh data' reloads them.")
        hc[1].metric("Corroboration coverage", pct(hm.get("corroboration_pct"), 1),
                     f"{hm.get('corroborated_cells', 0)}/{hm.get('sized_cells', 0)} sized cells", delta_color="off",
                     delta_arrow="off",
                     help=f"Sized cells whose value ≥2 independent domains agree on (CORROBORATED). "
                          f"{hm.get('independent_cells', 0)} cells have ≥2 independent sources at all; with "
                          f"high-authority filings {pct(hm.get('trusted_cells_pct'))} of sized cells are trusted.")
        hc[2].metric("Conflicted cells", intc(hm.get("conflicted_cells")),
                     f"{hm.get('conflicted_actionable_cells', 0)} actionable", delta_color="off", delta_arrow="off")
        hc[3].metric("Low confidence", intc(hm.get("low_conf_cells")), f"{pct(hm.get('low_conf_pct'))} of sized",
                     delta_color="off", delta_arrow="off")
        hc[4].metric("Health checks", f"{hm.get('n_pass', 0)}/{hm.get('n_checks', 0)} pass",
                     f"{hm.get('n_fail', 0)} fail · {hm.get('n_warn', 0)} warn", delta_color="off", delta_arrow="off")
        st.caption(f"Needs verification: {intc(hm.get('verify_cells'))} sized cells "
                   f"({intc(hm.get('verify_actionable_cells'))} actionable, {eur(hm.get('verify_actionable_eur'))}) — "
                   "CONFLICTED, LOW confidence, citation check abstained or low-authority source. "
                   f"{intc(hm.get('abstained_cells'))} cells carry n8n's abstain flag. Flags never drop a value; "
                   "they route it to review.")
        show_table(health["checks"], "data_health_checks", tags=("STATUS",),
                   cols=["CHECK", "STATUS", "VALUE", "EXPECTED", "DETAIL"],
                   config={"CHECK": "Check", "STATUS": c_tag("Status", "health", "FAIL = a data contract is "
                                                                                "broken; WARN = informational."),
                           "VALUE": "Value", "EXPECTED": "Expected", "DETAIL": "Detail"})
        with st.expander(":material/schedule: Freshness & row counts by object"):
            show_table(f0.get("objects"), "data_freshness", empty="freshness metadata unavailable",
                       config={"KIND": "Kind", "OBJECT": "Object", "ROW_COUNT": c_int("Rows"),
                               "TS_UTC": st.column_config.DatetimeColumn("Built / latest (UTC)",
                                                                        format="YYYY-MM-DD HH:mm")})

    with panel("Reliability of the opportunity"):
        need("split")
        st.subheader("Reliability of the opportunity")
        c = st.columns(4)
        c[0].metric("Gap value trusted", eur(split["trusted"]), f"{pct(split['trusted_pct'])} of actionable")
        c[1].metric("Single-source", eur(split["single"]))
        c[2].metric("Conflicted", eur(split["conflicted"]), f"{split['conflicted_cells']} cells", delta_color="off",
                    delta_arrow="off",
                    help="≥2 independent sources disagree — the authority winner is published but needs adjudication.")
        c[3].metric("Flagged low-source", eur(split["low_source"]))
        if split_legacy is not None:
            st.caption(f"Strict corroboration (distinct domains agreeing) vs the legacy 2+-URL rule: trusted "
                       f"{eur(split['trusted'])} ({pct(split['trusted_pct'])}) vs {eur(split_legacy['trusted'])} "
                       f"({pct(split_legacy['trusted_pct'])}) of the same {eur(split['total'])} actionable total — "
                       "the difference moved to single-source / conflicted, nothing was dropped.")

        cl, cr = st.columns(2)
        with cl:
            st.markdown("##### Actionable € by evidence reliability")
            rl = pd.DataFrame({"tier": ["Trusted", "Single-source", "Conflicted", "Low-source review"],
                               "val": [split["trusted"], split["single"], split["conflicted"], split["low_source"]]})
            fig = px.pie(rl, names="tier", values="val", hole=0.6, color="tier",
                         color_discrete_map={"Trusted": GREEN, "Single-source": AMBER, "Conflicted": PURPLE,
                                             "Low-source review": RED})
            fig.update_traces(textinfo="label+percent")
            fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=6, b=0))
            st.plotly_chart(fig, width="stretch")
        with cr:
            st.markdown("##### Reliability tiers (cells)")
            tc = gap.dropna(subset=["EXTERNAL_RELIABILITY"]).groupby("EXTERNAL_RELIABILITY").size().reset_index(name="n")
            fig = px.bar(tc, x="EXTERNAL_RELIABILITY", y="n", color="EXTERNAL_RELIABILITY", color_discrete_map=REL_C,
                         category_orders={"EXTERNAL_RELIABILITY": A.REL_TIERS})
            fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=6, b=0),
                              xaxis_title="", yaxis_title="cells")
            st.plotly_chart(fig, width="stretch")

    with panel("Coverage roadmap"):
        if "roadmap" in ISSUES:
            raise Unavailable(ISSUES["roadmap"])
        st.subheader("Coverage roadmap — research backlog (cells we cannot size yet)")
        st.caption("This is a RESEARCH to-do list, NOT a commercial market priority. These are abstained cells "
                   "with no admissible external count yet; the score ranks what to corroborate next via company "
                   "filings / official registers. It deliberately leans toward high-value brands' unknown markets, "
                   "so a big brand's unsized cells rank high here even though their opportunity is not sized. "
                   "For commercial market priority use the 'Priority — brand × market' composite tab.")
        show_table(roadmap, "coverage_roadmap", empty="no abstained cells left to corroborate",
                   config={"BRAND": "Brand", "COUNTRY": "Unsized market", "VERTICAL": "Vertical",
                           "SERVED_STORES": c_int("Served"), "REV_PER_STORE_EUR": c_eur("Rev/store"),
                           "ESCALATION_SCORE": st.column_config.ProgressColumn("Research priority", format="%.0f",
                                                                               min_value=0, max_value=100)})

    with panel("Data-quality quarantine"):
        st.subheader("Re-research worklist & data-quality quarantine")
        st.caption("Prioritised list fed to the n8n footprint workflow (lives in Snowflake as "
                   "V_EXTERNAL_NEEDS_REVIEW, ordered by priority_rank). Material cells carry real gap value on thin "
                   "evidence — re-running them can move the number. Hygiene cells (quarantined / saturated) are shown "
                   "honestly but carry €0, so re-running them changes no headline figure.")
        if nr is None or not len(nr):
            st.caption("V_EXTERNAL_NEEDS_REVIEW unavailable or empty.")
        else:
            _why_lab = {"A_CONFLICTED": "Sources disagree — re-run to break tie",
                        "B_LOW_CONF": "Low confidence — re-run to firm up",
                        "C_MEDIUM_SINGLE": "Single non-authoritative source",
                        "D_HIGH_SINGLE": "Single authoritative source"}
            _rvlab = {"QUARANTINED_ABOVE_CEILING": "Implausible figure (quarantined, €0)",
                      "QUARANTINED_UNRESOLVED": "Had facts, none publishable (€0)",
                      "LARGE_UNVERIFIED": "Large external-only, unverified (€0)",
                      "UNDERCOUNT_SUSPECT": "Served > external, saturated (€0)"}
            _mat = nr[nr["REVIEW_REASON"] == "THIN_EVIDENCE_MATERIAL"]
            _gap_mat = float(pd.to_numeric(_mat["GAP_EUR"], errors="coerce").fillna(0).sum())
            _qk = st.columns(4)
            _qk[0].metric("Material re-research cells", intc(len(_mat)),
                          help="Carry real gap value but rest on thin evidence. Re-run these first.")
            _qk[1].metric("Gap € at stake", f"€{int(round(_gap_mat)):,}",
                          help="Illustrative gap value sitting on the thin-evidence cells.")
            _qk[2].metric("Sources conflict (do first)", intc(int((_mat["WHY_THIN"] == "A_CONFLICTED").sum())),
                          help="Two or more sources disagree — top priority to break the tie.")
            _qk[3].metric("Hygiene cells (€0)", intc(int((nr["REVIEW_REASON"] != "THIN_EVIDENCE_MATERIAL").sum())),
                          help="Quarantined / saturated. Honest to surface, re-running changes no headline number.")
            _nrx = nr.copy()
            _nrx["REVIEW"] = _nrx.apply(
                lambda r: _why_lab.get(r["WHY_THIN"], r["WHY_THIN"])
                if r["REVIEW_REASON"] == "THIN_EVIDENCE_MATERIAL"
                else _rvlab.get(r["REVIEW_REASON"], r["REVIEW_REASON"]), axis=1)
            show_table(_nrx, "needs_review", height=340,
                       label=":material/download: Export re-research worklist", fname="command_needs_review.csv",
                       cols=["PRIORITY_RANK", "BRAND", "VERTICAL", "COUNTRY", "REVIEW", "GAP_EUR",
                             "FLAGGED_VALUE", "SERVED_STORES", "EXTERNAL_SITES", "TOP_SOURCE_URL"],
                       config={"PRIORITY_RANK": st.column_config.NumberColumn("#", format="%d"),
                               "BRAND": "Brand", "VERTICAL": "Vertical", "COUNTRY": "Market", "REVIEW": "Why flagged",
                               "GAP_EUR": c_eur("Gap € at stake"),
                               "FLAGGED_VALUE": c_int("Flagged figure"), "SERVED_STORES": c_int("We serve"),
                               "EXTERNAL_SITES": c_int("External"),
                               "TOP_SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open")})

# ═══ 6 · OPERATOR INTELLIGENCE (golden external) ════════════════════════════════
with tabs[5]:
    so_what(lambda: A.so_what_operator(op_trust))
    if opi is None or not len(opi):
        st.info("No data — MART_OPERATOR_INTEL is unavailable.", icon=":material/info:")
    else:
        st.subheader("Operator intelligence — who actually runs each brand, per market")
        st.caption("The verified EXTERNAL operator for each brand × market, reconciled from citation-gated evidence and "
                   "matched against Planet's INTERNAL (served) operator. VALIDATION_STATE: GOLD > CORROBORATED_CLEAN > "
                   "NEEDS_REVIEW. Read-only — corrections live in GOLD_OPERATOR_LABELS. Source: MART_OPERATOR_INTEL.")
        t = op_trust
        kk = st.columns(5)
        kk[0].metric("Verified operator cells", intc(t.get("with_operator")))
        kk[1].metric("Trusted", intc(t.get("trusted")), help="GOLD or CORROBORATED_CLEAN validation state")
        kk[2].metric("Agree (MATCH)", intc(t.get("matches")))
        kk[3].metric("Contradictions", intc(t.get("contradictions")),
                     help=f"{intc(t.get('contradictions_hc'))} at high confidence")
        kk[4].metric("Needs review", intc(t.get("needs_review")))

        VALID_C = {"GOLD": "#ECC94B", "CORROBORATED_CLEAN": GREEN, "NEEDS_REVIEW": AMBER, "NO_EXTERNAL": MUTED}
        REL_C = {"COMPANY_OWNED": ACCENT, "MASTER_FRANCHISEE": PURPLE, "FRANCHISED": TEAL,
                 "SUB_FRANCHISEE": TEAL, "JOINT_VENTURE": AMBER, "LICENSEE": ORANGE, "UNKNOWN": MUTED}
        c1, c2 = st.columns(2)
        with c1, panel("Validation mix"):
            mix = A.operator_mix(opi, "VALIDATION_STATE")
            fig = px.pie(mix, names="VALIDATION_STATE", values="CELLS", hole=0.55,
                         color="VALIDATION_STATE", color_discrete_map=VALID_C)
            fig.update_layout(**LAY, height=360, title="Cells by validation state", legend=dict(orientation="h", y=-0.1))
            st.plotly_chart(fig, width="stretch")
        with c2, panel("Relationship model"):
            mix = A.operator_mix(opi, "RELATIONSHIP_TYPE")
            fig = px.bar(mix, x="CELLS", y="RELATIONSHIP_TYPE", orientation="h",
                         color="RELATIONSHIP_TYPE", color_discrete_map=REL_C)
            fig.update_layout(**LAY, height=360, title="How the sites are run (external)", showlegend=False,
                              yaxis=dict(autorange="reversed"))
            st.plotly_chart(fig, width="stretch")

        with panel("Operator audit"):
            st.markdown("##### The operator column — brand × market")
            _optbl = A.operator_table(opi)
            _opn = int(_optbl["EXTERNAL_OPERATOR"].notna().sum()) if (len(_optbl) and "EXTERNAL_OPERATOR" in _optbl.columns) else len(_optbl)
            st.caption(f"One row per brand × market where research found a **verified external operator** ({_opn} cells). "
                       "Accounts with no external operator (single-site, service or owned-direct brands) are not listed "
                       "here — this is operator coverage, not the full universe.")
            show_table(_optbl, "operator_audit", height=430,
                       label=":material/download: Export operator intelligence", fname="command_operator_intel.csv",
                       config={"EXTERNAL_OPERATOR": "External operator", "RELATIONSHIP_TYPE": "Model",
                               "EXTERNAL_PARENT": "Parent group", "INTERNAL_OPERATOR": "Our internal operator",
                               "OPERATOR_CONTRADICTION": "Internal vs external", "VALIDATION_STATE": "Validation",
                               "EXTERNAL_RELIABILITY": "Reliability", "EXTERNAL_CLAIMED_SITES": c_int("Claimed sites"),
                               "HIGH_CONFIDENCE": st.column_config.CheckboxColumn("High-conf"),
                               "SOURCE_URL": st.column_config.LinkColumn("source"), "AS_OF_YEAR": "As of"})

        with panel("Contradiction queue"):
            st.markdown("##### Where our CRM operator looks stale or wrong")
            st.caption("Cells where the verified external operator disagrees with Planet's internal record — a CRM update list.")
            cq = A.operator_table(opi, only="CONTRADICTION")
            if "HIGH_CONFIDENCE" in cq.columns and len(cq):
                cq = cq.sort_values("HIGH_CONFIDENCE", ascending=False)
            show_table(cq, "operator_contradictions", height=400, empty="no contradictions for the current data",
                       label=":material/download: Export contradictions", fname="command_operator_contradictions.csv",
                       cols=["BRAND", "COUNTRY", "EXTERNAL_OPERATOR", "RELATIONSHIP_TYPE", "EXTERNAL_PARENT",
                             "INTERNAL_OPERATOR", "VALIDATION_STATE", "EXTERNAL_RELIABILITY", "HIGH_CONFIDENCE", "SOURCE_URL"],
                       config={"EXTERNAL_OPERATOR": "External operator", "RELATIONSHIP_TYPE": "Model",
                               "EXTERNAL_PARENT": "Parent", "INTERNAL_OPERATOR": "Our internal operator",
                               "VALIDATION_STATE": "Validation", "EXTERNAL_RELIABILITY": "Reliability",
                               "HIGH_CONFIDENCE": st.column_config.CheckboxColumn("High-conf"),
                               "SOURCE_URL": st.column_config.LinkColumn("source")})

        st.divider()
        st.markdown("##### Operator networks & warm-intro routes")
        st.info("**How to read this.** A *warm intro* = an operator group Planet **already works with** that **also "
                "runs a brand we don't yet serve**. Ask that group to introduce us to the gap brand — a warm route, "
                "not a cold call. The table lists those routes (most valuable first); the map shows which markets hold "
                "the most reachable opportunity.", icon=":material/lightbulb:")
        with panel("Warm-intro routes — who can introduce us, to which brand, worth how much"):
            fl = flow.copy() if (flow is not None and len(flow)) else None
            if fl is None or not len(fl):
                raise NoData("V_WARMINTRO_FLOW unavailable")
            if f_brands:
                fl = fl[fl["BRAND"].isin(f_brands)]
            if f_countries:
                fl = fl[fl["DST_COUNTRY"].isin(f_countries)]
            if not len(fl):
                st.info("No warm-intro routes for the current filters.")
            else:
                wc1, wc2 = st.columns([3, 2])
                with wc1:
                    tbl = (fl.groupby(["CANON_GROUP", "BRAND", "DST_COUNTRY"], as_index=False)
                             .agg(GAP_VALUE_EUR=("GAP_VALUE_EUR", "max"),
                                  SERVE_IN=("SRC_COUNTRY", lambda s: ", ".join(sorted(set(titlecountry(s))))),
                                  VALIDATION_STATE=("VALIDATION_STATE", "first")))
                    tbl = tbl.sort_values("GAP_VALUE_EUR", ascending=False).head(60)
                    tbl["BRAND"] = tbl["BRAND"].astype(str).str.title()
                    tbl["DST_COUNTRY"] = titlecountry(tbl["DST_COUNTRY"])
                    show_table(tbl, "warm_intro_routes", height=460,
                               cols=["CANON_GROUP", "BRAND", "DST_COUNTRY", "SERVE_IN", "GAP_VALUE_EUR",
                                     "VALIDATION_STATE"],
                               label=":material/download: Export warm-intro routes",
                               fname="command_warm_intro_routes.csv",
                               config={"CANON_GROUP": "Operator group (we serve)", "BRAND": "Target gap brand",
                                       "DST_COUNTRY": "Target market", "SERVE_IN": "We already serve them in",
                                       "GAP_VALUE_EUR": c_eur("Gap €"), "VALIDATION_STATE": "Validation"})
                with wc2:
                    vmap = (fl.assign(_C=titlecountry(fl["DST_COUNTRY"]))
                              .groupby("_C")["GAP_VALUE_EUR"].sum().to_dict())
                    deck = deck_choropleth(vmap, base_rgb=(237, 137, 54), label="reachable gap €",
                                           fmt=lambda v: f"€{v:,.0f}")
                    if deck is not None:
                        st.pydeck_chart(deck, height=400)
                    st.caption(f"Darker = more gap value reachable via an operator we already serve · "
                               f"{tbl['CANON_GROUP'].nunique()} groups · {len(fl)} routes.")

        with panel("Operator ↔ brand network — force-directed"):
            fg = A.force_graph_layout(net_canon, top=12)
            if not fg or fg["nodes"].empty:
                raise NoData("no cross-brand operator groups")
            nodes, edges = fg["nodes"], fg["edges"]
            esmax = max(1.0, float((edges["sites"] ** 0.5).max())) if len(edges) else 1.0
            nsmax = max(1.0, float((nodes["sites"] ** 0.5).max())) if len(nodes) else 1.0
            fig = go.Figure()
            for e in edges.itertuples():
                fig.add_trace(go.Scatter(x=[e.x0, e.x1], y=[e.y0, e.y1], mode="lines",
                    line=dict(width=0.6 + 3.0 * (e.sites ** 0.5) / esmax,
                              color="rgba(47,133,90,0.6)" if e.served else "rgba(255,255,255,0.12)"),
                    hoverinfo="skip", showlegend=False))
            for kind, color, sym in (("group", PURPLE, "diamond"), ("brand", ACCENT, "circle")):
                nd = nodes[nodes["kind"] == kind]
                if not len(nd):
                    continue
                sizes = 13 + 30 * (A._num(nd, "sites") ** 0.5) / nsmax
                fig.add_trace(go.Scatter(x=nd["x"], y=nd["y"], mode="markers+text", text=nd["id"],
                    textposition="top center", textfont=dict(size=9, color=INK),
                    marker=dict(size=sizes, color=color, symbol=sym, line=dict(width=1, color="rgba(255,255,255,0.4)")),
                    name=kind.title(), customdata=np.stack([nd["degree"], nd["sites"]], axis=-1),
                    hovertemplate="<b>%{text}</b><br>%{customdata[0]} links · %{customdata[1]:.0f} sites<extra></extra>"))
            fig.update_layout(**LAY, height=560, hovermode="closest",
                title="Purple = operator group · Blue = brand · green edge = Planet already serves · size = sites",
                xaxis=dict(visible=False), yaxis=dict(visible=False), legend=dict(orientation="h", y=-0.03))
            st.plotly_chart(fig, width="stretch")

        gc1, gc2 = st.columns(2)
        with gc1, panel("Hierarchy — group → brand → market"):
            sb = A.sunburst_frame(net_canon)
            if sb is None or not len(sb):
                raise NoData("no hierarchy")
            fig = px.sunburst(sb, path=["GROUP", "BRAND_T", "COUNTRY_T"], values="SITES",
                              color="SITES", color_continuous_scale="Teal")
            fig.update_layout(**LAY, height=520, title="Size = served sites (top 15 groups)")
            st.plotly_chart(fig, width="stretch")
        with gc2, panel("Flow — group → brand (served sites)"):
            sk = A.sankey_frame(net_canon)
            if not sk or not sk.get("source"):
                raise NoData("no flow")
            labels, ng = sk["labels"], sk.get("n_groups", 0)
            ncolors = [PURPLE] * ng + [ACCENT] * (len(labels) - ng)
            fig = go.Figure(go.Sankey(node=dict(label=labels, color=ncolors, pad=11, thickness=14,
                    line=dict(width=0.5, color="rgba(255,255,255,0.25)")),
                link=dict(source=sk["source"], target=sk["target"], value=sk["value"], color="rgba(49,151,149,0.28)")))
            fig.update_layout(**LAY, height=520, font_size=10, title="Width = served sites (top 10 groups)")
            st.plotly_chart(fig, width="stretch")

# ═══ 7 · REPORT STUDIO ══════════════════════════════════════════════════════════
with tabs[6]:
    so_what(lambda: "One click packages this board — evidence confidence, conflicted cells and today's data-health "
                    "checks included — into a signed, audit-ready PDF stamped with the data's as-of time.")
    st.subheader("Report studio — advanced signed PDF")
    st.caption("Generate the director-ready briefing: executive scorecard, reliability verdict, strict "
               "corroboration (incl. conflicted), data health & freshness, confidence-band sizing, prioritised "
               "lead board with AE feedback, segmentation, operator plays, AE gaps and coverage roadmap — then "
               "apply a real cryptographic digital signature (PAdES) or AES-256 encryption.")

    c1, c2 = st.columns(2)
    with c1:
        r_to = st.text_input("Report addressed to", placeholder="e.g. Jane Director, VP Commercial")
        r_title_role = st.text_input("Addressee title", placeholder="e.g. VP, Commercial Strategy")
        r_title = st.text_input("Report title", value="Footprint Cross-Sell — Commercial Activation Briefing")
    with c2:
        r_date = st.date_input("Report date", value=dt.date.today())
        signer_name = st.text_input("Signer", value="Planet Data Science & Analytics")
        protection = st.radio("Protection",
                              (["Digital signature (PAdES)"] if _PYHANKO_OK else [])
                              + ["AES-256 password", "None"],
                              horizontal=False)
        r_pw = st.text_input("Encryption password", type="password",
                             disabled=(protection != "AES-256 password"),
                             placeholder="required for AES-256")

    if _PYHANKO_OK:
        st.caption("The digital signature uses a self-signed PoC certificate generated locally — validate in "
                   "Adobe Acrobat. Swap for an organisational / CA / DocuSign certificate in production.")
    else:
        st.caption("PAdES digital signature is available in the local desktop app (pyHanko). In Streamlit-in-"
                   "Snowflake the report is produced unsigned or AES-256 encrypted; the visible signer block "
                   "and SHA-256 fingerprint are still rendered.")

    if st.button(":material/picture_as_pdf: Generate report", type="primary", width="stretch"):
        try:
            import importlib
            import pdf_report
            import signing
            importlib.reload(pdf_report)
            importlib.reload(signing)

            with st.spinner("Rendering the advanced report…"):
                cert = signing.ensure_cert(signer_name.strip() or "Planet Data Science & Analytics")
                pdf_bytes = pdf_report.generate_pdf(
                    board=board, bands=bands, operators=xb_ops, ae_gaps=ae_gaps, roadmap=roadmap,
                    split=split, kpis=kpis, bench=bench, report_title=r_title, report_date=r_date,
                    addressed_to=r_to, addressed_title=r_title_role, signer_block=cert,
                    legacy_split=split_legacy, conf_totals=conf_totals, conf_sizing=conf_sizing,
                    feedback=fb_sum, plays=plays, evalm=evalm,
                    health=health, fresh_stamp=A.freshness_stamp(fresh),
                )
                fname = f"footprint_command_briefing_{r_date.strftime('%Y%m%d')}.pdf"
                note = ""
                if protection == "Digital signature (PAdES)":
                    pdf_bytes, stt = signing.sign_pdf(pdf_bytes, cert,
                                                      reason="Commercial activation briefing",
                                                      name=signer_name)
                    if stt["signed"]:
                        v = signing.verify_pdf(pdf_bytes)
                        note = (f"Digitally signed · {stt['algo']} · {v.get('n_signatures',0)} signature · "
                                f"cert {cert['fingerprint_pretty']}")
                    else:
                        note = stt["note"]
                elif protection == "AES-256 password":
                    if not r_pw:
                        st.error("Enter an encryption password, or choose a different protection.")
                        st.stop()
                    pdf_bytes, stt = signing.encrypt_pdf(pdf_bytes, r_pw)
                    note = f"AES-256 encrypted · {stt['algo']}" if stt["encrypted"] else stt["note"]
                else:
                    note = "Unprotected PDF (visible signature block only)."

            st.success(f"Report generated ({len(pdf_bytes)/1024:.0f} KB). {note}")
            st.download_button(":material/download: Download signed report", pdf_bytes, fname,
                               "application/pdf", width="stretch", on_click="ignore")
            st.caption(f"Signer: {cert['subject']} ({cert['org']}) · cert valid {cert['not_before']} → "
                       f"{cert['not_after']} · SHA-256 {cert['fingerprint_pretty']}")
        except Exception as exc:
            st.error(f"Report generation failed: {type(exc).__name__}: {exc}")

    st.divider()
    st.markdown(
        "**Compliance guardrails baked into the report:** existing-customer expansion only — sales "
        "intelligence, not marketing automation; warm-intro via an operator we already serve, not cold; "
        "hand-off to Salesforce only after PIA + LIA + Privacy Notice; review-flagged items never auto-pushed."
    )

# ═══ 8 · PRIORITY MATRIX — brand × country, dual-filter, re-rankable (NEW) ══════════
with tabs[7]:
    with panel("Brand × country priority matrix"):
        st.subheader("Brand × country priority matrix")
        st.caption(
            "Pick a **brand** to rank its countries, or a **country** to rank its brands — not just the #1. "
            "Re-rank by the composite or any single glass-box component. Unsized cells carry no composite and "
            "sort last. Source: V_CELL_PRIORITY.")
        if cpri is None or not len(cpri):
            st.info("No data — V_CELL_PRIORITY unavailable (run sql/operator_intel/07_unified_views.sql).",
                    icon=":material/info:")
        else:
            cp = cpri.copy()
            BASES = {"Composite priority": "COMPOSITE_PRIORITY", "Gap value (€)": "C_GAP_VALUE",
                     "Unserved sites": "C_UNSERVED", "Operator readiness": "C_OPERATOR",
                     "Toehold": "C_TOEHOLD"}
            mc = st.columns([1.5, 1.2, 1.0])
            mode = mc[0].radio("View", ["By brand → ranked countries", "By country → ranked brands"],
                               key="cmd_mx_mode")
            basis = BASES[mc[1].selectbox("Rank by", list(BASES), key="cmd_mx_basis")]
            basis = basis if basis in cp.columns else "COMPOSITE_PRIORITY"
            topn = int(mc[2].slider("Show top", 5, 50, 15, key="cmd_mx_topn"))
            if mode.startswith("By brand"):
                opts = sorted(cp["BRAND"].dropna().astype(str).unique())
                _def = (cp.sort_values("GAP_VALUE_EUR", ascending=False, na_position="last")["BRAND"]
                        .astype(str).iloc[0] if len(cp) else (opts[0] if opts else None))
                _idx = opts.index(_def) if _def in opts else 0
                pick = st.selectbox("Brand", opts, index=_idx, key="cmd_mx_brand", format_func=lambda s: str(s).title())
                sub = cp[cp["BRAND"].astype(str) == pick].copy()
                label_col = "COUNTRY"
                keep = ["COUNTRY", "COVERAGE_STATE", "SERVED_STORES", "EXTERNAL_SITES", "COMPOSITE_PRIORITY",
                        "GAP_VALUE_EUR", "GAP_SITES", "PENETRATION_PCT",
                        "OPERATOR_NAME", "OPERATOR_VALIDATION_STATE", "RANK_IN_BRAND"]
            else:
                opts = sorted(cp["COUNTRY"].dropna().astype(str).unique())
                _idx = opts.index("FRANCE") if "FRANCE" in opts else 0
                pick = st.selectbox("Country", opts, index=_idx, key="cmd_mx_country", format_func=lambda s: str(s).title())
                sub = cp[cp["COUNTRY"].astype(str) == pick].copy()
                label_col = "BRAND"
                keep = ["BRAND", "VERTICAL", "COVERAGE_STATE", "SERVED_STORES", "EXTERNAL_SITES", "COMPOSITE_PRIORITY",
                        "GAP_VALUE_EUR", "GAP_SITES", "PENETRATION_PCT",
                        "OPERATOR_NAME", "OPERATOR_VALIDATION_STATE", "RANK_IN_COUNTRY"]
            sub = sub.sort_values(basis, ascending=False, na_position="last").head(topn)
            if sub.empty:
                st.info("No cells for this selection.", icon=":material/info:")
            else:
                bs = sub[sub[basis].notna()].copy()
                if len(bs):
                    bs[label_col] = bs[label_col].astype(str).str.title()
                    fig = px.bar(bs.iloc[::-1], x=basis, y=label_col, orientation="h", color=basis,
                                 color_continuous_scale="Tealgrn")
                    fig.update_layout(height=max(260, 26 * len(bs)), coloraxis_showscale=False,
                                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                                      font_color=INK, margin=dict(l=8, r=8, t=24, b=8))
                    st.plotly_chart(fig, width="stretch")
                if mode.startswith("By brand"):
                    vmap = {k: v for k, v in zip(titlecountry(sub["COUNTRY"]),
                                                 pd.to_numeric(sub[basis], errors="coerce")) if pd.notna(v)}
                    deck = deck_choropleth(vmap, base_rgb=(49, 130, 206), label="priority",
                                           fmt=lambda v: f"{v:,.1f}")
                    if deck is not None:
                        st.pydeck_chart(deck, height=380)
                        st.caption(f"{str(pick).title()}'s top {len(sub)} markets mapped — darker = higher priority.")
                else:
                    deck = deck_choropleth({titlecountry(pd.Series([pick])).iloc[0]: 1.0},
                                           base_rgb=(47, 133, 90), label="(selected market)", fmt=lambda v: "")
                    if deck is not None:
                        st.pydeck_chart(deck, height=320)
                show_table(sub, "priority_matrix", rows=topn, cols=keep, empty="no sized cells",
                           label=":material/download: Export ranking", fname="command_priority_matrix.csv",
                           config={"COVERAGE_STATE": "State",
                                   "SERVED_STORES": c_int("We serve"), "EXTERNAL_SITES": c_int("Market"),
                                   "COMPOSITE_PRIORITY": st.column_config.NumberColumn("Composite", format="%.1f"),
                                   "GAP_VALUE_EUR": c_eur("Gap value"),
                                   "GAP_SITES": st.column_config.NumberColumn("Unserved", format="%d"),
                                   "PENETRATION_PCT": c_pct("Pen %")})
                _nsz = int(sub["COMPOSITE_PRIORITY"].notna().sum()) if "COMPOSITE_PRIORITY" in sub.columns else 0
                st.caption(f"{_nsz} of {len(sub)} shown cells carry a sized external opportunity; the rest are markets with "
                           "no external footprint for this selection (single-site/service accounts or markets we don't "
                           "serve) — shown with coverage state and what we serve, blank where there is nothing to size.")

# ═══ 9 · OPERATOR REVIEW — Internal Planet Knowledge feedback loop (R2) ═════════════
with tabs[8]:
    so_what(lambda: "Confirm, reject or replace the operator our research published. A confirmed or replaced "
                    "pick becomes Internal Planet Knowledge — the highest-authority source — and outranks every "
                    "external finding on the next refresh. This is how the commercial team drives residual error to zero.")
    with panel("Operator roster & review"):
        st.subheader("Operator roster — confirm · reject · replace")
        st.caption(
            "Every operator our research found for a brand × country, with the published primary flagged. "
            "Franchised markets usually have several; a single-operator franchised cell is flagged as likely "
            "incomplete. Your verdict writes to OPERATOR_REVIEW and republishes as VERIFIED_INTERNAL on the "
            "next SP_OP_RECONCILE. Source: V_OPERATOR_CANDIDATES · MART_OPERATOR_INTEL.")
        if ocand is None or not len(ocand):
            st.info("No data — V_OPERATOR_CANDIDATES unavailable (run sql/operator_intel/07_unified_views.sql + "
                    "09_operator_feedback.sql).", icon=":material/info:")
        else:
            oc = ocand.copy()
            flags = opi.copy() if (opi is not None and len(opi)) else pd.DataFrame()
            m = st.columns(4)
            m[0].metric("Cells with an operator",
                        intc(int((flags["EXTERNAL_OPERATOR"].notna()).sum()) if "EXTERNAL_OPERATOR" in flags.columns else oc["BRAND"].nunique()))
            m[1].metric("Multi-operator cells",
                        intc(int(flags["MULTI_OPERATOR_FLAG"].sum()) if "MULTI_OPERATOR_FLAG" in flags.columns else 0))
            m[2].metric("Franchised, only one found",
                        intc(int(flags["FRANCHISED_MULTI_EXPECTED"].sum()) if "FRANCHISED_MULTI_EXPECTED" in flags.columns else 0),
                        help="Roster likely incomplete — a prime review target.")
            m[3].metric("Verified (Internal Planet Knowledge)",
                        intc(int((oc["VALIDATION_STATE"] == "VERIFIED_INTERNAL").sum()) if "VALIDATION_STATE" in oc.columns else 0))

            fc = st.columns([1.3, 1, 1])
            verts = ["(all)"] + (sorted(oc["VERTICAL"].dropna().astype(str).unique()) if "VERTICAL" in oc.columns else [])
            fv = fc[0].selectbox("Vertical", verts, key="rev_vert")
            only_multi = fc[1].checkbox("Only multi-operator", value=False, key="rev_multi")
            only_franch = fc[2].checkbox("Only franchised-alone", value=True, key="rev_franch")
            cells = (oc[["BRAND", "COUNTRY", "VERTICAL", "N_CANDIDATES"]].drop_duplicates()
                     if "VERTICAL" in oc.columns else oc[["BRAND", "COUNTRY", "N_CANDIDATES"]].drop_duplicates())
            if "MULTI_OPERATOR_FLAG" in flags.columns:
                cells = cells.merge(flags[["BRAND", "COUNTRY", "MULTI_OPERATOR_FLAG", "FRANCHISED_MULTI_EXPECTED"]],
                                    on=["BRAND", "COUNTRY"], how="left")
            if fv != "(all)" and "VERTICAL" in cells.columns:
                cells = cells[cells["VERTICAL"].astype(str) == fv]
            if only_multi and "MULTI_OPERATOR_FLAG" in cells.columns:
                cells = cells[cells["MULTI_OPERATOR_FLAG"] == True]  # noqa: E712
            if only_franch and "FRANCHISED_MULTI_EXPECTED" in cells.columns:
                cells = cells[cells["FRANCHISED_MULTI_EXPECTED"] == True]  # noqa: E712
            cells = cells.sort_values("N_CANDIDATES", ascending=False)
            if cells.empty:
                st.info("No cells match these filters.", icon=":material/info:")
            else:
                cells = cells.assign(CELL=cells["BRAND"].astype(str).str.title() + " · "
                                     + cells["COUNTRY"].astype(str).str.title())
                pick = st.selectbox(f"Cell ({len(cells)} match filters)", cells["CELL"].tolist(), key="rev_cell")
                crow = cells[cells["CELL"] == pick].iloc[0]
                b, c = crow["BRAND"], crow["COUNTRY"]
                roster = oc[(oc["BRAND"] == b) & (oc["COUNTRY"] == c)].sort_values("OPERATOR_RANK").copy()
                if "FRANCHISED_MULTI_EXPECTED" in crow.index and bool(crow.get("FRANCHISED_MULTI_EXPECTED")):
                    st.warning("Franchised market with a single operator found — roster likely incomplete. "
                               "Expect other franchisees; a REPLACE/CONFIRM here is high-value.",
                               icon=":material/info:")
                show_table(roster, "roster", empty="no operators",
                           cols=["OPERATOR_RANK", "OPERATOR_NAME", "RELATIONSHIP_TYPE", "PARENT_GROUP",
                                 "CONFIDENCE_BAND", "VALIDATION_STATE", "SOURCE_CATEGORY",
                                 "N_INDEPENDENT_SOURCES", "AS_OF_YEAR", "SOURCE_URL"],
                           config={"OPERATOR_RANK": st.column_config.NumberColumn("#", format="%d"),
                                   "SOURCE_URL": st.column_config.LinkColumn("Source")})

                roster_ops = roster["OPERATOR_NAME"].dropna().astype(str).tolist()
                with st.form("op_review", clear_on_submit=True):
                    st.markdown(f"**Review {str(b).title()} · {str(c).title()}**")
                    rc = st.columns([2, 1])
                    cand = rc[0].selectbox("Operator to act on (the roster candidate)", roster_ops or ["—"])
                    action = rc[1].radio("Action", OP_ACTIONS, key="rev_action",
                                         help="CONFIRM = accept as verified · REJECT = drop it · REPLACE = supply the correct one")
                    st.caption("REPLACE only — the corrected operator:")
                    pc = st.columns([2, 1, 2])
                    replacement = pc[0].text_input("Replacement operator")
                    rel = pc[1].selectbox("Relationship", REL_LABELS, key="rev_rel")
                    parent = pc[2].text_input("Parent group (optional)")
                    rc2 = st.columns([1, 2])
                    reviewer = rc2[0].text_input("Reviewer (your name)", max_chars=120)
                    note = rc2[1].text_input("Note / evidence (optional)", max_chars=1000)
                    go = st.form_submit_button(":material/send: Submit review")
                if go:
                    try:
                        if action == "REPLACE" and not replacement.strip():
                            st.error("REPLACE needs a replacement operator name.")
                        else:
                            rel_eff = rel
                            if action in ("CONFIRM", "REJECT") and cand in roster_ops:
                                rr = roster[roster["OPERATOR_NAME"].astype(str) == cand].iloc[0]
                                rel_eff = _s(rr.get("RELATIONSHIP_TYPE")) or rel
                                parent = parent or _s(rr.get("PARENT_GROUP"))
                            write_operator_review(b, c, cand, action, replacement, rel_eff, parent, reviewer, note)
                            verb = {"CONFIRM": "confirmed", "REJECT": "rejected", "REPLACE": "replaced"}[action]
                            st.success(f"Saved — {str(b).title()} · {str(c).title()} {verb}. It republishes as "
                                       "VERIFIED_INTERNAL on the next SP_OP_RECONCILE refresh.")
                    except Exception as exc:
                        st.error(f"Review not saved: {exc}")
                st.caption("Append-only row in OPERATOR_REVIEW via a separate uncached cursor with bound parameters. "
                           "CONFIRM/REPLACE → VERIFIED_INTERNAL (top authority); REJECT drops the operator next refresh.")
                log = load_operator_reviews()
                if log is None:
                    st.caption("OPERATOR_REVIEW not available yet (build sql/operator_intel/09_operator_feedback.sql).")
                elif len(log):
                    show_table(log, "operator_review_log", height=220, empty="no reviews captured yet")


# ═══ 10 · ANALYST WORKBENCH ═════════════════════════════════════════════════════
with tabs[9]:
    so_what(lambda: "Gap, operator, reliability and next-best action for every brand × market cell in one "
                    "filterable, exportable table — pick a brand to see all its markets, or a market for all brands.")
    with panel("Analyst workbench"):
        def _aw_frame() -> pd.DataFrame:
            """Cell-grain workbench: MART_GAP_CELL (gap + evidence) left-joined to operator
            (MART_OPERATOR_INTEL), brand next-best-action (MART_NEXT_BEST_ACTION) and cell ranks
            (V_CELL_PRIORITY). Explicit columns + dedupe on the join keys keep it one row per cell."""
            base = gap.copy()
            omap = {"PLANET_SERVES": "PLANET_SERVES", "INTERNAL_OPERATOR": "INTERNAL_OPERATOR",
                    "EXTERNAL_OPERATOR": "EXTERNAL_OPERATOR", "RELATIONSHIP_TYPE": "RELATIONSHIP_TYPE",
                    "EXTERNAL_PARENT": "EXTERNAL_PARENT", "EXTERNAL_CLAIMED_SITES": "EXTERNAL_CLAIMED_SITES",
                    "VALIDATION_STATE": "OPERATOR_VALIDATION_STATE", "EXTERNAL_RELIABILITY": "OPERATOR_RELIABILITY",
                    "CONFIDENCE_BAND": "OPERATOR_CONFIDENCE_BAND", "SOURCE_CATEGORY": "OPERATOR_SOURCE_CATEGORY",
                    "N_CANDIDATES": "N_CANDIDATES", "MULTI_OPERATOR_FLAG": "MULTI_OPERATOR_FLAG",
                    "OPERATOR_CONTRADICTION": "OPERATOR_CONTRADICTION"}
            if opi is not None and len(opi):
                keep = ["BRAND", "COUNTRY"] + [c for c in omap if c in opi.columns]
                base = base.merge(opi[keep].drop_duplicates(["BRAND", "COUNTRY"]).rename(columns=omap),
                                  on=["BRAND", "COUNTRY"], how="left")
            nmap = {"RECOMMENDED_ACTION": "RECOMMENDED_ACTION", "PLAY_TYPE": "PLAY_TYPE", "NBA_STATE": "NBA_STATE",
                    "PRIORITY_RANK": "BRAND_PRIORITY_RANK",
                    "EVIDENCE_CONFIDENCE_BAND": "BRAND_EVIDENCE_CONFIDENCE_BAND",
                    "TOP_CROSS_BRAND_OPERATOR": "TOP_CROSS_BRAND_OPERATOR", "FEEDBACK_VERDICT": "FEEDBACK_VERDICT"}
            if nba is not None and len(nba):
                keep = ["BRAND"] + [c for c in nmap if c in nba.columns]
                base = base.merge(nba[keep].drop_duplicates(["BRAND"]).rename(columns=nmap), on="BRAND", how="left")
            if cpri is not None and len(cpri):
                pc = [c for c in ("COMPOSITE_PRIORITY", "RANK_IN_BRAND", "RANK_IN_COUNTRY", "RANK_OVERALL")
                      if c in cpri.columns]
                if pc:
                    base = base.merge(cpri[["BRAND", "COUNTRY"] + pc].drop_duplicates(["BRAND", "COUNTRY"]),
                                      on=["BRAND", "COUNTRY"], how="left")
            return base

        _AW_ESSENTIAL = ["BRAND", "COUNTRY", "VERTICAL", "COVERAGE_STATE", "COVERAGE_STATE_SINGLESOURCE",
                         "SERVED_STORES", "SERVED_SINGLESOURCE", "EXTERNAL_SITES",
                         "GAP_SITES", "GAP_SITES_SINGLESOURCE", "PENETRATION_PCT", "PENETRATION_PCT_SINGLESOURCE",
                         "GAP_VALUE_ILLUSTRATIVE_EUR", "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE",
                         "EXTERNAL_RELIABILITY", "CONFIDENCE_BAND", "EXTERNAL_OPERATOR", "RELATIONSHIP_TYPE",
                         "OPERATOR_VALIDATION_STATE", "RECOMMENDED_ACTION", "PLAY_TYPE", "COMPOSITE_PRIORITY",
                         "SOURCE_URL"]
        _AW_ALLCOLS = ["BRAND", "COUNTRY", "VERTICAL",
                       "PLANET_SERVES", "SERVED_STORES", "SERVED_SINGLESOURCE", "REV_PER_STORE_EUR", "RPE_USED",
                       "INTERNAL_OPERATOR", "EXTERNAL_SITES", "EXTERNAL_SITES_LOW", "EXTERNAL_SITES_HIGH",
                       "EXTERNAL_OPERATOR", "RELATIONSHIP_TYPE", "EXTERNAL_PARENT", "EXTERNAL_CLAIMED_SITES",
                       "GAP_SITES", "GAP_SITES_SINGLESOURCE", "PENETRATION_PCT", "PENETRATION_PCT_SINGLESOURCE",
                       "COVERAGE_STATE", "COVERAGE_STATE_SINGLESOURCE", "GAP_VALUE_ILLUSTRATIVE_EUR",
                       "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE", "EXT_VS_SERVED_FLAG", "EXTERNAL_RELIABILITY",
                       "SOURCE_TIER", "CONFIDENCE_SCORE", "CONFIDENCE_BAND", "CONFIDENCE_BASIS", "N_SOURCES",
                       "N_INDEPENDENT_SOURCES", "N_AGREEING_SOURCES", "CORROBORATION_SCOPE", "ABSTAIN_FLAG",
                       "AS_OF_YEAR", "SOURCE_URL", "OPERATOR_VALIDATION_STATE", "OPERATOR_RELIABILITY",
                       "OPERATOR_CONFIDENCE_BAND", "OPERATOR_SOURCE_CATEGORY", "N_CANDIDATES", "MULTI_OPERATOR_FLAG",
                       "OPERATOR_CONTRADICTION", "OPERATING_MODEL", "COMPOSITE_PRIORITY", "RANK_IN_BRAND",
                       "RANK_IN_COUNTRY", "RANK_OVERALL", "RECOMMENDED_ACTION", "PLAY_TYPE", "NBA_STATE",
                       "BRAND_PRIORITY_RANK", "BRAND_EVIDENCE_CONFIDENCE_BAND", "TOP_CROSS_BRAND_OPERATOR",
                       "FEEDBACK_VERDICT"]
        _AW_CFG = {
            "GAP_VALUE_ILLUSTRATIVE_EUR": c_eur("Gap value (all)"),
            "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE": c_eur("Gap value (3C)"),
            "REV_PER_STORE_EUR": c_eur("€/store"), "RPE_USED": c_eur("€/store used"),
            "PENETRATION_PCT": c_pct("Pen % (all)"), "PENETRATION_PCT_SINGLESOURCE": c_pct("Pen % (3C)"),
            "EXTERNAL_SITES": c_int("Ext sites"), "EXTERNAL_SITES_LOW": c_int("Ext low"),
            "EXTERNAL_SITES_HIGH": c_int("Ext high"),
            "GAP_SITES": c_int("Gap sites (all)"), "GAP_SITES_SINGLESOURCE": c_int("Gap sites (3C)"),
            "SERVED_STORES": c_int("Served (all)"), "SERVED_SINGLESOURCE": c_int("Served (3C)"),
            "COVERAGE_STATE": st.column_config.TextColumn("State (all)"),
            "COVERAGE_STATE_SINGLESOURCE": st.column_config.TextColumn("State (3C)"),
            "COMPOSITE_PRIORITY": st.column_config.NumberColumn("Priority", format="%.0f"),
            "CONFIDENCE_SCORE": st.column_config.NumberColumn("Conf score", format="%.2f"),
            "SOURCE_URL": st.column_config.LinkColumn("Source"),
        }

        work = _aw_frame() if (gap is not None and len(gap)) else None
        if work is None or not len(work):
            st.info("No data — MART_GAP_CELL unavailable for the current filters.", icon=":material/info:")
        else:
            c1, c2, c3 = st.columns([2, 2, 3])
            b_opts = ["(All brands)"] + sorted(work["BRAND"].dropna().astype(str).unique().tolist())
            y_opts = ["(All markets)"] + sorted(work["COUNTRY"].dropna().astype(str).unique().tolist())
            pick_b = c1.selectbox("Brand", b_opts, key="cmd_aw_brand",
                                  format_func=lambda s: s if s.startswith("(") else s.title())
            pick_y = c2.selectbox("Market", y_opts, key="cmd_aw_country",
                                  format_func=lambda s: s if s.startswith("(") else s.title())
            search = c3.text_input("Search brand / market / operator", key="cmd_aw_search",
                                   placeholder="type to filter…")
            t1, t2, t3 = st.columns(3)
            only_action = t1.toggle("Actionable only (whitespace + partial)", key="cmd_aw_action")
            only_ext = t2.toggle("Has external footprint only", key="cmd_aw_ext")
            show_all = t3.toggle("Show all columns", key="cmd_aw_allcols")

            view = work
            if not pick_b.startswith("("):
                view = view[view["BRAND"].astype(str) == pick_b]
            if not pick_y.startswith("("):
                view = view[view["COUNTRY"].astype(str) == pick_y]
            if only_action and "COVERAGE_STATE" in view.columns:
                view = view[view["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])]
            if only_ext and "EXTERNAL_SITES" in view.columns:
                view = view[view["EXTERNAL_SITES"].notna() & (view["EXTERNAL_SITES"] > 0)]
            if search:
                s = search.strip().lower()
                op = view["EXTERNAL_OPERATOR"].astype(str) if "EXTERNAL_OPERATOR" in view.columns else ""
                hay = (view["BRAND"].astype(str) + " " + view["COUNTRY"].astype(str) + " " + op).str.lower()
                view = view[hay.str.contains(s, regex=False)]
            view = view.sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False, na_position="last")

            m = st.columns(4)
            m[0].metric("Cells shown", intc(len(view)))
            m[1].metric("Gap value (shown)", eur(float(view["GAP_VALUE_ILLUSTRATIVE_EUR"].sum())))
            m[2].metric("Actionable", intc(int(view["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"]).sum())))
            m[3].metric("HIGH confidence",
                        intc(int((view["CONFIDENCE_BAND"] == "HIGH").sum())) if "CONFIDENCE_BAND" in view.columns
                        else "—")

            cols = [c for c in (_AW_ALLCOLS if show_all else _AW_ESSENTIAL) if c in view.columns]
            show_table(view, "analyst_workbench", cols=cols,
                       config={k: v for k, v in _AW_CFG.items() if k in cols}, height=560,
                       label=":material/download: Export analyst workbench (filtered)",
                       fname="command_analyst_workbench.csv")
            st.caption("One row per brand × market cell (MART_GAP_CELL + MART_OPERATOR_INTEL + MART_NEXT_BEST_ACTION "
                       "+ V_CELL_PRIORITY ranks). Brand-level next-best-action repeats across the brand's markets. "
                       "Toggle **Show all columns** for the full evidence set.")
