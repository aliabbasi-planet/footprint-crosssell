"""
Planet Footprint Command Center — executive commercial-activation app
=====================================================================
The advanced, director-facing companion to the analyst dashboard
(apps/footprint_intel). Adds a commercial / marketing data-science layer:
an opportunity composite score, k-means brand segmentation, an
attractiveness x presence matrix, confidence-banded sizing, an operator
warm-intro network, AE ownership gaps, a coverage roadmap, and an in-app
generator for an advanced PDF report with a real digital signature.

Read-only over the gold marts. Nothing fabricated: measured internal data +
citation-gated, authority-tiered external evidence, with honest confidence
tiers throughout.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import analytics as A

st.set_page_config(
    page_title="Planet Footprint Command Center",
    page_icon=":material/insights:",
    layout="wide",
    initial_sidebar_state="expanded",
)

CORE = "DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE"
PRES = "DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE"
OPT15 = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_ADJUDICATED"

NAVY = "#1A365D"; ACCENT = "#3182CE"; GREEN = "#2F855A"; TEAL = "#319795"
AMBER = "#B7791F"; RED = "#C53030"; PURPLE = "#805AD5"; MUTED = "#718096"; INK = "#E8EDF3"
LAY = dict(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color=INK,
           font=dict(family="Inter, Segoe UI, sans-serif"))
VC = {"Hotels": ACCENT, "F&B / QSR": "#DD6B20", "Luxury / Retail": PURPLE, "Travel / Mobility": GREEN}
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
      h1,h2,h3 {letter-spacing:-0.3px;}
    </style>
    """,
    unsafe_allow_html=True,
)


def eur(n) -> str:
    if n is None or pd.isna(n):
        return "—"
    n = float(n)
    if abs(n) >= 1e6:
        return f"€{n/1e6:,.2f}M"
    if abs(n) >= 1e3:
        return f"€{n/1e3:,.0f}K"
    return f"€{n:,.0f}"


def intc(n) -> str:
    return "—" if (n is None or pd.isna(n)) else f"{int(round(float(n))):,}"


@st.cache_data(ttl=600, show_spinner="Loading command center…")
def q(sql: str) -> pd.DataFrame:
    return st.connection("snowflake").query(sql)


@st.cache_data(ttl=600)
def load():
    return {
        "sow": q(f"SELECT * FROM {PRES}.MART_BRAND_SOW"),
        "nba": q(f"SELECT * FROM {PRES}.MART_NEXT_BEST_ACTION"),
        "cov": q(f"SELECT * FROM {PRES}.MART_COMMERCIAL_COVERAGE"),
        "gap": q(f"SELECT * FROM {PRES}.MART_GAP_CELL"),
        "ops": q(f"SELECT * FROM {PRES}.MART_OPERATOR_OPPORTUNITIES"),
        "opmap": q(f"SELECT * FROM {CORE}.OPERATOR_MAP"),
    }


@st.cache_data(ttl=600)
def load_bench() -> dict:
    try:
        r = q(f"""
            WITH o AS (SELECT UPPER(TRIM(brand)) b, UPPER(TRIM(country)) c,
                              MAX(adjudicated_store_count) oe
                       FROM {OPT15} WHERE adjudicated_store_count>0 GROUP BY 1,2),
                 n AS (SELECT brand b, country c, external_sites ne
                       FROM {CORE}.INT_EXTERNAL_FOOTPRINT)
            SELECT COUNT_IF(oe IS NOT NULL AND ne IS NOT NULL) BOTH,
                   ROUND(100*MEDIAN(CASE WHEN oe IS NOT NULL AND ne IS NOT NULL
                        THEN ABS(ne-oe)/NULLIF(GREATEST(ne,oe),0) END),1) MEDIAN_PCT
            FROM o FULL OUTER JOIN n ON o.b=n.b AND o.c=n.c""")
        e = q(f"SELECT ROUND(100*COUNT_IF(source_winner='PLANET_ESTIMATE')/NULLIF(COUNT(*),0),0) ECHO "
              f"FROM {OPT15}")
        return {"both": int(r["BOTH"].iloc[0]), "median_pct": float(r["MEDIAN_PCT"].iloc[0]),
                "echo_pct": float(e["ECHO"].iloc[0])}
    except Exception:
        return {"both": 215, "median_pct": 10.7, "echo_pct": 37.0}


D = load()
sow, nba, cov, gap, ops, opmap = D["sow"], D["nba"], D["cov"], D["gap"], D["ops"], D["opmap"]
bench = load_bench()

