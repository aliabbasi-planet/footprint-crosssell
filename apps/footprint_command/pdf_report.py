"""
Footprint Command Center — advanced PDF report (reportlab + matplotlib)
=======================================================================
Continuous-flow, A4, dense and professional. Builds on the opt15 report pattern
but carries the new commercial data-science layer: the opportunity composite,
brand segmentation, confidence-banded sizing, operator warm-intro plays, AE
ownership gaps, the coverage roadmap, and an honest reliability verdict.

generate_pdf(...) returns UNSIGNED PDF bytes. The caller applies the real
PAdES digital signature (signing.sign_pdf) and/or AES-256 encryption
(signing.encrypt_pdf). The visible signature block here advertises the signer
cert; the cryptographic signature is embedded afterwards.

Charts are rendered with matplotlib (Agg) — no kaleido dependency, reliable
server-side. Money is printed as "EUR x.xM" for glyph-safety.
"""
from __future__ import annotations

import io
from datetime import datetime
from xml.sax.saxutils import escape as _xml_escape

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.lib.colors import HexColor  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

# ── palette ────────────────────────────────────────────────────────────────────
NY = HexColor("#1a365d"); BL = HexColor("#3182ce"); AC = HexColor("#2c5282")
T1 = HexColor("#1a202c"); T2 = HexColor("#4a5568"); T3 = HexColor("#718096")
BG = HexColor("#f7fafc"); BB = HexColor("#ebf8ff"); BD = HexColor("#e2e8f0")
GRN = HexColor("#2f855a"); RED = HexColor("#c53030"); AMB = HexColor("#b7791f")
SEG_C = {"Enter — whitespace": "#3182CE", "Expand — grow served": "#2F855A",
         "Defend — retain": "#805AD5", "Watch — low signal": "#A0AEC0"}

W, H = A4
M = 12 * mm
CW = W - 2 * M

_ss = getSampleStyleSheet()


def _a(n, **k):
    if n not in _ss:
        _ss.add(ParagraphStyle(n, **k))


_a("Title1", fontSize=16, leading=19, textColor=NY, fontName="Helvetica-Bold")
_a("Sub", fontSize=8, leading=10, textColor=T2, fontName="Helvetica")
_a("H", fontSize=10, leading=12, textColor=NY, fontName="Helvetica-Bold", spaceBefore=8, spaceAfter=3)
_a("Hs", fontSize=8, leading=10, textColor=AC, fontName="Helvetica-Bold", spaceBefore=4, spaceAfter=2)
_a("Body", fontSize=7.2, leading=9.5, textColor=T1, fontName="Helvetica")
_a("Small", fontSize=6, leading=7.6, textColor=T2, fontName="Helvetica")
_a("Cap", fontSize=5.6, leading=7, textColor=T3, fontName="Helvetica-Oblique")
_a("KV", fontSize=12, leading=13, textColor=NY, fontName="Helvetica-Bold", alignment=TA_CENTER)
_a("KL", fontSize=5.4, leading=6.4, textColor=T3, fontName="Helvetica", alignment=TA_CENTER)
_a("CH", fontSize=5.8, leading=7, textColor=colors.white, fontName="Helvetica-Bold")
_a("C", fontSize=5.8, leading=7, textColor=T1, fontName="Helvetica")
_a("Cr", fontSize=5.8, leading=7, textColor=T1, fontName="Helvetica", alignment=TA_RIGHT)
_a("Verdict", fontSize=7.4, leading=9.6, textColor=HexColor("#22543d"), fontName="Helvetica",
   backColor=HexColor("#f0fff4"), borderWidth=0.4, borderColor=GRN, borderPadding=5,
   spaceBefore=3, spaceAfter=3)
_a("Sig", fontSize=6.4, leading=8.2, textColor=T1, fontName="Helvetica",
   backColor=BB, borderWidth=0.5, borderColor=BL, borderPadding=6, spaceBefore=4)


def P(t, s="C"):
    return Paragraph("" if t is None else str(t), _ss[s])


def money(n) -> str:
    if n is None or (isinstance(n, float) and np.isnan(n)):
        return "-"
    n = float(n)
    if abs(n) >= 1e6:
        return f"EUR {n/1e6:,.2f}M"
    if abs(n) >= 1e3:
        return f"EUR {n/1e3:,.0f}K"
    return f"EUR {n:,.0f}"


