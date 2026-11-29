"""
Footprint Command Center — commercial / marketing analytics engine
===================================================================
Glass-box, honest analytics derived ONLY from the gold marts. Nothing is
fabricated: every output traces to measured internal data + citation-gated,
authority-tiered external evidence. Scores are transparent weighted blends,
never presented as trained probabilities (we have no outcome labels yet).

Pure functions: take pandas DataFrames (uppercase Snowflake columns), return
enriched DataFrames / dicts. No Streamlit, no I/O — unit-testable.
"""
from __future__ import annotations

from urllib.parse import urlsplit

import networkx as nx
import numpy as np
import pandas as pd

# ── transparent composite-score weights (documented, sum = 1.0) ────────────────
COMPOSITE_WEIGHTS = {
    "gap_value": 0.40,        # illustrative € opportunity
    "reliability": 0.20,      # internal-coverage reliability (MART_BRAND_SCORE: served stores + countries)
    "headroom": 0.15,         # unserved share (100 - penetration)
    "warm_intro": 0.15,       # an operator we already serve can introduce us
    "reach": 0.10,            # multi-market footprint (strategic breadth)
}

SEGMENT_ORDER = ["Enter — whitespace", "Expand — grow served", "Defend — retain", "Watch — low signal"]

# Strict reconcile vocabulary (09). CONFLICTED = >=2 independent sources disagree; the value is
# still published, so it stays in every total and is bucketed as "review" (needs adjudication).
REL_TIERS = ["HIGH_AUTHORITY", "CORROBORATED", "CONFLICTED", "SINGLE_SOURCE", "LOW_SOURCE_REVIEW"]
TIER_BUCKET = {"HIGH_AUTHORITY": "trusted", "CORROBORATED": "trusted", "SINGLE_SOURCE": "single",
               "CONFLICTED": "review", "LOW_SOURCE_REVIEW": "review"}
CONFIDENCE_BANDS = ["HIGH", "MEDIUM", "LOW"]
PLAY_TYPES = ["DIRECT_TO_BRAND", "OPERATOR_PLAY", "DIRECT_AND_OPERATOR", "UNKNOWN"]

# Decision-table vocabulary, read straight off the reconcile tiers (never re-derived from raw evidence).
# REPORTED = any other published tier: one independent source, incl. an official filing (HIGH_AUTHORITY).
EVIDENCE_STATUS = ["CORROBORATED", "REPORTED", "CONFLICTED"]
VERIFY_STATES = ["NEEDS VERIFICATION", "OK", "NO EVIDENCE"]
HEALTH_STATES = ["PASS", "WARN", "FAIL"]
SEGMENT_PLAY = {"Enter — whitespace": "land via an operator warm-intro",
                "Expand — grow served": "widen within the brands we already serve",
                "Defend — retain": "protect and upsell", "Watch — low signal": "corroborate before spend"}

# Data-health thresholds (named so the bar is explicit, not buried in the UI).
MART_MAX_AGE_H = 24 * 7          # marts older than a week -> refresh()/TASK_FI_REFRESH is not running
EVIDENCE_MAX_AGE_H = 24 * 30     # evidence older than a month -> the research lane is idle
DATED_MIN_PCT = 50.0             # share of sized cells whose source declares an as-of year


# ── shared formatting (app tables/KPIs/'so what' lines use the same rules) ─────
def _missing(n) -> bool:
    try:
        return n is None or bool(pd.isna(n))
    except (TypeError, ValueError):
        return False


def _txt(v) -> str:
    """Display text; '' for None / NaN (pandas 3 string columns hold NaN, not None)."""
    return "" if _missing(v) else str(v)


def fmt_eur(n) -> str:
    if _missing(n):
        return "—"
    n = float(n)
    if abs(n) >= 1e6:
        return f"€{n/1e6:,.2f}M"
    if abs(n) >= 1e3:
        return f"€{n/1e3:,.0f}K"
    return f"€{n:,.0f}"


def fmt_int(n) -> str:
    return "—" if _missing(n) else f"{int(round(float(n))):,}"


def fmt_pct(x, digits: int = 0) -> str:
    return "—" if _missing(x) else f"{float(x):.{digits}f}%"


def fmt_age(hours) -> str:
    if _missing(hours):
        return "—"
    h = max(float(hours), 0.0)
    if h < 1:
        return f"{int(round(h * 60))} min"
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} d"


def source_domain(url) -> str | None:
    """Display host of a citation URL (scheme and leading www. stripped); None when absent/unparseable."""
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        host = urlsplit(url.strip()).hostname or ""
    except ValueError:
        return None
    host = host[4:] if host.startswith("www.") else host
    return host or None


def _minmax(s: pd.Series) -> pd.Series:
    s = pd.to_numeric(s, errors="coerce").fillna(0.0)
    lo, hi = float(s.min()), float(s.max())
    if hi - lo < 1e-12:
        return pd.Series(np.zeros(len(s)), index=s.index)
    return (s - lo) / (hi - lo)


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series(np.zeros(len(df)), index=df.index)
    return pd.to_numeric(df[col], errors="coerce").fillna(0.0)


def brand_master(sow: pd.DataFrame, nba: pd.DataFrame) -> pd.DataFrame:
    """Per-brand master frame: SoW economics + NBA reliability / warm-intro."""
    keep = ["BRAND", "RELIABILITY_SCORE", "RELIABILITY_TIER", "TOP_CROSS_BRAND_OPERATOR",
            "OPERATOR_BRAND_COUNT", "LOW_SOURCE_CELLS", "RECOMMENDED_ACTION",
            "PRIORITY_RANK", "COVERAGE_STATE",
            # reconcile upgrade (09) — present once the integrated build has run; NBA is brand-grain
            "CONFLICTED_CELLS", "EVIDENCE_CONFIDENCE_SCORE", "EVIDENCE_CONFIDENCE_BAND",
            "OPERATING_MODEL", "PLAY_TYPE", "TOP_PARENT_GROUP", "PARENT_GROUP_BRAND_COUNT",
            "FEEDBACK_VERDICT", "FEEDBACK_MULTIPLIER", "FEEDBACK_RANK"]
    nba_cols = [c for c in keep if c in nba.columns]
    m = sow.merge(nba[nba_cols].drop_duplicates("BRAND"), on="BRAND", how="left", suffixes=("", "_NBA"))
    m["PENETRATION_PCT"] = _num(m, "PENETRATION_PCT")
    m["HEADROOM_PCT"] = (100.0 - m["PENETRATION_PCT"]).clip(lower=0.0, upper=100.0)
    m["WARM_INTRO"] = m.get("TOP_CROSS_BRAND_OPERATOR").notna() if "TOP_CROSS_BRAND_OPERATOR" in m else False
    m["RELIABILITY_SCORE"] = _num(m, "RELIABILITY_SCORE")
    return m


def add_composite(m: pd.DataFrame, weights: dict | None = None) -> pd.DataFrame:
    """Transparent 0–100 opportunity composite. Glass-box: components shown."""
    w = weights or COMPOSITE_WEIGHTS
    m = m.copy()
    gapval_n = _minmax(_num(m, "GAP_VALUE_ILLUSTRATIVE_EUR"))
    rel_n = (_num(m, "RELIABILITY_SCORE") / 100.0).clip(0, 1)
    head_n = (_num(m, "HEADROOM_PCT") / 100.0).clip(0, 1)
    warm_n = m["WARM_INTRO"].astype(float) if "WARM_INTRO" in m else pd.Series(np.zeros(len(m)), index=m.index)
    reach_n = _minmax(_num(m, "SERVED_COUNTRIES"))
    m["C_GAPVAL"] = gapval_n
    m["C_RELIABILITY"] = rel_n
    m["C_HEADROOM"] = head_n
    m["C_WARM"] = warm_n
    m["C_REACH"] = reach_n
    m["COMPOSITE_SCORE"] = (
        100.0 * (w["gap_value"] * gapval_n + w["reliability"] * rel_n
                 + w["headroom"] * head_n + w["warm_intro"] * warm_n + w["reach"] * reach_n)
    ).round(1)
    m = m.sort_values("COMPOSITE_SCORE", ascending=False).reset_index(drop=True)
    m.insert(0, "RANK", np.arange(1, len(m) + 1))
    return m