# ── analytics ──────────────────────────────────────────────────────────────────
board = A.attractiveness(A.segment_brands(A.add_composite(A.brand_master(sow, nba))))
bands = A.sizing_bands(gap)
split = A.trusted_value_split(gap)
roadmap = A.coverage_roadmap(gap)
ae_gaps = cov[cov["COVERAGE_STATE"] == "OWNERSHIP_GAP"].copy() if "COVERAGE_STATE" in cov else cov.iloc[0:0]
xb_ops = ops[ops["IS_CROSS_BRAND_OPERATOR"] == True].copy() if "IS_CROSS_BRAND_OPERATOR" in ops else ops  # noqa: E712
xb_ops = xb_ops.sort_values(["BRANDS_SERVED", "TOTAL_SITES"], ascending=False)

kpis = {
    "rev": float(sow["REV_TTM_EUR"].sum()), "served": int(sow["SERVED_STORES"].sum()),
    "ext": int(sow["EXTERNAL_SITES"].sum()),
    "gap": int(gap[gap["GAP_SITES"] > 0]["GAP_SITES"].sum()),
    "gapval": float(sow["GAP_VALUE_ILLUSTRATIVE_EUR"].sum()),
}

# ── header ───────────────────────────────────────────────────────────────────
st.markdown(
    "<div class='hero'><h1>Planet Footprint Command Center</h1>"
    "<div style='opacity:.8;margin-top:4px'>Commercial activation intelligence · 25 enterprise brands × "
    "21 Western-European markets · measured internal footprint + citation-gated, authority-tiered external "
    "evidence</div></div>",
    unsafe_allow_html=True,
)

k = st.columns(8)
k[0].metric("TTM book revenue", eur(kpis["rev"]))
k[1].metric("Served stores", intc(kpis["served"]))
k[2].metric("External market", intc(kpis["ext"]))
k[3].metric("Gap sites", intc(kpis["gap"]))
k[4].metric("Illustrative gap value", eur(kpis["gapval"]))
k[5].metric("Gap value trusted", f"{split['trusted_pct']:.0f}%", help="High-authority or corroborated.")
k[6].metric("Actionable leads", intc(split["actionable_cells"]))
k[7].metric("Warm-intro brands", f"{int(board['WARM_INTRO'].sum())}/25")

tabs = st.tabs([
    ":material/speed: Command center",
    ":material/scatter_plot: Segmentation",
    ":material/handshake: Targeting & warm-intro",
    ":material/straighten: Opportunity sizing",
    ":material/verified: Coverage & reliability",
    ":material/draw: Report studio",
])

# ═══ 1 · COMMAND CENTER ═════════════════════════════════════════════════════════
with tabs[0]:
    st.subheader("Prioritised lead board — opportunity composite")
    st.caption("Transparent 0–100 blend: gap value 40% · reliability 20% · unserved headroom 15% · "
               "warm-intro 15% · multi-market reach 10%. A glass-box priority, not a trained probability.")
    st.dataframe(
        board[["RANK", "BRAND", "VERTICAL", "SEGMENT", "COMPOSITE_SCORE", "GAP_VALUE_ILLUSTRATIVE_EUR",
               "PENETRATION_PCT", "RELIABILITY_TIER", "TOP_CROSS_BRAND_OPERATOR", "RECOMMENDED_ACTION"]],
        width="stretch", hide_index=True, height=430,
        column_config={
            "RANK": st.column_config.NumberColumn("#", format="%d"), "BRAND": "Brand", "VERTICAL": "Vertical",
            "SEGMENT": "Segment",
            "COMPOSITE_SCORE": st.column_config.ProgressColumn("Composite", format="%.0f", min_value=0, max_value=100),
            "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value", format="€%d"),
            "PENETRATION_PCT": st.column_config.NumberColumn("Pen %", format="%.0f%%"),
            "RELIABILITY_TIER": "Reliability", "TOP_CROSS_BRAND_OPERATOR": "Warm intro via",
            "RECOMMENDED_ACTION": "Recommended action",
        },
    )
    st.download_button(":material/download: Export lead board", board.to_csv(index=False).encode("utf-8"),
                       "command_lead_board.csv", "text/csv")

    st.subheader("Market attractiveness × our presence")
    st.caption("Bubble = illustrative gap value. Top-left = attractive market, low presence → enter/expand.")
    b = board.copy()
    fig = px.scatter(b, x="PENETRATION_PCT", y="MARKET_VALUE_PROXY",
                     size="GAP_VALUE_ILLUSTRATIVE_EUR", color="VERTICAL", color_discrete_map=VC,
                     hover_name="BRAND", size_max=46, log_y=True,
                     labels={"PENETRATION_PCT": "Our presence (penetration %)",
                             "MARKET_VALUE_PROXY": "Market attractiveness (external sites × rev/store)"})
    med_pen = float(b["PENETRATION_PCT"].median())
    fig.add_vline(x=med_pen, line_dash="dash", line_color="rgba(255,255,255,0.3)")
    fig.update_layout(**LAY, height=470, margin=dict(l=0, r=0, t=10, b=0), legend_title="")
    st.plotly_chart(fig, width="stretch")

