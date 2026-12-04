"""
Planet Footprint Intelligence — 191 enterprise brands x 21 Western-European markets
===================================================================================
Professional commercial-activation dashboard for the cross-sell gap study.

Everything shown is either MEASURED from Planet's unified internal data (CCL, 12
source systems) or EXTERNALLY GROUNDED via the multi-agent pipeline
(Cortex Planner -> n8n researcher -> Cortex verifier -> authority-weighted
reconciler). External figures are citation-confirmed, grain-corrected and
source-authority-tiered; weak sources are flagged LOW_SOURCE_REVIEW rather than
trusted silently. Nothing is guessed.

Reads the gold marts in DEV_PRESENTATION_AAB.FOOTPRINT_ENTERPRISE and the
internal / external footprint + evidence in DEV_CORE_AAB.FOOTPRINT_ENTERPRISE.
option15 / optionA are read-only benchmarks, never mutated.
"""
from __future__ import annotations

import html
import json
import traceback
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st

import marketing_viz as MV
from lib import config
from lib.connection import execute_write, fetch_uncached
from lib.connection import query as _sf_query

st.set_page_config(
    page_title="Planet Footprint Intelligence — 191 brands x 21 markets",
    page_icon=":material/travel_explore:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── fully-qualified sources (resolved from config: env -> app_config.json -> defaults) ──
CORE = config.CORE
PRES = config.PRES
OPT15 = config.OPT15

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

# Strict reconcile tiers (09). CONFLICTED = >=2 independent sources that disagree; the
# authority winner is still published, so CONFLICTED cells stay in every total.
REL_TIERS = ["HIGH_AUTHORITY", "CORROBORATED", "CONFLICTED", "SINGLE_SOURCE", "LOW_SOURCE_REVIEW"]
REL_COLOR = {"HIGH_AUTHORITY": GREEN, "CORROBORATED": TEAL, "CONFLICTED": PURPLE, "SINGLE_SOURCE": AMBER,
             "LOW_SOURCE_REVIEW": RED, "NONE": GREY, None: GREY}
BAND_COLOR = {"HIGH": GREEN, "MEDIUM": AMBER, "LOW": RED, None: GREY}
OPM_COLOR = {"OWNED": ACCENT, "FRANCHISED": PURPLE, "MIXED": TEAL, "UNKNOWN": GREY}
PLAY_COLOR = {"DIRECT_TO_BRAND": ACCENT, "OPERATOR_PLAY": PURPLE, "DIRECT_AND_OPERATOR": TEAL, "UNKNOWN": GREY}
VERDICTS = ["GOOD", "BAD", "PURSUING", "WON", "LOST"]
CACHE_TTL = 600
STATE_COLOR = {"WHITESPACE": ACCENT, "PARTIAL": AMBER, "SATURATED": "#2C5282", "NO_EXTERNAL": GREY}
TIER_COLOR = {"HIGH": GREEN, "MEDIUM": AMBER, "LOW": RED, "NONE": GREY, None: GREY}
STATUS_COLOR = {"PASS": GREEN, "WARN": AMBER, "FAIL": RED, "INFO": MUTED,
                "MATCH": GREEN, "WRONG": RED, "NOT_SIZED": MUTED}
# Label columns tinted in tables. Only the font colour changes: values, sorting and CSV stay raw.
TINT = {"CONFIDENCE_BAND": BAND_COLOR, "EVIDENCE_CONFIDENCE_BAND": BAND_COLOR, "EXTERNAL_RELIABILITY": REL_COLOR,
        "LEGACY_TIER": REL_COLOR, "SOURCE_TIER": TIER_COLOR, "RELIABILITY_TIER": {"High": GREEN, "Medium": AMBER, "Low": RED},
        "OPERATING_MODEL": OPM_COLOR, "PLAY_TYPE": PLAY_COLOR, "STATUS": STATUS_COLOR,
        "VALIDATION_STATE": {"GOLD": "#ECC94B", "CORROBORATED_CLEAN": GREEN, "NEEDS_REVIEW": AMBER, "NO_EXTERNAL": GREY},
        "OPERATOR_CONTRADICTION": {"MATCH": GREEN, "CONTRADICTION": RED, "NO_EXTERNAL": GREY, "NOT_SERVED": MUTED}}
EUR_FMT = "€%.0f"  # whole euros, no cents (Streamlit's NumberColumn printf has no thousands-separator flag)
NUM_FMT = "%.0f"


def _s(v) -> str:
    """Scalar -> clean display string ('' for NULL / NaN / None)."""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() in ("none", "nan") else s


def _i(v) -> str:
    """Scalar -> grouped integer string ('—' for NULL / NaN)."""
    try:
        if pd.isna(v):
            return "—"
        return f"{int(round(float(v))):,}"
    except (TypeError, ValueError):
        return "—"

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
      .sowhat {border-left: 4px solid #4299E1; background: rgba(66,153,225,0.08);
               border-radius: 8px; padding: 8px 14px; margin: 2px 0 12px 0;}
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


# Europe country geometry bundled next to app.py. SiS blocks CDN topojson/tiles (CSP), so geo charts
# must carry their geometry INLINE. Filtered to Europe to keep the figure payload small.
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


# Per-metric colour ramps for the deck.gl country choropleth (SiS-safe: plotly's geo subplot needs
# CDN topojson and renders blank under the SiS CSP, so maps go through pydeck GeoJsonLayer instead).
_RAMP = {"YlOrRd": (237, 137, 54), "Blues": (66, 153, 225), "Greens": (72, 187, 120), "Purples": (159, 122, 234)}


def deck_choropleth(vmap: dict, *, base_rgb=(49, 130, 206), label="value",
                    fmt=lambda v: f"{v:,.0f}", lat=54.0, lon=10.0, zoom=2.9):
    """High-contrast Europe choropleth (SiS-safe pydeck GeoJsonLayer).

    Colours each country by the QUANTILE rank of its value (not value/max), so one dominant
    country can no longer wash the rest to a single faint shade; low→light, high→saturated
    base_rgb. Countries absent from vmap render as distinct no-data grey. vmap keys are the
    title-cased country names used by the geojson 'name' property.
    """
    gj = load_geojson()
    if gj is None:
        return None
    vals = sorted(float(v) for v in vmap.values() if v is not None and not pd.isna(v))
    n = len(vals)

    def _q(v):  # quantile position of v within the populated values, in [0,1]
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
            inten = 0.22 + 0.78 * _q(v)  # keep a visible floor so the lowest bucket still reads as coloured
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


def pct(x) -> str:
    return "—" if x is None or pd.isna(x) else f"{float(x)*100:.1f}%"


def usd(n) -> str:
    return "—" if (n is None or pd.isna(n)) else f"USD {float(n):,.2f}"


NOT_BUILT = ("not in the marts yet — run the integrated build (python -m footprint_intel build) to "
             "materialise the upgraded 09 reconcile marts.")
# trusted / single / review split; CONFLICTED needs adjudication, so it is review (buckets sum to the total).
BUCKET = {"HIGH_AUTHORITY": "trusted", "CORROBORATED": "trusted", "SINGLE_SOURCE": "single",
          "CONFLICTED": "review", "LOW_SOURCE_REVIEW": "review"}


def so_what(text: str) -> None:
    """One-line takeaway under a panel title. Escaped: it carries brand / operator names from the marts."""
    st.markdown(f'<div class="sowhat"><b>So what:</b> {html.escape(text)}</div>', unsafe_allow_html=True)


def tint(df: pd.DataFrame):
    """Colour the confidence / reliability / status labels (TINT) of a table; a plain frame if none apply."""
    cols = [c for c in df.columns if c in TINT]
    if not cols or df.empty:
        return df
    sty = (df if df.index.is_unique else df.reset_index(drop=True)).style
    for c in cols:
        sty = sty.map(lambda v, m=TINT[c]: f"color: {m[v]}; font-weight: 600" if isinstance(v, str) and v in m else "",
                      subset=[c])
    return sty


@contextmanager
def isolate(name: str):
    """Error-isolate one panel/section: a failure is shown inline and the rest of the app still renders.
    st.rerun / st.stop raise BaseException subclasses, so they pass through untouched."""
    try:
        yield
    except Exception as exc:
        st.error(f"{name} could not render — the rest of the dashboard is unaffected. {type(exc).__name__}: {exc}")
        with st.expander("Error details"):
            st.code(traceback.format_exc(), language=None)


@contextmanager
def panel(container, name: str):
    with container, isolate(name):
        yield


# ── data loaders ─────────────────────────────────────────────────────────────
@st.cache_data(ttl=CACHE_TTL, show_spinner="Loading footprint intelligence…")
def q(sql: str) -> pd.DataFrame:
    # Cached at this layer (ttl) so a refreshed mart shows up on the next load.
    return _sf_query(sql)


def q_safe(sql: str) -> pd.DataFrame | None:
    """Read an optional object (feedback / eval / research state); None if it is not built yet."""
    try:
        return q(sql)
    except Exception:
        return None


def has(df: pd.DataFrame | None, *cols: str) -> bool:
    return df is not None and all(c in df.columns for c in cols)


def _fetch_uncached(sql: str) -> pd.DataFrame:
    return fetch_uncached(sql)


def load_feedback() -> pd.DataFrame | None:
    """Deliberately uncached (plain cursor, no st.cache_data): a submitted verdict shows on the next rerun."""
    try:
        return _fetch_uncached(
            f"SELECT brand, country, verdict, note, ae_owner, nba_ref, created_at "
            f"FROM {CORE}.AE_FEEDBACK ORDER BY created_at DESC LIMIT 200")
    except Exception:
        return None


def write_feedback(brand: str, verdict: str, ae_owner: str | None, note: str | None, nba_ref: str) -> None:
    """Separate, uncached write path with bound parameters (never via q / conn.query)."""
    if verdict not in VERDICTS:
        raise ValueError(f"verdict must be one of {VERDICTS}")
    # qmark placeholders bound by the connection layer; never string-formatted.
    execute_write(
        f"INSERT INTO {CORE}.AE_FEEDBACK (brand, country, nba_ref, ae_owner, verdict, note) "
        "VALUES (?, NULL, ?, ?, ?, ?)",
        (brand, nba_ref[:500], (ae_owner or "").strip() or None, verdict, (note or "").strip() or None),
    )
    q.clear()          # drop the cached mart reads so the next rerun re-reads after the write
    load_all.clear()


@st.cache_data(ttl=600)
def load_all() -> dict:
    return {
        "sow": q(f"SELECT * FROM {PRES}.MART_BRAND_SOW ORDER BY rev_ttm_eur DESC"),
        "nba": q(f"SELECT * FROM {PRES}.MART_NEXT_BEST_ACTION ORDER BY priority_rank"),
        "cov": q(f"SELECT * FROM {PRES}.MART_COMMERCIAL_COVERAGE ORDER BY rev_ttm_eur DESC NULLS LAST"),
        "score": q(f"SELECT * FROM {PRES}.MART_BRAND_SCORE ORDER BY priority_rank"),
        "gap": q(f"SELECT * FROM {PRES}.MART_GAP_CELL"),
        "ops": q(f"SELECT * FROM {PRES}.MART_OPERATOR_OPPORTUNITIES ORDER BY brands_served DESC, total_sites DESC"),
        "opi": q(f"SELECT * FROM {PRES}.MART_OPERATOR_INTEL"),
        "net_canon": q_safe(f"SELECT * FROM {PRES}.V_OPERATOR_NETWORK_CANON"),
        "flow": q_safe(f"SELECT * FROM {PRES}.V_WARMINTRO_FLOW"),
        "pb": q_safe(f"SELECT * FROM {PRES}.V_TARGET_PLAYBOOK"),
        "cpri": q_safe(f"SELECT * FROM {PRES}.V_CELL_PRIORITY"),
        "needs_review": q_safe(f"SELECT * FROM {PRES}.V_EXTERNAL_NEEDS_REVIEW ORDER BY priority_rank"),
        "bp": q_safe(f"SELECT * FROM {PRES}.V_BRAND_PRIORITY"),
        "ocand": q_safe(f"SELECT * FROM {PRES}.V_OPERATOR_CANDIDATES"),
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
        "loaded_at": pd.Timestamp.now(tz="UTC"),   # when this cached snapshot was read
    }


@st.cache_data(ttl=CACHE_TTL)
def load_freshness() -> pd.DataFrame | None:
    """Last change + row count of every pipeline table (INFORMATION_SCHEMA; CREATE OR REPLACE resets CREATED).
    None when the metadata is unreadable — the app then shows '—' instead of a guessed timestamp."""
    df = q_safe(" UNION ALL ".join(
        f"SELECT '{db}' AS layer, table_name, table_type, created, last_altered, row_count "
        f"FROM {db}.INFORMATION_SCHEMA.TABLES WHERE table_schema = '{sch}' AND NOT CONTAINS(table_name, '_BKP_')"
        for db, sch in (CORE.split("."), PRES.split("."))))
    if df is None or df.empty:
        return None
    for c in ("CREATED", "LAST_ALTERED"):
        df[c] = pd.to_datetime(df[c], utc=True)
    return df


@st.cache_data(ttl=600)
def load_benchmark() -> pd.DataFrame:
    # BENCHMARK_OPT15 is a legacy 25-brand artifact and is intentionally absent at
    # enterprise scale. Degrade cleanly so the benchmark panels show "unavailable".
    try:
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
    except Exception:
        return pd.DataFrame(columns=["BRAND", "COUNTRY", "OPT15_SITES", "SOURCE_WINNER",
                                     "PLANET_EST", "NEW_SITES", "EXTERNAL_RELIABILITY", "SOURCE_TIER"])


@st.cache_data(ttl=600)
def load_opt15_mix() -> pd.DataFrame:
    try:
        return q(f"SELECT source_winner, COUNT(*) n FROM {OPT15} GROUP BY 1 ORDER BY 2 DESC")
    except Exception:
        return pd.DataFrame(columns=["SOURCE_WINNER", "N"])


@st.cache_data(ttl=CACHE_TTL)
def bench_stats() -> dict | None:
    """Live option15-vs-new headline numbers (replaces hardcoded literals); None if the benchmark is unreadable."""
    try:
        bench, mix = load_benchmark(), load_opt15_mix()
    except Exception:
        return None
    both = bench.dropna(subset=["OPT15_SITES", "NEW_SITES"])
    both = both[(both["OPT15_SITES"] > 0) & (both["NEW_SITES"] > 0)].copy()
    if both.empty:
        return None
    hi = both[["OPT15_SITES", "NEW_SITES"]].max(axis=1)
    both["RELDIFF"] = (both["NEW_SITES"] - both["OPT15_SITES"]).abs() / hi
    both["RATIO"] = hi / both[["OPT15_SITES", "NEW_SITES"]].min(axis=1)
    total = int(mix["N"].sum()) if len(mix) else 0
    echo = int(mix.loc[mix["SOURCE_WINNER"] == "PLANET_ESTIMATE", "N"].sum()) if len(mix) else 0
    worst = both.sort_values("RATIO", ascending=False).head(2)
    return {"n_both": len(both), "median": float(both["RELDIFF"].median()),
            "agree25": float((both["RELDIFF"] <= 0.25).mean()), "echo": echo, "total": total,
            "echo_pct": echo / total if total else 0.0,
            "worst": [(r.BRAND, r.COUNTRY, r.OPT15_SITES, r.NEW_SITES) for r in worst.itertuples()]}


GOLD_CSV = Path(__file__).resolve().parents[2] / "src" / "footprint_intel" / "eval" / "gold_labels.csv"


@st.cache_data(ttl=CACHE_TTL)
def load_gold() -> tuple[pd.DataFrame | None, str]:
    """Gold labels: the GOLD_EVAL_LABELS table (14), else the seed CSV the eval harness also reads."""
    df = q_safe(f"SELECT brand, country, external_units, source_url, as_of FROM {CORE}.GOLD_EVAL_LABELS")
    if df is not None and len(df):
        return df, "GOLD_EVAL_LABELS"
    if GOLD_CSV.exists():
        c = pd.read_csv(GOLD_CSV)
        c.columns = [x.upper() for x in c.columns]
        return c, "gold_labels.csv (seed — GOLD_EVAL_LABELS not built yet)"
    return None, "unavailable"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return max(0.0, c - h), min(1.0, c + h)


def score_vs_gold(gold: pd.DataFrame, pred: pd.DataFrame, col: str,
                  rel_tol: float = 0.15, abs_tol: float = 1.0) -> tuple[dict, pd.DataFrame]:
    """Same rule as footprint_intel.eval.harness: match when |pred - gold| <= max(abs_tol, rel_tol x gold)."""
    g = gold.copy()
    g["BRAND"], g["COUNTRY"] = g["BRAND"].str.upper().str.strip(), g["COUNTRY"].str.upper().str.strip()
    keep = ["BRAND", "COUNTRY", col] + [c for c in ("EXTERNAL_RELIABILITY", "CONFIDENCE_BAND") if c in pred.columns]
    m = g.merge(pred[keep].drop_duplicates(["BRAND", "COUNTRY"]), on=["BRAND", "COUNTRY"], how="left")
    m = m.rename(columns={col: "PRED"})
    m["GOLD"] = pd.to_numeric(m["EXTERNAL_UNITS"], errors="coerce")
    m["ABS_ERR"] = (m["PRED"] - m["GOLD"]).abs()
    m["STATUS"] = "NOT_SIZED"
    sized = m["PRED"].notna()
    m.loc[sized, "STATUS"] = (m.loc[sized, "ABS_ERR"] <= (rel_tol * m.loc[sized, "GOLD"].abs()).clip(lower=abs_tol)
                              ).map({True: "MATCH", False: "WRONG"})
    n_gold, n_sized, n_match = len(m), int(sized.sum()), int((m["STATUS"] == "MATCH").sum())
    ape = (m.loc[sized & (m["GOLD"] > 0), "ABS_ERR"] / m.loc[sized & (m["GOLD"] > 0), "GOLD"])
    return {"n_gold": n_gold, "n_sized": n_sized, "n_match": n_match,
            "precision": n_match / n_sized if n_sized else None, "precision_ci": wilson(n_match, n_sized),
            "recall": n_match / n_gold if n_gold else None, "recall_ci": wilson(n_match, n_gold),
            "mae": float(m.loc[sized, "ABS_ERR"].mean()) if n_sized else None,
            "median_ape": float(ape.median()) if len(ape) else None}, m


D = load_all()
sow, nba, cov, score = D["sow"], D["nba"], D["cov"], D["score"]
gap, ops, opmap = D["gap"], D["ops"], D["opmap"]
opi = D["opi"]
net_canon, flow, pb = D.get("net_canon"), D.get("flow"), D.get("pb")
cpri = D.get("cpri")
nr = D.get("needs_review")
bp = D.get("bp")
ocand = D.get("ocand")
internal, external, evidence = D["internal"], D["external"], D["evidence"]
jobs, runs = D["jobs"], D["runs"]
FRESH = load_freshness()


def as_of(obj: str) -> str:
    """When a pipeline table last changed (UTC, INFORMATION_SCHEMA.LAST_ALTERED); '—' if unknown."""
    t = FRESH.loc[FRESH["TABLE_NAME"] == obj, "LAST_ALTERED"] if FRESH is not None else pd.Series(dtype=object)
    return "—" if t.empty or pd.isna(t.max()) else t.max().strftime("%Y-%m-%d %H:%M UTC")


def fqn(obj: str) -> str:
    layer = FRESH.loc[FRESH["TABLE_NAME"] == obj, "LAYER"] if FRESH is not None else pd.Series(dtype=object)
    return f"{layer.iloc[0]}.{config.SCHEMA}.{obj}" if len(layer) else obj


def prov(*objs: str) -> None:
    """Source + as-of line under a decision table."""
    st.caption("Source: " + " · ".join(f"{o} (as of {as_of(o)})" for o in objs))


# ── header ───────────────────────────────────────────────────────────────────
st.title("Planet Footprint Intelligence")
st.caption(
    f"**{sow['BRAND'].nunique()} enterprise brands · {gap['COUNTRY'].nunique()} Western-European markets · "
    f"{len(gap):,} brand × country cells** — of which "
    f"**{gap.loc[gap['EXTERNAL_SITES'].notna(), 'BRAND'].nunique()} have a researched external footprint** "
    "(the rest are single-site or service accounts — e.g. a parking garage or a city — with no external footprint "
    "to size). Internal footprint measured from CCL (12 source systems); external market sized by the "
    "citation-gated, grain-corrected, authority-weighted multi-agent pipeline (SerpApi evidence)."
)
hc = st.columns([6, 1], vertical_alignment="center")
loaded = D.get("loaded_at")
hc[0].caption(
    f":material/schedule: **Data as of {as_of('MART_NEXT_BEST_ACTION')}** (reconcile marts last rebuilt) · "
    f"evidence last landed {as_of('FACT_EXTERNAL_EVIDENCE')} · read from Snowflake "
    + (f"at {loaded:%H:%M} UTC" if loaded is not None else "—") + f", cached {CACHE_TTL // 60} min."
)
if hc[1].button(":material/refresh: Refresh", width="stretch",
                help="Re-read every table now (clears the cache). It does not rebuild the marts — "
                     "SP_FI_REFRESH / the build does that."):
    st.cache_data.clear()
    st.rerun()

# ── sidebar: scope + global filters ────────────────────────────────────────────
all_brands = sorted(sow["BRAND"].dropna().unique().tolist())
all_countries = sorted(gap["COUNTRY"].dropna().unique().tolist())
all_verticals = sorted(gap["VERTICAL"].dropna().unique().tolist()) if "VERTICAL" in gap.columns else []
OPVAL_STATES = ["GOLD", "VERIFIED_INTERNAL", "CORROBORATED_CLEAN", "NEEDS_REVIEW", "NO_EXTERNAL"]
# Accounts worth footprint analysis: a researched external footprint OR we already serve them.
# The rest are single-site / service accounts (parking garage, city, hospital) with nothing to size.
footprint_brands = (set(gap.loc[gap["EXTERNAL_SITES"].notna(), "BRAND"].dropna().astype(str))
                    | set(sow.loc[pd.to_numeric(sow["SERVED_STORES"], errors="coerce").fillna(0) > 0,
                                  "BRAND"].dropna().astype(str)))
run_row = runs.iloc[0] if len(runs) else None

with st.sidebar:
    st.subheader("Scope")
    sc = st.columns(3)
    sc[0].metric("Brands", intc(len(all_brands)))
    sc[1].metric("Markets", intc(len(all_countries)))
    sc[2].metric("Cells", intc(len(gap)))
    st.divider()

    st.subheader("Filters")
    st.caption("Leave a filter empty to include everything.")
    f_brands = st.multiselect("Brands", all_brands, default=[], placeholder="All brands")
    f_countries = st.multiselect("Markets", all_countries, default=[], placeholder="All markets")
    f_verticals = st.multiselect("Vertical", all_verticals, default=[], placeholder="All verticals")
    f_rel = st.multiselect(
        "External reliability",
        REL_TIERS,
        default=[], placeholder="All tiers",
    )
    f_opval = st.multiselect("Operator validation", OPVAL_STATES, default=[], placeholder="All states")
    f_actionable = st.toggle("Actionable cells only (whitespace + partial)", value=False)
    f_footprint = st.toggle(
        "Footprint accounts only", value=False,
        help="Show only accounts with a researched external footprint or that Planet already serves "
             f"({len(footprint_brands)} of {len(all_brands)}); hides single-site / service accounts "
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

    st.subheader("Pipeline status")
    st.success("Internal backbone — LIVE (measured)")
    st.success("External evidence — LIVE (grounded)")
    if run_row is not None:
        st.caption(
            f"Last run `{run_row['RUN_ID']}` · {run_row['STATUS']} · "
            f"{intc(run_row['SIGNALS_LANDED'])} signals · {usd(run_row['EST_COST_USD'])}."
        )
    st.caption(
        "Reliability = verify-or-abstain. External facts are citation-confirmed, "
        "grained (country vs global), and tiered by source authority."
    )


def flt_brand(df: pd.DataFrame) -> pd.DataFrame:
    d = df
    if f_brands and "BRAND" in d.columns:
        d = d[d["BRAND"].isin(f_brands)]
    if f_footprint and "BRAND" in d.columns:
        d = d[d["BRAND"].astype(str).isin(footprint_brands)]
    if f_verticals and "VERTICAL" in d.columns:
        d = d[d["VERTICAL"].isin(f_verticals)]
    return d


def flt_cell(df: pd.DataFrame) -> pd.DataFrame:
    d = df
    if f_brands and "BRAND" in d.columns:
        d = d[d["BRAND"].isin(f_brands)]
    if f_footprint and "BRAND" in d.columns:
        d = d[d["BRAND"].astype(str).isin(footprint_brands)]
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


def dl(df: pd.DataFrame, label: str, fname: str, src: str | None = None):
    """CSV download; a decision table passes src so every exported row carries its source table + as-of."""
    out = df.assign(SOURCE_TABLE=fqn(src), DATA_AS_OF=as_of(src)) if src else df
    st.download_button(f":material/download: {label}", out.to_csv(index=False).encode("utf-8"),
                       fname, "text/csv", width="stretch")


# ── headline KPIs (respect brand filter) ───────────────────────────────────────
sow_f = flt_brand(sow)
gap_f = flt_cell(gap)
# Served-basis toggle: the active served/gap columns drive the KPIs + single-metric views
# (maps, scatter). Tables show both bases side by side. Falls back to multisource if the
# single-source columns are absent (app loaded before the mart rebuild).
_SINGLE = str(served_basis).startswith("Single")


def abcol(df, single_name, multi_name):
    """Active column for the chosen served basis, with a safe multisource fallback."""
    return single_name if (_SINGLE and df is not None and single_name in df.columns) else multi_name


SERVED_COL = abcol(sow_f, "SERVED_SINGLESOURCE", "SERVED_STORES")
GAPSITES_COL = abcol(gap_f, "GAP_SITES_SINGLESOURCE", "GAP_SITES")
GAPVAL_COL = abcol(gap_f, "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE", "GAP_VALUE_ILLUSTRATIVE_EUR")
PEN_COL = abcol(gap_f, "PENETRATION_PCT_SINGLESOURCE", "PENETRATION_PCT")
COV_COL = abcol(gap_f, "COVERAGE_STATE_SINGLESOURCE", "COVERAGE_STATE")
_bt = "3C" if _SINGLE else "all-src"
served_total = int(sow_f[SERVED_COL].sum())
rev_total = float(sow_f["REV_TTM_EUR"].sum())
ext_total = int(sow_f["EXTERNAL_SITES"].sum())
gap_total = int(gap_f[gap_f[GAPSITES_COL] > 0][GAPSITES_COL].sum())
gap_val = float(gap_f[GAPVAL_COL].sum())
ws_cells = int((gap_f[COV_COL] == "WHITESPACE").sum())
sized_cells = int(gap_f["EXTERNAL_RELIABILITY"].notna().sum())
high_auth = int((gap_f["EXTERNAL_RELIABILITY"] == "HIGH_AUTHORITY").sum())
low_src = int((gap_f["EXTERNAL_RELIABILITY"] == "LOW_SOURCE_REVIEW").sum())

k = st.columns(8)
k[0].metric(f"Served stores ({_bt})", intc(served_total), help=f"Basis: {served_basis}. Internal footprint from CCL.")
k[1].metric("TTM book revenue", eur(rev_total))
k[2].metric("External market sites", intc(ext_total), help="Citation-gated, grain-corrected.")
k[3].metric(f"Gap sites ({_bt})", intc(gap_total), help="External sites in cells we don't fully serve.")
k[4].metric(f"Illustrative gap value ({_bt})", eur(gap_val))
k[5].metric(f"Whitespace cells ({_bt})", intc(ws_cells))
k[6].metric("High-authority cells", f"{high_auth}/{sized_cells}")
k[7].metric("Flagged for review", intc(low_src), help="LOW_SOURCE_REVIEW — weak source, verify before use.")
st.caption(f":material/info: Served basis: **{served_basis}** — drives the KPIs above, the maps and single-metric "
           "views. Decision tables show the all-sources and 3C single-source columns side by side.")

# Confidence + conflicts up front, straight from the strict tiers / bands the reconcile marts publish (09).
conf_f = gap_f[gap_f["EXTERNAL_RELIABILITY"] == "CONFLICTED"]
n_conflicted, conflicted_val = len(conf_f), float(conf_f[GAPVAL_COL].sum())
trusted_val = float(gap_f.loc[gap_f["EXTERNAL_RELIABILITY"].map(BUCKET) == "trusted", GAPVAL_COL].sum())
has_band = has(gap_f, "CONFIDENCE_BAND")
hi_val = float(gap_f.loc[gap_f["CONFIDENCE_BAND"] == "HIGH", GAPVAL_COL].sum()) if has_band else None
n_hi = int((gap_f["CONFIDENCE_BAND"] == "HIGH").sum()) if has_band else None


def share_of_gap(v) -> str | None:
    return f"{v / gap_val * 100:.0f}% of gap value" if v is not None and gap_val else None


with isolate("Confidence KPIs"):
    k2 = st.columns(5)
    k2[0].metric("HIGH-confidence cells", f"{n_hi}/{sized_cells}" if has_band else "—",
                 help="confidence_band = HIGH (heuristic, uncalibrated — see Corroboration & confidence).")
    k2[1].metric("HIGH-confidence gap value", eur(hi_val), delta=share_of_gap(hi_val), delta_color="off",
                 delta_arrow="off")
    k2[2].metric("Trusted gap value", eur(trusted_val), delta=share_of_gap(trusted_val), delta_color="off",
                 delta_arrow="off", help="Strict HIGH_AUTHORITY + CORROBORATED cells.")
    k2[3].metric("CONFLICTED cells", intc(n_conflicted),
                 help="≥2 independent sources disagree; the authority winner is published, adjudicate before quoting.")
    k2[4].metric("CONFLICTED gap value", eur(conflicted_val), delta=share_of_gap(conflicted_val), delta_color="off",
                 delta_arrow="off")

tabs = st.tabs([
    ":material/dashboard: Executive summary",
    ":material/grid_on: Gap & whitespace",
    ":material/public: Country map",
    ":material/storefront: Brand deep-dive",
    ":material/pie_chart: Share of wallet",
    ":material/badge: Commercial coverage",
    ":material/hub: Operator portfolio",
    ":material/rocket_launch: Next best action",
    ":material/leaderboard: Top-10 explorer",
    ":material/verified: Data quality",
    ":material/description: Report generator",
    ":material/fact_check: Corroboration & confidence",
    ":material/filter_alt: Research funnel",
    ":material/handshake: Operating model & plays",
    ":material/checklist: Data completeness",
    ":material/verified_user: Operator intelligence",
    ":material/table_view: Priority matrix",
    ":material/groups: Operator roster",
    ":material/table_chart: Analyst workbench",
])
# Warm-intro site floor in force when the NBA mart was built (09: FP_WARM_INTRO_MIN_SITES); None on older marts.
wi_floor = (int(nba["WARM_INTRO_MIN_SITES"].dropna().iloc[0])
            if has(nba, "WARM_INTRO_MIN_SITES") and nba["WARM_INTRO_MIN_SITES"].notna().any() else None)
floor_txt = f"≥{wi_floor} of the brand's served sites" if wi_floor else "the 09 minimum-site floor"

# ═══════════════════════════════════════════════════════════════════════════════
# 1 · EXECUTIVE SUMMARY
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[0], "Executive summary"):
    n0 = flt_brand(nba).sort_values("PRIORITY_RANK")
    lead = n0.iloc[0] if len(n0) else None
    so_what(
        f"{eur(gap_val)} of illustrative gap across "
        f"{intc(gap_f.loc[gap_f['GAP_VALUE_ILLUSTRATIVE_EUR'] > 0, 'BRAND'].nunique())} brands"
        + (f"; start with {lead['BRAND']} ({eur(lead['GAP_VALUE_ILLUSTRATIVE_EUR'])})" if lead is not None else "")
        + (f". {share_of_gap(hi_val)} is HIGH-confidence" if share_of_gap(hi_val) else "")
        + f"; {intc(n_conflicted)} CONFLICTED cells ({eur(conflicted_val)}) need adjudication before quoting."
    )
    st.caption(
        "Every external figure below is citation-confirmed, grain-corrected and source-authority-weighted — "
        "measured-or-abstained, never estimated. Each cell carries its own reliability tier (shown throughout)."
    )
    st.write("")

    st.markdown("##### Brand priority — board with #1 market, golden relationship & next-best action")
    if bp is None or not len(bp):
        st.caption("V_BRAND_PRIORITY unavailable — run sql/operator_intel/08_playbook.sql.")
    else:
        _bpf = flt_brand(bp)
        bpd = (_bpf if len(_bpf) else bp).sort_values("PRIORITY_RANK")
        st.dataframe(
            bpd[["PRIORITY_RANK", "BRAND", "TOP_MARKET", "REV_TTM_EUR", "SERVED_STORES", "EXTERNAL_SITES",
                 "GAP_SITES", "PENETRATION_PCT_CAPPED", "REV_PER_STORE_EUR", "GAP_VALUE_EUR",
                 "DOMINANT_RELATIONSHIP", "STATUS", "COMMERCIAL_APPROACH"]],
            width="stretch", hide_index=True, height=520,
            column_config={
                "PRIORITY_RANK": st.column_config.NumberColumn("Priority", format="%d"),
                "BRAND": "Brand", "TOP_MARKET": "Mkt",
                "REV_TTM_EUR": st.column_config.NumberColumn("Rev TTM", format=EUR_FMT),
                "SERVED_STORES": st.column_config.NumberColumn("Serv*", format=NUM_FMT),
                "EXTERNAL_SITES": st.column_config.NumberColumn("Ext*", format=NUM_FMT),
                "GAP_SITES": st.column_config.NumberColumn("Gap*", format=NUM_FMT),
                "PENETRATION_PCT_CAPPED": st.column_config.NumberColumn("Pen*", format="%.0f%%"),
                "REV_PER_STORE_EUR": st.column_config.NumberColumn("€/store", format=EUR_FMT),
                "GAP_VALUE_EUR": st.column_config.NumberColumn("Opp.*", format=EUR_FMT),
                "DOMINANT_RELATIONSHIP": "Rel. (golden)", "STATUS": "Status",
                "COMMERCIAL_APPROACH": st.column_config.TextColumn("Recommended commercial action", width="large"),
            })
        st.caption("Serv*/Ext*/Gap*/Pen*/€store/Opp* are for the #1 market (Mkt), not brand-wide. €/store = rate "
                   "used to value a new store there (realized where we serve it, else the brand median). Brand-wide "
                   "total + a low–high sizing band are in the expander below. Pen* capped at 100 (grain-safe). "
                   "Source: V_BRAND_PRIORITY.")
        dl(bpd, "Export brand priority", "footprint_brand_priority.csv", src="V_BRAND_PRIORITY")
        with st.expander("Opportunity basis & brand-wide context", expanded=False):
            _who = bpd["BRAND"].astype(str).tolist()
            _pick = st.selectbox("Brand", _who, key="intel_bp_basis", format_func=lambda s: str(s).title())
            _r = bpd[bpd["BRAND"].astype(str) == _pick].iloc[0]
            _basis = _r.get("TOP_MARKET_RPE_BASIS") or "—"
            st.markdown(
                f"**{str(_pick).title()} — {str(_r.get('TOP_MARKET') or '—').title()}:** top-market opportunity "
                f"{eur(_r.get('GAP_VALUE_EUR'))} (range {eur(_r.get('TOP_MARKET_OPP_LOW_EUR'))} – "
                f"{eur(_r.get('TOP_MARKET_OPP_HIGH_EUR'))}) · brand-wide {eur(_r.get('BRAND_TOTAL_GAP_VALUE_EUR'))} "
                f"across {intc(_r.get('BRAND_TOTAL_GAP'))} sites · €/store basis **{_basis}**")
            if _basis == "BRAND_MEDIAN":
                st.caption("€/store = the brand's median market rate (we don't serve this market yet, so there is no "
                           "local realized rate). A brand's blended €/store can be distorted by served markets with "
                           "incomplete revenue feeds (e.g. a large market reporting near-zero revenue), so the robust "
                           "median is used for sizing.")
    st.write("")

    cL, cR = st.columns([5, 4])
    with cL:
        st.markdown(f"##### Cell coverage across the {len(gap)}-cell grid")
        cov_cnt = (gap_f.groupby("COVERAGE_STATE").size().reset_index(name="n")
                   .sort_values("n", ascending=False))
        fig = px.pie(cov_cnt, names="COVERAGE_STATE", values="n", hole=0.62,
                     color="COVERAGE_STATE", color_discrete_map=STATE_COLOR)
        fig.update_traces(textinfo="label+value", textposition="outside")
        fig.update_layout(**LAY, height=330, showlegend=False, margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, width="stretch")
        st.caption("WHITESPACE = external presence, zero internal (pure opportunity). "
                   "PARTIAL = under-served. SATURATED = we serve ≥ the external estimate. NO_EXTERNAL = no usable external figure.")
    with cR:
        st.markdown("##### Top brands by illustrative gap value · coloured by evidence confidence")
        topg = flt_brand(nba).sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False).head(10).copy()
        if has(topg, "EVIDENCE_CONFIDENCE_BAND"):
            topg["CONFIDENCE"] = topg["EVIDENCE_CONFIDENCE_BAND"].fillna("n/a")
            fig = px.bar(topg, x="GAP_VALUE_ILLUSTRATIVE_EUR", y="BRAND", orientation="h", color="CONFIDENCE",
                         color_discrete_map={**BAND_COLOR, "n/a": GREY},
                         category_orders={"BRAND": topg["BRAND"].tolist(), "CONFIDENCE": ["HIGH", "MEDIUM", "LOW", "n/a"]},
                         hover_data=[c for c in ("EVIDENCE_CONFIDENCE_SCORE", "CONFLICTED_CELLS") if c in topg.columns])
        else:
            fig = px.bar(topg, x="GAP_VALUE_ILLUSTRATIVE_EUR", y="BRAND", orientation="h",
                         color="GAP_VALUE_ILLUSTRATIVE_EUR", color_continuous_scale="Teal")
        fig.update_layout(**LAY, height=330, yaxis=dict(autorange="reversed"), coloraxis_showscale=False,
                          margin=dict(l=0, r=0, t=10, b=0), xaxis_title="Illustrative gap value (EUR)", yaxis_title="",
                          legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, title=dict(text="")))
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
            "VERTICAL": "Vertical", "brands": "Brands", "served": st.column_config.NumberColumn("Served", format=NUM_FMT),
            "external": st.column_config.NumberColumn("External", format=NUM_FMT),
            "gap": st.column_config.NumberColumn("Gap sites", format=NUM_FMT),
            "rev": st.column_config.NumberColumn("TTM revenue", format=EUR_FMT),
            "gapval": st.column_config.NumberColumn("Illustrative gap value", format=EUR_FMT),
        },
    )
    dl(vv, "Export gap value by vertical", "footprint_gap_by_vertical.csv", src="MART_BRAND_SOW")