def num(n) -> str:
    if n is None or (isinstance(n, float) and np.isnan(n)):
        return "-"
    return f"{int(round(float(n))):,}"


# Base-14 Helvetica has no glyph for these; app strings (health checks, stamps) are transliterated.
_GLYPH = {"€": "EUR ", "≥": ">=", "≤": "<=", "≠": "!=", "Σ": "sum ", "Δ": "delta ", "→": "->", "…": "..."}


def _plain(t) -> str:
    """Glyph-safe, XML-escaped text for a Paragraph built from data (brand names, check details)."""
    s = "" if t is None or (isinstance(t, float) and np.isnan(t)) else str(t)
    for k, v in _GLYPH.items():
        s = s.replace(k, v)
    return _xml_escape(s)


HEALTH_BG = {"PASS": HexColor("#f0fff4"), "WARN": HexColor("#fffaf0"), "FAIL": HexColor("#fff5f5")}


def _hr(c=BD, t=0.3):
    return HRFlowable(width="100%", thickness=t, color=c, spaceAfter=3, spaceBefore=3)


def _mpl(fig, w=CW):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    from PIL import Image as PI
    pw, ph = PI.open(buf).size
    buf.seek(0)
    return Image(buf, width=w, height=w * ph / pw)


def _table(rows, widths, aligns=None, header=True, fs=5.8):
    data = []
    for i, r in enumerate(rows):
        styled = []
        for j, c in enumerate(r):
            if i == 0 and header:
                styled.append(P(c, "CH"))
            else:
                al = (aligns or [])[j] if aligns and j < len(aligns) else "L"
                styled.append(P(c, "Cr" if al == "R" else "C"))
        data.append(styled)
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -1), 0.2, BD),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG]),
    ]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), NY))
    t.setStyle(TableStyle(st))
    return t


# ── charts ─────────────────────────────────────────────────────────────────────
def _chart_split(split: dict):
    fig, ax = plt.subplots(figsize=(7.2, 0.9))
    conflicted = split.get("conflicted", 0) or 0
    vals = [split.get("trusted", 0), split.get("single", 0), conflicted,
            split.get("low_source", split.get("review", 0) - conflicted)]
    labs = ["Trusted (high-authority / corroborated)", "Single-source", "Conflicted", "Low-source review"]
    cols = ["#2F855A", "#B7791F", "#805AD5", "#C53030"]
    left = 0
    tot = sum(vals) or 1
    for v, c, lb in zip(vals, cols, labs):
        ax.barh(0, v, left=left, color=c, edgecolor="white")
        if v / tot > 0.06:
            ax.text(left + v / 2, 0, f"{money(v)}\n{v/tot*100:.0f}%", ha="center", va="center",
                    color="white", fontsize=7, fontweight="bold")
        left += v
    ax.set_xlim(0, tot); ax.axis("off")
    ax.set_title("Actionable opportunity by evidence reliability", fontsize=8,
                 color="#1a365d", fontweight="bold", loc="left")
    return _mpl(fig)


def _chart_segments(board: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(3.5, 2.6))
    for seg, sub in board.groupby("SEGMENT"):
        ax.scatter(sub["PENETRATION_PCT"], sub["GAP_VALUE_ILLUSTRATIVE_EUR"] / 1e3,
                   s=34, alpha=0.8, color=SEG_C.get(seg, "#718096"), label=seg, edgecolor="white")
    ax.axvline(board["PENETRATION_PCT"].median(), color="#CBD5E0", lw=0.7, ls="--")
    ax.set_xlabel("Penetration %", fontsize=6.5)
    ax.set_ylabel("Gap value (EUR k)", fontsize=6.5)
    ax.tick_params(labelsize=5.5)
    ax.legend(fontsize=4.6, loc="upper right", framealpha=0.9)
    ax.set_title("Brand segmentation (k-means)", fontsize=7.5, color="#1a365d", fontweight="bold")
    for sp in ax.spines.values():
        sp.set_color("#E2E8F0")
    return _mpl(fig, w=CW * 0.49)