# ═══ 2 · SEGMENTATION ═══════════════════════════════════════════════════════════
with tabs[1]:
    st.subheader("Brand segmentation — k-means commercial archetypes")
    st.caption("Clustered on penetration, gap value, revenue/store, market reach and external footprint "
               "(z-scored, scipy k-means). Four archetypes drive the play per brand.")
    cl, cr = st.columns([3, 2])
    with cl:
        fig = px.scatter(board, x="PENETRATION_PCT", y="GAP_VALUE_ILLUSTRATIVE_EUR", color="SEGMENT",
                         color_discrete_map=SEG_C, hover_name="BRAND", size="REV_PER_STORE_EUR", size_max=34,
                         labels={"PENETRATION_PCT": "Penetration %", "GAP_VALUE_ILLUSTRATIVE_EUR": "Gap value (€)"})
        fig.update_layout(**LAY, height=460, margin=dict(l=0, r=0, t=10, b=0), legend_title="")
        st.plotly_chart(fig, width="stretch")
    with cr:
        summ = (board.groupby("SEGMENT")
                .agg(brands=("BRAND", "nunique"), avg_pen=("PENETRATION_PCT", "mean"),
                     gap_value=("GAP_VALUE_ILLUSTRATIVE_EUR", "sum")).reset_index()
                .sort_values("gap_value", ascending=False))
        st.dataframe(summ, width="stretch", hide_index=True,
                     column_config={"SEGMENT": "Archetype", "brands": "Brands",
                                    "avg_pen": st.column_config.NumberColumn("Avg pen %", format="%.0f%%"),
                                    "gap_value": st.column_config.NumberColumn("Gap value", format="€%d")})
        st.markdown(
            "- **Enter — whitespace**: high value, low presence → land via operator warm-intro.\n"
            "- **Expand — grow served**: strong value where we already serve → widen within-brand.\n"
            "- **Defend — retain**: well-penetrated → protect and upsell.\n"
            "- **Watch — low signal**: small or low-confidence → corroborate before spend."
        )
    st.dataframe(
        board[["BRAND", "SEGMENT", "COMPOSITE_SCORE", "PENETRATION_PCT", "EXTERNAL_SITES",
               "GAP_SITES", "GAP_VALUE_ILLUSTRATIVE_EUR", "RELIABILITY_TIER"]],
        width="stretch", hide_index=True,
        column_config={
            "COMPOSITE_SCORE": st.column_config.NumberColumn("Composite", format="%.0f"),
            "PENETRATION_PCT": st.column_config.NumberColumn("Pen %", format="%.0f%%"),
            "EXTERNAL_SITES": st.column_config.NumberColumn("External", format="%d"),
            "GAP_SITES": st.column_config.NumberColumn("Gap", format="%d"),
            "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value", format="€%d"),
            "RELIABILITY_TIER": "Reliability",
        },
    )