# ═══════════════════════════════════════════════════════════════════════════════
# 2 · GAP & WHITESPACE
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[1], "Gap & whitespace"):
    st.subheader("Gap & whitespace — brand × country")
    top_cell = gap_f[gap_f["GAP_SITES"] > 0].sort_values("GAP_SITES", ascending=False).head(1)
    so_what(f"{intc(ws_cells)} whitespace cells (external presence, zero served) and {intc(gap_total)} gap sites in view"
            + "".join(f"; the biggest single cell is {r.BRAND.title()} × {r.COUNTRY.title()} "
                      f"({intc(r.GAP_SITES)} sites, {r.EXTERNAL_RELIABILITY or 'unsized'})"
                      for r in top_cell.itertuples()) + ".")
    st.caption("Per-cell reconciliation of internal served stores vs the externally-sized market. "
               "Switch the metric to see gap, external market, served base, or penetration.")
    hcmode = st.radio("Heatmap", ["Coverage state", "Gap sites", "External sites", "Served stores", "Penetration %"],
                      horizontal=True, label_visibility="collapsed")
    if hcmode == "Coverage state":
        code = {"WHITESPACE": 3, "PARTIAL": 2, "SATURATED": 1, "NO_EXTERNAL": 0}
        hv = gap_f.copy()
        hv["_C"] = hv[COV_COL].map(code).fillna(0)
        rankb = (hv.assign(_A=hv[COV_COL].isin(["WHITESPACE", "PARTIAL"]).astype(int))
                   .groupby("BRAND")["_A"].sum().sort_values(ascending=False))
        nb = int(hv["BRAND"].nunique())
        topn = st.slider("Brands shown (most actionable first)", 10, max(10, nb), min(40, nb), key="hm_state_n")
        keepb = list(rankb.head(topn).index)
        piv = hv[hv["BRAND"].isin(keepb)].pivot_table(index="BRAND", columns="COUNTRY", values="_C", aggfunc="max")
        piv = piv.loc[[b for b in rankb.index if b in piv.index]]
        if piv.empty:
            st.info("No cells match the current filters.")
        else:
            cscale = [[0.0, GREY], [0.34, GREEN], [0.67, AMBER], [1.0, ACCENT]]
            fig = px.imshow(piv, color_continuous_scale=cscale, aspect="auto", zmin=0, zmax=3,
                            labels=dict(color="state"))
            fig.update_layout(**LAY, height=max(320, 20 * len(piv)), margin=dict(l=0, r=0, t=10, b=0),
                              coloraxis_colorbar=dict(title="State", tickvals=[0, 1, 2, 3],
                                  ticktext=["No external", "Saturated", "Partial", "Whitespace"],
                                  thickness=14, len=0.7))
            st.plotly_chart(fig, width="stretch")
            st.caption("Every cell is coloured. **Whitespace** (external presence, we serve none) = the opportunity; "
                       "**grey** = brand not present in that market (no external footprint found).")
    else:
        colmap = {"Gap sites": (GAPSITES_COL, "Reds"), "External sites": ("EXTERNAL_SITES", "Blues"),
                  "Served stores": (SERVED_COL, "Greens"), "Penetration %": (PEN_COL, "RdYlGn")}
        vcol, scale = colmap[hcmode]
        hv = gap_f.copy()
        rankb = hv.groupby("BRAND")[vcol].sum().sort_values(ascending=False)
        rankb = rankb[rankb > 0]
        if not len(rankb):
            st.info("No cells with this metric in view.")
        else:
            topn = st.slider("Brands shown (ranked by this metric)", 10, max(10, len(rankb)),
                             min(40, len(rankb)), key="hm_num_n")
            keepb = list(rankb.head(topn).index)
            piv = hv[hv["BRAND"].isin(keepb)].pivot_table(index="BRAND", columns="COUNTRY", values=vcol, aggfunc="sum")
            piv = piv.loc[[b for b in rankb.index if b in piv.index]]
            fig = px.imshow(piv, color_continuous_scale=scale, aspect="auto", labels=dict(color=hcmode))
            fig.update_layout(**LAY, height=max(320, 20 * len(piv)), margin=dict(l=0, r=0, t=10, b=0),
                              coloraxis_colorbar=dict(title=hcmode, thickness=14, len=0.7))
            st.plotly_chart(fig, width="stretch")
            st.caption(f"Top {len(piv)} brands by {hcmode.lower()} (of {hv['BRAND'].nunique()} in view). "
                       "Blank = brand not present in that market.")

    st.markdown(f"##### The {len(gap)}-cell grid — per-cell state, sizing, confidence and source authority")
    grid_show = gap_f[[c for c in ["BRAND", "COUNTRY", "SERVED_STORES", "SERVED_SINGLESOURCE", "EXTERNAL_SITES",
                                   "EXTERNAL_SITES_LOW", "EXTERNAL_SITES_HIGH", "GAP_SITES", "GAP_SITES_SINGLESOURCE",
                                   "PENETRATION_PCT", "PENETRATION_PCT_SINGLESOURCE", "COVERAGE_STATE",
                                   "COVERAGE_STATE_SINGLESOURCE", "EXTERNAL_RELIABILITY", "CONFIDENCE_BAND",
                                   "SOURCE_TIER", "N_SOURCES", "AS_OF_YEAR", "GAP_VALUE_ILLUSTRATIVE_EUR",
                                   "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE", "SOURCE_URL"] if c in gap_f.columns]].copy()
    grid_show = grid_show.sort_values(["GAP_SITES", "EXTERNAL_SITES"], ascending=False)
    st.dataframe(
        tint(grid_show), width="stretch", hide_index=True, height=360,
        column_config={
            "SERVED_STORES": st.column_config.NumberColumn("Served (all)", format=NUM_FMT),
            "SERVED_SINGLESOURCE": st.column_config.NumberColumn("Served (3C)", format=NUM_FMT),
            "EXTERNAL_SITES": st.column_config.NumberColumn("External", format=NUM_FMT),
            "EXTERNAL_SITES_LOW": st.column_config.NumberColumn("Ext low", format=NUM_FMT),
            "EXTERNAL_SITES_HIGH": st.column_config.NumberColumn("Ext high", format=NUM_FMT),
            "GAP_SITES": st.column_config.NumberColumn("Gap (all)", format=NUM_FMT),
            "GAP_SITES_SINGLESOURCE": st.column_config.NumberColumn("Gap (3C)", format=NUM_FMT),
            "PENETRATION_PCT": st.column_config.NumberColumn("Pen % (all)", format="%.0f%%"),
            "PENETRATION_PCT_SINGLESOURCE": st.column_config.NumberColumn("Pen % (3C)", format="%.0f%%"),
            "COVERAGE_STATE": "State (all)", "COVERAGE_STATE_SINGLESOURCE": "State (3C)",
            "EXTERNAL_RELIABILITY": "Reliability", "SOURCE_TIER": "Tier",
            "N_SOURCES": st.column_config.NumberColumn("# src", format=NUM_FMT),
            "AS_OF_YEAR": st.column_config.NumberColumn("As-of", format="%d"),
            "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value (all)", format=EUR_FMT),
            "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE": st.column_config.NumberColumn("Gap value (3C)", format=EUR_FMT),
            "SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
        },
    )
    st.caption("(all) = all-sources multisource (distinct store addresses). (3C) = single-source, distinct 3C UIDs "
               "at the last completed month — the commercial headline definition. Both shown so the gap is auditable "
               "under either lens.")
    prov("MART_GAP_CELL")
    dl(grid_show, "Export cell grid (filtered)", "footprint_gap_grid.csv", src="MART_GAP_CELL")