def segment_brands(m: pd.DataFrame, k: int = 4, seed: int = 7) -> pd.DataFrame:
    """k-means (scipy) brand segmentation into commercial archetypes."""
    m = m.copy()
    feats = ["PENETRATION_PCT", "GAP_VALUE_ILLUSTRATIVE_EUR", "REV_PER_STORE_EUR",
             "SERVED_COUNTRIES", "EXTERNAL_SITES"]
    X = np.column_stack([_num(m, f).to_numpy(dtype=float) for f in feats])
    # z-score standardise (guard zero-variance)
    mu = X.mean(axis=0)
    sd = X.std(axis=0)
    sd[sd < 1e-12] = 1.0
    Z = (X - mu) / sd

    n = len(m)
    if n < k:
        m["CLUSTER"] = 0
        m["SEGMENT"] = SEGMENT_ORDER[0]
        return m

    try:
        from scipy.cluster.vq import kmeans2
        np.random.seed(seed)
        _, labels = kmeans2(Z, k, minit="++", seed=seed)
    except Exception:
        # deterministic fallback: quantile bucket on composite
        labels = pd.qcut(_num(m, "GAP_VALUE_ILLUSTRATIVE_EUR").rank(method="first"),
                         k, labels=False, duplicates="drop").to_numpy()
    m["CLUSTER"] = labels.astype(int)

    # label clusters by archetype using cluster mean gap-value vs penetration
    med_gap = _num(m, "GAP_VALUE_ILLUSTRATIVE_EUR").median()
    med_pen = _num(m, "PENETRATION_PCT").median()

    def _label(sub: pd.DataFrame) -> str:
        g = _num(sub, "GAP_VALUE_ILLUSTRATIVE_EUR").mean()
        p = _num(sub, "PENETRATION_PCT").mean()
        if g >= med_gap and p < med_pen:
            return "Enter — whitespace"
        if g >= med_gap and p >= med_pen:
            return "Expand — grow served"
        if g < med_gap and p >= med_pen:
            return "Defend — retain"
        return "Watch — low signal"

    lab_map = {c: _label(m[m["CLUSTER"] == c]) for c in sorted(m["CLUSTER"].unique())}
    m["SEGMENT"] = m["CLUSTER"].map(lab_map)
    return m


def attractiveness(m: pd.DataFrame) -> pd.DataFrame:
    """Market-attractiveness (external market € value proxy) vs our presence."""
    m = m.copy()
    m["MARKET_VALUE_PROXY"] = (_num(m, "EXTERNAL_SITES") * _num(m, "REV_PER_STORE_EUR"))
    return m


def sizing_bands(gap: pd.DataFrame) -> pd.DataFrame:
    """Per-brand low / base / high illustrative gap value from the evidence range."""
    g = gap.copy()
    served = _num(g, "SERVED_STORES")
    rpe = _num(g, "RPE_USED")
    if rpe.sum() == 0:
        rpe = _num(g, "REV_PER_STORE_EUR")
    base_sites = _num(g, "EXTERNAL_SITES")
    lo_sites = _num(g, "EXTERNAL_SITES_LOW").where(_num(g, "EXTERNAL_SITES_LOW") > 0, base_sites)
    hi_sites = _num(g, "EXTERNAL_SITES_HIGH").where(_num(g, "EXTERNAL_SITES_HIGH") > 0, base_sites)
    g["GAP_LOW_EUR"] = ((lo_sites - served).clip(lower=0) * rpe)
    g["GAP_BASE_EUR"] = _num(g, "GAP_VALUE_ILLUSTRATIVE_EUR")
    g["GAP_HIGH_EUR"] = ((hi_sites - served).clip(lower=0) * rpe)
    out = (g.groupby("BRAND")
           .agg(GAP_LOW_EUR=("GAP_LOW_EUR", "sum"), GAP_BASE_EUR=("GAP_BASE_EUR", "sum"),
                GAP_HIGH_EUR=("GAP_HIGH_EUR", "sum"))
           .reset_index())
    # ensure low <= base <= high
    out["GAP_LOW_EUR"] = out[["GAP_LOW_EUR", "GAP_BASE_EUR"]].min(axis=1)
    out["GAP_HIGH_EUR"] = out[["GAP_HIGH_EUR", "GAP_BASE_EUR"]].max(axis=1)
    return out.sort_values("GAP_BASE_EUR", ascending=False).reset_index(drop=True)


def operator_graph(ops: pd.DataFrame, opmap: pd.DataFrame, top: int = 10) -> dict:
    """Bipartite operator→brand graph for the warm-intro portfolio plays."""
    xb = ops.copy()
    if "IS_CROSS_BRAND_OPERATOR" in xb.columns:
        xb = xb[xb["IS_CROSS_BRAND_OPERATOR"] == True]  # noqa: E712
    xb = xb.sort_values(["BRANDS_SERVED", "TOTAL_SITES"], ascending=False).head(top)
    top_ops = xb["OPERATOR"].tolist()

    em = opmap[opmap["OPERATOR"].isin(top_ops)].copy()
    em = (em.groupby(["OPERATOR", "BRAND"])
          .agg(SITES=("SITES", "sum")).reset_index())

    operators = top_ops
    brands = sorted(em["BRAND"].dropna().unique().tolist())
    o_y = {o: i for i, o in enumerate(operators)}
    b_y = {b: i for i, b in enumerate(brands)}
    nspan = max(len(operators), len(brands), 1)

    def _scale(idx, count):
        if count <= 1:
            return nspan / 2.0
        return idx * (nspan - 1) / (count - 1)

    nodes = []
    for o in operators:
        nodes.append({"id": o, "kind": "operator", "x": 0.0, "y": _scale(o_y[o], len(operators)),
                      "size": float(xb.loc[xb["OPERATOR"] == o, "TOTAL_SITES"].sum())})
    for b in brands:
        nodes.append({"id": b, "kind": "brand", "x": 1.0, "y": _scale(b_y[b], len(brands)),
                      "size": float(em.loc[em["BRAND"] == b, "SITES"].sum())})
    nodes_df = pd.DataFrame(nodes)
    edges = []
    for _, r in em.iterrows():
        edges.append({"x0": 0.0, "y0": _scale(o_y[r["OPERATOR"]], len(operators)),
                      "x1": 1.0, "y1": _scale(b_y[r["BRAND"]], len(brands)),
                      "operator": r["OPERATOR"], "brand": r["BRAND"], "sites": r["SITES"]})
    return {"nodes": nodes_df, "edges": pd.DataFrame(edges), "summary": xb}


def coverage_roadmap(gap: pd.DataFrame, top: int = 25) -> pd.DataFrame:
    """Illustrative escalation backlog: abstained cells ranked for Option-A corroboration.

    NOT a sized figure — abstained cells have no admissible external count yet. The
    rank blends the brand's observed value density with the market's observed external
    footprint, both measured, to point the next (governed) research pass at the cells
    most likely to matter.
    """
    g = gap.copy()
    abstained = g[g["EXTERNAL_RELIABILITY"].isna() | (g["COVERAGE_STATE"] == "NO_EXTERNAL")].copy()
    sized = g[g["EXTERNAL_RELIABILITY"].notna()].copy()

    brand_val = (sized.groupby("BRAND")["GAP_VALUE_ILLUSTRATIVE_EUR"].sum())
    country_ext = (sized.groupby("COUNTRY")["EXTERNAL_SITES"].sum())
    bn = _minmax(abstained["BRAND"].map(brand_val).fillna(0.0))
    cn = _minmax(abstained["COUNTRY"].map(country_ext).fillna(0.0))
    rpe = _num(abstained, "REV_PER_STORE_EUR")
    rpe_n = _minmax(rpe)
    abstained = abstained.assign(
        ESCALATION_SCORE=(100.0 * (0.5 * bn.values + 0.3 * cn.values + 0.2 * rpe_n.values)).round(1)
    )
    cols = ["BRAND", "COUNTRY", "VERTICAL", "SERVED_STORES", "REV_PER_STORE_EUR", "ESCALATION_SCORE"]
    cols = [c for c in cols if c in abstained.columns]
    return abstained.sort_values("ESCALATION_SCORE", ascending=False)[cols].head(top).reset_index(drop=True)