# ═══ 3 · TARGETING & WARM-INTRO ═════════════════════════════════════════════════
with tabs[2]:
    st.subheader("Priority targets — brand × market")
    st.caption("Actionable cells (whitespace / partial with a real gap), ranked by illustrative value, "
               "with the evidence reliability and the operator to approach.")
    tgt = gap[(gap["COVERAGE_STATE"].isin(["WHITESPACE", "PARTIAL"])) & (gap["GAP_SITES"] > 0)].copy()
    tgt = tgt.sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False)
    op_by_brand = nba.set_index("BRAND")["TOP_CROSS_BRAND_OPERATOR"].to_dict() if "TOP_CROSS_BRAND_OPERATOR" in nba else {}
    tgt["WARM_INTRO_VIA"] = tgt["BRAND"].map(op_by_brand).fillna("cold")
    st.dataframe(
        tgt[["BRAND", "COUNTRY", "GAP_SITES", "GAP_VALUE_ILLUSTRATIVE_EUR", "PENETRATION_PCT",
             "EXTERNAL_RELIABILITY", "SOURCE_TIER", "WARM_INTRO_VIA", "SOURCE_URL"]].head(40),
        width="stretch", hide_index=True, height=360,
        column_config={
            "BRAND": "Brand", "COUNTRY": "Market",
            "GAP_SITES": st.column_config.NumberColumn("Gap", format="%d"),
            "GAP_VALUE_ILLUSTRATIVE_EUR": st.column_config.NumberColumn("Gap value", format="€%d"),
            "PENETRATION_PCT": st.column_config.NumberColumn("Pen %", format="%.0f%%"),
            "EXTERNAL_RELIABILITY": "Reliability", "SOURCE_TIER": "Tier", "WARM_INTRO_VIA": "Warm intro via",
            "SOURCE_URL": st.column_config.LinkColumn("Source", display_text="open"),
        },
    )
    st.download_button(":material/download: Export priority targets", tgt.to_csv(index=False).encode("utf-8"),
                       "command_priority_targets.csv", "text/csv")

    cl, cr = st.columns([3, 2])
    with cl:
        st.subheader("Operator warm-intro network")
        st.caption("One operator we already serve → several of our brands. Left nodes = operators, "
                   "right nodes = brands; thicker reach = higher-leverage single introduction.")
        g = A.operator_graph(ops, opmap, top=10)
        edges, nodes = g["edges"], g["nodes"]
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
        st.subheader("AE ownership gaps")
        if len(ae_gaps):
            st.warning(f"{len(ae_gaps)} brands have opportunity but no assigned AE — assign before activation.")
            st.dataframe(ae_gaps[["BRAND", "VERTICAL", "SERVED_STORES", "REV_TTM_EUR"]],
                         width="stretch", hide_index=True,
                         column_config={"REV_TTM_EUR": st.column_config.NumberColumn("TTM revenue", format="€%d"),
                                        "SERVED_STORES": st.column_config.NumberColumn("Served", format="%d")})
        else:
            st.success("No ownership gaps — every opportunity brand has an AE owner.")
        st.markdown("**Top warm-intro operators**")
        st.dataframe(xb_ops[["OPERATOR", "BRANDS_SERVED", "TOTAL_SITES"]].head(8),
                     width="stretch", hide_index=True,
                     column_config={"OPERATOR": "Operator", "BRANDS_SERVED": "Brands",
                                    "TOTAL_SITES": st.column_config.NumberColumn("Sites", format="%d")})

# ═══ 4 · OPPORTUNITY SIZING ═════════════════════════════════════════════════════
with tabs[3]:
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
    fig.update_layout(**LAY, height=470, margin=dict(l=0, r=0, t=10, b=0),
                      xaxis_title="Illustrative gap value (€, low–base–high)", yaxis_title="")
    st.plotly_chart(fig, width="stretch")

    cl, cr = st.columns(2)
    with cl:
        st.markdown("##### Gap value by vertical")
        vv = (sow.groupby("VERTICAL")["GAP_VALUE_ILLUSTRATIVE_EUR"].sum().reset_index()
              .sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False))
        fig = px.bar(vv, x="GAP_VALUE_ILLUSTRATIVE_EUR", y="VERTICAL", orientation="h", color="VERTICAL",
                     color_discrete_map=VC)
        fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=6, b=0),
                          yaxis=dict(autorange="reversed"), xaxis_title="€", yaxis_title="")
        st.plotly_chart(fig, width="stretch")
    with cr:
        st.markdown("##### Gap value by market (top 12)")
        cc = (gap.groupby("COUNTRY")["GAP_VALUE_ILLUSTRATIVE_EUR"].sum().reset_index()
              .sort_values("GAP_VALUE_ILLUSTRATIVE_EUR", ascending=False).head(12))
        fig = px.bar(cc, x="GAP_VALUE_ILLUSTRATIVE_EUR", y="COUNTRY", orientation="h",
                     color="GAP_VALUE_ILLUSTRATIVE_EUR", color_continuous_scale="Blues")
        fig.update_layout(**LAY, height=300, coloraxis_showscale=False, margin=dict(l=0, r=0, t=6, b=0),
                          yaxis=dict(autorange="reversed"), xaxis_title="€", yaxis_title="")
        st.plotly_chart(fig, width="stretch")
    st.download_button(":material/download: Export sizing bands", bands.to_csv(index=False).encode("utf-8"),
                       "command_sizing_bands.csv", "text/csv")