# ═══════════════════════════════════════════════════════════════════════════════
# 3 · COUNTRY MAP (Europe choropleth)
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[2], "Country map"):
    st.subheader("European market view")
    st.caption("Aggregated across the brands in scope. Hover a country for its served / external / gap split.")
    mopt = st.radio("Map metric", ["Gap sites", "External sites", "Served stores", "Whitespace cells"],
                    horizontal=True, label_visibility="collapsed")
    cmap = {"Gap sites": ("GAP_SITES", "YlOrRd"), "External sites": ("EXTERNAL_SITES", "Blues"),
            "Served stores": ("SERVED_STORES", "Greens"), "Whitespace cells": ("IS_WS", "Purples")}
    mcol, mscale = cmap[mopt]
    g = gap_f.copy()
    g["IS_WS"] = (g[COV_COL] == "WHITESPACE").astype(int)
    agg = (g.groupby("COUNTRY").agg(GAP_SITES=(GAPSITES_COL, "sum"), EXTERNAL_SITES=("EXTERNAL_SITES", "sum"),
                                    SERVED_STORES=(SERVED_COL, "sum"), IS_WS=("IS_WS", "sum"),
                                    brands=("BRAND", "nunique")).reset_index())
    agg["CMAP"] = titlecountry(agg["COUNTRY"])
    if len(agg) and agg["GAP_SITES"].sum() > 0:
        tc = agg.sort_values("GAP_SITES", ascending=False).iloc[0]
        so_what(f"{tc['CMAP']} carries the most gap: {intc(tc['GAP_SITES'])} sites "
                f"({pct(tc['GAP_SITES'] / agg['GAP_SITES'].sum())} of the gap in view) across {intc(tc['brands'])} brands.")
    cl, cr = st.columns([5, 3])
    with cl:
        if agg.empty:
            st.info("No cells match the current filters.")
        else:
            rgb = _RAMP.get(mscale, (49, 130, 206))
            vmap = {r["CMAP"]: float(r[mcol]) for _, r in agg.iterrows() if pd.notna(r[mcol])}
            deck = deck_choropleth(vmap, base_rgb=rgb, label=mopt.lower(), fmt=lambda v: f"{int(v):,}")
            if deck is None:
                st.info("Country geometry asset missing (world_countries.geo.json) — see the ranking at right.")
            else:
                st.pydeck_chart(deck, height=560)
    with cr:
        st.markdown("##### Country ranking")
        rank = agg.sort_values(mcol, ascending=False)[["COUNTRY", "SERVED_STORES", "EXTERNAL_SITES",
                                                        "GAP_SITES", "IS_WS", "brands"]]
        st.dataframe(
            rank, width="stretch", hide_index=True, height=520,
            column_config={
                "COUNTRY": "Market", "SERVED_STORES": st.column_config.NumberColumn("Served", format=NUM_FMT),
                "EXTERNAL_SITES": st.column_config.NumberColumn("External", format=NUM_FMT),
                "GAP_SITES": st.column_config.NumberColumn("Gap", format=NUM_FMT),
                "IS_WS": st.column_config.NumberColumn("Whitespace", format=NUM_FMT),
                "brands": "Brands",
            },
        )
    dl(rank, "Export country ranking", "footprint_country_ranking.csv", src="MART_GAP_CELL")

# ═══════════════════════════════════════════════════════════════════════════════
# 4 · BRAND DEEP-DIVE
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[3], "Brand deep-dive"):
    st.subheader("Brand deep-dive")
    if f_brands:
        _def_idx = all_brands.index(f_brands[0])
    else:
        _by_val = sow.sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False, na_position="last")
        _default_brand = _by_val["BRAND"].iloc[0] if len(_by_val) else all_brands[0]
        _def_idx = all_brands.index(_default_brand) if _default_brand in all_brands else 0
    bsel = st.selectbox("Brand", all_brands, index=_def_idx)
    brow = sow[sow["BRAND"] == bsel].iloc[0]
    nrow = nba[nba["BRAND"] == bsel]
    nrow = nrow.iloc[0] if len(nrow) else None
    bcells = gap[gap["BRAND"] == bsel].copy()
    top_mkt = bcells[bcells["GAP_SITES"] > 0].sort_values("GAP_SITES", ascending=False).head(1)
    band = nrow.get("EVIDENCE_CONFIDENCE_BAND") if nrow is not None else None
    n_cf = nrow.get("CONFLICTED_CELLS") if nrow is not None else None
    so_what(f"{bsel}: {intc(brow['GAP_SITES'])} gap sites worth {eur(brow.get('GAP_VALUE_ILLUSTRATIVE_EUR'))}"
            + "".join(f", biggest in {r.COUNTRY.title()} ({intc(r.GAP_SITES)} sites)" for r in top_mkt.itertuples())
            + (f"; evidence confidence {band}" if isinstance(band, str) else "")
            + (f" with {intc(n_cf)} CONFLICTED cell(s)" if n_cf is not None and pd.notna(n_cf) and n_cf > 0 else "")
            + ".")

    m = st.columns(6)
    m[0].metric("Vertical", str(brow["VERTICAL"]))
    m[1].metric("Served stores", intc(brow["SERVED_STORES"]))
    m[2].metric("External market", intc(brow["EXTERNAL_SITES"]))
    m[3].metric("Gap sites", intc(brow["GAP_SITES"]))
    m[4].metric("Penetration", "—" if pd.isna(brow["PENETRATION_PCT"]) else f"{brow['PENETRATION_PCT']:.0f}%")
    m[5].metric("Illustrative gap value", eur(brow.get("GAP_VALUE_ILLUSTRATIVE_EUR")))

    st.markdown("##### Market priority — all markets, re-rankable by basis")
    st.caption("Every market this brand operates in, ranked. Priority (composite) is a transparent 0–100 blend: "
               "gap value 40% · unserved 20% · operator readiness 25% · toehold 15%, and is 0 where there is no "
               "gap (a market we already serve fully) — so a good operator alone can't out-rank a real gap. "
               "Markets with no external market size show a blank composite and sort last. Source: V_CELL_PRIORITY.")
    if cpri is None or not len(cpri):
        st.caption("V_CELL_PRIORITY unavailable — run sql/operator_intel/07_unified_views.sql.")
    else:
        bpri = cpri[cpri["BRAND"] == bsel].copy()
        pbasis = st.radio("Rank by", ["Priority (composite)", "Gap value (€)", "Unserved sites",
                                      "Operator readiness", "Toehold (expand where we serve)"],
                          horizontal=True, key="intel_cpri_basis")
        pcol = {"Priority (composite)": "COMPOSITE_PRIORITY", "Gap value (€)": "C_GAP_VALUE",
                "Unserved sites": "C_UNSERVED", "Operator readiness": "C_OPERATOR",
                "Toehold (expand where we serve)": "C_TOEHOLD"}[pbasis]
        bpri = bpri.sort_values([pcol, "RANK_IN_BRAND"], ascending=[False, True], na_position="last")
        n_sized = int(bpri["COMPOSITE_PRIORITY"].notna().sum())
        if n_sized == 0:
            st.info(f"No external market evidence (store counts or operators) was found for "
                    f"**{str(bsel).title()}** in any market, so composite priority is blank. The table shows "
                    "where Planet already serves this brand (internal coverage) — there is no sized cross-sell gap to rank.")
        st.dataframe(
            bpri[["COUNTRY", "COVERAGE_STATE", "SERVED_STORES", "EXTERNAL_SITES", "GAP_SITES", "GAP_VALUE_EUR",
                  "PENETRATION_PCT", "COMPOSITE_PRIORITY", "C_GAP_VALUE", "C_UNSERVED", "C_OPERATOR", "C_TOEHOLD",
                  "OPERATOR_NAME", "OPERATOR_VALIDATION_STATE", "GAP_SOURCE_URL"]],
            width="stretch", hide_index=True, height=560,
            column_config={
                "COUNTRY": "Market",
                "COVERAGE_STATE": "State",
                "SERVED_STORES": st.column_config.NumberColumn("We serve", format=NUM_FMT),
                "EXTERNAL_SITES": st.column_config.NumberColumn("Market size", format=NUM_FMT),
                "GAP_SITES": st.column_config.NumberColumn("Gap", format=NUM_FMT),
                "GAP_VALUE_EUR": st.column_config.NumberColumn("Gap €", format=EUR_FMT),
                "PENETRATION_PCT": st.column_config.NumberColumn("Pen %", format="%.0f%%"),
                "COMPOSITE_PRIORITY": st.column_config.ProgressColumn("Priority", format="%.0f",
                                                                      min_value=0, max_value=100),
                "C_GAP_VALUE": st.column_config.NumberColumn("Gap-val", format="%.2f"),
                "C_UNSERVED": st.column_config.NumberColumn("Unserved", format="%.2f"),
                "C_OPERATOR": st.column_config.NumberColumn("Operator", format="%.2f"),
                "C_TOEHOLD": st.column_config.NumberColumn("Toehold", format="%.2f"),
                "OPERATOR_NAME": "Operator (this market)",
                "OPERATOR_VALIDATION_STATE": "Validation",
                "GAP_SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
            },
        )
        st.caption(f"All {len(bpri)} markets for {str(bsel).title()} — {n_sized} with a sized external "
                   "opportunity (ranked first); the rest show internal coverage only.")

    if nrow is not None:
        st.markdown(
            f"**AE owner:** {nrow['AE_OWNER'] or '—'}  ·  **Coverage:** {nrow['COVERAGE_STATE']}  ·  "
            f"**Reliability tier:** {nrow['RELIABILITY_TIER']}  ·  "
            f"**Warm intro (09 picks, {floor_txt}):** operator {nrow['TOP_CROSS_BRAND_OPERATOR'] or '—'} · "
            f"parent group {nrow.get('TOP_PARENT_GROUP') or '—'}  ·  "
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
        st.markdown("##### Per-cell evidence, confidence & source authority")
        ev = bcells[[c for c in ["COUNTRY", "EXTERNAL_SITES", "GAP_SITES", "COVERAGE_STATE", "EXTERNAL_RELIABILITY",
                                 "CONFIDENCE_BAND", "SOURCE_TIER", "AS_OF_YEAR", "SOURCE_URL"] if c in bcells.columns]].copy()
        ev = ev.sort_values("GAP_SITES", ascending=False)
        st.dataframe(
            tint(ev), width="stretch", hide_index=True, height=430,
            column_config={
                "COUNTRY": "Market", "EXTERNAL_SITES": st.column_config.NumberColumn("External", format=NUM_FMT),
                "GAP_SITES": st.column_config.NumberColumn("Gap", format=NUM_FMT),
                "COVERAGE_STATE": "State", "EXTERNAL_RELIABILITY": "Reliability", "SOURCE_TIER": "Tier",
                "CONFIDENCE_BAND": "Confidence",
                "AS_OF_YEAR": st.column_config.NumberColumn("As-of", format="%d"),
                "SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
            },
        )
    prov("MART_GAP_CELL", "MART_NEXT_BEST_ACTION")
    dl(bcells, f"Export {bsel} cells", f"footprint_{bsel.replace(' ', '_').lower()}.csv", src="MART_GAP_CELL")

# ═══════════════════════════════════════════════════════════════════════════════
# 5 · SHARE OF WALLET
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[4], "Share of wallet"):
    st.subheader("Share of wallet — penetration & modelled opportunity")
    st.caption("Penetration = served ÷ externally-sized market. The unserved split is the modelled "
               "opportunity; low/high bands come from the evidence range, tiered by reliability.")
    sdf = flt_brand(sow).copy()
    sdf["UNSERVED"] = (sdf["EXTERNAL_SITES"].fillna(0) - sdf["SERVED_STORES"].fillna(0)).clip(lower=0)
    # golden external operator intelligence: dominant relationship + commercial approach per brand
    if pb is not None and len(pb) and "DOMINANT_RELATIONSHIP" in pb.columns:
        sdf = sdf.merge(pb[["BRAND", "DOMINANT_RELATIONSHIP", "COMMERCIAL_APPROACH"]].drop_duplicates("BRAND"),
                        on="BRAND", how="left")
    for _c in ("DOMINANT_RELATIONSHIP", "COMMERCIAL_APPROACH"):
        if _c not in sdf.columns:
            sdf[_c] = None
    so_what(f"{intc((sdf['PENETRATION_PCT'] < 50).sum())} of {len(sdf)} brands are under 50% penetrated (the largest "
            f"modelled headroom); {intc((sdf['PENETRATION_PCT'] >= 100).sum())} sit at or above 100% "
            "(saturated, or the external count is low).")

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
             "PENETRATION_PCT", "REV_TTM_EUR", "REV_PER_STORE_EUR", "GAP_VALUE_ILLUSTRATIVE_EUR",
             "DOMINANT_RELATIONSHIP", "SOW_STATE", "COMMERCIAL_APPROACH"]],
        width="stretch", hide_index=True,
        column_config={
            "BRAND": "Brand", "VERTICAL": "Vertical",
            "SERVED_STORES": st.column_config.NumberColumn("Served", format=NUM_FMT),
            "SERVED_COUNTRIES": st.column_config.NumberColumn("Markets", format=NUM_FMT),
            "EXTERNAL_SITES": st.column_config.NumberColumn("External", format=NUM_FMT),
            "GAP_SITES": st.column_config.NumberColumn("Gap", format=NUM_FMT),
            "PENETRATION_PCT": st.column_config.ProgressColumn("Penetration", format="%.0f%%",
                                                              min_value=0, max_value=200),
            "REV_TTM_EUR": st.column_config.NumberColumn("TTM revenue", format=EUR_FMT),
            "REV_PER_STORE_EUR": st.column_config.NumberColumn("Rev / store", format=EUR_FMT),
            "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Opp. (gap €)", format=EUR_FMT),
            "DOMINANT_RELATIONSHIP": st.column_config.TextColumn("Rel. (golden)"),
            "SOW_STATE": "Status",
            "COMMERCIAL_APPROACH": st.column_config.TextColumn("Recommended commercial action", width="large"),
        },
    )
    dl(sdf, "Export share-of-wallet", "footprint_share_of_wallet.csv", src="MART_BRAND_SOW")

