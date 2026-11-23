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

import numpy as np
import pandas as pd

# ── transparent composite-score weights (documented, sum = 1.0) ────────────────
COMPOSITE_WEIGHTS = {
    "gap_value": 0.40,        # illustrative € opportunity
    "reliability": 0.20,      # source authority / corroboration of the gap
    "headroom": 0.15,         # unserved share (100 - penetration)
    "warm_intro": 0.15,       # an operator we already serve can introduce us
    "reach": 0.10,            # multi-market footprint (strategic breadth)
}

SEGMENT_ORDER = ["Enter — whitespace", "Expand — grow served", "Defend — retain", "Watch — low signal"]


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
            "PRIORITY_RANK", "COVERAGE_STATE"]
    nba_cols = [c for c in keep if c in nba.columns]
    m = sow.merge(nba[nba_cols], on="BRAND", how="left", suffixes=("", "_NBA"))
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


def trusted_value_split(gap: pd.DataFrame) -> dict:
    """Headline reliability split of the actionable € opportunity."""
    a = gap[(gap["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])) & (_num(gap, "GAP_SITES") > 0)]
    total = float(_num(a, "GAP_VALUE_ILLUSTRATIVE_EUR").sum())
    trusted = float(_num(a[a["EXTERNAL_RELIABILITY"].isin(["HIGH_AUTHORITY", "CORROBORATED"])],
                         "GAP_VALUE_ILLUSTRATIVE_EUR").sum())
    single = float(_num(a[a["EXTERNAL_RELIABILITY"] == "SINGLE_SOURCE"], "GAP_VALUE_ILLUSTRATIVE_EUR").sum())
    review = float(_num(a[a["EXTERNAL_RELIABILITY"] == "LOW_SOURCE_REVIEW"], "GAP_VALUE_ILLUSTRATIVE_EUR").sum())
    return {
        "total": total, "trusted": trusted, "single": single, "review": review,
        "trusted_pct": (100.0 * trusted / total) if total else 0.0,
        "actionable_cells": int(len(a)),
        "trusted_cells": int((a["EXTERNAL_RELIABILITY"].isin(["HIGH_AUTHORITY", "CORROBORATED"])).sum()),
    }