def _chart_bands(bands: pd.DataFrame, n=12):
    b = bands.head(n).iloc[::-1]
    fig, ax = plt.subplots(figsize=(3.5, 2.6))
    y = np.arange(len(b))
    lo = b["GAP_LOW_EUR"] / 1e3
    hi = b["GAP_HIGH_EUR"] / 1e3
    base = b["GAP_BASE_EUR"] / 1e3
    ax.hlines(y, lo, hi, color="#90CDF4", lw=3, alpha=0.9)
    ax.scatter(base, y, color="#2B6CB0", s=18, zorder=3)
    ax.set_yticks(y); ax.set_yticklabels(b["BRAND"], fontsize=5)
    ax.set_xlabel("Gap value range (EUR k)", fontsize=6.5)
    ax.tick_params(labelsize=5.5)
    ax.set_title("Confidence-banded sizing", fontsize=7.5, color="#1a365d", fontweight="bold")
    for sp in ax.spines.values():
        sp.set_color("#E2E8F0")
    return _mpl(fig, w=CW * 0.49)


# ── main ─────────────────────────────────────────────────────────────────────
def generate_pdf(*, board: pd.DataFrame, bands: pd.DataFrame, operators: pd.DataFrame,
                 ae_gaps: pd.DataFrame, roadmap: pd.DataFrame, split: dict, kpis: dict,
                 bench: dict | None, report_title: str, report_date, addressed_to: str = "",
                 addressed_title: str = "", signer_block: dict | None = None,
                 legacy_split: dict | None = None, conf_totals: pd.DataFrame | None = None,
                 conf_sizing: pd.DataFrame | None = None, feedback: dict | None = None,
                 plays: pd.DataFrame | None = None, evalm: dict | None = None,
                 health: dict | None = None, fresh_stamp: str | None = None) -> bytes:
    sb = signer_block or {}
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    date_str = report_date.strftime("%d %B %Y") if hasattr(report_date, "strftime") else str(report_date)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=M, rightMargin=M,
                            topMargin=11 * mm, bottomMargin=11 * mm,
                            title=report_title, author="Planet Data Science & Analytics")
    s = []

    # header
    s.append(Paragraph(report_title, _ss["Title1"]))
    nb, nm = kpis.get("brands"), kpis.get("markets")
    scope = (f"{nb} enterprise brands &times; {nm} Western-European markets" if nb and nm
             else "enterprise brands &times; Western-European markets")
    sub = f"Commercial activation intelligence &bull; {scope} &bull; {date_str}"
    s.append(Paragraph(sub, _ss["Sub"]))
    if fresh_stamp:
        s.append(Paragraph(_plain(fresh_stamp), _ss["Small"]))
    if addressed_to:
        s.append(Paragraph(f"Prepared for <b>{addressed_to}</b>"
                           + (f", {addressed_title}" if addressed_title else "")
                           + " &nbsp;|&nbsp; Confidential — internal use only", _ss["Small"]))
    s.append(_hr(BL, 0.6))

    # scorecard
    cells = [
        (money(kpis.get("rev")), "TTM book revenue"),
        (num(kpis.get("served")), "Served stores"),
        (num(kpis.get("ext")), "External market sites"),
        (num(kpis.get("gap")), "Gap sites"),
        (money(kpis.get("gapval")), "Illustrative gap value"),
        (f"{split['trusted_pct']:.0f}%" if split.get("trusted_pct") is not None else "-", "Gap value trusted"),
    ]
    kv = [[P(v, "KV") for v, _ in cells], [P(l, "KL") for _, l in cells]]
    kt = Table(kv, colWidths=[CW / 6] * 6)
    kt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BB), ("BOX", (0, 0), (-1, -1), 0.4, BD),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.white),
        ("TOPPADDING", (0, 0), (-1, 0), 5), ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    s.append(kt)

    # verdict vs opt15 (live numbers only; explicit unavailable state, never stale literals)
    s.append(Paragraph("Reliability verdict vs the previous (option15) run", _ss["H"]))
    if bench:
        verdict_vs = (
            f"On the {bench['both']} cells both methods sized, the median difference is "
            f"<b>{bench['median_pct']:.1f}%</b> — they agree on typical cells. Where they diverge, "
            f"the previous run is the unreliable one: <b>{bench['echo_pct']:.0f}% of its 'external' "
            f"footprint was Planet's own internal estimate echoed back</b>"
            + (f", plus grain blow-ups ({bench['worst']})" if bench.get("worst") else "") + ". ")
    else:
        verdict_vs = "The option15 benchmark was unavailable when this report was generated, so no head-to-head is quoted. "
    s.append(Paragraph(
        verdict_vs + "This pipeline is measured-or-abstained, citation-confirmed, grain-corrected and "
        f"source-authority-weighted — so <b>{money(split.get('trusted'))} ({split.get('trusted_pct',0):.0f}%)</b> "
        "of the actionable opportunity rests on high-authority or strictly corroborated sources.", _ss["Verdict"]))
    s.append(_chart_split(split))

    # strict corroboration (+ conflicted) and evaluation
    s.append(Paragraph("Corroboration — independent sources, strict rule", _ss["H"]))
    s.append(Paragraph(
        "An independent source is a distinct registrable domain (search/redirect hosts never count; brand-owned "
        "domains are one family). CORROBORATED = at least two independent sources agree with the published value "
        "within 15% (floor 2 sites); CONFLICTED = they disagree — the authority winner is still published but "
        "routed to review.", _ss["Cap"]))
    crow = [["Rule", "Trusted", "Trusted %", "Single-source", "Conflicted", "Low-source", "Actionable total"]]
    for lab, sp in [("Strict (current)", split), ("Legacy 2+ URLs", legacy_split)]:
        if sp:
            crow.append([lab, money(sp.get("trusted")), f"{sp.get('trusted_pct', 0):.0f}%", money(sp.get("single")),
                         money(sp.get("conflicted")), money(sp.get("low_source", sp.get("review"))),
                         money(sp.get("total"))])
    s.append(_table(crow, [CW * x for x in (0.18, 0.14, 0.10, 0.15, 0.14, 0.14, 0.15)],
                    aligns=["L", "R", "R", "R", "R", "R", "R"]))
    if evalm:
        pr = "-" if evalm.get("precision") is None else f"{100 * evalm['precision']:.0f}%"
        rc = "-" if evalm.get("recall") is None else f"{100 * evalm['recall']:.0f}%"
        mae = "-" if evalm.get("mae") is None else f"{evalm['mae']:.1f}"
        s.append(Paragraph(
            f"<b>Evaluation vs a filing-backed gold set</b> ({evalm['n_gold']} cells, {evalm['brands']} brands; "
            f"agent-curated, pending human review): precision {pr} ({evalm['n_match']}/{evalm['n_sized']} sized "
            f"cells within max(1, 15%)), recall {rc}, MAE {mae} sites. Directional — small seed set.", _ss["Body"]))

    # data health & freshness (the trust layer under every number above and below)
    if health:
        hm = health.get("metrics", {}) or {}
        s.append(Paragraph("Data health &amp; freshness", _ss["H"]))
        if fresh_stamp:
            s.append(Paragraph(_plain(fresh_stamp), _ss["Cap"]))
        p1 = lambda x: "-" if x is None else f"{x:.1f}%"  # noqa: E731
        hcells = [
            (p1(hm.get("corroboration_pct")), f"Corroboration coverage ({num(hm.get('corroborated_cells'))}/"
                                              f"{num(hm.get('sized_cells'))} sized)"),
            (num(hm.get("conflicted_cells")), f"Conflicted cells ({num(hm.get('conflicted_actionable_cells'))} actionable)"),
            (num(hm.get("low_conf_cells")), "Low-confidence cells"),
            (f"{num(hm.get('verify_actionable_cells'))}/{num(hm.get('actionable_cells'))}",
             f"Actionable cells to verify ({money(hm.get('verify_actionable_eur'))})"),
            (f"{hm.get('n_pass', 0)}/{hm.get('n_checks', 0)}",
             f"Health checks pass ({hm.get('n_fail', 0)} fail, {hm.get('n_warn', 0)} warn)"),
        ]
        ht = Table([[P(v, "KV") for v, _ in hcells], [P(lb, "KL") for _, lb in hcells]], colWidths=[CW / 5] * 5)
        ht.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), BG), ("BOX", (0, 0), (-1, -1), 0.4, BD),
            ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.white),
            ("TOPPADDING", (0, 0), (-1, 0), 5), ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        s.append(ht)
        checks = health.get("checks")
        if checks is not None and len(checks):
            hrows = [["Check", "Status", "Value", "Expected", "Detail"]]
            for _, r in checks.iterrows():
                hrows.append([_plain(r.get("CHECK")), _plain(r.get("STATUS")), _plain(r.get("VALUE")),
                              _plain(r.get("EXPECTED")), _plain(str(r.get("DETAIL") or "")[:140])])
            t = _table(hrows, [CW * x for x in (0.30, 0.07, 0.19, 0.16, 0.28)], aligns=["L", "L", "R", "R", "L"])
            t.setStyle(TableStyle([("BACKGROUND", (1, i), (1, i), HEALTH_BG[st_])
                                   for i, st_ in enumerate(checks["STATUS"], start=1) if st_ in HEALTH_BG]))
            s.append(t)
        s.append(Paragraph("FAIL = a data contract is broken (load, grain, nulls, reconciliation); WARN = "
                           "informational, the value is still published (e.g. sources that declare no as-of year). "
                           "Flags never drop a value: CONFLICTED / LOW-confidence / abstained cells are routed to "
                           "review and marked 'needs verification'.", _ss["Cap"]))

    # confidence-band sizing
    if conf_totals is not None and len(conf_totals):
        s.append(Paragraph("Confidence-band sizing — how much of the gap rests on strong evidence", _ss["H"]))
        s.append(Paragraph("confidence_score (0-1) = 0.55 x source authority + 0.45 x independent corroboration "
                           "agreement, x0.75 when the n8n citation check abstained. Heuristic and uncalibrated; "
                           "bands HIGH &ge; 0.75 &gt; MEDIUM &ge; 0.50 &gt; LOW.", _ss["Cap"]))
        brow = [["Confidence band", "Actionable cells", "Gap value", "Share"]]
        for _, r in conf_totals.iterrows():
            brow.append([str(r["CONFIDENCE_BAND"]), num(r["CELLS"]), money(r["GAP_EUR"]), f"{r['SHARE_PCT']:.0f}%"])
        if conf_sizing is not None and len(conf_sizing):
            tot = float(conf_totals["GAP_EUR"].sum())
            cw = float(conf_sizing["CONF_WEIGHTED_EUR"].sum())
            brow.append(["Confidence-weighted", "", money(cw), f"{(100 * cw / tot) if tot else 0:.0f}%"])
        s.append(_table(brow, [CW * x for x in (0.34, 0.22, 0.24, 0.20)], aligns=["L", "R", "R", "R"]))

    # AE feedback loop
    if feedback and feedback.get("available"):
        s.append(Paragraph("AE feedback loop", _ss["H"]))
        vd = ", ".join(f"{k} {v}" for k, v in sorted(feedback.get("verdicts", {}).items())) or "none yet"
        s.append(Paragraph(
            f"{feedback.get('with_feedback', 0)} brand(s) carry a brand-level AE verdict ({vd}); "
            f"{feedback.get('moved', 0)} re-ranked on the feedback-adjusted board (BAD x0.5, LOST x0.3, GOOD x1.1, "
            "PURSUING/WON x1.2 on priority value). The raw priority rank is kept unchanged alongside; an empty "
            "feedback store is an exact no-op.", _ss["Body"]))
        if "FEEDBACK_VERDICT" in board.columns:
            fb = board[board["FEEDBACK_VERDICT"].notna()]
            if len(fb):
                frow = [["Brand", "AE verdict", "Composite #", "Feedback rank", "Gap value"]]
                for _, r in fb.head(12).iterrows():
                    frow.append([r.get("BRAND", ""), str(r.get("FEEDBACK_VERDICT")), num(r.get("RANK")),
                                 num(r.get("FEEDBACK_RANK")), money(r.get("GAP_VALUE_ILLUSTRATIVE_EUR"))])
                s.append(_table(frow, [CW * x for x in (0.30, 0.18, 0.16, 0.16, 0.20)],
                                aligns=["L", "L", "R", "R", "R"]))

    # composite lead board
    s.append(Paragraph("Opportunity composite — prioritised lead board", _ss["H"]))
    s.append(Paragraph("Transparent 0-100 blend: gap value 40%, internal-coverage reliability 20%, unserved "
                       "headroom 15%, warm-intro availability 15%, multi-market reach 10%. Not a trained "
                       "probability. Evid. = evidence confidence band (source authority + corroboration); "
                       "Check = VERIFY when evidence confidence is LOW or a cell is CONFLICTED.",
                       _ss["Cap"]))
    head = ["#", "Brand", "Vertical", "Segment", "Score", "Gap value", "Reliab.", "Evid.", "Check", "Warm-intro via"]
    chk = {"NEEDS VERIFICATION": "VERIFY", "OK": "OK", "NO EVIDENCE": "none"}
    rows = [head]
    for _, r in board.head(15).iterrows():
        rows.append([
            num(r.get("RANK")), _plain(r.get("BRAND", "")), _plain(r.get("VERTICAL", "")),
            (r.get("SEGMENT", "") or "").split(" — ")[0],
            f"{r.get('COMPOSITE_SCORE', 0):.0f}", money(r.get("GAP_VALUE_ILLUSTRATIVE_EUR")),
            str(r.get("RELIABILITY_TIER", "") or "-"),
            str(r.get("EVIDENCE_CONFIDENCE_BAND") or "-") if pd.notna(r.get("EVIDENCE_CONFIDENCE_BAND")) else "-",
            chk.get(r.get("VERIFY_STATE"), "-"),
            _plain(r.get("TOP_CROSS_BRAND_OPERATOR") or "cold"),
        ])
    s.append(_table(rows, [CW * x for x in (0.04, 0.15, 0.11, 0.08, 0.05, 0.11, 0.08, 0.07, 0.08, 0.23)],
                    aligns=["R", "L", "L", "L", "R", "R", "L", "L", "L", "L"]))

    # segmentation + sizing side by side
    s.append(Paragraph("Segmentation &amp; confidence-banded sizing", _ss["H"]))
    try:
        twin = Table([[_chart_segments(board), _chart_bands(bands)]],
                     colWidths=[CW * 0.5, CW * 0.5])
        twin.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                  ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        s.append(twin)
    except Exception:
        pass
    s.append(Paragraph("Left: brands clustered on penetration, gap value, revenue/store and reach into "
                       "four commercial archetypes. Right: low / base / high gap value from the evidence "
                       "range — the honest uncertainty around each number.", _ss["Cap"]))

    # operator warm-intro plays
    s.append(Paragraph("Operator warm-intro plays — one relationship, several brands", _ss["H"]))
    oh = ["Operator (who to contact)", "Brands", "Markets", "Sites", "Brand portfolio"]
    orows = [oh]
    for _, r in operators.head(8).iterrows():
        bl = str(r.get("BRANDS", "")).replace("[", "").replace("]", "").replace('"', "")
        orows.append([r.get("OPERATOR", ""), num(r.get("BRANDS_SERVED")),
                      num(r.get("COUNTRIES_SERVED")), num(r.get("TOTAL_SITES")), bl[:70]])
    s.append(_table(orows, [CW * x for x in (0.24, 0.08, 0.09, 0.09, 0.50)],
                    aligns=["L", "R", "R", "R", "L"]))

    # direct-to-brand vs operator play (owned vs franchised)
    if plays is not None and len(plays):
        s.append(Paragraph("Owned vs franchised — direct-to-brand vs operator play", _ss["H"]))
        prow = [["Play", "Brands", "Gap value", "With warm-intro operator", "With parent group"]]
        for _, r in plays.iterrows():
            prow.append([str(r["PLAY_TYPE"]), num(r["BRANDS"]), money(r["GAP_EUR"]),
                         num(r["WITH_WARM_INTRO"]), num(r["WITH_PARENT_GROUP"])])
        s.append(_table(prow, [CW * x for x in (0.28, 0.12, 0.20, 0.22, 0.18)], aligns=["L", "R", "R", "R", "R"]))
        s.append(Paragraph("UNKNOWN = no operating-model evidence yet (not assumed owned). Parent group = Salesforce "
                           "ultimate-parent rollup, which reflects account hierarchy rather than legal ownership.",
                           _ss["Cap"]))

    # AE ownership gaps
    if len(ae_gaps):
        s.append(Paragraph("AE ownership gaps — assign before activation", _ss["H"]))
        ah = ["Brand", "Vertical", "Served", "TTM revenue"]
        arows = [ah] + [[r.get("BRAND", ""), r.get("VERTICAL", ""), num(r.get("SERVED_STORES")),
                         money(r.get("REV_TTM_EUR"))] for _, r in ae_gaps.head(10).iterrows()]
        s.append(_table(arows, [CW * x for x in (0.3, 0.3, 0.2, 0.2)], aligns=["L", "L", "R", "R"]))

    # coverage roadmap
    if len(roadmap):
        s.append(Paragraph("Coverage roadmap — research backlog (cells we cannot size yet)", _ss["H"]))
        s.append(Paragraph("A RESEARCH to-do list, NOT a commercial market priority. Abstained cells with no "
                           "admissible external count yet, ranked for the next governed research pass. The score "
                           "leans toward high-value brands' unknown markets, so a big brand's unsized cells rank "
                           "high here even though their opportunity is not sized.", _ss["Cap"]))
        rh = ["Brand", "Unsized market", "Vertical", "Served", "Research priority"]
        rrows = [rh] + [[r.get("BRAND", ""), r.get("COUNTRY", ""), r.get("VERTICAL", ""),
                         num(r.get("SERVED_STORES")), f"{r.get('ESCALATION_SCORE',0):.0f}"]
                        for _, r in roadmap.head(10).iterrows()]
        s.append(_table(rrows, [CW * x for x in (0.26, 0.22, 0.26, 0.13, 0.13)],
                        aligns=["L", "L", "L", "R", "R"]))

    # method & compliance
    s.append(Paragraph("Method &amp; compliance", _ss["H"]))
    s.append(Paragraph(
        "<b>Pipeline:</b> Cortex Planner (VoI-gated query authoring) &rarr; n8n researcher "
        "(SerpApi lanes + citation-confirm) &rarr; Cortex verifier (grain: country vs global, stock vs "
        "flow) &rarr; authority-weighted reconciler. <b>Reliability = verify-or-abstain:</b> cells with no "
        "qualifying external evidence are abstained, never guessed; weak sources are tiered LOW and "
        "flagged for review. <b>Activation guardrails:</b> existing-customer expansion only — sales "
        "intelligence, not marketing automation; warm-intro via an operator we already serve, not cold; "
        "hand-off to Salesforce only after PIA + LIA + Privacy Notice; review-flagged items are never "
        "auto-pushed.", _ss["Body"]))

    # signature block
    s.append(Spacer(1, 4))
    sig = (
        f"<b>DIGITAL SIGNATURE</b> &nbsp; This document is cryptographically signed (PAdES / PKCS#7, "
        f"SHA-256) — open in Adobe Acrobat to validate.<br/>"
        f"Signer: <b>{sb.get('subject','Planet Data Science &amp; Analytics')}</b> "
        f"({sb.get('org','Planet')}) &nbsp;|&nbsp; Certificate SHA-256: {sb.get('fingerprint_pretty','-')}<br/>"
        f"Valid {sb.get('not_before','-')} to {sb.get('not_after','-')} &nbsp;|&nbsp; Generated {ts} "
        f"&nbsp;|&nbsp; {'Self-signed PoC certificate' if sb.get('self_signed') else 'CA-issued'}"
    )
    s.append(Paragraph(sig, _ss["Sig"]))
    s.append(Paragraph("Illustrative gap values = unserved sites &times; Planet's observed revenue per "
                       "served store; a planning proxy, not booked revenue. Currency UNVERIFIED_ASSUMED_EUR.",
                       _ss["Cap"]))

    def _pg(canvas, d):
        canvas.saveState()
        canvas.setStrokeColor(BD); canvas.setLineWidth(0.3)
        canvas.line(M, 8 * mm, W - M, 8 * mm)
        canvas.setFont("Helvetica", 5.5); canvas.setFillColor(T3)
        canvas.drawString(M, 5.5 * mm, "Planet — Footprint Cross-Sell Intelligence — Confidential")
        canvas.drawRightString(W - M, 5.5 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(s, onFirstPage=_pg, onLaterPages=_pg)
    return buf.getvalue()