# ═══════════════════════════════════════════════════════════════════════════════
# 6 · COMMERCIAL COVERAGE
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[5], "Commercial coverage"):
    st.subheader("Commercial coverage & assignment")
    st.caption("Which AE owns each brand, and where ownership is unassigned (gaps to close before activation).")
    cdf = flt_brand(cov).copy()
    gaps = cdf[cdf["COVERAGE_STATE"] == "OWNERSHIP_GAP"]
    brand_gap = flt_brand(nba).drop_duplicates("BRAND").set_index("BRAND")["GAP_VALUE_ILLUSTRATIVE_EUR"]
    so_what(f"{len(gaps)} brand(s) have no AE owner and hold {eur(brand_gap.reindex(gaps['BRAND']).sum())} of "
            "illustrative gap — assign them before activation." if len(gaps)
            else "Every brand in view has an AE owner — activation can start from the Next best action board.")
    cc = st.columns(3)
    cc[0].metric("Brands owned", intc((cdf["COVERAGE_STATE"] != "OWNERSHIP_GAP").sum()))
    cc[1].metric("Ownership gaps", intc(len(gaps)))
    cc[2].metric("AEs active", intc(cdf["AE_OWNER"].nunique()))
    if len(gaps):
        _gv = brand_gap.reindex(gaps["BRAND"]).fillna(0).sort_values(ascending=False)
        _named = [f"{str(b).title()} ({eur(v)})" for b, v in _gv.head(8).items() if v > 0]
        _unsized = int((_gv <= 0).sum())
        st.warning(f"**{len(gaps)} ownership gaps** (opportunity, no AE owner). "
                   + ("Highest illustrative gap value: " + ", ".join(_named) + ". " if _named else "")
                   + (f"The other {_unsized} are single-site / service accounts with no sized external footprint. "
                      if _unsized else "")
                   + "Full list in the table below.")

    cl, cr = st.columns([3, 2])
    with cl:
        st.dataframe(
            cdf[["BRAND", "VERTICAL", "AE_OWNER", "COVERAGE_STATE", "SERVED_STORES", "REV_TTM_EUR"]],
            width="stretch", hide_index=True, height=440,
            column_config={
                "BRAND": "Brand", "VERTICAL": "Vertical", "AE_OWNER": "AE owner", "COVERAGE_STATE": "State",
                "SERVED_STORES": st.column_config.NumberColumn("Served", format=NUM_FMT),
                "REV_TTM_EUR": st.column_config.NumberColumn("TTM revenue", format=EUR_FMT),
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
    prov("MART_COMMERCIAL_COVERAGE")
    dl(cdf, "Export commercial coverage", "footprint_commercial_coverage.csv", src="MART_COMMERCIAL_COVERAGE")

    st.markdown("##### Territory heatmap — illustrative gap value by AE owner × market")
    ae_of = cov.drop_duplicates("BRAND").set_index("BRAND")["AE_OWNER"]
    tg = gap_f.assign(AE_OWNER=gap_f["BRAND"].map(ae_of).fillna("UNASSIGNED"))
    terr = tg.pivot_table(index="AE_OWNER", columns="COUNTRY", values="GAP_VALUE_ILLUSTRATIVE_EUR",
                          aggfunc="sum", fill_value=0)
    if terr.empty or not (terr.to_numpy() > 0).any():
        st.info("No illustrative gap value in the cells that match the current filters.")
    else:
        terr = terr.loc[terr.sum(axis=1).sort_values(ascending=False).index]
        terr = terr[terr.sum(axis=0).sort_values(ascending=False).index]
        terr.columns = titlecountry(pd.Series(terr.columns)).tolist()
        fig = px.imshow(terr, color_continuous_scale="YlOrRd", aspect="auto", labels=dict(color="gap €", x="", y=""))
        fig.update_layout(**LAY, height=max(260, 34 * len(terr) + 120), margin=dict(l=0, r=0, t=10, b=0),
                          coloraxis_colorbar=dict(title="gap €", thickness=14, len=0.7))
        st.plotly_chart(fig, width="stretch")
        hot = terr.stack().sort_values(ascending=False).head(1)
        st.caption("Rows = AE owner from MART_COMMERCIAL_COVERAGE (UNASSIGNED = ownership gap); cells = sum of "
                   "MART_GAP_CELL illustrative gap value for that AE's brands in the market. Hottest territory: "
                   + "; ".join(f"{a} × {c} ({eur(v)})" for (a, c), v in hot.items()) + ".")
        dl(terr.reset_index(), "Export territory heatmap", "footprint_territory_heatmap.csv", src="MART_GAP_CELL")

# ═══════════════════════════════════════════════════════════════════════════════
# 7 · OPERATOR PORTFOLIO
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[6], "Operator portfolio"):
    st.subheader("Operator portfolio map — who to contact")
    st.caption("Operators Planet already serves that run more than one of our brands: one warm "
               "introduction can cover a whole portfolio. Contact these before any cold approach.")
    xb = ops[ops["IS_CROSS_BRAND_OPERATOR"] == True].copy() if "IS_CROSS_BRAND_OPERATOR" in ops.columns else ops.copy()
    nb_f = flt_brand(nba)
    n_pick = int((nb_f["TOP_CROSS_BRAND_OPERATOR"].notna()
                  | (nb_f["TOP_PARENT_GROUP"].notna() if "TOP_PARENT_GROUP" in nb_f.columns else False)).sum())
    so_what(f"{intc(len(xb))} operators we already serve run 2+ of our brands; {n_pick} of {len(nb_f)} brands carry a "
            f"warm-intro pick on the Next best action board (09: never the brand's own family, {floor_txt}).")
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
            "BRANDS_SERVED": st.column_config.NumberColumn("Brands", format=NUM_FMT),
            "COUNTRIES_SERVED": st.column_config.NumberColumn("Markets", format=NUM_FMT),
            "TOTAL_SITES": st.column_config.NumberColumn("Sites", format=NUM_FMT),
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
    st.caption("Owned-vs-franchised per brand x market now comes from OPERATING_MODEL evidence (UNKNOWN-dominant "
               "until the research lane captures it) and parent groups from the Salesforce ultimate-parent "
               "resolution — see the Operating model & plays tab.")
    prov("MART_OPERATOR_OPPORTUNITIES", "OPERATOR_MAP")
    dl(disp, "Export operators", "footprint_operators.csv", src="MART_OPERATOR_OPPORTUNITIES")

# ═══════════════════════════════════════════════════════════════════════════════
# 8 · NEXT BEST ACTION
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[7], "Next best action"):
    st.subheader("Next best action & approach plan")
    ndf = flt_brand(nba).sort_values("PRIORITY_RANK")
    if len(ndf):
        top10 = ndf.head(10)
        weak = (int(((top10["EVIDENCE_CONFIDENCE_BAND"] == "LOW") | (top10["CONFLICTED_CELLS"].fillna(0) > 0)).sum())
                if has(top10, "EVIDENCE_CONFIDENCE_BAND", "CONFLICTED_CELLS") else 0)
        so_what(f"Start with {ndf.iloc[0]['BRAND']}: {ndf.iloc[0]['RECOMMENDED_ACTION']}."
                + (f" {weak} of the top {len(top10)} carry LOW evidence confidence or CONFLICTED cells — check those "
                   "columns before quoting a number." if weak else ""))
    st.caption("Externally-grounded priority list: the market gap, €/store economics, evidence confidence and "
               f"conflicts, the warm-intro operator / parent group (09 picks, {floor_txt}), the reliability tier, "
               "and how many cells still need source verification.")
    with isolate("Next-best-action table"):
        ncols = [c for c in ["PRIORITY_RANK", "BRAND", "VERTICAL", "AE_OWNER", "GAP_SITES", "GAP_VALUE_ILLUSTRATIVE_EUR",
                             "EVIDENCE_CONFIDENCE_BAND", "CONFLICTED_CELLS", "REV_PER_STORE_EUR", "RELIABILITY_TIER",
                             "LOW_SOURCE_CELLS", "TOP_CROSS_BRAND_OPERATOR", "TOP_PARENT_GROUP", "RECOMMENDED_ACTION",
                             "NBA_STATE"] if c in ndf.columns]
        ndisp = ndf[ncols].copy()
        for _c in ("TOP_CROSS_BRAND_OPERATOR", "TOP_PARENT_GROUP"):
            if _c in ndisp.columns:
                ndisp[_c] = ndisp[_c].fillna("—")
        st.dataframe(
            tint(ndisp),
            width="stretch", hide_index=True, height=520,
            column_config={
                "PRIORITY_RANK": st.column_config.NumberColumn("#", format=NUM_FMT), "BRAND": "Brand",
                "VERTICAL": "Vertical", "AE_OWNER": "AE owner",
                "GAP_SITES": st.column_config.NumberColumn("Gap", format=NUM_FMT),
                "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value", format=EUR_FMT),
                "EVIDENCE_CONFIDENCE_BAND": "Confidence",
                "CONFLICTED_CELLS": st.column_config.NumberColumn("Conflicted", format=NUM_FMT),
                "REV_PER_STORE_EUR": st.column_config.NumberColumn("Rev / store", format=EUR_FMT),
                "RELIABILITY_TIER": "Reliability", "LOW_SOURCE_CELLS": st.column_config.NumberColumn("Review cells", format=NUM_FMT),
                "TOP_CROSS_BRAND_OPERATOR": "Warm-intro operator", "TOP_PARENT_GROUP": "Warm-intro parent group",
                "RECOMMENDED_ACTION": "Recommended action", "NBA_STATE": "State",
            },
        )
        prov("MART_NEXT_BEST_ACTION")
        st.markdown(
            "**Activation path:** (1) assign every RELIABLE opportunity to its AE; flag ownership gaps. "
            "(2) enter via the operator/franchisee we already serve, not cold. (3) existing-customer "
            "expansion only — intelligence, not marketing automation; after PIA + LIA + Privacy Notice. "
            "(4) REQUIRES_REVIEW items stay visible but are never auto-pushed to Salesforce."
        )
        dl(ndf, "Export next-best-action", "footprint_next_best_action.csv", src="MART_NEXT_BEST_ACTION")

    st.divider()
    st.markdown("##### Feedback-adjusted priority")
    with isolate("Feedback-adjusted priority"):
        if has(nba, "FEEDBACK_RANK", "FEEDBACK_MULTIPLIER"):
            st.caption("PRIORITY_RANK stays the raw gap-value rank. FEEDBACK_RANK re-ranks by the latest brand-level AE "
                       "verdict: BAD x0.5, LOST x0.3, GOOD x1.1, PURSUING x1.2, WON x1.2. With no feedback the two ranks "
                       "are identical. Verdicts take effect on the next reconcile refresh (SP_FI_REFRESH).")
            fcols = [c for c in ["FEEDBACK_RANK", "PRIORITY_RANK", "BRAND", "FEEDBACK_VERDICT", "FEEDBACK_MULTIPLIER",
                                 "PRIORITY_VALUE", "FEEDBACK_ADJUSTED_PRIORITY", "PLAY_TYPE", "EVIDENCE_CONFIDENCE_BAND",
                                 "FEEDBACK_NOTE", "FEEDBACK_AT"] if c in nba.columns]
            fdf = flt_brand(nba).sort_values("FEEDBACK_RANK")[fcols]
            moved = int((fdf["FEEDBACK_RANK"] != fdf["PRIORITY_RANK"]).sum())
            st.caption(f"{moved} brand(s) moved by AE feedback.")
            st.dataframe(tint(fdf), width="stretch", hide_index=True, height=360, column_config={
                "FEEDBACK_RANK": st.column_config.NumberColumn("Adj #", format=NUM_FMT),
                "PRIORITY_RANK": st.column_config.NumberColumn("Raw #", format=NUM_FMT),
                "FEEDBACK_MULTIPLIER": st.column_config.NumberColumn("x", format="%.1f"),
                "PRIORITY_VALUE": st.column_config.NumberColumn("Priority value", format=EUR_FMT),
                "FEEDBACK_ADJUSTED_PRIORITY": st.column_config.NumberColumn("Adjusted", format=EUR_FMT),
                "EVIDENCE_CONFIDENCE_BAND": "Confidence",
            })
            prov("MART_NEXT_BEST_ACTION", "AE_FEEDBACK")
            dl(fdf, "Export feedback-adjusted priority", "footprint_feedback_priority.csv", src="MART_NEXT_BEST_ACTION")
        else:
            st.info("Feedback re-ranking columns are not in MART_NEXT_BEST_ACTION yet — run the integrated build "
                    "(python -m footprint_intel build) to materialise the upgraded 09 marts.")

    st.markdown("##### AE feedback capture")
    with st.form("ae_feedback", clear_on_submit=True):
        fc = st.columns([2, 1, 2])
        fb_brand = fc[0].selectbox("Brand", sorted(nba["BRAND"].dropna().unique().tolist()))
        fb_verdict = fc[1].selectbox("Verdict", VERDICTS)
        fb_owner = fc[2].text_input("AE owner (your name)", max_chars=120)
        fb_note = st.text_area("Note (optional)", max_chars=1000)
        submitted = st.form_submit_button(":material/send: Submit verdict")
    if submitted:
        row = nba.loc[nba["BRAND"] == fb_brand].iloc[0]
        ref = f"rank={int(row['PRIORITY_RANK'])} | {row['RECOMMENDED_ACTION']}"   # snapshot: NBA is rebuilt each refresh
        try:
            write_feedback(fb_brand, fb_verdict, fb_owner, fb_note, ref)
            st.success(f"Saved {fb_verdict} for {fb_brand} (brand-level). It re-ranks the lead board on the next refresh.")
        except Exception as exc:  # surface, never swallow, a failed write
            st.error(f"Feedback not saved: {exc}")
    st.caption("Writes one append-only row to AE_FEEDBACK (brand-level, country NULL) through a separate "
               "uncached connection path with bound parameters. Running locally, it writes as your Snowflake "
               "user — identity is the AE name you enter (unauthenticated).")
    fbh = load_feedback()
    if fbh is None:
        st.caption("AE_FEEDBACK not available yet (build 11_feedback.sql).")
    elif len(fbh):
        st.dataframe(fbh, width="stretch", hide_index=True, height=220)
        dl(fbh, "Export AE feedback (latest 200)", "footprint_ae_feedback.csv")
    else:
        st.caption("No AE feedback captured yet.")

# ═══════════════════════════════════════════════════════════════════════════════
# 9 · TOP-10 EXPLORER — priority countries per brand / brands per market (mapped)
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[8], "Top-10 explorer"):
    st.subheader("Top-10 explorer — priority countries per brand & priority brands per market")
    st.caption("The highest-priority cells, mapped. Priority = opportunity (gap value 40% · unserved 20% · "
               "operator readiness 25% · toehold 15%, and 0 where a market has no gap). Re-rank by any basis. "
               "Source: V_CELL_PRIORITY.")
    if cpri is None or not len(cpri):
        st.info("V_CELL_PRIORITY unavailable — run sql/operator_intel/07_unified_views.sql.")
    else:
        cp = flt_cell(cpri)
        cp = cp if len(cp) else cpri
        ec = st.columns([1.6, 1.3, 1.0])
        emode = ec[0].radio("View", ["Brand → top countries", "Market → top brands"], key="tue_mode")
        EB = {"Priority (composite)": "COMPOSITE_PRIORITY", "Gap value (€)": "GAP_VALUE_EUR",
              "Unserved sites": "GAP_SITES"}
        basis_label = ec[1].selectbox("Rank by", list(EB), key="tue_basis")
        ebasis = EB[basis_label]
        etopn = int(ec[2].slider("Top", 5, 20, 10, key="tue_topn"))
        _fmt = (lambda v: f"€{v:,.0f}") if ebasis == "GAP_VALUE_EUR" else (lambda v: f"{v:,.0f}")

        if emode.startswith("Brand"):
            brs = sorted(cp["BRAND"].dropna().astype(str).unique())
            pick = st.selectbox("Brand", brs, key="tue_brand", format_func=lambda s: s.title())
            sub = cp[cp["BRAND"].astype(str) == pick].copy()
            sub = sub[sub[ebasis].notna() & (sub[ebasis] > 0)].sort_values(ebasis, ascending=False).head(etopn)
            if not len(sub):
                st.info(f"{pick.title()} has no sized opportunity markets on this basis.")
            else:
                sub["_CMAP"] = titlecountry(sub["COUNTRY"])
                vmap = dict(zip(sub["_CMAP"], sub[ebasis].astype(float)))
                lo, co = st.columns([3, 2])
                with lo:
                    deck = deck_choropleth(vmap, base_rgb=(49, 130, 206),
                                           label=("gap €" if ebasis == "GAP_VALUE_EUR" else "value"), fmt=_fmt)
                    if deck is not None:
                        st.pydeck_chart(deck, height=460)
                    else:
                        st.info("Country geometry asset missing.")
                with co:
                    show = sub[["COUNTRY", "COMPOSITE_PRIORITY", "GAP_VALUE_EUR", "GAP_SITES",
                                "COVERAGE_STATE", "OPERATOR_NAME"]].copy()
                    show["COUNTRY"] = titlecountry(show["COUNTRY"])
                    st.dataframe(show, width="stretch", hide_index=True, height=460, column_config={
                        "COUNTRY": "Market",
                        "COMPOSITE_PRIORITY": st.column_config.ProgressColumn("Priority", format="%.0f",
                                                                              min_value=0, max_value=100),
                        "GAP_VALUE_EUR": st.column_config.NumberColumn("Gap €", format=EUR_FMT),
                        "GAP_SITES": st.column_config.NumberColumn("Gap", format=NUM_FMT),
                        "COVERAGE_STATE": "State", "OPERATOR_NAME": "Operator"})
                st.caption(f"{pick.title()}'s top {len(sub)} markets by {basis_label.lower()}. "
                           "Darker = higher priority; grey markets are outside the top list or have no gap.")
                dl(sub, "Export this ranking", "footprint_top_countries.csv", src="V_CELL_PRIORITY")
        else:
            cos = sorted(cp["COUNTRY"].dropna().astype(str).unique())
            pick = st.selectbox("Market", cos, key="tue_country", format_func=lambda s: s.title())
            sub = cp[cp["COUNTRY"].astype(str) == pick].copy()
            sub = sub[sub[ebasis].notna() & (sub[ebasis] > 0)].sort_values(ebasis, ascending=False).head(etopn)
            lo, co = st.columns([2, 3])
            with lo:
                deck = deck_choropleth({titlecountry(pd.Series([pick])).iloc[0]: 1.0}, base_rgb=(72, 187, 120),
                                       label="(selected market)", fmt=lambda v: "")
                if deck is not None:
                    st.pydeck_chart(deck, height=440)
            with co:
                if not len(sub):
                    st.info(f"No sized opportunity brands in {pick.title()} on this basis.")
                else:
                    bar = sub.copy()
                    bar["BRAND"] = bar["BRAND"].astype(str).str.title()
                    fig = px.bar(bar.iloc[::-1], x=ebasis, y="BRAND", orientation="h", color=ebasis,
                                 color_continuous_scale="Tealgrn")
                    fig.update_layout(**LAY, height=440, coloraxis_showscale=False,
                                      margin=dict(l=0, r=0, t=10, b=0), xaxis_title=basis_label, yaxis_title="")
                    st.plotly_chart(fig, width="stretch")
            if len(sub):
                show = sub[["BRAND", "VERTICAL", "COMPOSITE_PRIORITY", "GAP_VALUE_EUR", "GAP_SITES",
                            "COVERAGE_STATE", "OPERATOR_NAME"]].copy()
                show["BRAND"] = show["BRAND"].astype(str).str.title()
                st.dataframe(show, width="stretch", hide_index=True, column_config={
                    "BRAND": "Brand", "VERTICAL": "Vertical",
                    "COMPOSITE_PRIORITY": st.column_config.ProgressColumn("Priority", format="%.0f",
                                                                          min_value=0, max_value=100),
                    "GAP_VALUE_EUR": st.column_config.NumberColumn("Gap €", format=EUR_FMT),
                    "GAP_SITES": st.column_config.NumberColumn("Gap", format=NUM_FMT),
                    "COVERAGE_STATE": "State", "OPERATOR_NAME": "Operator"})
                st.caption(f"Top {len(sub)} brands to win in {pick.title()} by {basis_label.lower()} (RANK_IN_COUNTRY).")
                dl(sub, "Export this ranking", "footprint_top_brands.csv", src="V_CELL_PRIORITY")