def trusted_value_split(gap: pd.DataFrame, tier_col: str = "EXTERNAL_RELIABILITY") -> dict:
    """Headline reliability split of the actionable € opportunity.

    trusted = HIGH_AUTHORITY + CORROBORATED · single = SINGLE_SOURCE · review = CONFLICTED +
    LOW_SOURCE_REVIEW (+ any unknown tier), so trusted + single + review == total always.
    tier_col="LEGACY_TIER" gives the pre-upgrade lenient split for a like-for-like comparison.
    """
    a = gap[(gap["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])) & (_num(gap, "GAP_SITES") > 0)]
    total = float(_num(a, "GAP_VALUE_ILLUSTRATIVE_EUR").sum())
    tier = a[tier_col] if tier_col in a.columns else pd.Series([None] * len(a), index=a.index, dtype=object)
    bucket = tier.map(TIER_BUCKET).fillna("review")
    val = _num(a, "GAP_VALUE_ILLUSTRATIVE_EUR")
    trusted, single = float(val[bucket == "trusted"].sum()), float(val[bucket == "single"].sum())
    review = float(val[bucket == "review"].sum())
    conflicted = float(val[tier == "CONFLICTED"].sum())
    return {
        "total": total, "trusted": trusted, "single": single, "review": review,
        "conflicted": conflicted, "low_source": review - conflicted,
        "trusted_pct": (100.0 * trusted / total) if total else 0.0,
        "actionable_cells": int(len(a)),
        "trusted_cells": int((bucket == "trusted").sum()),
        "conflicted_cells": int((tier == "CONFLICTED").sum()),
        "tier_col": tier_col,
    }


def confidence_sizing(gap: pd.DataFrame) -> pd.DataFrame:
    """Per-brand actionable gap € split by confidence_band, plus a confidence-weighted value.

    CONF_WEIGHTED_EUR = sum(gap € x confidence_score): a transparent, heuristic (uncalibrated)
    haircut, not a probability. Empty frame until the reconcile marts carry CONFIDENCE_BAND.
    """
    cols = ["BRAND", "GAP_HIGH_CONF_EUR", "GAP_MEDIUM_CONF_EUR", "GAP_LOW_CONF_EUR", "GAP_TOTAL_EUR",
            "CONF_WEIGHTED_EUR"]
    if "CONFIDENCE_BAND" not in gap.columns or "CONFIDENCE_SCORE" not in gap.columns:
        return pd.DataFrame(columns=cols)
    a = gap[(gap["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])) & (_num(gap, "GAP_SITES") > 0)].copy()
    a["_V"] = _num(a, "GAP_VALUE_ILLUSTRATIVE_EUR")
    a["_W"] = a["_V"] * _num(a, "CONFIDENCE_SCORE")
    for band in CONFIDENCE_BANDS:
        a[f"GAP_{band}_CONF_EUR"] = a["_V"].where(a["CONFIDENCE_BAND"] == band, 0.0)
    out = (a.groupby("BRAND")
           .agg(GAP_HIGH_CONF_EUR=("GAP_HIGH_CONF_EUR", "sum"), GAP_MEDIUM_CONF_EUR=("GAP_MEDIUM_CONF_EUR", "sum"),
                GAP_LOW_CONF_EUR=("GAP_LOW_CONF_EUR", "sum"), GAP_TOTAL_EUR=("_V", "sum"),
                CONF_WEIGHTED_EUR=("_W", "sum"))
           .reset_index())
    return out.sort_values("GAP_TOTAL_EUR", ascending=False).reset_index(drop=True)[cols]


def confidence_band_totals(gap: pd.DataFrame) -> pd.DataFrame:
    """Actionable cells and gap € per confidence band (HIGH / MEDIUM / LOW); empty if not built."""
    if "CONFIDENCE_BAND" not in gap.columns:
        return pd.DataFrame(columns=["CONFIDENCE_BAND", "CELLS", "GAP_EUR", "SHARE_PCT"])
    a = gap[(gap["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])) & (_num(gap, "GAP_SITES") > 0)].copy()
    a["_V"] = _num(a, "GAP_VALUE_ILLUSTRATIVE_EUR")
    t = (a.groupby("CONFIDENCE_BAND").agg(CELLS=("BRAND", "size"), GAP_EUR=("_V", "sum"))
         .reindex(CONFIDENCE_BANDS).fillna(0.0).rename_axis("CONFIDENCE_BAND").reset_index())
    tot = float(t["GAP_EUR"].sum())
    t["SHARE_PCT"] = (100.0 * t["GAP_EUR"] / tot) if tot else 0.0
    t["CELLS"] = t["CELLS"].astype(int)
    return t


def play_split(nba: pd.DataFrame) -> pd.DataFrame:
    """Direct-to-brand vs operator play mix (brand grain), with warm-intro availability.

    PLAY_TYPE comes from the brand's operating model (OWNED -> DIRECT_TO_BRAND, FRANCHISED ->
    OPERATOR_PLAY, MIXED -> DIRECT_AND_OPERATOR, no evidence -> UNKNOWN). Empty until built.
    """
    cols = ["PLAY_TYPE", "BRANDS", "GAP_EUR", "WITH_WARM_INTRO", "WITH_PARENT_GROUP"]
    if "PLAY_TYPE" not in nba.columns:
        return pd.DataFrame(columns=cols)
    n = nba.copy()
    n["_V"] = _num(n, "GAP_VALUE_ILLUSTRATIVE_EUR")
    n["_WARM"] = (n["TOP_CROSS_BRAND_OPERATOR"].notna() if "TOP_CROSS_BRAND_OPERATOR" in n.columns
                  else pd.Series(False, index=n.index))
    n["_PG"] = (n["TOP_PARENT_GROUP"].notna() if "TOP_PARENT_GROUP" in n.columns
                else pd.Series(False, index=n.index))
    out = (n.groupby("PLAY_TYPE")
           .agg(BRANDS=("BRAND", "nunique"), GAP_EUR=("_V", "sum"), WITH_WARM_INTRO=("_WARM", "sum"),
                WITH_PARENT_GROUP=("_PG", "sum"))
           .reindex([p for p in PLAY_TYPES if p in set(n["PLAY_TYPE"])]).rename_axis("PLAY_TYPE").reset_index())
    return out[cols]


def feedback_summary(nba: pd.DataFrame) -> dict:
    """AE feedback state on the lead board: verdict counts and how many brands it re-ranked."""
    if "FEEDBACK_VERDICT" not in nba.columns:
        return {"available": False, "with_feedback": 0, "moved": 0, "verdicts": {}}
    v = nba["FEEDBACK_VERDICT"].dropna()
    moved = 0
    if "FEEDBACK_RANK" in nba.columns and "PRIORITY_RANK" in nba.columns:
        moved = int((_num(nba, "FEEDBACK_RANK") != _num(nba, "PRIORITY_RANK")).sum())
    return {"available": True, "with_feedback": int(len(v)), "moved": moved,
            "verdicts": {k: int(c) for k, c in v.value_counts().items()}}


def score_vs_gold(gold: pd.DataFrame, pred: pd.DataFrame, col: str = "EXTERNAL_SITES",
                  rel_tol: float = 0.15, abs_tol: float = 1.0) -> dict:
    """Precision / recall / MAE vs a gold set — same rule as footprint_intel.eval.harness:
    a cell matches when |pred - gold| <= max(abs_tol, rel_tol x gold)."""
    g = gold.copy()
    g["BRAND"] = g["BRAND"].astype(str).str.upper().str.strip()
    g["COUNTRY"] = g["COUNTRY"].astype(str).str.upper().str.strip()
    p = pred[["BRAND", "COUNTRY", col]].dropna(subset=[col]).drop_duplicates(["BRAND", "COUNTRY"])
    m = g.merge(p, on=["BRAND", "COUNTRY"], how="left")
    gold_v = pd.to_numeric(m["EXTERNAL_UNITS"], errors="coerce")
    pred_v = pd.to_numeric(m[col], errors="coerce")
    sized = pred_v.notna()
    err = (pred_v - gold_v).abs()
    match = sized & (err <= (rel_tol * gold_v.abs()).clip(lower=abs_tol))
    n_gold, n_sized, n_match = int(len(m)), int(sized.sum()), int(match.sum())
    return {"n_gold": n_gold, "n_sized": n_sized, "n_match": n_match,
            "precision": (n_match / n_sized) if n_sized else None,
            "recall": (n_match / n_gold) if n_gold else None,
            "mae": float(err[sized].mean()) if n_sized else None,
            "brands": int(g["BRAND"].nunique())}


# ── reliability layer for decision tables + data health (reflects 09, re-derives nothing) ──────
def _col(df: pd.DataFrame, col: str) -> pd.Series:
    """Column as object dtype (None-safe); all-missing when the mart predates it."""
    if col in df.columns:
        return df[col].astype(object)
    return pd.Series([None] * len(df), index=df.index, dtype=object)


def _flag(df: pd.DataFrame, col: str) -> pd.Series:
    """Nullable boolean column -> plain bool (missing / NULL = False)."""
    if col not in df.columns:
        return pd.Series(False, index=df.index, dtype=bool)
    return df[col].map(lambda v: v is True or (isinstance(v, (bool, np.bool_)) and bool(v))).astype(bool)


def _actionable(df: pd.DataFrame) -> pd.Series:
    return _col(df, "COVERAGE_STATE").isin(["WHITESPACE", "PARTIAL"]) & (_num(df, "GAP_SITES") > 0)


def evidence_flags(gap: pd.DataFrame) -> pd.DataFrame:
    """Cell-grain decision columns read straight off MART_GAP_CELL.

    EVIDENCE_STATUS  CORROBORATED / CONFLICTED as tiered by 09; REPORTED for any other published tier;
                     None when the cell has no admissible external count.
    VERIFY_STATE     NEEDS VERIFICATION when CONFLICTED, LOW confidence, n8n's citation check abstained
                     or the source is low-authority (VERIFY_REASON lists which); NO EVIDENCE when
                     unsized; else OK. A flag, never a veto: the value stays in every total.
    SOURCE_DOMAIN    citation host, shown next to SOURCE_URL / AS_OF_YEAR for the audit trail.
    """
    d = gap.copy()
    tier, band = _col(d, "EXTERNAL_RELIABILITY"), _col(d, "CONFIDENCE_BAND")
    sized = tier.notna()
    d["EVIDENCE_STATUS"] = tier.where(tier.isin(["CORROBORATED", "CONFLICTED"]), "REPORTED").where(sized, None)
    reasons = {
        "conflicting sources": sized & tier.eq("CONFLICTED"),
        "low confidence": sized & band.eq("LOW"),
        "citation check abstained": sized & _flag(d, "ABSTAIN_FLAG"),
        "low-authority source": sized & tier.eq("LOW_SOURCE_REVIEW"),
    }
    hits = np.column_stack([m.to_numpy(dtype=bool) for m in reasons.values()])
    needs = hits.any(axis=1)
    d["VERIFY_REASON"] = [", ".join(n for n, h in zip(reasons, row) if h) for row in hits]
    d["NEEDS_VERIFICATION"] = needs
    d["VERIFY_STATE"] = np.where(~sized.to_numpy(dtype=bool), "NO EVIDENCE",
                                 np.where(needs, "NEEDS VERIFICATION", "OK"))
    d["SOURCE_DOMAIN"] = _col(d, "SOURCE_URL").map(source_domain)
    return d


def brand_flags(board: pd.DataFrame) -> pd.DataFrame:
    """Brand-grain evidence check for the lead board, from NBA's EVIDENCE_CONFIDENCE_BAND (gap-€-weighted
    over the brand's cells) and CONFLICTED_CELLS. NO EVIDENCE = the brand has no sized cell yet."""
    b = board.copy()
    if "EVIDENCE_CONFIDENCE_BAND" not in b.columns:      # mart predates the reconcile upgrade
        b["VERIFY_STATE"], b["VERIFY_REASON"] = None, ""
        return b
    band = _col(b, "EVIDENCE_CONFIDENCE_BAND")
    conflicted = _num(b, "CONFLICTED_CELLS").astype(int)
    reasons = [", ".join(r for r in ("low confidence" if low else "",
                                     f"{c} conflicted cell{'' if c == 1 else 's'}" if c > 0 else "") if r)
               for low, c in zip(band.eq("LOW").to_numpy(dtype=bool), conflicted)]
    b["VERIFY_REASON"] = reasons
    b["VERIFY_STATE"] = np.where(band.isna().to_numpy(dtype=bool), "NO EVIDENCE",
                                 np.where(np.array([bool(r) for r in reasons], dtype=bool),
                                          "NEEDS VERIFICATION", "OK"))
    return b


def priority_targets(gapx: pd.DataFrame, nba: pd.DataFrame) -> pd.DataFrame:
    """Actionable brand x market cells ranked by illustrative value, with the NBA's warm-intro route
    reflected per brand as published ('cold' when the mart has none)."""
    t = gapx[_actionable(gapx)].copy()
    if "GAP_VALUE_ILLUSTRATIVE_EUR" in t.columns:
        t = t.sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False)
    via_col = next((c for c in ("WARM_INTRO", "TOP_CROSS_BRAND_OPERATOR") if c in nba.columns), None)
    via = (nba.drop_duplicates("BRAND").set_index("BRAND")[via_col]
           if via_col and "BRAND" in nba.columns else pd.Series(dtype=object))
    t["WARM_INTRO_VIA"] = _col(t, "BRAND").map(via).astype(object).where(lambda s: s.notna(), "cold")
    return t.reset_index(drop=True)


def territory_matrix(gapx: pd.DataFrame) -> dict:
    """Brand x market grid for the territory heatmap.

    z = actionable illustrative gap €; 0 where sized but no gap (saturated); NaN where no admissible
    external count exists (unknown, not 'no gap'). Rows/columns ordered by total value. `verify`
    marks actionable cells that need verification before outreach; `text` is the hover label.
    """
    g = gapx.dropna(subset=["BRAND", "COUNTRY"]).drop_duplicates(["BRAND", "COUNTRY"]).copy()
    sized = _col(g, "EXTERNAL_RELIABILITY").notna().to_numpy(dtype=bool)
    act = _actionable(g).to_numpy(dtype=bool)
    val = _num(g, "GAP_VALUE_ILLUSTRATIVE_EUR").to_numpy(dtype=float)
    g["_V"] = np.where(act, val, np.where(sized, 0.0, np.nan))
    g["_F"] = act & _flag(g, "NEEDS_VERIFICATION").to_numpy(dtype=bool)
    state, status, band, why = (_col(g, c).map(_txt) for c in ("COVERAGE_STATE", "EVIDENCE_STATUS",
                                                               "CONFIDENCE_BAND", "VERIFY_REASON"))
    g["_T"] = [
        f"{b} · {c}<br>{s or 'NO DATA'}" + (f" · gap {fmt_eur(v)}" if v > 0 else "")
        + (f"<br>{es} · {bd or '?'} confidence" if es else "<br>no admissible external count")
        + (f"<br>needs verification: {w}" if f else "")
        for b, c, s, v, es, bd, w, f in zip(g["BRAND"], g["COUNTRY"], state, g["_V"].fillna(0.0), status, band,
                                            why, g["_F"])
    ]
    z = g.pivot(index="BRAND", columns="COUNTRY", values="_V")
    rows = z.sum(axis=1).sort_values(ascending=False).index
    cols = z.sum(axis=0).sort_values(ascending=False).index
    z = z.loc[rows, cols]
    text = g.pivot(index="BRAND", columns="COUNTRY", values="_T").reindex(index=rows, columns=cols).fillna("")
    verify = (g.pivot(index="BRAND", columns="COUNTRY", values="_F").reindex(index=rows, columns=cols)
              .astype(object).where(lambda x: x.notna(), False).astype(bool))
    return {"z": z, "text": text, "verify": verify}


def freshness(meta: pd.DataFrame | None, gap: pd.DataFrame | None = None, now=None) -> dict:
    """'Data as of' facts: mart build times (INFORMATION_SCHEMA LAST_ALTERED, UTC), latest evidence
    extraction / research run, the query fetch time, and the as-of years the sources declare.

    `meta` rows: KIND (mart / evidence / research / dimension / fetched), OBJECT, ROW_COUNT, TS_UTC.
    `now` (naive UTC) defaults to the fetch time, so ages are measured on the warehouse clock.
    """
    m = meta if meta is not None and len(meta) else pd.DataFrame(columns=["KIND", "OBJECT", "ROW_COUNT", "TS_UTC"])
    ts = pd.to_datetime(m["TS_UTC"], errors="coerce")
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_convert("UTC").dt.tz_localize(None)
    kind = m["KIND"].astype(str)

    def _latest(k):
        s = ts[kind == k].dropna()
        return s.max() if len(s) else None

    marts = ts[kind == "mart"].dropna()
    fetched = _latest("fetched")
    ref = pd.Timestamp(now) if now is not None else (fetched if fetched is not None
                                                     else pd.Timestamp.now(tz="UTC").tz_localize(None))
    built, evidence = (marts.max() if len(marts) else None), _latest("evidence")
    hours = lambda t: None if t is None else (ref - t).total_seconds() / 3600.0  # noqa: E731
    g = gap if gap is not None else pd.DataFrame()
    sized = _col(g, "EXTERNAL_RELIABILITY").notna()
    yrs = pd.to_numeric(_col(g, "AS_OF_YEAR"), errors="coerce")[sized].dropna()
    return {
        "marts_built_at": built, "oldest_mart_at": marts.min() if len(marts) else None,
        "evidence_at": evidence, "research_at": _latest("research"), "fetched_at": fetched,
        "mart_age_h": hours(built), "evidence_age_h": hours(evidence),
        "as_of_min": int(yrs.min()) if len(yrs) else None, "as_of_max": int(yrs.max()) if len(yrs) else None,
        "dated_cells": int(len(yrs)), "sized_cells": int(sized.sum()),
        "objects": m.assign(TS_UTC=ts)[["KIND", "OBJECT", "ROW_COUNT", "TS_UTC"]].reset_index(drop=True),
    }


def freshness_stamp(f: dict | None, ttl_min: int | None = None) -> str:
    """One-line 'Data as of …' stamp for the header and the PDF."""
    if not f:
        return "Data as of: freshness metadata unavailable."
    ts = lambda t: t.strftime("%d %b %Y %H:%M")  # noqa: E731
    parts = []
    if f.get("marts_built_at") is not None:
        parts.append(f"marts built {ts(f['marts_built_at'])} UTC ({fmt_age(f.get('mart_age_h'))} ago)")
    if f.get("evidence_at") is not None:
        parts.append(f"evidence extracted {ts(f['evidence_at'])} UTC")
    if f.get("as_of_max") is not None:
        lo, hi = f.get("as_of_min"), f["as_of_max"]
        parts.append(f"sources dated {lo}–{hi}" if lo is not None and lo != hi else f"sources dated {hi}")
        parts[-1] += f" ({f.get('dated_cells', 0)}/{f.get('sized_cells', 0)} sized cells declare an as-of year)"
    if f.get("fetched_at") is not None:
        parts.append(f"fetched {ts(f['fetched_at'])} UTC" + (f", cached {ttl_min} min" if ttl_min else ""))
    return ("Data as of: " + " · ".join(parts)) if parts else "Data as of: freshness metadata unavailable."


def data_health(gapx: pd.DataFrame, nba: pd.DataFrame, sow: pd.DataFrame, fresh: dict | None = None,
                loaded: dict | None = None, load_issues: dict | None = None) -> dict:
    """Data-health scorecard: freshness, corroboration coverage, CONFLICTED / low-confidence /
    needs-verification counts, and null / row-count / grain sanity checks over the loaded marts.

    `gapx` = evidence_flags(MART_GAP_CELL). `loaded` = {mart: rows the app loaded}, compared with the
    warehouse row counts in fresh['objects']. `load_issues` = {source: error} for failed loads.
    Every check is PASS / WARN / FAIL; WARN informs (values still published), FAIL breaks a contract.
    """
    g = gapx
    tier, band = _col(g, "EXTERNAL_RELIABILITY"), _col(g, "CONFIDENCE_BAND")
    sized, act, verify = tier.notna(), _actionable(g), _flag(g, "NEEDS_VERIFICATION")
    val = _num(g, "GAP_VALUE_ILLUSTRATIVE_EUR")
    n_sized = int(sized.sum())
    yrs = pd.to_numeric(_col(g, "AS_OF_YEAR"), errors="coerce")
    corroborated, trusted = int(tier.eq("CORROBORATED").sum()), int(tier.isin(["HIGH_AUTHORITY", "CORROBORATED"]).sum())
    independent = int((sized & (_num(g, "N_INDEPENDENT_SOURCES") >= 2)).sum())
    low = int((sized & band.eq("LOW")).sum())
    dated = int((sized & yrs.notna()).sum())
    m = {
        "cells": int(len(g)), "sized_cells": n_sized, "actionable_cells": int(act.sum()),
        "corroborated_cells": corroborated, "corroboration_pct": share_of(corroborated, n_sized),
        "independent_cells": independent, "independent_pct": share_of(independent, n_sized),
        "trusted_cells": trusted, "trusted_cells_pct": share_of(trusted, n_sized),
        "conflicted_cells": int(tier.eq("CONFLICTED").sum()),
        "conflicted_actionable_cells": int((act & tier.eq("CONFLICTED")).sum()),
        "low_conf_cells": low, "low_conf_pct": share_of(low, n_sized),
        "abstained_cells": int((sized & _flag(g, "ABSTAIN_FLAG")).sum()),
        "verify_cells": int((sized & verify).sum()),
        "verify_actionable_cells": int((act & verify).sum()),
        "verify_actionable_eur": float(val[act & verify].sum()),
        "dated_cells": dated, "dated_pct": share_of(dated, n_sized),
    }

    rows: list[dict] = []

    def check(name, value, expected, ok, severity="FAIL", detail=""):
        rows.append({"CHECK": name, "VALUE": str(value), "EXPECTED": str(expected),
                     "STATUS": "PASS" if ok else severity, "DETAIL": "" if ok else detail})

    for src, err in (load_issues or {}).items():
        check(f"Load {src}", "error", "loads", False, "FAIL", err)

    objs = (fresh or {}).get("objects")
    objs = objs if isinstance(objs, pd.DataFrame) else pd.DataFrame(columns=["KIND", "OBJECT", "ROW_COUNT"])
    dims = {r.OBJECT: r.ROW_COUNT for r in objs.itertuples() if r.KIND == "dimension" and not _missing(r.ROW_COUNT)}
    n_b = int(dims.get("DIM_BRAND") or _col(g, "BRAND").nunique())
    n_c = int(dims.get("DIM_COUNTRY") or _col(g, "COUNTRY").nunique())
    check("Gap grid complete (brand × market)", f"{len(g):,} cells", f"{n_b * n_c:,} = {n_b} × {n_c}",
          len(g) == n_b * n_c and len(g) > 0, detail="missing or extra brand × market cells")
    dup = int(g.duplicated(["BRAND", "COUNTRY"]).sum()) if {"BRAND", "COUNTRY"} <= set(g.columns) else 0
    check("Cell grain unique (brand × market)", dup, 0, dup == 0, detail="duplicate cells double-count €")
    null_keys = int((_col(g, "BRAND").isna() | _col(g, "COUNTRY").isna()).sum())
    check("Null brand / market keys", null_keys, 0, null_keys == 0)
    nb = _col(nba, "BRAND")
    check("Next-best-action: one row per brand", f"{len(nba)} rows / {nb.nunique()} brands", "1 row per brand",
          len(nba) > 0 and len(nba) == nb.nunique(), detail="NBA fan-out duplicates lead-board rows")
    sow_b, nba_b = set(_col(sow, "BRAND").dropna()), set(nb.dropna())
    check("NBA covers every SoW brand", f"{len(sow_b & nba_b)}/{len(sow_b)}", "all",
          bool(sow_b) and sow_b <= nba_b, "WARN", ", ".join(sorted(sow_b - nba_b)))
    unknown = sorted(set(tier.dropna()) - set(REL_TIERS))
    check("Reliability tiers in the strict vocabulary", len(unknown), 0, not unknown, "WARN", ", ".join(unknown))
    no_band = int((sized & band.isna()).sum())
    check("Sized cells carry a confidence band", f"{n_sized - no_band}/{n_sized}", "all", no_band == 0, "WARN")
    no_url = int((sized & _col(g, "SOURCE_URL").isna()).sum())
    check("Sized cells carry a source URL (audit trail)", f"{n_sized - no_url}/{n_sized}", "all", no_url == 0, "WARN")
    check("Sized cells dated (source as-of year)", f"{dated}/{n_sized} ({fmt_pct(m['dated_pct'])})",
          f"≥ {DATED_MIN_PCT:.0f}%", (m["dated_pct"] or 0.0) >= DATED_MIN_PCT, "WARN",
          "undated sources cannot be aged; their values are still used")
    sow_eur, cell_eur = float(_num(sow, "GAP_VALUE_ILLUSTRATIVE_EUR").sum()), float(val.sum())
    tol = max(1.0, float(len(sow)))                      # SoW/NBA round per brand
    check("Gap € reconciles: brand SoW = Σ cells", f"{fmt_eur(sow_eur)} vs {fmt_eur(cell_eur)}",
          f"|Δ| ≤ €{tol:,.0f}", abs(sow_eur - cell_eur) <= tol, detail=f"Δ = €{sow_eur - cell_eur:,.0f}")
    wh = {r.OBJECT: r.ROW_COUNT for r in objs.itertuples() if r.KIND == "mart" and not _missing(r.ROW_COUNT)}
    pairs = {k: (n, int(wh[k])) for k, n in (loaded or {}).items() if k in wh}
    if pairs:
        off = [f"{k} {a:,}≠{b:,}" for k, (a, b) in pairs.items() if a != b]
        check("Rows loaded = warehouse row counts", f"{len(pairs) - len(off)}/{len(pairs)} marts", "all match",
              not off, "WARN", "; ".join(off) + " — app cache older than the last rebuild: Refresh")
    if fresh:
        age, ev = fresh.get("mart_age_h"), fresh.get("evidence_age_h")
        check("Marts rebuilt recently", f"{fmt_age(age)} ago", f"≤ {fmt_age(MART_MAX_AGE_H)}",
              age is not None and age <= MART_MAX_AGE_H, "WARN", "run refresh / resume TASK_FI_REFRESH")
        check("Evidence extracted recently", f"{fmt_age(ev)} ago", f"≤ {fmt_age(EVIDENCE_MAX_AGE_H)}",
              ev is not None and ev <= EVIDENCE_MAX_AGE_H, "WARN", "research lane idle — re-run the planner")
    else:
        check("Freshness metadata", "unavailable", "readable", False, "WARN", "INFORMATION_SCHEMA query failed")

    checks = pd.DataFrame(rows, columns=["CHECK", "VALUE", "EXPECTED", "STATUS", "DETAIL"])
    m.update({f"n_{s.lower()}": int((checks["STATUS"] == s).sum()) for s in HEALTH_STATES})
    m["n_checks"] = int(len(checks))
    return {"metrics": m, "checks": checks}


# ── one-line 'so what' per tab (plain-language implication of the panel) ──────────────────────
def so_what_board(board: pd.DataFrame, top: int = 10) -> str:
    if board is None or board.empty:
        return ""
    t = board.head(top)
    top5, tot = float(_num(t.head(5), "GAP_VALUE_ILLUSTRATIVE_EUR").sum()), float(_num(board, "GAP_VALUE_ILLUSTRATIVE_EUR").sum())
    warm = int(t["WARM_INTRO"].astype(bool).sum()) if "WARM_INTRO" in t.columns else 0
    s = (f"{', '.join(str(b) for b in t['BRAND'].head(3))} lead the board; the top 5 hold {fmt_eur(top5)} "
         f"({fmt_pct(share_of(top5, tot))}) of illustrative gap value. {warm}/{len(t)} of the top {len(t)} have a warm intro")
    if "VERIFY_STATE" in t.columns and t["VERIFY_STATE"].notna().any():
        s += f"; {int(_col(t, 'VERIFY_STATE').eq('NEEDS VERIFICATION').sum())} need evidence verification before outreach"
    return s + "."


def so_what_segments(board: pd.DataFrame) -> str:
    if board is None or board.empty or "SEGMENT" not in board.columns:
        return ""
    s = (board.assign(_V=_num(board, "GAP_VALUE_ILLUSTRATIVE_EUR"))
         .groupby("SEGMENT").agg(n=("BRAND", "nunique"), v=("_V", "sum")))
    top = s["v"].idxmax()
    return (f"'{top}' holds {fmt_eur(s.loc[top, 'v'])} ({fmt_pct(share_of(s.loc[top, 'v'], s['v'].sum()))}) of gap "
            f"value across {int(s.loc[top, 'n'])} brands — {SEGMENT_PLAY.get(top, 'prioritise accordingly')}.")


def so_what_targets(tgt: pd.DataFrame, split: dict | None, top: int = 10) -> str:
    if tgt is None or tgt.empty:
        return ""
    t = tgt.head(top)
    v = float(_num(t, "GAP_VALUE_ILLUSTRATIVE_EUR").sum())
    tot = (split or {}).get("total") or float(_num(tgt, "GAP_VALUE_ILLUSTRATIVE_EUR").sum())
    warm = int((_col(t, "WARM_INTRO_VIA").where(lambda x: x.notna(), "cold") != "cold").sum())
    ver = int(_col(t, "VERIFY_STATE").eq("NEEDS VERIFICATION").sum())
    return (f"The top {len(t)} brand × market targets carry {fmt_eur(v)} ({fmt_pct(share_of(v, tot))} of actionable "
            f"value); {warm}/{len(t)} come with a warm intro and {ver}/{len(t)} need evidence verification first.")


def so_what_sizing(conf_totals: pd.DataFrame | None, conf_sizing: pd.DataFrame | None,
                   bands: pd.DataFrame | None = None) -> str:
    if conf_totals is not None and len(conf_totals) and float(_num(conf_totals, "GAP_EUR").sum()) > 0:
        tot = float(_num(conf_totals, "GAP_EUR").sum())
        hi = float(_num(conf_totals[conf_totals["CONFIDENCE_BAND"] == "HIGH"], "GAP_EUR").sum())
        s = f"{fmt_eur(hi)} ({fmt_pct(share_of(hi, tot))}) of the {fmt_eur(tot)} actionable gap rests on HIGH-confidence evidence"
        if conf_sizing is not None and len(conf_sizing):
            cw = float(_num(conf_sizing, "CONF_WEIGHTED_EUR").sum())
            s += f"; confidence-weighted it is {fmt_eur(cw)} ({fmt_pct(share_of(cw, tot))}) — the difference is evidence risk"
        return s + "."
    if bands is not None and len(bands):
        return (f"Base case {fmt_eur(_num(bands, 'GAP_BASE_EUR').sum())} within an evidence range of "
                f"{fmt_eur(_num(bands, 'GAP_LOW_EUR').sum())}–{fmt_eur(_num(bands, 'GAP_HIGH_EUR').sum())}.")
    return ""


def so_what_reliability(split: dict | None, health: dict | None) -> str:
    sp, m = split or {}, (health or {}).get("metrics", {})
    s = f"{fmt_pct(sp.get('trusted_pct'))} of actionable € is trusted (high-authority or corroborated)"
    if m:
        s += (f"; {fmt_int(m.get('conflicted_cells'))} CONFLICTED cells ({fmt_eur(sp.get('conflicted'))} actionable) "
              f"need adjudication and {fmt_int(m.get('verify_actionable_cells'))} actionable cells need verification; "
              f"health checks {m.get('n_fail', 0)} fail / {m.get('n_warn', 0)} warn")
    return s + "."


def share_of(part, whole):
    """part as a % of whole; None (rendered '—') when whole is 0 / missing."""
    return None if _missing(whole) or not float(whole) else 100.0 * float(part) / float(whole)


# ══════════════════════════════════════════════════════════════════════════════════════
# Operator-intelligence layer (unified app) — the golden EXTERNAL operator truth, reconciled
# from citation-gated evidence and matched against Planet's internal (served) operator record.
# ══════════════════════════════════════════════════════════════════════════════════════
OPERATOR_VALIDATION = ["GOLD", "CORROBORATED_CLEAN", "NEEDS_REVIEW", "NO_EXTERNAL"]
OPERATOR_CONTRA = ["MATCH", "CONTRADICTION", "NO_EXTERNAL", "NOT_SERVED"]
OPERATOR_REL = ["COMPANY_OWNED", "MASTER_FRANCHISEE", "FRANCHISED", "SUB_FRANCHISEE",
                "JOINT_VENTURE", "LICENSEE", "UNKNOWN"]


def operator_trust(opi: pd.DataFrame) -> dict:
    """Headline golden-operator trust: validation-state mix, internal-vs-external agreement, trusted share.

    opi = MART_OPERATOR_INTEL (brand × country). Nothing re-derived: reads the reconciled
    VALIDATION_STATE / OPERATOR_CONTRADICTION / HIGH_CONFIDENCE exactly as published.
    """
    if opi is None or not len(opi):
        return {}
    d = opi.copy()
    vs, co = _col(d, "VALIDATION_STATE"), _col(d, "OPERATOR_CONTRADICTION")
    served, hc = _flag(d, "PLANET_SERVES"), _flag(d, "HIGH_CONFIDENCE")
    with_ext = _col(d, "EXTERNAL_OPERATOR").notna()
    n_ext, trusted = int(with_ext.sum()), int(vs.isin(["GOLD", "CORROBORATED_CLEAN"]).sum())
    return {
        "cells": int(len(d)), "with_operator": n_ext,
        "gold": int(vs.eq("GOLD").sum()), "clean": int(vs.eq("CORROBORATED_CLEAN").sum()),
        "needs_review": int(vs.eq("NEEDS_REVIEW").sum()),
        "trusted": trusted, "trusted_pct": share_of(trusted, n_ext),
        "matches": int(co.eq("MATCH").sum()),
        "contradictions": int(co.eq("CONTRADICTION").sum()),
        "contradictions_hc": int((co.eq("CONTRADICTION") & hc).sum()),
        "served_cells": int(served.sum()),
        "served_trusted": int((served & vs.isin(["GOLD", "CORROBORATED_CLEAN"])).sum()),
    }


def operator_mix(opi: pd.DataFrame, field: str) -> pd.DataFrame:
    """Count cells by a categorical operator field (VALIDATION_STATE / RELATIONSHIP_TYPE / ...)."""
    if opi is None or not len(opi) or field not in opi.columns:
        return pd.DataFrame(columns=[field, "CELLS"])
    out = (opi.assign(_K=_col(opi, field).fillna("—"))
           .groupby("_K").size().reset_index(name="CELLS").rename(columns={"_K": field})
           .sort_values("CELLS", ascending=False).reset_index(drop=True))
    return out


def operator_table(uni: pd.DataFrame, only: str | None = None) -> pd.DataFrame:
    """Per brand × country operator audit: external operator vs internal, with validation + source host.

    uni = V_UNIFIED_CELL. only='CONTRADICTION'/'MATCH' filters to that agreement state; None = all with an operator.
    """
    if uni is None or not len(uni):
        return pd.DataFrame()
    d = uni[_col(uni, "OPERATOR_NAME").notna()].copy()
    if only:
        d = d[_col(d, "OPERATOR_CONTRADICTION").eq(only)]
    d["OPERATOR_SOURCE_HOST"] = _col(d, "OPERATOR_SOURCE_URL").map(source_domain)
    cols = ["BRAND", "COUNTRY", "VERTICAL", "OPERATOR_NAME", "OPERATOR_RELATIONSHIP", "OPERATOR_PARENT",
            "OPERATOR_CLAIMED_SITES", "INTERNAL_OPERATOR", "OPERATOR_CONTRADICTION",
            "OPERATOR_VALIDATION_STATE", "OPERATOR_RELIABILITY", "OPERATOR_HIGH_CONFIDENCE",
            "OPERATOR_SOURCE_HOST", "OPERATOR_SOURCE_URL", "OPERATOR_AS_OF"]
    return d[[c for c in cols if c in d.columns]].reset_index(drop=True)


def operator_groups(opnet: pd.DataFrame, top: int = 40) -> pd.DataFrame:
    """Operator / parent groups ranked by reach (distinct brands × countries) for the network & portfolio."""
    if opnet is None or not len(opnet):
        return pd.DataFrame()
    g = (opnet.groupby("OPERATOR_GROUP")
         .agg(BRANDS=("BRAND", "nunique"), COUNTRIES=("COUNTRY", "nunique"), CELLS=("BRAND", "size"),
              SERVED_CELLS=("PLANET_SERVES", "sum"), TRUSTED_CELLS=("HIGH_CONFIDENCE", "sum"),
              SITES=("SERVED_STORES", "sum"))
         .reset_index())
    g["CROSS_BRAND"] = g["BRANDS"] > 1
    return g.sort_values(["BRANDS", "COUNTRIES", "CELLS"], ascending=False).head(top).reset_index(drop=True)


def operator_network_graph(opnet: pd.DataFrame, top: int = 12) -> dict:
    """Bipartite operator-group → brand graph (external, verified) for the warm-intro map."""
    if opnet is None or not len(opnet):
        return {"nodes": pd.DataFrame(), "edges": pd.DataFrame(), "summary": pd.DataFrame()}
    grp = operator_groups(opnet, top=top)
    grp = grp[grp["CROSS_BRAND"]] if (grp["CROSS_BRAND"]).any() else grp
    top_groups = grp["OPERATOR_GROUP"].tolist()
    em = (opnet[opnet["OPERATOR_GROUP"].isin(top_groups)]
          .groupby(["OPERATOR_GROUP", "BRAND"])
          .agg(SITES=("SERVED_STORES", "sum"), SERVED=("PLANET_SERVES", "max")).reset_index())
    operators, brands = top_groups, sorted(em["BRAND"].dropna().unique().tolist())
    o_y = {o: i for i, o in enumerate(operators)}
    b_y = {b: i for i, b in enumerate(brands)}
    nspan = max(len(operators), len(brands), 1)

    def _scale(idx, count):
        return nspan / 2.0 if count <= 1 else idx * (nspan - 1) / (count - 1)

    nodes = [{"id": o, "kind": "operator", "x": 0.0, "y": _scale(o_y[o], len(operators)),
              "size": float(grp.loc[grp["OPERATOR_GROUP"] == o, "BRANDS"].sum())} for o in operators]
    nodes += [{"id": b, "kind": "brand", "x": 1.0, "y": _scale(b_y[b], len(brands)),
               "size": float(em.loc[em["BRAND"] == b, "SITES"].sum())} for b in brands]
    edges = [{"x0": 0.0, "y0": _scale(o_y[r.OPERATOR_GROUP], len(operators)),
              "x1": 1.0, "y1": _scale(b_y[r.BRAND], len(brands)),
              "operator": r.OPERATOR_GROUP, "brand": r.BRAND, "sites": r.SITES,
              "served": bool(r.SERVED)} for r in em.itertuples()]
    return {"nodes": pd.DataFrame(nodes), "edges": pd.DataFrame(edges), "summary": grp}


def unified_headline(uni: pd.DataFrame) -> dict:
    """Top-of-app KPIs fusing gap economics with golden operator coverage (from V_UNIFIED_CELL)."""
    if uni is None or not len(uni):
        return {}
    d = uni.copy()
    served = _flag(d, "PLANET_SERVES")
    act = _col(d, "COVERAGE_STATE").isin(["WHITESPACE", "PARTIAL"]) & (_num(d, "GAP_SITES") > 0)
    gapv = _num(d, "GAP_VALUE_EUR")
    vs = _col(d, "OPERATOR_VALIDATION_STATE")
    return {
        "cells": int(len(d)), "served_cells": int(served.sum()),
        "brands": int(_col(d, "BRAND").nunique()), "countries": int(_col(d, "COUNTRY").nunique()),
        "gap_eur": float(gapv.sum()), "actionable_eur": float(gapv[act].sum()), "actionable_cells": int(act.sum()),
        "with_operator": int(_col(d, "OPERATOR_NAME").notna().sum()),
        "operator_trusted": int(vs.isin(["GOLD", "CORROBORATED_CLEAN"]).sum()),
        "contradictions": int(_col(d, "OPERATOR_CONTRADICTION").eq("CONTRADICTION").sum()),
    }


def so_what_operator(trust: dict) -> str:
    if not trust:
        return ""
    return (f"{fmt_int(trust.get('with_operator'))} of {fmt_int(trust.get('cells'))} cells have an external operator identified; "
            f"{fmt_int(trust.get('trusted'))} are golden or corroborated ({fmt_pct(trust.get('trusted_pct'))}). "
            f"{fmt_int(trust.get('matches'))} agree with our internal record and {fmt_int(trust.get('contradictions'))} disagree "
            f"({fmt_int(trust.get('contradictions_hc'))} at high confidence) — the disagreements are where Planet's CRM operator is stale or wrong.")


def so_what_unified(h: dict) -> str:
    if not h:
        return ""
    return (f"Across {fmt_int(h.get('brands'))} brands × {fmt_int(h.get('countries'))} markets, {fmt_eur(h.get('actionable_eur'))} of "
            f"illustrative gap is actionable over {fmt_int(h.get('actionable_cells'))} cells; we have a verified operator for "
            f"{fmt_int(h.get('with_operator'))} cells ({fmt_int(h.get('operator_trusted'))} trusted), the warm-intro routes into the gap.")


# ══════════════════════════════════════════════════════════════════════════════════════
# MARKETING NETWORK / GEO / PLAYBOOK  (advanced viz data-prep — pure, render in app)
# Inputs are the 08_playbook views: V_OPERATOR_NETWORK_CANON, V_WARMINTRO_FLOW,
# V_TARGET_PLAYBOOK. All columns uppercase. No Streamlit / Plotly / pydeck here.
# ══════════════════════════════════════════════════════════════════════════════════════
TRUSTED_STATES = ["GOLD", "CORROBORATED_CLEAN"]


def force_graph_layout(net: pd.DataFrame, top: int = 12, seed: int = 42) -> dict:
    """Force-directed operator-group ↔ brand graph (networkx spring layout).

    Nodes = canonical operator groups + brands; edges = 'group runs brand'.
    Returns {nodes: df[id,kind,x,y,sites,degree,trusted], edges: df[x0,y0,x1,y1,served,sites,group,brand]}.
    """
    empty = {"nodes": pd.DataFrame(), "edges": pd.DataFrame()}
    if net is None or not len(net) or "CANON_GROUP" not in net.columns or "BRAND" not in net.columns:
        return empty
    d = net[net["CANON_GROUP"].notna() & net["BRAND"].notna()].copy()
    if not len(d):
        return empty
    d = d.assign(
        _SITES=_num(d, "SERVED_STORES").clip(lower=0),
        _TR=_col(d, "VALIDATION_STATE").isin(TRUSTED_STATES).astype(int),
        _SV=_flag(d, "PLANET_SERVES").astype(int))
    em = (d.groupby(["CANON_GROUP", "BRAND"], as_index=False)
            .agg(SITES=("_SITES", "sum"), SERVED=("_SV", "max"), TRUSTED=("_TR", "max")))
    grank = (em.groupby("CANON_GROUP")
               .agg(BRANDS=("BRAND", "nunique"), SITES=("SITES", "sum")).reset_index()
               .sort_values(["BRANDS", "SITES"], ascending=False).head(top))
    em = em[em["CANON_GROUP"].isin(set(grank["CANON_GROUP"]))]
    if not len(em):
        return empty
    g = nx.Graph()
    for grp in em["CANON_GROUP"].unique():
        g.add_node(("G", grp))
    for b in em["BRAND"].unique():
        g.add_node(("B", b))
    for r in em.itertuples():
        g.add_edge(("G", r.CANON_GROUP), ("B", r.BRAND), weight=float(r.SITES))
    pos = nx.spring_layout(g, seed=seed, k=0.9, iterations=200)
    gb = em.groupby("CANON_GROUP").agg(SITES=("SITES", "sum"), BRANDS=("BRAND", "nunique"),
                                       TRUSTED=("TRUSTED", "max")).to_dict("index")
    bb = em.groupby("BRAND").agg(SITES=("SITES", "sum"), GROUPS=("CANON_GROUP", "nunique")).to_dict("index")
    nodes = []
    for (kind, name), (x, y) in pos.items():
        if kind == "G":
            info = gb.get(name, {})
            nodes.append({"id": name, "kind": "group", "x": float(x), "y": float(y),
                          "sites": float(info.get("SITES", 0)), "degree": int(info.get("BRANDS", 0)),
                          "trusted": int(info.get("TRUSTED", 0))})
        else:
            info = bb.get(name, {})
            nodes.append({"id": str(name).title(), "kind": "brand", "x": float(x), "y": float(y),
                          "sites": float(info.get("SITES", 0)), "degree": int(info.get("GROUPS", 0)),
                          "trusted": 0})
    edges = []
    for r in em.itertuples():
        gx, gy = pos[("G", r.CANON_GROUP)]
        bx, by = pos[("B", r.BRAND)]
        edges.append({"x0": float(gx), "y0": float(gy), "x1": float(bx), "y1": float(by),
                      "served": int(r.SERVED), "sites": float(r.SITES),
                      "group": r.CANON_GROUP, "brand": str(r.BRAND).title()})
    return {"nodes": pd.DataFrame(nodes), "edges": pd.DataFrame(edges)}


def warmintro_arcs(flow: pd.DataFrame) -> pd.DataFrame:
    """Prepare V_WARMINTRO_FLOW for a pydeck ArcLayer: adds WIDTH, COLOR (RGBA), LABEL."""
    if flow is None or not len(flow):
        return pd.DataFrame()
    need = {"SRC_LON", "SRC_LAT", "DST_LON", "DST_LAT"}
    if not need.issubset(flow.columns):
        return pd.DataFrame()
    d = flow.dropna(subset=list(need)).copy()
    if not len(d):
        return pd.DataFrame()
    gv = _num(d, "GAP_VALUE_EUR").fillna(0.0).clip(lower=0)
    d["GAP_VALUE_EUR"] = gv
    w = np.sqrt(gv)
    wn = (w - w.min()) / (w.max() - w.min()) if w.max() > w.min() else pd.Series(0.5, index=w.index)
    d["WIDTH"] = (2 + 6 * wn).round(1)

    def _color(row):
        trusted = str(row.get("VALIDATION_STATE")) in TRUSTED_STATES
        if bool(row.get("CROSS_BRAND")):
            return [245, 185, 66, 230] if trusted else [245, 185, 66, 150]   # amber = cross-brand
        return [66, 153, 225, 205] if trusted else [66, 153, 225, 130]        # blue = single-brand
    d["COLOR"] = d.apply(_color, axis=1)
    d["LABEL"] = (d["CANON_GROUP"].astype(str) + " · " + d["BRAND"].astype(str).str.title()
                  + " (" + d["SRC_COUNTRY"].astype(str).str.title() + " → "
                  + d["DST_COUNTRY"].astype(str).str.title() + ")")
    return d


def country_footprint(net: pd.DataFrame) -> pd.DataFrame:
    """Per-country operator footprint for the map scatter/column layer."""
    if net is None or not len(net) or "COUNTRY" not in net.columns:
        return pd.DataFrame()
    d = net.copy()
    d["_TR"] = _col(d, "VALIDATION_STATE").isin(TRUSTED_STATES).astype(int)
    d["_SITES"] = _num(d, "SERVED_STORES").clip(lower=0)
    g = (d.groupby("COUNTRY", as_index=False)
           .agg(LAT=("LAT", "first"), LON=("LON", "first"),
                GROUPS=("CANON_GROUP", "nunique"), BRANDS=("BRAND", "nunique"),
                TRUSTED=("_TR", "sum"), SERVED_SITES=("_SITES", "sum")))
    g["COUNTRY_T"] = g["COUNTRY"].astype(str).str.title()
    return g.dropna(subset=["LAT", "LON"])


def sunburst_frame(net: pd.DataFrame, top: int = 15) -> pd.DataFrame:
    """Group → brand → country hierarchy rows for px.sunburst (values = sites)."""
    if net is None or not len(net):
        return pd.DataFrame()
    d = net[net["CANON_GROUP"].notna() & net["BRAND"].notna() & net["COUNTRY"].notna()].copy()
    if not len(d):
        return pd.DataFrame()
    d["_SITES"] = _num(d, "SERVED_STORES").clip(lower=0)
    topg = d.groupby("CANON_GROUP")["_SITES"].sum().sort_values(ascending=False).head(top).index
    d = d[d["CANON_GROUP"].isin(topg)]
    g = (d.groupby(["CANON_GROUP", "BRAND", "COUNTRY"], as_index=False)
           .agg(SITES=("_SITES", "sum"),
                TRUSTED=("VALIDATION_STATE", lambda s: int(s.isin(TRUSTED_STATES).any()))))
    g["SITES"] = g["SITES"].clip(lower=1)
    g["GROUP"] = g["CANON_GROUP"].astype(str)
    g["BRAND_T"] = g["BRAND"].astype(str).str.title()
    g["COUNTRY_T"] = g["COUNTRY"].astype(str).str.title()
    return g


def sankey_frame(net: pd.DataFrame, top: int = 10) -> dict:
    """Operator-group → brand flow for go.Sankey (value = sites)."""
    empty = {"labels": [], "source": [], "target": [], "value": [], "n_groups": 0}
    if net is None or not len(net):
        return empty
    d = net[net["CANON_GROUP"].notna() & net["BRAND"].notna()].copy()
    if not len(d):
        return empty
    d["_SITES"] = _num(d, "SERVED_STORES").clip(lower=0)
    topg = d.groupby("CANON_GROUP")["_SITES"].sum().sort_values(ascending=False).head(top).index
    d = d[d["CANON_GROUP"].isin(topg)]
    gb = d.groupby(["CANON_GROUP", "BRAND"], as_index=False)["_SITES"].sum()
    gb = gb[gb["_SITES"] > 0]
    if not len(gb):
        return empty
    groups = list(dict.fromkeys(gb["CANON_GROUP"].tolist()))
    brands = list(dict.fromkeys(gb["BRAND"].astype(str).str.title().tolist()))
    labels = groups + brands
    idx = {name: i for i, name in enumerate(labels)}
    source = [idx[grp] for grp in gb["CANON_GROUP"]]
    target = [idx[b.title()] for b in gb["BRAND"].astype(str)]
    value = [float(v) for v in gb["_SITES"]]
    return {"labels": labels, "source": source, "target": target, "value": value, "n_groups": len(groups)}


def icp_components(row) -> pd.DataFrame:
    """Six transparent ICP components (0-100) for a radar chart, from a V_TARGET_PLAYBOOK row."""
    if row is None:
        return pd.DataFrame()

    def g(k):
        try:
            v = row.get(k)
        except AttributeError:
            v = None
        return float(v) if v is not None and not pd.isna(v) else 0.0
    axes = [("Vertical fit", "C_VERTICAL_FIT"), ("Opportunity €", "C_GAP_VALUE"),
            ("Whitespace", "C_WHITESPACE"), ("Warm intro", "C_WARM_INTRO"),
            ("Evidence", "C_EVIDENCE"), ("Enterprise", "C_ENTERPRISE")]
    return pd.DataFrame([{"AXIS": lab, "VALUE": round(100 * g(k), 0)} for lab, k in axes])


def playbook_cards(pb: pd.DataFrame, top: int = 10) -> pd.DataFrame:
    """Top-N targets with the playbook columns for display."""
    if pb is None or not len(pb):
        return pd.DataFrame()
    cols = ["BRAND", "VERTICAL", "ICP_SCORE", "ICP_BAND",
            "RECOMMENDED_OPERATOR", "OUTREACH_TYPE", "DOMINANT_RELATIONSHIP",
            "GAP_VALUE_EUR", "PRIMARY_PRODUCTS", "ELIGIBLE_PRODUCTS",
            "WARM_INTRO_PATH", "COMMERCIAL_APPROACH"]
    d = pb.copy()
    for c in cols:
        if c not in d.columns:
            d[c] = None
    return d.sort_values("ICP_SCORE", ascending=False).head(top)[cols].reset_index(drop=True)


def so_what_playbook(pb: pd.DataFrame) -> str:
    if pb is None or not len(pb):
        return ""
    d = pb.copy()
    prime = int(_col(d, "ICP_BAND").astype(str).str.startswith("A").sum())
    warm = int((~_col(d, "WARM_INTRO_PATH").astype(str).str.startswith("No ")).sum())
    top = d.sort_values("ICP_SCORE", ascending=False).head(1)
    lead = str(top.iloc[0]["BRAND"]).title() if len(top) else "—"
    return (f"{prime} brands score A–Prime on ICP fit and {warm} have a warm-intro route via an operator group that "
            f"already runs multiple Planet brands. Lead target: {lead}. Every target carries its eligible products "
            f"(by business type) and a relationship-specific commercial approach — no generic playbook.")
