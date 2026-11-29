"""
Advanced marketing visualization data-prep — networks, geo arcs, hierarchy, ICP playbook.

Pure functions over the 08_playbook views (V_OPERATOR_NETWORK_CANON, V_WARMINTRO_FLOW,
V_TARGET_PLAYBOOK). Self-contained (pandas / numpy / networkx only) so the analytics app,
which has no shared analytics module, can import it directly. Rendering happens in the app.
"""
from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd

TRUSTED_STATES = ["GOLD", "CORROBORATED_CLEAN"]


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series(0.0, index=df.index)
    return pd.to_numeric(df[col], errors="coerce").fillna(0.0)


def _col(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series([""] * len(df), index=df.index)
    return df[col].astype(object).where(df[col].notna(), "")


def _flag(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series(False, index=df.index)
    return df[col].fillna(False).astype(bool)


def force_graph_layout(net: pd.DataFrame, top: int = 12, seed: int = 42) -> dict:
    """Force-directed operator-group <-> brand graph (networkx spring layout)."""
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
            return [245, 185, 66, 230] if trusted else [245, 185, 66, 150]
        return [66, 153, 225, 205] if trusted else [66, 153, 225, 130]
    d["COLOR"] = d.apply(_color, axis=1)
    d["LABEL"] = (d["CANON_GROUP"].astype(str) + " · " + d["BRAND"].astype(str).str.title()
                  + " (" + d["SRC_COUNTRY"].astype(str).str.title() + " -> "
                  + d["DST_COUNTRY"].astype(str).str.title() + ")")
    return d


def country_footprint(net: pd.DataFrame) -> pd.DataFrame:
    """Per-country operator footprint for the map scatter layer."""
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
    """Group -> brand -> country hierarchy rows for px.sunburst (values = sites)."""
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
    """Operator-group -> brand flow for go.Sankey (value = sites)."""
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
    axes = [("Vertical fit", "C_VERTICAL_FIT"), ("Opportunity", "C_GAP_VALUE"),
            ("Whitespace", "C_WHITESPACE"), ("Warm intro", "C_WARM_INTRO"),
            ("Evidence", "C_EVIDENCE"), ("Enterprise", "C_ENTERPRISE")]
    return pd.DataFrame([{"AXIS": lab, "VALUE": round(100 * g(k), 0)} for lab, k in axes])


def playbook_cards(pb: pd.DataFrame, top: int = 25) -> pd.DataFrame:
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