def health_checks() -> pd.DataFrame:
    """Integrity + freshness checks. They only reflect what the marts and INFORMATION_SCHEMA already say."""
    rows: list[dict] = []

    def chk(check: str, status: str, detail: str) -> None:
        rows.append({"CHECK": check, "STATUS": status, "DETAIL": detail})

    meta = FRESH.drop_duplicates("TABLE_NAME").set_index("TABLE_NAME") if FRESH is not None else None
    rc = (lambda o: meta["ROW_COUNT"].get(o)) if meta is not None else (lambda o: None)
    changed = (lambda o: meta["LAST_ALTERED"].get(o)) if meta is not None else (lambda o: None)

    chk("Freshness metadata readable", "PASS" if meta is not None else "WARN",
        "INFORMATION_SCHEMA.TABLES read for both layers" if meta is not None
        else "INFORMATION_SCHEMA unreadable — as-of stamps show '—'")
    grid = rc("BRAND_COUNTRY_GRID")
    chk("Gap grid complete", "INFO" if grid is None or pd.isna(grid) else ("PASS" if len(gap) == grid else "FAIL"),
        f"MART_GAP_CELL {len(gap):,} rows vs BRAND_COUNTRY_GRID {intc(grid)}")
    dup = int(nba["BRAND"].duplicated().sum())
    chk("One next-best-action row per brand", "PASS" if dup == 0 and len(nba) == sow["BRAND"].nunique() else "FAIL",
        f"{len(nba)} NBA rows · {sow['BRAND'].nunique()} brands · {dup} duplicates")
    sized = gap["EXTERNAL_SITES"].notna()
    untiered = int((sized & gap["EXTERNAL_RELIABILITY"].isna()).sum())
    chk("Every sized cell carries a strict tier", "PASS" if untiered == 0 else "FAIL",
        f"{int(sized.sum())} sized cells · {untiered} without EXTERNAL_RELIABILITY")
    if "CONFIDENCE_BAND" in gap.columns:
        unbanded = int((sized & gap["CONFIDENCE_BAND"].isna()).sum())
        chk("Every sized cell carries a confidence band", "PASS" if unbanded == 0 else "FAIL",
            f"{unbanded} sized cells without CONFIDENCE_BAND")
    built, ev_at = changed("MART_NEXT_BEST_ACTION"), changed("FACT_EXTERNAL_EVIDENCE")
    if built is not None and ev_at is not None:
        chk("Marts rebuilt after the latest evidence", "PASS" if built >= ev_at else "WARN",
            f"marts {as_of('MART_NEXT_BEST_ACTION')} · evidence {as_of('FACT_EXTERNAL_EVIDENCE')}"
            + ("" if built >= ev_at else " — run SP_FI_REFRESH so the marts reflect it"))
    fb_at, fb_n = changed("AE_FEEDBACK"), rc("AE_FEEDBACK")
    if built is not None and fb_at is not None:
        pending = bool(fb_at > built and (fb_n or 0) > 0)
        chk("AE feedback applied to the ranking", "WARN" if pending else "PASS",
            f"{intc(fb_n)} verdict row(s); AE_FEEDBACK last changed {as_of('AE_FEEDBACK')}"
            + (" — newer than the marts: it re-ranks on the next refresh" if pending else ""))
    cf = gap[gap["EXTERNAL_RELIABILITY"] == "CONFLICTED"]
    chk("CONFLICTED cells", "INFO", f"{len(cf)} of {int(sized.sum())} sized cells "
        f"({eur(cf['GAP_VALUE_ILLUSTRATIVE_EUR'].sum())}) — independent sources disagree")
    if "ABSTAIN_FLAG" in gap.columns:
        ab = gap[gap["ABSTAIN_FLAG"].fillna(False).astype(bool)]
        chk("Abstain-flagged sized cells", "INFO",
            f"{len(ab)} cells ({eur(ab['GAP_VALUE_ILLUSTRATIVE_EUR'].sum())}) kept with a x0.75 confidence down-weight")
    if "REVIEW_STATE" in evidence.columns:
        unrev = int((evidence["REVIEW_STATE"].fillna("UNREVIEWED") == "UNREVIEWED").sum())
        chk("Evidence human review", "INFO", f"{unrev} of {len(evidence)} facts UNREVIEWED")
    if "OPERATING_MODEL" in gap.columns:
        chk("Operating-model coverage", "INFO", f"{int((gap['OPERATING_MODEL'] != 'UNKNOWN').sum())} of {len(gap)} cells known")
    if wi_floor:
        picks = int((nba["TOP_CROSS_BRAND_OPERATOR"].notna() | nba["TOP_PARENT_GROUP"].notna()).sum())
        chk("Warm-intro site floor", "INFO", f"{floor_txt} per pick (FP_WARM_INTRO_MIN_SITES) · "
            f"{picks} of {len(nba)} brands have a pick")
    return pd.DataFrame(rows)