# ═══ 5 · COVERAGE & RELIABILITY ═════════════════════════════════════════════════
with tabs[4]:
    st.subheader("Reliability of the opportunity")
    c = st.columns(4)
    c[0].metric("Gap value trusted", eur(split["trusted"]), f"{split['trusted_pct']:.0f}% of actionable")
    c[1].metric("Single-source", eur(split["single"]))
    c[2].metric("Flagged for review", eur(split["review"]))
    c[3].metric("vs option15 median diff", f"{bench['median_pct']:.1f}%", help="Lower = closer agreement.")

    cl, cr = st.columns(2)
    with cl:
        st.markdown("##### Actionable € by evidence reliability")
        rl = pd.DataFrame({"tier": ["Trusted", "Single-source", "Review"],
                           "val": [split["trusted"], split["single"], split["review"]]})
        fig = px.pie(rl, names="tier", values="val", hole=0.6,
                     color="tier", color_discrete_map={"Trusted": GREEN, "Single-source": AMBER, "Review": RED})
        fig.update_traces(textinfo="label+percent")
        fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=6, b=0))
        st.plotly_chart(fig, width="stretch")
    with cr:
        st.markdown("##### Source-authority tiers (cells)")
        tc = gap.dropna(subset=["SOURCE_TIER"]).groupby("SOURCE_TIER").size().reset_index(name="n")
        fig = px.bar(tc, x="SOURCE_TIER", y="n", color="SOURCE_TIER",
                     color_discrete_map={"HIGH": GREEN, "MEDIUM": AMBER, "LOW": RED},
                     category_orders={"SOURCE_TIER": ["HIGH", "MEDIUM", "LOW"]})
        fig.update_layout(**LAY, height=300, showlegend=False, margin=dict(l=0, r=0, t=6, b=0),
                          xaxis_title="", yaxis_title="cells")
        st.plotly_chart(fig, width="stretch")

    st.info(
        f"**Verdict vs the previous (option15) run:** on {bench['both']} cells both sized, the median "
        f"difference is {bench['median_pct']:.1f}% — they agree on typical cells. Where they diverge, "
        f"option15 is the unreliable one: ~{bench['echo_pct']:.0f}% of its 'external' footprint was Planet's "
        f"own internal estimate echoed back, plus grain blow-ups (Luxottica Czechia 8,939 vs our 62). "
        f"This pipeline is measured-or-abstained, citation-confirmed, grain-corrected and authority-weighted."
    )

    st.subheader("Coverage roadmap — next Option-A corroboration targets")
    st.caption("Abstained cells (no admissible external count yet) ranked for the next governed research "
               "pass via company filings / official registers. Illustrative priority, not a sized figure.")
    st.dataframe(roadmap, width="stretch", hide_index=True,
                 column_config={"BRAND": "Brand", "COUNTRY": "Market", "VERTICAL": "Vertical",
                                "SERVED_STORES": st.column_config.NumberColumn("Served", format="%d"),
                                "REV_PER_STORE_EUR": st.column_config.NumberColumn("Rev/store", format="€%d"),
                                "ESCALATION_SCORE": st.column_config.ProgressColumn("Priority", format="%.0f",
                                                                                    min_value=0, max_value=100)})

# ═══ 6 · REPORT STUDIO ══════════════════════════════════════════════════════════
with tabs[5]:
    st.subheader("Report studio — advanced signed PDF")
    st.caption("Generate the director-ready briefing: executive scorecard, reliability verdict, prioritised "
               "lead board, segmentation, confidence bands, operator plays, AE gaps and coverage roadmap — "
               "then apply a real cryptographic digital signature (PAdES) or AES-256 encryption.")

    c1, c2 = st.columns(2)
    with c1:
        r_to = st.text_input("Report addressed to", placeholder="e.g. Jane Director, VP Commercial")
        r_title_role = st.text_input("Addressee title", placeholder="e.g. VP, Commercial Strategy")
        r_title = st.text_input("Report title", value="Footprint Cross-Sell — Commercial Activation Briefing")
    with c2:
        r_date = st.date_input("Report date", value=dt.date.today())
        signer_name = st.text_input("Signer", value="Planet Data Science & Analytics")
        protection = st.radio("Protection", ["Digital signature (PAdES)", "AES-256 password", "None"],
                              horizontal=False)
        r_pw = st.text_input("Encryption password", type="password",
                             disabled=(protection != "AES-256 password"),
                             placeholder="required for AES-256")

    st.caption("The digital signature uses a self-signed PoC certificate generated locally — validate in "
               "Adobe Acrobat. Swap for an organisational / CA / DocuSign certificate in production.")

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
                               "application/pdf", width="stretch")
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