# ═══════════════════════════════════════════════════════════════════════════════
# 10 · DATA QUALITY & PROVENANCE
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[9], "Data quality"):
    st.subheader("Data quality & provenance")
    with isolate("Data health"):
        hdf = health_checks()
        gated = hdf[hdf["STATUS"] != "INFO"]
        bad = gated[gated["STATUS"] != "PASS"]
        so_what(f"{int((gated['STATUS'] == 'PASS').sum())} of {len(gated)} integrity and freshness checks pass"
                + (" — attention: " + "; ".join(bad["CHECK"].str.lower()) + "." if len(bad)
                   else " — the marts are complete and current with the evidence."))
        st.markdown("##### Data health — integrity & freshness")
        h1, h2 = st.columns([3, 2])
        with h1:
            st.dataframe(tint(hdf), width="stretch", hide_index=True,
                         column_config={"CHECK": "Check", "STATUS": "Status", "DETAIL": "Detail"})
            dl(hdf, "Export data-health checks", "footprint_data_health.csv")
        with h2:
            if FRESH is None:
                st.info("INFORMATION_SCHEMA is not readable from this role — table freshness is not shown rather "
                        "than guessed.")
            else:
                fr = FRESH.assign(AGE_H=((pd.Timestamp.now(tz="UTC") - FRESH["LAST_ALTERED"]).dt.total_seconds()
                                         / 3600).round(1))
                fr = fr.sort_values("LAST_ALTERED", ascending=False)[
                    ["TABLE_NAME", "LAYER", "TABLE_TYPE", "ROW_COUNT", "LAST_ALTERED", "AGE_H"]]
                st.dataframe(fr, width="stretch", hide_index=True, height=320, column_config={
                    "TABLE_NAME": "Object", "LAYER": "Database", "TABLE_TYPE": "Type",
                    "ROW_COUNT": st.column_config.NumberColumn("Rows", format=NUM_FMT),
                    "LAST_ALTERED": st.column_config.DatetimeColumn("Last changed (UTC)", format="YYYY-MM-DD HH:mm"),
                    "AGE_H": st.column_config.NumberColumn("Age (h)", format="%.1f")})
                dl(fr, "Export table freshness", "footprint_table_freshness.csv")
        st.divider()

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
    pc[3].metric("Run cost", usd(runs["EST_COST_USD"].sum() if len(runs) else 0))
    if len(runs):
        st.dataframe(runs, width="stretch", hide_index=True,
                     column_config={"EST_COST_USD": st.column_config.NumberColumn("Cost (USD)", format="%.2f")})
        dl(runs, "Export research runs", "footprint_research_runs.csv", src="RESEARCH_RUNS")

    no_ext = int((gap["COVERAGE_STATE"] == "NO_EXTERNAL").sum())
    with st.expander("Lineage, compliance & reliability stance"):
        st.markdown(
            f"""
- **Internal (measured):** `PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER` (served) +
  `PROD_PRESENTATION.CURATED.CURATED_CCL_REVENUE` (revenue) — unified master across Planet's
  12 source systems; brand/operator resolved via validated `RESOLVE_BRAND25`.
- **External (grounded):** Cortex Planner VoI-gates cells → authors one query per cell → n8n runs
  SerpApi lanes + citation-confirm (fetch URL, confirm digits) → Cortex verifier grains each fact
  (country vs global; stock vs flow) → authority-weighted reconciler (`FP_SOURCE_TIER`).
- **Reliability = verify-or-abstain.** {no_ext} cells returned no qualifying external evidence and are
  abstained (NO_EXTERNAL), never guessed. Weak sources (blogs, scrapers, social) are tiered LOW and
  flagged `LOW_SOURCE_REVIEW` instead of silently trusted; cells whose independent sources disagree
  are tiered `CONFLICTED` (value kept, confidence lowered).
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
    dl(evidence, "Export evidence facts", "footprint_evidence.csv", src="FACT_EXTERNAL_EVIDENCE")

# ═══════════════════════════════════════════════════════════════════════════════
# 11 · REPORT GENERATOR
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[10], "Report generator"):
    st.subheader("Report generator & exports")
    so_what(f"The briefing below is generated from the live marts (data as of {as_of('MART_NEXT_BEST_ACTION')}); "
            "every underlying table downloads as CSV with its source and as-of stamp.")
    st.caption("One-click commercial briefing plus every underlying table as CSV. Hand-off to "
               "Salesforce carries the gap, SoW band and approach note once PIA/LIA is cleared.")

    topn = nba.sort_values("PRIORITY_RANK").head(10)
    lines = [
        "# Planet Footprint Intelligence — Commercial Briefing",
        "",
        f"_Data as of {as_of('MART_NEXT_BEST_ACTION')} (reconcile marts) · evidence last landed "
        f"{as_of('FACT_EXTERNAL_EVIDENCE')}._",
        "",
        "## Scope",
        f"- {sow['BRAND'].nunique()} enterprise brands x {gap['COUNTRY'].nunique()} Western-European markets "
        f"({len(gap)} brand x country cells).",
        f"- Served stores (measured): {intc(served_total)}  ·  TTM book revenue: {eur(rev_total)}.",
        f"- External market sized: {intc(ext_total)} sites across {sized_cells} cells "
        f"({high_auth} high-authority, {low_src} flagged for review).",
        f"- Gap: {intc(gap_total)} sites  ·  illustrative gap value {eur(gap_val)}  ·  "
        f"{ws_cells} pure-whitespace cells.",
        f"- Confidence: {eur(trusted_val)} of the gap is trusted (HIGH_AUTHORITY + CORROBORATED)"
        + (f", {eur(hi_val)} HIGH-confidence" if hi_val is not None else "")
        + f"; {n_conflicted} CONFLICTED cells ({eur(conflicted_val)}) need adjudication before quoting.",
        "",
        "## Top 10 next-best-actions",
    ]
    for _, r in topn.iterrows():
        conf = r.get("EVIDENCE_CONFIDENCE_BAND")
        lines.append(   # the warm intro is the one 09 chose, carried inside RECOMMENDED_ACTION
            f"{int(r['PRIORITY_RANK'])}. **{r['BRAND']}** ({r['VERTICAL']}) — gap {intc(r['GAP_SITES'])} "
            f"sites / {eur(r['GAP_VALUE_ILLUSTRATIVE_EUR'])}; reliability {r['RELIABILITY_TIER']}"
            + (f"; evidence confidence {conf}" if isinstance(conf, str) else "")
            + f"; AE {r['AE_OWNER'] or 'UNASSIGNED'}. {r['RECOMMENDED_ACTION']}"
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
        dl(nba, "Next-best-action (CSV)", "footprint_nba.csv", src="MART_NEXT_BEST_ACTION")
        dl(sow, "Share-of-wallet (CSV)", "footprint_sow.csv", src="MART_BRAND_SOW")
        dl(gap, f"Full {len(gap)}-cell grid (CSV)", "footprint_grid_full.csv", src="MART_GAP_CELL")
        dl(ops, "Operators (CSV)", "footprint_operators_full.csv", src="MART_OPERATOR_OPPORTUNITIES")
        st.caption("PDF export: print this tab to PDF from the browser, or deploy to "
                   "Streamlit-in-Snowflake for server-side signed PDFs.")


# ═══════════════════════════════════════════════════════════════════════════════
# 12 · CORROBORATION & CONFIDENCE
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[11], "Corroboration & confidence"):
    st.subheader("Corroboration & confidence — independent-source agreement")
    if not has(gap, "LEGACY_TIER", "CONFIDENCE_SCORE", "CONFIDENCE_BAND", "N_INDEPENDENT_SOURCES", "AGREE_TOL"):
        st.info("Strict corroboration and confidence columns are " + NOT_BUILT)
    else:
        sized = flt_cell(gap)
        sized = sized[sized["EXTERNAL_RELIABILITY"].notna()].copy()
        tol = sized["AGREE_TOL"].dropna()
        floor = sized["AGREE_ABS_TOL"].dropna() if "AGREE_ABS_TOL" in sized.columns else pd.Series(dtype=float)
        rule = (f"±{tol.iloc[0]*100:.0f}%" + (f" (floor {floor.iloc[0]:.0f} sites)" if len(floor) else "")) if len(tol) else "the configured tolerance"
        st.caption(
            "Strict rule: an independent source is a distinct registrable domain (search/redirect hosts never count; "
            f"brand-owned domains are one family). CORROBORATED = ≥2 independent sources agree with the published value "
            f"within {rule}; CONFLICTED = ≥2 that do not (the authority winner is still published). The legacy rule "
            "counted any 2+ URLs — both are shown so the headline number stays explainable."
        )
        val = "GAP_VALUE_ILLUSTRATIVE_EUR"
        n_corr = int((sized["EXTERNAL_RELIABILITY"] == "CORROBORATED").sum())
        n_corr_leg = int((sized["LEGACY_TIER"] == "CORROBORATED").sum())
        strict_b = sized["EXTERNAL_RELIABILITY"].map(BUCKET).fillna("review")
        legacy_b = sized["LEGACY_TIER"].map(BUCKET).fillna("review")
        tr_strict = float(sized.loc[strict_b == "trusted", val].sum())
        tr_legacy = float(sized.loc[legacy_b == "trusted", val].sum())
        k5 = st.columns(5)
        k5[0].metric("Corroborated (strict)", intc(n_corr), delta=f"{n_corr - n_corr_leg:+d} vs legacy", delta_color="off")
        k5[1].metric("Conflicted", intc((sized["EXTERNAL_RELIABILITY"] == "CONFLICTED").sum()))
        k5[2].metric("Trusted gap value (strict)", eur(tr_strict), delta=f"{eur(tr_strict - tr_legacy)} vs legacy",
                     delta_color="off", help="Trusted = HIGH_AUTHORITY + CORROBORATED.")
        k5[3].metric("High-confidence cells", f"{int((sized['CONFIDENCE_BAND'] == 'HIGH').sum())}/{len(sized)}")
        k5[4].metric("Median independent sources", f"{sized['N_INDEPENDENT_SOURCES'].median():.0f}" if len(sized) else "—")
        cfl = sized[sized["EXTERNAL_RELIABILITY"] == "CONFLICTED"]
        so_what(f"Strict corroboration holds {n_corr} cells (legacy rule: {n_corr_leg}); {len(cfl)} CONFLICTED cells "
                f"carry {eur(cfl[val].sum())} of gap value — adjudicate them before quoting. Trusted gap value is "
                f"{eur(tr_strict)} under the strict rule vs {eur(tr_legacy)} legacy.")

        cl, cr = st.columns(2)
        with cl:
            st.markdown("##### Gap value by trust bucket — strict vs legacy")
            split = pd.concat([
                sized.assign(bucket=strict_b, rule="strict").groupby(["rule", "bucket"])[val].sum(),
                sized.assign(bucket=legacy_b, rule="legacy").groupby(["rule", "bucket"])[val].sum(),
            ]).reset_index()
            fig = px.bar(split, x="bucket", y=val, color="rule", barmode="group",
                         category_orders={"bucket": ["trusted", "single", "review"], "rule": ["legacy", "strict"]},
                         color_discrete_map={"legacy": MUTED, "strict": TEAL})
            fig.update_layout(**LAY, height=320, margin=dict(l=0, r=0, t=10, b=0), xaxis_title="",
                              yaxis_title="illustrative gap €", legend_title="")
            st.plotly_chart(fig, width="stretch")
            st.caption("Buckets: trusted = HIGH_AUTHORITY + CORROBORATED · single = SINGLE_SOURCE · "
                       "review = CONFLICTED + LOW_SOURCE_REVIEW. Each rule's buckets sum to the same total.")
        with cr:
            st.markdown("##### Confidence bands (heuristic, uncalibrated)")
            bc = (sized.groupby("CONFIDENCE_BAND").agg(cells=("BRAND", "size"), gap_value=(val, "sum"))
                  .reindex(["HIGH", "MEDIUM", "LOW"]).rename_axis("CONFIDENCE_BAND").fillna(0).reset_index())
            fig = px.bar(bc, x="CONFIDENCE_BAND", y="cells", color="CONFIDENCE_BAND", color_discrete_map=BAND_COLOR,
                         hover_data={"gap_value": ":,.0f"})
            fig.update_layout(**LAY, height=320, showlegend=False, margin=dict(l=0, r=0, t=10, b=0),
                              xaxis_title="", yaxis_title="cells")
            st.plotly_chart(fig, width="stretch")
            st.caption("confidence_score = (0.55 × source authority + 0.45 × corroboration agreement) × 0.75 if the "
                       "n8n citation check abstained. Band HIGH ≥ 0.75 > MEDIUM ≥ 0.50 > LOW. Served-vs-external is "
                       "deliberately not an input. Calibration waits on the gold set (Evaluation tab).")

        st.markdown("##### Tier transition — legacy → strict (cells · gap value)")
        cols_present = [t for t in REL_TIERS if t in set(sized["EXTERNAL_RELIABILITY"])]
        tm_n = pd.crosstab(sized["LEGACY_TIER"], sized["EXTERNAL_RELIABILITY"]).reindex(columns=cols_present, fill_value=0)
        tm_v = (sized.pivot_table(index="LEGACY_TIER", columns="EXTERNAL_RELIABILITY", values=val, aggfunc="sum",
                                  fill_value=0).reindex(columns=cols_present, fill_value=0).round(0))
        t1, t2 = st.columns(2)
        with t1:
            st.dataframe(tm_n.reset_index(), width="stretch", hide_index=True)
            dl(tm_n.reset_index(), "Export tier transition (cells)", "footprint_tier_transition_cells.csv",
               src="MART_GAP_CELL")
        with t2:
            st.dataframe(tm_v.reset_index(), width="stretch", hide_index=True,
                         column_config={c: st.column_config.NumberColumn(c, format=EUR_FMT) for c in cols_present})
            dl(tm_v.reset_index(), "Export tier transition (gap value)", "footprint_tier_transition_value.csv",
               src="MART_GAP_CELL")

        if "CORROBORATION_SCOPE" in sized.columns:
            scope = (sized[sized["EXTERNAL_RELIABILITY"] == "CORROBORATED"]["CORROBORATION_SCOPE"]
                     .fillna("n/a").value_counts().rename_axis("scope").reset_index(name="cells"))
            st.caption("Corroboration scope — CROSS_ENGINE / MULTI_SEARCH = independent searches agree; "
                       "SINGLE_ANSWER = distinct domains cited inside one AI answer: "
                       + (", ".join(f"{r.scope} {r.cells}" for r in scope.itertuples()) or "none"))

        st.markdown("##### Conflicted cells — independent sources disagree (adjudicate before use)")
        conf_cols = [c for c in ["BRAND", "COUNTRY", "EXTERNAL_SITES", "EXTERNAL_SITES_LOW", "EXTERNAL_SITES_HIGH",
                                 "N_INDEPENDENT_SOURCES", "N_AGREEING_SOURCES", "SOURCE_TIER", "CONFIDENCE_SCORE",
                                 "CONFIDENCE_BAND", val, "AS_OF_YEAR", "SOURCE_URL"] if c in sized.columns]
        cdf = sized[sized["EXTERNAL_RELIABILITY"] == "CONFLICTED"].sort_values(val, ascending=False)[conf_cols]
        cdf = cdf.assign(COUNTRY=titlecountry(cdf["COUNTRY"]))
        st.dataframe(tint(cdf), width="stretch", hide_index=True, height=300, column_config={
            "EXTERNAL_SITES": st.column_config.NumberColumn("Published", format=NUM_FMT),
            "EXTERNAL_SITES_LOW": st.column_config.NumberColumn("Low", format=NUM_FMT),
            "EXTERNAL_SITES_HIGH": st.column_config.NumberColumn("High", format=NUM_FMT),
            "CONFIDENCE_SCORE": st.column_config.ProgressColumn("Confidence", min_value=0.0, max_value=1.0, format="%.2f"),
            "CONFIDENCE_BAND": "Band",
            val: st.column_config.NumberColumn("Gap value", format=EUR_FMT),
            "AS_OF_YEAR": st.column_config.NumberColumn("As-of", format="%d"),
            "SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
        })
        prov("MART_GAP_CELL", "INT_EXTERNAL_FOOTPRINT")
        dl(cdf, "Export conflicted cells", "footprint_conflicted_cells.csv", src="MART_GAP_CELL")
        dl(sized, "Export reconciled cells (strict + legacy tiers, confidence)", "footprint_corroboration.csv",
           src="MART_GAP_CELL")

# ═══════════════════════════════════════════════════════════════════════════════
# 13 · RESEARCH FUNNEL — ABSTAIN → ESCALATION
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[12], "Research funnel"):
    st.subheader("Research funnel — abstain → escalation")
    rj = q_safe(f"""
        SELECT j.job_id, j.brand, j.country, j.engine, j.question_kind, j.status,
               j.source_lane, j.attempt_no, j.abstain_reason, j.escalation_state,
               COALESCE(r.landings, 0) AS landings, COALESCE(r.abstained, FALSE) AS abstained,
               COALESCE(f.facts, 0) AS facts
        FROM {CORE}.RESEARCH_JOBS j
        LEFT JOIN (SELECT job_id, COUNT(*) AS landings,
                          BOOLOR_AGG(CONTAINS(COALESCE(dq_flags, ''), 'ABSTAINED')) AS abstained
                   FROM {CORE}.LANDING_SERP_RAW GROUP BY job_id) r ON r.job_id = j.job_id
        LEFT JOIN (SELECT job_id, COUNT(*) AS facts
                   FROM {CORE}.FACT_EXTERNAL_EVIDENCE GROUP BY job_id) f ON f.job_id = j.job_id""")
    if rj is None:
        st.info("Research lane state (RESEARCH_JOBS source_lane / attempt_no / escalation_state) is not readable "
                "yet — build 06–08 first.")
    else:
        rjf = flt_cell(rj)
        landed = rjf[rjf["LANDINGS"] > 0]
        g_f = flt_cell(gap)
        stages = pd.DataFrame({
            "stage": ["Jobs planned", "Answer landed", "Facts extracted", "Cells sized", "Cells corroborated (strict)"],
            "n": [len(rjf), len(landed), int((rjf["FACTS"] > 0).sum()),
                  int(g_f["EXTERNAL_RELIABILITY"].notna().sum()),
                  int((g_f["EXTERNAL_RELIABILITY"] == "CORROBORATED").sum())],
        })
        n_abs = int(landed["ABSTAINED"].astype(bool).sum())
        so_what(f"{len(landed)} of {len(rjf)} research jobs landed an answer and {stages['n'].iloc[3]} cells are sized; "
                f"{n_abs} landed answers are abstain-flagged — kept with a confidence down-weight and eligible for "
                "an escalated re-query by the planner.")
        cl, cr = st.columns([3, 2])
        with cl:
            fig = go.Figure(go.Funnel(y=stages["stage"], x=stages["n"], textinfo="value+percent initial",
                                      marker=dict(color=[ACCENT, TEAL, PURPLE, AMBER, GREEN])))
            fig.update_layout(**LAY, height=340, margin=dict(l=0, r=0, t=10, b=0))
            st.plotly_chart(fig, width="stretch")
            st.caption("Jobs are brand × market × question × engine; the last two stages are brand × market cells.")
        with cr:
            st.metric("Landed answers abstain-flagged by n8n", f"{n_abs}/{len(landed)}",
                      help="n8n could not fetch-confirm the number against the first citation (fetch errors and "
                           "timeouts also abstain).")
            if has(g_f, "ABSTAIN_FLAG"):
                ab = g_f[g_f["ABSTAIN_FLAG"].fillna(False).astype(bool)]
                st.metric("Sized cells carrying an abstain flag", intc(len(ab)),
                          help="Kept (abstain is a confidence down-weight ×0.75, never a veto).")
                st.metric("…their illustrative gap value", eur(ab["GAP_VALUE_ILLUSTRATIVE_EUR"].sum()))
            st.caption("Abstained / single-source / conflicted cells are re-queued by the planner with an escalated "
                       "query on a corroborating engine, up to the max attempt; then marked EXHAUSTED.")

        e1, e2, e3 = st.columns(3)
        for col, field, title, fill in [(e1, "ESCALATION_STATE", "Escalation state", "INITIAL (legacy)"),
                                        (e2, "SOURCE_LANE", "Research lane", "LEGACY (pre-lanes)"),
                                        (e3, "ATTEMPT_NO", "Attempt", "1 (legacy)")]:
            s = rjf[field]
            s = pd.to_numeric(s, errors="coerce").astype("Int64") if field == "ATTEMPT_NO" else s
            vc = s.astype("string").fillna(fill).value_counts().rename_axis(field).reset_index(name="jobs")
            fig = px.bar(vc, x=field, y="jobs", color_discrete_sequence=[ACCENT])
            fig.update_layout(**LAY, height=240, margin=dict(l=0, r=0, t=30, b=0), title=title,
                              xaxis_title="", yaxis_title="jobs")
            col.plotly_chart(fig, width="stretch")
        st.markdown("##### Abstain-flagged or escalated jobs")
        flag = rjf[rjf["ABSTAINED"].astype(bool)
                   | rjf["ESCALATION_STATE"].fillna("").astype(str).str.match(r"^(ESCALATED|EXHAUSTED)")]
        st.dataframe(flag.drop(columns=["JOB_ID"]), width="stretch", hide_index=True, height=300)
        prov("RESEARCH_JOBS", "LANDING_SERP_RAW", "FACT_EXTERNAL_EVIDENCE")
        dl(flag, "Export abstain-flagged / escalated jobs", "footprint_flagged_jobs.csv", src="RESEARCH_JOBS")
        dl(rjf, "Export research jobs (lanes, attempts, escalation)", "footprint_research_funnel.csv", src="RESEARCH_JOBS")

# ═══════════════════════════════════════════════════════════════════════════════
# 14 · OPERATING MODEL & PLAYS
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[13], "Operating model & plays"):
    st.subheader("Operating model & plays — owned vs franchised, direct vs operator")
    if not has(gap, "OPERATING_MODEL") or not has(nba, "PLAY_TYPE", "TOP_PARENT_GROUP"):
        st.info("Operating-model and play columns are " + NOT_BUILT)
    else:
        g_f, n_f = flt_cell(gap), flt_brand(nba)
        known = g_f[g_f["OPERATING_MODEL"] != "UNKNOWN"]
        so_what(f"Operating model is evidenced for {len(known)} of {len(g_f)} cells, so most plays stay UNKNOWN until the "
                f"research lane fills it; {intc(n_f['TOP_PARENT_GROUP'].notna().sum())} of {len(n_f)} brands have a "
                f"parent-group warm intro ({floor_txt}).")
        k4 = st.columns(4)
        k4[0].metric("Cells with operating-model evidence", f"{len(known)}/{len(g_f)}")
        k4[1].metric("Brands with a known model", f"{int((n_f['OPERATING_MODEL'] != 'UNKNOWN').sum())}/{len(n_f)}")
        k4[2].metric("Operator / mixed plays", intc(n_f["PLAY_TYPE"].isin(["OPERATOR_PLAY", "DIRECT_AND_OPERATOR"]).sum()))
        k4[3].metric("Brands with a cross-brand parent group", intc(n_f["TOP_PARENT_GROUP"].notna().sum()))
        st.caption("Honest coverage: UNKNOWN means no OPERATING_MODEL evidence yet — it is not a default to "
                   "'owned'. The operating-model research lane fills this over time; plays stay UNKNOWN until then.")
        cl, cr = st.columns(2)
        with cl:
            st.markdown("##### Operating model — brand × market cells")
            om_cnt = g_f["OPERATING_MODEL"].value_counts().rename_axis("OPERATING_MODEL").reset_index(name="cells")
            fig = px.bar(om_cnt, x="OPERATING_MODEL", y="cells", color="OPERATING_MODEL", color_discrete_map=OPM_COLOR,
                         category_orders={"OPERATING_MODEL": list(OPM_COLOR)})
            fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=10, b=0),
                              xaxis_title="", yaxis_title="cells")
            st.plotly_chart(fig, width="stretch")
        with cr:
            st.markdown("##### Play mix — brands and gap value")
            pm = (n_f.groupby("PLAY_TYPE").agg(brands=("BRAND", "size"), gap_value=("GAP_VALUE_ILLUSTRATIVE_EUR", "sum"))
                  .reset_index())
            fig = px.bar(pm, x="PLAY_TYPE", y="gap_value", color="PLAY_TYPE", color_discrete_map=PLAY_COLOR,
                         text="brands", category_orders={"PLAY_TYPE": list(PLAY_COLOR)})
            fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=10, b=0),
                              xaxis_title="", yaxis_title="illustrative gap €")
            st.plotly_chart(fig, width="stretch")
            st.caption("Bar label = brands. DIRECT_TO_BRAND = company-owned (sell to brand HQ); OPERATOR_PLAY = "
                       "franchised (work franchisees/operators); DIRECT_AND_OPERATOR = mixed.")

        st.markdown("##### Play board — direct vs operator, with parent-group warm intro")
        pcols = [c for c in ["PRIORITY_RANK", "BRAND", "PLAY_TYPE", "OPERATING_MODEL", "OPERATING_MODEL_KNOWN_CELLS",
                             "TOP_PARENT_GROUP", "PARENT_GROUP_BRAND_COUNT", "TOP_CROSS_BRAND_OPERATOR",
                             "OPERATOR_BRAND_COUNT", "GAP_VALUE_ILLUSTRATIVE_EUR", "EVIDENCE_CONFIDENCE_BAND",
                             "RECOMMENDED_ACTION"]
                 if c in n_f.columns]
        board = n_f.sort_values("PRIORITY_RANK")[pcols].copy()
        for _c in ("TOP_PARENT_GROUP", "TOP_CROSS_BRAND_OPERATOR"):
            if _c in board.columns:
                board[_c] = board[_c].fillna("—")
        st.dataframe(tint(board), width="stretch", hide_index=True, height=380,
                     column_config={
                         "PRIORITY_RANK": st.column_config.NumberColumn("#", format=NUM_FMT),
                         "OPERATING_MODEL_KNOWN_CELLS": st.column_config.NumberColumn("Known cells", format=NUM_FMT),
                         "TOP_PARENT_GROUP": "Parent group (SF ultimate parent)",
                         "PARENT_GROUP_BRAND_COUNT": st.column_config.NumberColumn("Group brands", format=NUM_FMT),
                         "TOP_CROSS_BRAND_OPERATOR": "Top operator",
                         "OPERATOR_BRAND_COUNT": st.column_config.NumberColumn("Operator brands", format=NUM_FMT),
                         "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value", format=EUR_FMT),
                         "EVIDENCE_CONFIDENCE_BAND": "Confidence",
                     })
        st.caption(f"Warm-intro picks are 09's (MART_NEXT_BEST_ACTION): a different served operator / parent group "
                   f"running 2+ of our brands, never the brand's own family, and backed by {floor_txt} "
                   "(FP_WARM_INTRO_MIN_SITES — single-site links are not offered as intros).")
        prov("MART_NEXT_BEST_ACTION")
        dl(board, "Export play board", "footprint_play_board.csv", src="MART_NEXT_BEST_ACTION")
        if len(known):
            st.markdown("##### Cells with operating-model evidence")
            kd = known[["BRAND", "COUNTRY", "OPERATING_MODEL", "OPERATING_MODEL_SOURCE_URL"]].copy()
            kd["COUNTRY"] = titlecountry(kd["COUNTRY"])
            st.dataframe(tint(kd), width="stretch", hide_index=True, column_config={
                "OPERATING_MODEL_SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open")})
            dl(kd, "Export operating-model evidence", "footprint_operating_model_cells.csv", src="MART_GAP_CELL")

    st.markdown("##### Parent-group rollup — operators grouped by Salesforce ultimate parent")
    with isolate("Parent-group rollup"):
        # Which groups are warm intros comes from the NBA mart (09), never recomputed here; wi/mat mirror
        # 09's base filters (served sites, no payment umbrellas, >= 5% group share) for the descriptive stats only.
        pg = q_safe(f"""
            WITH wi AS (
                SELECT m.brand, m.operator, m.country, m.sites,
                       COALESCE(r.parent_group, UPPER(TRIM(m.operator))) AS parent_group
                FROM {CORE}.OPERATOR_MAP m
                LEFT JOIN {CORE}.DIM_OPERATOR_RESOLUTION r ON r.operator_raw = m.operator
                WHERE m.sites > 0 AND NOT COALESCE(r.non_operator, FALSE)
            ), mat AS (
                SELECT brand, parent_group FROM wi GROUP BY brand, parent_group
                QUALIFY RATIO_TO_REPORT(SUM(sites)) OVER (PARTITION BY parent_group) >= 0.05
            ), pick AS (
                SELECT top_parent_group AS parent_group, MAX(parent_group_brand_count) AS group_brands,
                       LISTAGG(brand, ', ') WITHIN GROUP (ORDER BY brand) AS warm_intro_for,
                       SUM(gap_sites) AS gap_sites, SUM(gap_value_illustrative_eur) AS gap_value_eur
                FROM {PRES}.MART_NEXT_BEST_ACTION
                WHERE top_parent_group IS NOT NULL GROUP BY top_parent_group
            )
            SELECT p.parent_group, p.warm_intro_for, p.group_brands,
                   LISTAGG(DISTINCT w.brand, ', ') WITHIN GROUP (ORDER BY w.brand) AS our_brands,
                   COUNT(DISTINCT w.operator) AS operators, COUNT(DISTINCT w.country) AS markets,
                   SUM(w.sites) AS sites, p.gap_sites, p.gap_value_eur
            FROM pick p
            JOIN wi w ON w.parent_group = p.parent_group
            JOIN mat t ON t.brand = w.brand AND t.parent_group = w.parent_group
            GROUP BY p.parent_group, p.warm_intro_for, p.group_brands, p.gap_sites, p.gap_value_eur
            ORDER BY p.gap_value_eur DESC, sites DESC""")
        if pg is None:
            st.info("Warm-intro parent groups are " + NOT_BUILT)
        else:
            st.caption(f"{len(pg)} parent groups are a brand's warm-intro pick on the play board (MART_NEXT_BEST_ACTION): "
                       "served, not a payment umbrella, running 2+ of our brands (≥5% of the group's sites each), "
                       f"never the brand's own family, and backed by {floor_txt}. The SF hierarchy reflects Planet's "
                       "account structure, not legal ownership; DUNS resolution is a documented, disabled design.")
            st.dataframe(pg, width="stretch", hide_index=True, height=320, column_config={
                "WARM_INTRO_FOR": "Warm intro for",
                "GROUP_BRANDS": st.column_config.NumberColumn("Group brands", format=NUM_FMT),
                "OUR_BRANDS": "Our brands in group",
                "GAP_SITES": st.column_config.NumberColumn("Gap sites", format=NUM_FMT),
                "GAP_VALUE_EUR": st.column_config.NumberColumn("Gap value", format=EUR_FMT),
            })
            prov("MART_NEXT_BEST_ACTION", "OPERATOR_MAP", "DIM_OPERATOR_RESOLUTION")
            dl(pg, "Export parent-group rollup", "footprint_parent_group_rollup.csv", src="MART_NEXT_BEST_ACTION")

# ═══════════════════════════════════════════════════════════════════════════════
# 15 · DATA COMPLETENESS & TRUST
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[14], "Data completeness"):
    st.subheader("Data completeness & trust — every cell researched, every figure cited")
    st.caption("How complete and how trustworthy the externally-grounded layer is. Nothing is estimated: a cell is "
               "sized only from citation-gated SerpApi evidence; where none was found it is honestly marked "
               "NO_EXTERNAL rather than guessed.")
    gcur = gap_f if len(gap_f) else gap
    n_cells = len(gcur); n_brands = gcur["BRAND"].nunique(); n_mkts = gcur["COUNTRY"].nunique()
    sized = gcur["EXTERNAL_SITES"].notna()
    srcless = (int((sized & (gcur["SOURCE_URL"].isna() | (gcur["SOURCE_URL"].astype(str).str.strip() == ""))).sum())
               if "SOURCE_URL" in gcur.columns else 0)
    trusted = int(gcur["EXTERNAL_RELIABILITY"].isin(["HIGH_AUTHORITY", "CORROBORATED"]).sum())
    so_what(f"{n_brands} brands × {n_mkts} markets = {intc(n_cells)} cells; {intc(int(sized.sum()))} carry citation-gated "
            f"external evidence, {intc(srcless)} are sourceless (must be 0), {intc(trusted)} are trusted "
            "(high-authority or corroborated).")
    k = st.columns(5)
    k[0].metric("Brands × markets", f"{n_brands} × {n_mkts}")
    k[1].metric("Cells", intc(n_cells))
    k[2].metric("With external evidence", intc(int(sized.sum())))
    k[3].metric("Sourceless (uncited)", intc(srcless),
                help="Must be 0 — the pipeline cannot publish a figure without a citation.")
    k[4].metric("Trusted cells", intc(trusted), help="HIGH_AUTHORITY + CORROBORATED")
    cc1, cc2 = st.columns(2)
    with cc1:
        st.markdown("##### Coverage composition")
        cov_comp = gcur["COVERAGE_STATE"].value_counts().reset_index()
        cov_comp.columns = ["COVERAGE_STATE", "CELLS"]
        fig = px.bar(cov_comp, x="CELLS", y="COVERAGE_STATE", orientation="h", color="COVERAGE_STATE",
                     color_discrete_map={"WHITESPACE": ACCENT, "PARTIAL": AMBER, "SATURATED": GREEN, "NO_EXTERNAL": GREY})
        fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=10, b=0),
                          xaxis_title="cells", yaxis_title="")
        st.plotly_chart(fig, width="stretch")
        st.caption("NO_EXTERNAL = no usable external figure for the cell (none found, abstained, or a cited "
                   "found-zero presence). Figures our plausibility guard rejected are quarantined below — never shown as gaps.")
    with cc2:
        st.markdown("##### Source-authority distribution")
        rel = (gcur.dropna(subset=["EXTERNAL_RELIABILITY"]).groupby("EXTERNAL_RELIABILITY")
               .size().reset_index(name="n"))
        fig = px.bar(rel, x="EXTERNAL_RELIABILITY", y="n", color="EXTERNAL_RELIABILITY",
                     color_discrete_map=REL_COLOR, category_orders={"EXTERNAL_RELIABILITY": REL_TIERS})
        fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=10, b=0),
                          xaxis_title="", yaxis_title="cells")
        st.plotly_chart(fig, width="stretch")
        st.caption("Weak sources are flagged LOW_SOURCE_REVIEW / CONFLICTED, never silently trusted.")
    st.markdown("##### Evidence provenance")
    st.caption(f"{len(evidence):,} citation-gated facts underpin the sized cells; every published figure carries a "
               "source URL and an as-of year. Cells with no citation never reach the gold layer.")
    prov("MART_GAP_CELL", "INT_EXTERNAL_FOOTPRINT", "FACT_EXTERNAL_EVIDENCE")

    st.divider()
    st.markdown("##### Re-research worklist & data-quality quarantine")
    st.caption("Prioritised list fed to the n8n footprint workflow (also lives in Snowflake as "
               "V_EXTERNAL_NEEDS_REVIEW, ordered by priority_rank). **Material** cells carry real gap value on "
               "thin evidence — re-running them can move the number. **Hygiene** cells (quarantined / saturated) "
               "are shown honestly but carry €0, so re-running them changes no headline figure.")
    if nr is None or not len(nr):
        st.caption("V_EXTERNAL_NEEDS_REVIEW unavailable or empty — run sql/operator_intel/07_unified_views.sql.")
    else:
        _why_lab = {"A_CONFLICTED": "Sources disagree — re-run to break tie",
                    "B_LOW_CONF": "Low confidence — re-run to firm up",
                    "C_MEDIUM_SINGLE": "Single non-authoritative source",
                    "D_HIGH_SINGLE": "Single authoritative source"}
        _lab = {"QUARANTINED_ABOVE_CEILING": "Implausible figure (quarantined, €0)",
                "QUARANTINED_UNRESOLVED": "Had facts, none publishable (€0)",
                "LARGE_UNVERIFIED": "Large external-only, unverified (€0)",
                "UNDERCOUNT_SUSPECT": "Served > external, saturated (€0)"}
        _mat = nr[nr["REVIEW_REASON"] == "THIN_EVIDENCE_MATERIAL"]
        _gap_mat = float(pd.to_numeric(_mat["GAP_EUR"], errors="coerce").fillna(0).sum())
        qk = st.columns(4)
        qk[0].metric("Material re-research cells", intc(len(_mat)),
                     help="Carry real gap value but rest on thin evidence. Re-run these first — they can move the number.")
        qk[1].metric("Gap € at stake", f"€{int(round(_gap_mat)):,}",
                     help="Illustrative gap value sitting on the thin-evidence cells.")
        qk[2].metric("Sources conflict (do first)", intc(int((_mat["WHY_THIN"] == "A_CONFLICTED").sum())),
                     help="Two or more sources disagree on the external figure — top priority to break the tie.")
        qk[3].metric("Hygiene cells (€0)", intc(int((nr["REVIEW_REASON"] != "THIN_EVIDENCE_MATERIAL").sum())),
                     help="Quarantined / saturated. Honest to surface, but re-running them changes no headline number.")
        show = nr.copy()
        show["REVIEW"] = show.apply(
            lambda r: _why_lab.get(r["WHY_THIN"], r["WHY_THIN"])
            if r["REVIEW_REASON"] == "THIN_EVIDENCE_MATERIAL"
            else _lab.get(r["REVIEW_REASON"], r["REVIEW_REASON"]), axis=1)
        st.dataframe(
            show[["PRIORITY_RANK", "BRAND", "VERTICAL", "COUNTRY", "REVIEW", "GAP_EUR",
                  "FLAGGED_VALUE", "SERVED_STORES", "EXTERNAL_SITES", "TOP_SOURCE_URL"]],
            width="stretch", hide_index=True, height=360,
            column_config={
                "PRIORITY_RANK": st.column_config.NumberColumn("#", format="%d"),
                "BRAND": "Brand", "VERTICAL": "Vertical", "COUNTRY": "Market", "REVIEW": "Why flagged",
                "GAP_EUR": st.column_config.NumberColumn("Gap € at stake", format=EUR_FMT),
                "FLAGGED_VALUE": st.column_config.NumberColumn("Flagged figure", format=NUM_FMT),
                "SERVED_STORES": st.column_config.NumberColumn("We serve", format=NUM_FMT),
                "EXTERNAL_SITES": st.column_config.NumberColumn("External", format=NUM_FMT),
                "TOP_SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
            })
        dl(show, "Export re-research worklist", "footprint_needs_review.csv", src="V_EXTERNAL_NEEDS_REVIEW")

# ═══════════════════════════════════════════════════════════════════════════════
# 16 · OPERATOR INTELLIGENCE (golden external)
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[15], "Operator intelligence"):
    st.subheader("Operator intelligence — who actually runs each brand, per market (external, golden)")
    st.caption("The verified EXTERNAL operator for each brand × market, reconciled from citation-gated evidence and "
               "matched against Planet's INTERNAL (served) operator. Validation: GOLD > CORROBORATED_CLEAN > "
               "NEEDS_REVIEW. New golden layer from the operator study — complements the internal 'Operator portfolio' "
               "tab. Read-only; corrections live in GOLD_OPERATOR_LABELS. Source: MART_OPERATOR_INTEL.")
    oi = opi
    if f_brands:
        oi = oi[oi["BRAND"].isin(f_brands)]
    if f_countries:
        oi = oi[oi["COUNTRY"].isin(f_countries)]
    if not len(oi):
        st.info("No operator cells for the current filters.")
    else:
        ext = oi[oi["EXTERNAL_OPERATOR"].notna()].copy()
        vs = oi["VALIDATION_STATE"].astype(object)
        co = oi["OPERATOR_CONTRADICTION"].astype(object)
        hc = (oi["HIGH_CONFIDENCE"].fillna(False).astype(bool) if "HIGH_CONFIDENCE" in oi.columns
              else pd.Series(False, index=oi.index))
        n_ext = int(len(ext)); n_trusted = int(vs.isin(["GOLD", "CORROBORATED_CLEAN"]).sum())
        n_match = int((co == "MATCH").sum()); n_contra = int((co == "CONTRADICTION").sum())
        n_contra_hc = int(((co == "CONTRADICTION") & hc).sum()); n_review = int((vs == "NEEDS_REVIEW").sum())
        so_what(f"{intc(n_ext)} cells have a verified external operator; {intc(n_trusted)} are golden or corroborated. "
                f"{intc(n_match)} agree with our internal record and {intc(n_contra)} disagree ({intc(n_contra_hc)} at "
                f"high confidence) — the disagreements are where Planet's CRM operator is stale or wrong.")
        oc = st.columns(5)
        oc[0].metric("Verified operator cells", intc(n_ext))
        oc[1].metric("Trusted", intc(n_trusted), help="GOLD or CORROBORATED_CLEAN")
        oc[2].metric("Agree (MATCH)", intc(n_match))
        oc[3].metric("Contradictions", intc(n_contra), help=f"{intc(n_contra_hc)} high-confidence")
        oc[4].metric("Needs review", intc(n_review))

        REL_CMAP = {"COMPANY_OWNED": ACCENT, "MASTER_FRANCHISEE": PURPLE, "FRANCHISED": TEAL,
                    "SUB_FRANCHISEE": TEAL, "JOINT_VENTURE": AMBER, "LICENSEE": "#B7791F", "UNKNOWN": GREY}
        cc = st.columns(2)
        with cc[0]:
            vm = ext.groupby("VALIDATION_STATE").size().reset_index(name="CELLS")
            fig = px.pie(vm, names="VALIDATION_STATE", values="CELLS", hole=0.55, color="VALIDATION_STATE",
                         color_discrete_map=TINT["VALIDATION_STATE"])
            fig.update_layout(**LAY, height=330, margin=dict(l=0, r=0, t=36, b=0), title="By validation state")
            st.plotly_chart(fig, width="stretch")
        with cc[1]:
            rm = ext.groupby("RELATIONSHIP_TYPE").size().reset_index(name="CELLS").sort_values("CELLS")
            fig = px.bar(rm, x="CELLS", y="RELATIONSHIP_TYPE", orientation="h", color="RELATIONSHIP_TYPE",
                         color_discrete_map=REL_CMAP)
            fig.update_layout(**LAY, height=330, margin=dict(l=0, r=0, t=36, b=0), showlegend=False,
                              title="By relationship model")
            st.plotly_chart(fig, width="stretch")

        AUDIT_CFG = {"EXTERNAL_OPERATOR": "External operator", "RELATIONSHIP_TYPE": "Model",
                     "EXTERNAL_PARENT": "Parent group", "INTERNAL_OPERATOR": "Our internal operator",
                     "OPERATOR_CONTRADICTION": "Internal vs external", "VALIDATION_STATE": "Validation",
                     "EXTERNAL_RELIABILITY": "Reliability",
                     "EXTERNAL_CLAIMED_SITES": st.column_config.NumberColumn("Claimed sites", format=NUM_FMT),
                     "HIGH_CONFIDENCE": st.column_config.CheckboxColumn("High-conf"),
                     "SOURCE_URL": st.column_config.LinkColumn("source", display_text="open"), "AS_OF_YEAR": "As of"}
        audit_cols = [c for c in ["BRAND", "COUNTRY", "VERTICAL", "EXTERNAL_OPERATOR", "RELATIONSHIP_TYPE",
                                  "EXTERNAL_PARENT", "EXTERNAL_CLAIMED_SITES", "INTERNAL_OPERATOR",
                                  "OPERATOR_CONTRADICTION", "VALIDATION_STATE", "EXTERNAL_RELIABILITY",
                                  "HIGH_CONFIDENCE", "SOURCE_URL", "AS_OF_YEAR"] if c in ext.columns]
        st.markdown("##### The operator column — brand × market")
        st.dataframe(tint(ext[audit_cols].sort_values(["VALIDATION_STATE", "BRAND"])), width="stretch",
                     hide_index=True, height=420, column_config=AUDIT_CFG)
        dl(ext, "Export operator intelligence", "footprint_operator_intel.csv", src="MART_OPERATOR_INTEL")

        st.markdown("##### Contradiction queue — where our CRM operator looks stale or wrong")
        st.caption("Cells where the verified external operator disagrees with Planet's internal record — a CRM update list.")
        cq = ext[ext["OPERATOR_CONTRADICTION"] == "CONTRADICTION"].copy()
        if "HIGH_CONFIDENCE" in cq.columns and len(cq):
            cq = cq.sort_values("HIGH_CONFIDENCE", ascending=False)
        if len(cq):
            st.dataframe(tint(cq[audit_cols]), width="stretch", hide_index=True, height=360, column_config=AUDIT_CFG)
            dl(cq, "Export contradictions", "footprint_operator_contradictions.csv", src="MART_OPERATOR_INTEL")
        else:
            st.caption("No contradictions for the current filters.")
        prov("MART_OPERATOR_INTEL")

        # ── advanced marketing: operator networks, warm-intro map, hierarchy, ICP playbook ──
        st.divider()
        st.markdown("##### Operator networks & warm-intro routes")
        st.info("**How to read this.** A *warm intro* = an operator group Planet **already works with** (we serve some "
                "of its sites) that **also runs a brand we don't yet serve**. Ask that group to introduce us to the gap "
                "brand — a warm route, not a cold call. The table lists those routes (most valuable first); the map "
                "shows which markets hold the most reachable opportunity.", icon=":material/lightbulb:")
        with isolate("Warm-intro routes"):
            fl = flow.copy() if (flow is not None and len(flow)) else pd.DataFrame()
            if f_brands and len(fl):
                fl = fl[fl["BRAND"].isin(f_brands)]
            if f_countries and len(fl):
                fl = fl[fl["DST_COUNTRY"].isin(f_countries)]
            if not len(fl):
                st.info("No warm-intro routes for the current filters (V_WARMINTRO_FLOW).")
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
                    st.dataframe(tbl, width="stretch", hide_index=True, height=460, column_config={
                        "CANON_GROUP": "Operator group (we serve)", "BRAND": "Target gap brand",
                        "DST_COUNTRY": "Target market", "SERVE_IN": "We already serve them in",
                        "GAP_VALUE_EUR": st.column_config.NumberColumn("Gap €", format=EUR_FMT),
                        "VALIDATION_STATE": "Validation"})
                    dl(tbl, "Export warm-intro routes", "footprint_warm_intro_routes.csv", src="V_WARMINTRO_FLOW")
                with wc2:
                    vmap = (fl.assign(_C=titlecountry(fl["DST_COUNTRY"]))
                              .groupby("_C")["GAP_VALUE_EUR"].sum().to_dict())
                    deck = deck_choropleth(vmap, base_rgb=(237, 137, 54), label="reachable gap €",
                                           fmt=lambda v: f"€{v:,.0f}")
                    if deck is not None:
                        st.pydeck_chart(deck, height=400)
                    st.caption("Darker = more gap value reachable via an operator we already serve. "
                               f"{tbl['CANON_GROUP'].nunique()} groups · {len(fl)} routes in view.")

        with isolate("Operator network"):
            fg = MV.force_graph_layout(net_canon, top=12) if (net_canon is not None and len(net_canon)) else None
            if not fg or fg["nodes"].empty:
                st.info("No cross-brand operator groups to graph.")
            else:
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
                    sizes = 13 + 30 * (pd.to_numeric(nd["sites"], errors="coerce").fillna(0) ** 0.5) / nsmax
                    fig.add_trace(go.Scatter(x=nd["x"], y=nd["y"], mode="markers+text", text=nd["id"],
                        textposition="top center", textfont=dict(size=9, color=INK),
                        marker=dict(size=sizes, color=color, symbol=sym, line=dict(width=1, color="rgba(255,255,255,0.4)")),
                        name=kind.title(), customdata=np.stack([nd["degree"], nd["sites"]], axis=-1),
                        hovertemplate="<b>%{text}</b><br>%{customdata[0]} links · %{customdata[1]:.0f} sites<extra></extra>"))
                fig.update_layout(**LAY, height=560, hovermode="closest",
                    title="Purple = operator group · Blue = brand · green edge = Planet already serves · size = sites",
                    xaxis=dict(visible=False), yaxis=dict(visible=False), legend=dict(orientation="h", y=-0.03))
                st.plotly_chart(fig, width="stretch")

        gcols = st.columns(2)
        with gcols[0], isolate("Hierarchy"):
            sb = MV.sunburst_frame(net_canon) if (net_canon is not None and len(net_canon)) else pd.DataFrame()
            if sb is None or not len(sb):
                st.info("No hierarchy to show.")
            else:
                fig = px.sunburst(sb, path=["GROUP", "BRAND_T", "COUNTRY_T"], values="SITES",
                                  color="SITES", color_continuous_scale="Teal")
                fig.update_layout(**LAY, height=500, title="Group → brand → market (size = served sites)")
                st.plotly_chart(fig, width="stretch")
        with gcols[1], isolate("Flow"):
            sk = MV.sankey_frame(net_canon) if (net_canon is not None and len(net_canon)) else None
            if not sk or not sk.get("source"):
                st.info("No flow to show.")
            else:
                labels, ng = sk["labels"], sk.get("n_groups", 0)
                ncolors = [PURPLE] * ng + [ACCENT] * (len(labels) - ng)
                fig = go.Figure(go.Sankey(node=dict(label=labels, color=ncolors, pad=11, thickness=14,
                        line=dict(width=0.5, color="rgba(255,255,255,0.25)")),
                    link=dict(source=sk["source"], target=sk["target"], value=sk["value"], color="rgba(56,178,172,0.28)")))
                fig.update_layout(**LAY, height=500, font_size=10, title="Group → brand (width = served sites)")
                st.plotly_chart(fig, width="stretch")

        st.divider()
        st.markdown("##### Priority playbook — ICP fit · eligible products · commercial approach")
        with isolate("Priority playbook"):
            if pb is None or not len(pb):
                st.info("Target playbook view (V_TARGET_PLAYBOOK) unavailable.")
            else:
                cards = MV.playbook_cards(pb, top=25)
                PB_CFG = {"ICP_SCORE": st.column_config.NumberColumn("ICP /100", format="%d"),
                          "GAP_VALUE_EUR": st.column_config.NumberColumn("Gap €", format="€%.0f"),
                          "RECOMMENDED_OPERATOR": "Reach out to", "OUTREACH_TYPE": "Route",
                          "DOMINANT_RELATIONSHIP": "Operating model", "PRIMARY_PRODUCTS": "Primary products",
                          "WARM_INTRO_PATH": "Warm-intro path"}
                show_cols = ["BRAND", "VERTICAL", "ICP_SCORE", "ICP_BAND", "RECOMMENDED_OPERATOR", "OUTREACH_TYPE",
                             "DOMINANT_RELATIONSHIP", "GAP_VALUE_EUR", "PRIMARY_PRODUCTS", "WARM_INTRO_PATH"]
                st.dataframe(cards[show_cols], width="stretch", hide_index=True, height=420, column_config=PB_CFG)
                dl(cards, "Export playbook", "footprint_target_playbook.csv", src="V_TARGET_PLAYBOOK")
                st.caption("ICP = transparent weighted fit (vertical .25 · opportunity .25 · whitespace .15 · warm-intro .15 "
                           "· evidence .10 · enterprise .10). Eligible products map to the brand's business type. Source: V_TARGET_PLAYBOOK.")

        with isolate("Target detail"):
            if pb is None or not len(pb):
                st.info("Target playbook view unavailable.")
            else:
                dd = pb.sort_values("ICP_SCORE", ascending=False)
                names = dd["BRAND"].astype(str).tolist()
                pick = st.selectbox("Target brand", names, index=0, key="intel_pb_pick",
                                    format_func=lambda s: str(s).title())
                row = dd[dd["BRAND"].astype(str) == pick].iloc[0]
                dcols = st.columns([2, 3])
                with dcols[0]:
                    comp = MV.icp_components(row)
                    fig = go.Figure(go.Scatterpolar(r=comp["VALUE"], theta=comp["AXIS"], fill="toself",
                        line_color=ACCENT, fillcolor="rgba(66,153,225,0.30)", hovertemplate="%{theta}: %{r}<extra></extra>"))
                    fig.update_layout(**LAY, height=360, title=f"ICP {int(row['ICP_SCORE'])} / 100 · {row['ICP_BAND']}",
                        polar=dict(bgcolor="rgba(0,0,0,0)",
                                   radialaxis=dict(range=[0, 100], showline=False, gridcolor="rgba(255,255,255,0.15)"),
                                   angularaxis=dict(gridcolor="rgba(255,255,255,0.15)")))
                    st.plotly_chart(fig, width="stretch")
                with dcols[1]:
                    st.markdown(f"#### {str(pick).title()}")
                    st.caption(f"{row.get('VERTICAL')} · {row.get('DOMINANT_RELATIONSHIP') or 'operator not yet verified'}")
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
                            f"{_s(row.get('WARM_BRANDS'))} · {_i(row.get('WARM_SITES'))} sites across "
                            f"{_i(row.get('WARM_COUNTRY_COUNT'))} markets.")
                        if dop:
                            st.markdown(
                                f"- **Direct alternative:** {dop}{dparent} — {drel}, "
                                f"~{_i(row.get('DIRECT_SITES'))} sites · evidence {dval}.")
                    else:
                        st.markdown(
                            f"- **{dop or rec}**{dparent} — {drel}, ~{_i(row.get('DIRECT_SITES'))} sites · evidence {dval}.")
                    _url = _s(row.get("DIRECT_SOURCE_URL"))
                    if _url.startswith("http"):
                        st.markdown(f"[Evidence source]({_url})")
                    st.markdown("---")
                    st.markdown(f"**How to approach.** {row.get('COMMERCIAL_APPROACH')}")
                    st.markdown(f"**Eligible products** (by business type). {row.get('ELIGIBLE_PRODUCTS')}")
                    st.markdown(f"**Warm-intro path.** {row.get('WARM_INTRO_PATH')}")
                    if row.get("RECOMMENDED_ACTION"):
                        st.info("Next best action: " + str(row.get("RECOMMENDED_ACTION")), icon=":material/bolt:")
        prov("V_OPERATOR_NETWORK_CANON", "V_WARMINTRO_FLOW", "V_TARGET_PLAYBOOK")

# ═══════════════════════════════════════════════════════════════════════════════
# 17 · PRIORITY MATRIX — brand × country, dual-filter, re-rankable (NEW)
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[16], "Priority matrix"):
    st.subheader("Brand × country priority matrix")
    st.caption(
        "Pick a **brand** to rank its countries, or a **country** to rank its brands — not just the #1. "
        "Re-rank by the composite score or any single glass-box component. Unsized cells (no external "
        "market size) carry no composite and sort last, so an unsized market can never out-rank a sized "
        "gap. Source: V_CELL_PRIORITY.")
    if cpri is None or not len(cpri):
        st.info("V_CELL_PRIORITY unavailable — run sql/operator_intel/07_unified_views.sql.")
    else:
        cp = cpri.copy()
        BASES = {
            "Composite priority": "COMPOSITE_PRIORITY",
            "Gap value (€)": "C_GAP_VALUE",
            "Unserved sites": "C_UNSERVED",
            "Operator readiness": "C_OPERATOR",
            "Toehold (grow where present)": "C_TOEHOLD",
        }
        mcols = st.columns([1.5, 1.2, 1.0])
        mode = mcols[0].radio("View", ["By brand → ranked countries", "By country → ranked brands"],
                              key="mx_mode", horizontal=False)
        basis_label = mcols[1].selectbox("Rank by", list(BASES), key="mx_basis")
        basis = BASES[basis_label] if BASES[basis_label] in cp.columns else "COMPOSITE_PRIORITY"
        topn = int(mcols[2].slider("Show top", 5, 50, 15, key="mx_topn"))

        num_fmt = {
            "COMPOSITE_PRIORITY": st.column_config.NumberColumn("Composite", format="%.1f"),
            "GAP_VALUE_EUR": st.column_config.NumberColumn("Gap value €", format="%.0f"),
            "GAP_SITES": st.column_config.NumberColumn("Unserved", format="%d"),
            "PENETRATION_PCT": st.column_config.NumberColumn("Penetration %", format="%.0f"),
            "C_GAP_VALUE": st.column_config.NumberColumn("c·gap", format="%.2f"),
            "C_UNSERVED": st.column_config.NumberColumn("c·unserved", format="%.2f"),
            "C_OPERATOR": st.column_config.NumberColumn("c·operator", format="%.2f"),
            "C_TOEHOLD": st.column_config.NumberColumn("c·toehold", format="%.2f"),
        }

        if mode.startswith("By brand"):
            brands = sorted(cp["BRAND"].dropna().astype(str).unique().tolist())
            pick = st.selectbox("Brand", brands, key="mx_brand", format_func=lambda s: str(s).title())
            sub = cp[cp["BRAND"].astype(str) == pick].copy()
            label_col, keep = "COUNTRY", [
                "COUNTRY", "COMPOSITE_PRIORITY", "GAP_VALUE_EUR", "GAP_SITES", "PENETRATION_PCT",
                "OPERATOR_NAME", "OPERATOR_VALIDATION_STATE", "C_GAP_VALUE", "C_UNSERVED",
                "C_OPERATOR", "C_TOEHOLD", "RANK_IN_BRAND"]
            axis_title = f"{str(pick).title()} — priority countries"
        else:
            countries = sorted(cp["COUNTRY"].dropna().astype(str).unique().tolist())
            pick = st.selectbox("Country", countries, key="mx_country", format_func=lambda s: str(s).title())
            sub = cp[cp["COUNTRY"].astype(str) == pick].copy()
            label_col, keep = "BRAND", [
                "BRAND", "VERTICAL", "COMPOSITE_PRIORITY", "GAP_VALUE_EUR", "GAP_SITES", "PENETRATION_PCT",
                "OPERATOR_NAME", "OPERATOR_VALIDATION_STATE", "C_GAP_VALUE", "C_UNSERVED",
                "C_OPERATOR", "C_TOEHOLD", "RANK_IN_COUNTRY"]
            axis_title = f"{str(pick).title()} — priority brands"

        sub = sub.sort_values(basis, ascending=False, na_position="last").head(topn)
        sized = sub[sub["COMPOSITE_PRIORITY"].notna()] if "COMPOSITE_PRIORITY" in sub.columns else sub
        if sub.empty:
            st.info("No cells for this selection.")
        else:
            bar_src = sub[sub[basis].notna()].copy()
            if len(bar_src):
                bar_src[label_col] = bar_src[label_col].astype(str).str.title()
                fig = px.bar(bar_src.iloc[::-1], x=basis, y=label_col, orientation="h",
                             color=basis, color_continuous_scale="Teal")
                fig.update_layout(**LAY, height=max(260, 26 * len(bar_src)), title=axis_title,
                                  coloraxis_showscale=False, margin=dict(l=8, r=8, t=40, b=8))
                st.plotly_chart(fig, width="stretch")
            show = sub[[c for c in keep if c in sub.columns]].copy()
            for c in ("BRAND", "COUNTRY", "OPERATOR_NAME"):
                if c in show.columns:
                    show[c] = show[c].astype(str).str.title()
            st.dataframe(show, width="stretch", hide_index=True,
                         column_config={k: v for k, v in num_fmt.items() if k in show.columns})
            st.caption(f"{len(sized)} sized / {len(sub)} shown cells. "
                       "Composite = 100·(0.40·gap + 0.20·unserved + 0.25·operator + 0.15·toehold).")
            dl(sub, "Export this ranking", "priority_matrix_slice.csv", src="V_CELL_PRIORITY")

        with st.expander("Vertical heatmap (brand × country composite)"):
            verts = sorted(cp["VERTICAL"].dropna().astype(str).unique().tolist()) if "VERTICAL" in cp.columns else []
            if not verts:
                st.info("No vertical dimension available.")
            else:
                v = st.selectbox("Vertical", verts, key="mx_heat_vert")
                hv = cp[(cp["VERTICAL"].astype(str) == v) & cp["COMPOSITE_PRIORITY"].notna()]
                if hv.empty:
                    st.info("No sized cells in this vertical yet (research pending).")
                else:
                    piv = hv.pivot_table(index="BRAND", columns="COUNTRY",
                                         values="COMPOSITE_PRIORITY", aggfunc="max")
                    piv = piv.loc[piv.max(axis=1).sort_values(ascending=False).index]
                    piv.index = [str(i).title() for i in piv.index]
                    piv.columns = [str(c).title() for c in piv.columns]
                    hfig = px.imshow(piv, color_continuous_scale="Teal", aspect="auto",
                                     labels=dict(color="Composite"))
                    hfig.update_layout(**LAY, height=max(300, 22 * len(piv)),
                                       margin=dict(l=8, r=8, t=10, b=8))
                    st.plotly_chart(hfig, width="stretch")

# ═══════════════════════════════════════════════════════════════════════════════
# 18 · OPERATOR ROSTER — every operator found per cell (R1) + verified (R2) badges
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[17], "Operator roster"):
    st.subheader("Operator roster — every operator we found")
    st.caption(
        "We publish one top operator per brand × country, but franchised markets usually have several. "
        "This shows the **full roster** with each candidate's confidence, the published **primary** marked, "
        "and human-verified **Internal Planet Knowledge** picks flagged. Franchised cells where we found "
        "only one operator are flagged *'multiple operators expected'* — the roster is not exhaustive. "
        "Source: V_OPERATOR_CANDIDATES · MART_OPERATOR_INTEL.")
    if ocand is None or not len(ocand):
        st.info("V_OPERATOR_CANDIDATES unavailable — run sql/operator_intel/07_unified_views.sql.")
    else:
        oc = ocand.copy()
        flags = opi.copy() if opi is not None else pd.DataFrame()
        n_cells = int((flags["EXTERNAL_OPERATOR"].notna()).sum()) if has(flags, "EXTERNAL_OPERATOR") else oc["BRAND"].nunique()
        n_multi = int(flags["MULTI_OPERATOR_FLAG"].sum()) if has(flags, "MULTI_OPERATOR_FLAG") else 0
        n_franch = int(flags["FRANCHISED_MULTI_EXPECTED"].sum()) if has(flags, "FRANCHISED_MULTI_EXPECTED") else 0
        n_verified = int((oc["VALIDATION_STATE"] == "VERIFIED_INTERNAL").sum()) if has(oc, "VALIDATION_STATE") else 0
        mk = st.columns(4)
        mk[0].metric("Cells with an operator", intc(n_cells))
        mk[1].metric("Multi-operator cells", intc(n_multi))
        mk[2].metric("Franchised, only one found", intc(n_franch), help="Roster likely incomplete — review.")
        mk[3].metric("Verified (Internal Planet Knowledge)", intc(n_verified))

        fc = st.columns([1.3, 1, 1])
        verts = ["(all)"] + (sorted(oc["VERTICAL"].dropna().astype(str).unique().tolist()) if "VERTICAL" in oc.columns else [])
        fv = fc[0].selectbox("Vertical", verts, key="rost_vert")
        only_multi = fc[1].checkbox("Only multi-operator", value=True, key="rost_multi")
        only_franch = fc[2].checkbox("Only franchised-alone", value=False, key="rost_franch")

        cells = oc[["BRAND", "COUNTRY", "VERTICAL", "N_CANDIDATES"]].drop_duplicates() if "VERTICAL" in oc.columns \
            else oc[["BRAND", "COUNTRY", "N_CANDIDATES"]].drop_duplicates()
        if has(flags, "MULTI_OPERATOR_FLAG"):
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
            st.info("No cells match these filters.")
        else:
            cells = cells.assign(CELL=cells["BRAND"].astype(str).str.title() + " · " + cells["COUNTRY"].astype(str).str.title())
            pick = st.selectbox(f"Cell ({len(cells)} match filters)", cells["CELL"].tolist(), key="rost_cell")
            row = cells[cells["CELL"] == pick].iloc[0]
            roster = oc[(oc["BRAND"] == row["BRAND"]) & (oc["COUNTRY"] == row["COUNTRY"])].copy()
            roster = roster.sort_values("OPERATOR_RANK")
            if "FRANCHISED_MULTI_EXPECTED" in row.index and bool(row.get("FRANCHISED_MULTI_EXPECTED")):
                st.warning("Franchised market with a single operator found — the roster is likely incomplete. "
                           "Expect other franchisees; flag for Internal Planet Knowledge review.",
                           icon=":material/info:")
            badge = []
            for r in roster.itertuples():
                tag = "★ PRIMARY" if getattr(r, "IS_PUBLISHED_WINNER", False) else f"#{getattr(r, 'OPERATOR_RANK', '')}"
                vi = " · ✔ VERIFIED (Internal Planet Knowledge)" if getattr(r, "VALIDATION_STATE", "") == "VERIFIED_INTERNAL" else ""
                badge.append({
                    "": tag,
                    "Operator": _s(getattr(r, "OPERATOR_NAME", "")),
                    "Relationship": _s(getattr(r, "RELATIONSHIP_TYPE", "")).replace("_", " ").title(),
                    "Parent": _s(getattr(r, "PARENT_GROUP", "")),
                    "Confidence": _s(getattr(r, "CONFIDENCE_BAND", "")),
                    "Validation": _s(getattr(r, "VALIDATION_STATE", "")) + vi,
                    "Source": _s(getattr(r, "SOURCE_CATEGORY", "")),
                    "Sources #": getattr(r, "N_INDEPENDENT_SOURCES", None),
                    "As of": _s(getattr(r, "AS_OF_YEAR", "")),
                    "URL": _s(getattr(r, "SOURCE_URL", "")),
                })
            st.dataframe(pd.DataFrame(badge), width="stretch", hide_index=True,
                         column_config={"URL": st.column_config.LinkColumn("URL")})
            st.caption(f"{len(roster)} distinct operator(s) found in {pick}. "
                       "The commercial Command Center lets reviewers CONFIRM / REJECT / REPLACE any of these "
                       "— a confirmed pick becomes the top-authority VERIFIED_INTERNAL operator on the next refresh.")
            dl(roster, "Export roster (this cell)", "operator_roster_cell.csv", src="V_OPERATOR_CANDIDATES")
        prov("V_OPERATOR_CANDIDATES", "MART_OPERATOR_INTEL")


# ═══════════════════════════════════════════════════════════════════════════════
# 19 · ANALYST WORKBENCH — one filterable cell table (gap · operator · evidence · NBA)
# ═══════════════════════════════════════════════════════════════════════════════
with panel(tabs[18], "Analyst workbench"):
    so_what("Gap, operator, reliability and next-best action for every brand × market cell in one filterable, "
            "exportable table — pick a brand to see all its markets, or a market to see all its brands.")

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
                "PRIORITY_RANK": "BRAND_PRIORITY_RANK", "EVIDENCE_CONFIDENCE_BAND": "BRAND_EVIDENCE_CONFIDENCE_BAND",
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
                     "GAP_VALUE_ILLUSTRATIVE_EUR", "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE", "EXTERNAL_RELIABILITY",
                     "CONFIDENCE_BAND", "EXTERNAL_OPERATOR", "RELATIONSHIP_TYPE", "OPERATOR_VALIDATION_STATE",
                     "RECOMMENDED_ACTION", "PLAY_TYPE", "COMPOSITE_PRIORITY", "SOURCE_URL"]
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
        "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value (all)", format="€%.0f"),
        "GAP_VALUE_ILLUSTRATIVE_EUR_SINGLESOURCE": st.column_config.NumberColumn("Gap value (3C)", format="€%.0f"),
        "REV_PER_STORE_EUR": st.column_config.NumberColumn("€/store", format="€%.0f"),
        "RPE_USED": st.column_config.NumberColumn("€/store used", format="€%.0f"),
        "PENETRATION_PCT": st.column_config.NumberColumn("Pen % (all)", format="%.0f%%"),
        "PENETRATION_PCT_SINGLESOURCE": st.column_config.NumberColumn("Pen % (3C)", format="%.0f%%"),
        "EXTERNAL_SITES": st.column_config.NumberColumn("Ext sites", format="%.0f"),
        "EXTERNAL_SITES_LOW": st.column_config.NumberColumn("Ext low", format="%.0f"),
        "EXTERNAL_SITES_HIGH": st.column_config.NumberColumn("Ext high", format="%.0f"),
        "GAP_SITES": st.column_config.NumberColumn("Gap sites (all)", format="%.0f"),
        "GAP_SITES_SINGLESOURCE": st.column_config.NumberColumn("Gap sites (3C)", format="%.0f"),
        "SERVED_STORES": st.column_config.NumberColumn("Served (all)", format="%.0f"),
        "SERVED_SINGLESOURCE": st.column_config.NumberColumn("Served (3C)", format="%.0f"),
        "COVERAGE_STATE": st.column_config.TextColumn("State (all)"),
        "COVERAGE_STATE_SINGLESOURCE": st.column_config.TextColumn("State (3C)"),
        "COMPOSITE_PRIORITY": st.column_config.NumberColumn("Priority", format="%.0f"),
        "CONFIDENCE_SCORE": st.column_config.NumberColumn("Conf score", format="%.2f"),
        "SOURCE_URL": st.column_config.LinkColumn("Source"),
    }

    work = flt_cell(_aw_frame())
    if work is None or not len(work):
        st.info("No cells match the current sidebar filters.", icon=":material/info:")
    else:
        c1, c2, c3 = st.columns([2, 2, 3])
        b_opts = ["(All brands)"] + sorted(work["BRAND"].dropna().astype(str).unique().tolist())
        y_opts = ["(All markets)"] + sorted(work["COUNTRY"].dropna().astype(str).unique().tolist())
        pick_b = c1.selectbox("Brand", b_opts, key="aw_brand",
                              format_func=lambda s: s if s.startswith("(") else s.title())
        pick_y = c2.selectbox("Market", y_opts, key="aw_country",
                              format_func=lambda s: s if s.startswith("(") else s.title())
        search = c3.text_input("Search brand / market / operator", key="aw_search", placeholder="type to filter…")
        t1, t2, t3 = st.columns(3)
        only_action = t1.toggle("Actionable only (whitespace + partial)", key="aw_action")
        only_ext = t2.toggle("Has external footprint only", key="aw_ext")
        show_all = t3.toggle("Show all columns", key="aw_allcols")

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
                    intc(int((view["CONFIDENCE_BAND"] == "HIGH").sum())) if "CONFIDENCE_BAND" in view.columns else "—")

        cols = [c for c in (_AW_ALLCOLS if show_all else _AW_ESSENTIAL) if c in view.columns]
        st.dataframe(tint(view[cols]), width="stretch", hide_index=True, height=560,
                     column_config={k: v for k, v in _AW_CFG.items() if k in cols})
        st.caption("One row per brand × market cell. Brand-level next-best-action fields (recommended action, play, "
                   "brand priority) repeat across that brand's markets. Toggle **Show all columns** for the full "
                   "evidence / explainability set.")
        prov("MART_GAP_CELL", "MART_OPERATOR_INTEL", "MART_NEXT_BEST_ACTION")
        dl(view, "Export analyst workbench (filtered)", "footprint_analyst_workbench.csv", src="MART_GAP_CELL")
