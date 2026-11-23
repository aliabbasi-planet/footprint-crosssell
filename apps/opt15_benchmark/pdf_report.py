"""
PDF Report — Footprint Cross-Sell Opportunity (revenue-weighted)
================================================================
Continuous-flow layout. No hard page breaks. Dense, professional.
Ranks all 25 Group-A brands by an illustrative, revenue-grounded opportunity
value (unserved sites x Planet's own observed revenue/served-store). External
AI counts are NON-SIZING and gated for reliability; everything is honest and
self-critical. Charts are compact; content flows like a document.
"""
from __future__ import annotations
import hashlib, io
from datetime import datetime
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import numpy as np
import pandas as pd
import plotly.express as px

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, Paragraph, SimpleDocTemplate, Spacer,
    Table, TableStyle, HRFlowable, KeepTogether,
)
from reportlab.lib.colors import HexColor

NY=HexColor("#1a365d"); BL=HexColor("#3182ce"); AC=HexColor("#2c5282")
T1=HexColor("#1a202c"); T2=HexColor("#4a5568"); T3=HexColor("#718096")
BG=HexColor("#f7fafc"); BB=HexColor("#ebf8ff"); BD=HexColor("#e2e8f0")
GRN=HexColor("#2f855a"); RED=HexColor("#c53030"); AMB=HexColor("#b7791f")
QUAL_C={"RELIABLE":"#2F855A","UNDERCOUNTED_LOW":"#B7791F",
        "IMPLAUSIBLE_HIGH":"#C53030","NO_EXTERNAL":"#A0AEC0"}
VC={"Hotels":"#3182CE","F&B / QSR":"#DD6B20","Luxury / Retail":"#805AD5",
    "Travel / Mobility":"#38A169"}

W, H = A4; M = 11*mm; CW = W - 2*M; G = 6; COL = (CW-G)/2

_ss = getSampleStyleSheet()
def _a(n,**k):
    if n not in _ss: _ss.add(ParagraphStyle(n,**k))
_a("H",fontSize=8,leading=9.5,textColor=NY,fontName="Helvetica-Bold",spaceBefore=5,spaceAfter=2)
_a("Hs",fontSize=7,leading=8.5,textColor=AC,fontName="Helvetica-Bold",spaceBefore=3,spaceAfter=1)
_a("B",fontSize=6,leading=7.5,textColor=T1,fontName="Helvetica")
_a("Bj",fontSize=6,leading=7.5,textColor=T1,fontName="Helvetica",alignment=TA_JUSTIFY)
_a("Bs",fontSize=5.5,leading=7,textColor=T2,fontName="Helvetica")
_a("Cap",fontSize=5,leading=6.5,textColor=T3,fontName="Helvetica-Oblique")
_a("CH",fontSize=5.5,leading=7,textColor=colors.white,fontName="Helvetica-Bold")
_a("C",fontSize=5.5,leading=7,textColor=T1,fontName="Helvetica")
_a("Cb",fontSize=5.5,leading=7,textColor=T1,fontName="Helvetica-Bold")
_a("Cr",fontSize=5.5,leading=7,textColor=T1,fontName="Helvetica",alignment=TA_RIGHT)
_a("KV",fontSize=10.5,leading=12,textColor=NY,fontName="Helvetica-Bold",alignment=TA_CENTER)
_a("KL",fontSize=5,leading=6,textColor=T3,fontName="Helvetica",alignment=TA_CENTER)
_a("Warn",fontSize=5.5,leading=7,textColor=HexColor("#92400e"),fontName="Helvetica",
   backColor=HexColor("#fffbeb"),borderWidth=0.3,borderColor=HexColor("#d69e2e"),
   borderPadding=3,spaceBefore=2,spaceAfter=2)

def P(t,s="C"): return Paragraph(str(t),_ss[s])
def Ph(t): return Paragraph(str(t),_ss["CH"])
def Pb(t): return Paragraph(str(t),_ss["Cb"])
def Pr(t): return Paragraph(str(t),_ss["Cr"])

def _img(fig,w=CW,dpi=150):
    buf=io.BytesIO()
    fig.savefig(buf,format="png",dpi=dpi,bbox_inches="tight",facecolor="white",edgecolor="none")
    plt.close(fig);buf.seek(0)
    from PIL import Image as PI
    pw,ph=PI.open(buf).size;buf.seek(0)
    return Image(buf,width=w,height=w*ph/pw)

def _pimg(fig,w=CW):
    raw=fig.to_image(format="png",width=int(w*2.2),height=int(w*1.2),scale=2)
    buf=io.BytesIO(raw)
    from PIL import Image as PI
    pw,ph=PI.open(buf).size;buf.seek(0)
    return Image(buf,width=w,height=w*ph/pw)

def _hr(): return HRFlowable(width="100%",thickness=0.3,color=BD,spaceAfter=3,spaceBefore=3)
def _hb(): return HRFlowable(width="100%",thickness=0.5,color=BL,spaceAfter=2,spaceBefore=2)

def _2c(l,r):
    t=Table([[l,r]],colWidths=[COL,COL],hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),
        ("LEFTPADDING",(0,0),(0,0),0),("RIGHTPADDING",(0,0),(0,0),G/2),
        ("LEFTPADDING",(1,0),(1,0),G/2),("RIGHTPADDING",(1,0),(1,0),0)]))
    return t

def _tbl(hdrs,rows,ws,ar=None):
    data=[[Ph(h) for h in hdrs]]
    for row in rows:
        data.append([Pr(c) if ar and i>=ar else P(c) for i,c in enumerate(row)])
    t=Table(data,colWidths=ws,repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),NY),("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("GRID",(0,0),(-1,-1),0.2,BD),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,BG]),
        ("TOPPADDING",(0,0),(-1,-1),1.5),("BOTTOMPADDING",(0,0),(-1,-1),1.5),
        ("LEFTPADDING",(0,0),(-1,-1),2.5),("RIGHTPADDING",(0,0),(-1,-1),2.5)]))
    return t

# ── compact charts (smaller, no title overlap) ──
def _bar(labels,vals,title,clrs=None,fs=(3.5,2.5)):
    fig,ax=plt.subplots(figsize=fs)
    c=clrs or["#3182CE"]*len(vals)
    bars=ax.barh(labels,vals,color=c,edgecolor="white",linewidth=0.3,height=0.72)
    ax.set_title(title,fontsize=7,fontweight="bold",color="#1a365d",pad=10)
    ax.tick_params(axis="both",labelsize=5)
    ax.spines["top"].set_visible(False);ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#e2e8f0");ax.spines["bottom"].set_color("#e2e8f0")
    mx=max(vals) if len(vals) else 1
    for b,v in zip(bars,vals):
        ax.text(b.get_width()+mx*0.02,b.get_y()+b.get_height()/2,
                f"{int(v):,}",va="center",fontsize=4,color="#4a5568")
    fig.subplots_adjust(top=0.88)
    fig.tight_layout();return fig

def _donut(labels,vals,clrs,title,fs=(2.6,1.7)):
    # Donut on the left, clean legend on the right — no inline labels (no overlap)
    fig,ax=plt.subplots(figsize=fs)
    total=sum(vals) or 1
    wedges,_=ax.pie(vals,colors=clrs,startangle=90,radius=1.0,
                    wedgeprops=dict(width=0.40,edgecolor="white",linewidth=0.6))
    ax.set_title(title,fontsize=6.5,fontweight="bold",color="#1a365d",
                 pad=6,loc="left",x=0.0)
    leg_labels=[f"{l}  {v}  ({v/total*100:.0f}%)" for l,v in zip(labels,vals)]
    ax.legend(wedges,leg_labels,loc="center left",bbox_to_anchor=(1.0,0.5),
              fontsize=4.8,frameon=False,handlelength=0.9,handleheight=0.9,
              labelspacing=0.35)
    ax.set(aspect="equal")
    fig.tight_layout();return fig

def _heatmap(df,title,fs=(10,5.5)):
    piv=df.pivot_table(index="BRAND",columns="COUNTRY",values="GAP",aggfunc="sum",fill_value=0)
    piv=piv.loc[piv.sum(axis=1).sort_values(ascending=False).index]
    fig,ax=plt.subplots(figsize=fs)
    cm=mcolors.LinearSegmentedColormap.from_list("g",["#ebf8ff","#3182ce","#e53e3e"])
    im=ax.imshow(piv.values,cmap=cm,aspect="auto")
    ax.set_xticks(range(len(piv.columns)))
    ax.set_xticklabels(piv.columns,rotation=50,ha="right",fontsize=4.5)
    ax.set_yticks(range(len(piv.index)))
    ax.set_yticklabels(piv.index,fontsize=5)
    ax.set_title(title,fontsize=7,fontweight="bold",color="#1a365d",pad=10)
    vmax=piv.values.max() or 1
    for i in range(len(piv.index)):
        for j in range(len(piv.columns)):
            v=piv.values[i,j]
            if v>0:
                ax.text(j,i,f"{int(v)}",ha="center",va="center",fontsize=3.5,
                        color="white" if v>vmax*0.45 else "#1a365d")
    cb=fig.colorbar(im,ax=ax,shrink=0.7,pad=0.012)
    cb.set_label("Unserved (reliable)",fontsize=4.5);cb.ax.tick_params(labelsize=4)
    fig.subplots_adjust(top=0.92)
    fig.tight_layout();return fig

def _emap(ca,title):
    fig=px.choropleth(ca,locations="COUNTRY",locationmode="country names",
        color="total_gap",hover_name="COUNTRY",
        color_continuous_scale=["#ebf8ff","#3182ce","#e53e3e"],
        labels={"total_gap":"Gap"})
    fig.update_layout(
        geo=dict(scope="europe",showframe=False,showcoastlines=True,
                 coastlinecolor="#cbd5e0",landcolor="#f7fafc",bgcolor="white",
                 center=dict(lat=54,lon=10),projection_type="natural earth"),
        paper_bgcolor="white",font_color="#1a365d",
        title=dict(text=title,font=dict(size=11,color="#1a365d")),
        margin=dict(l=0,r=0,t=10,b=0),height=430,width=760,
        coloraxis_colorbar=dict(title="Unserved",thickness=10,len=0.7))
    return fig


# ── domain helpers ───────────────────────────────────────────────────────────
HOTELS={"MARRIOTT","IHG HOTELS","RADISSON","SCANDIC HOTELS","NH HOTEL GROUP",
        "SOHO HOUSE","WHITBREAD","MANDARIN ORIENTAL","ROSEWOOD HOTELS",
        "CLERMONT HOTELS","GLH HOTELS"}
FNB={"STARBUCKS","BURGER KING","SSP","KRISPY KREME"}
TRAVEL={"EUROPCAR"}
PRODUCTS={"Hotels":"Gateway, Acquiring, DCC, PAX, Fraud, 3RI",
          "F&B / QSR":"Gateway, Acquiring, DCC, Tokens, Fraud, S&F",
          "Luxury / Retail":"Tax Free, Gateway, DCC, Acquiring, OMS",
          "Travel / Mobility":"Gateway, Acquiring, DCC, PAX, Fraud"}

def _vert(b):
    if b in HOTELS: return "Hotels"
    if b in FNB: return "F&B / QSR"
    if b in TRAVEL: return "Travel / Mobility"
    return "Luxury / Retail"

def _num(x):
    try:
        x=float(x)
    except (TypeError,ValueError): return None
    return None if pd.isna(x) else x

def _eur(n):
    n=_num(n)
    if n is None: return "—"
    if abs(n)>=1e6: return f"€{n/1e6:.1f}M"
    if abs(n)>=1e3: return f"€{n/1e3:.0f}K"
    return f"€{n:.0f}"

def _intc(n):
    n=_num(n)
    return "—" if n is None else f"{int(round(n)):,}"

def _rec_action(r):
    b=r["BRAND"]; v=_vert(b)
    prio=(r.get("PRIORITY_COUNTRY") or "—")
    prio=prio.title() if isinstance(prio,str) else "—"
    status=r.get("OPPORTUNITY_STATUS")
    pm_gap=int(_num(r.get("PM_GAP")) or 0); pm_served=int(_num(r.get("PM_SERVED")) or 0)
    pm_ev=r.get("PM_EV"); rps=r.get("REV_PER_STORE_EUR")
    revc=int(_num(r.get("REVIEW_COUNTRIES")) or 0); rev=r.get("REV_TTM_EUR")
    if status=="SIZED_OPPORTUNITY":
        if pm_served==0:
            return (f"Enter {prio}: ~{pm_gap:,} unserved {v} sites "
                    f"(~{_eur(pm_ev)}/yr illustrative). Map the operator, pursue market entry.")
        return (f"Expand {prio}: +{pm_gap:,} sites at current {_eur(rps)}/store economics "
                f"(~{_eur(pm_ev)}/yr). Deepen the live relationship + cross-sell {PRODUCTS.get(v,'')}.")
    return (f"Protect &amp; cross-sell the {_eur(rev)} book; external footprint unreliable in "
            f"{revc} market(s) — verify via Option-A sources before sizing new gap.")


def generate_pdf(
    opp_brand: pd.DataFrame, opp_value: pd.DataFrame,
    report_title: str, report_date: Any,
    addressed_to: str = "", addressed_title: str = "", password: str = "",
    revenue_window: str = "Apr 2024 – Mar 2025 (TTM)",
    # legacy kwargs accepted but unused (kept so old callers don't break):
    df: Any = None, brand_agg: Any = None, country_agg: Any = None,
) -> bytes:

    buf=io.BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=A4,leftMargin=M,rightMargin=M,
        topMargin=10*mm,bottomMargin=10*mm,title=report_title,
        author="R. Waddington & A. Abbasi")

    ob=opp_brand.copy().sort_values("OPPORTUNITY_RANK")
    ov=opp_value.copy()

    nb=int(ob["BRAND"].nunique())
    tot_rev=float(ob["REV_TTM_EUR"].fillna(0).sum())
    tot_served=int(ob["SERVED_STORES"].fillna(0).sum())
    tot_opp=float(ob["PM_EV"].fillna(0).sum())
    n_sized=int((ob["OPPORTUNITY_STATUS"]=="SIZED_OPPORTUNITY").sum())
    n_review=nb-n_sized
    q=ov["EXTERNAL_QUALITY"].value_counts()
    c_rel=int(q.get("RELIABLE",0))
    c_low=int(q.get("UNDERCOUNTED_LOW",0))
    c_high=int(q.get("IMPLAUSIBLE_HIGH",0))
    c_none=int(q.get("NO_EXTERNAL",0))

    dt=report_date.strftime("%d %b %Y") if hasattr(report_date,"strftime") else str(report_date)
    ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S UTC")
    dig=hashlib.sha256(f"{report_title}|{ts}|{nb}|{int(tot_opp)}".encode()).hexdigest()
    s=[]

    # ── HEADER ──
    hdr_l=f"<b>Planet</b> DS&amp;A | {dt} | R. Waddington &amp; A. Abbasi"
    hdr_r=f"SHA-256: <font face='Courier' size='4.5'>{dig[:24]}…</font>"
    if addressed_to: hdr_l+=f" | To: {addressed_to}"
    hl=Table([[Paragraph(hdr_l,_ss["Bs"]),Paragraph(hdr_r,_ss["Bs"])]],colWidths=[CW*0.7,CW*0.3])
    hl.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("TOPPADDING",(0,0),(-1,-1),1),("BOTTOMPADDING",(0,0),(-1,-1),1),
        ("LEFTPADDING",(0,0),(-1,-1),0)]))
    s.append(hl); s.append(_hb())

    s.append(Paragraph(report_title,ParagraphStyle("tt",fontSize=10,leading=12,
             textColor=NY,fontName="Helvetica-Bold",spaceAfter=1)))
    s.append(Paragraph("Revenue-weighted cross-sell &amp; footprint-expansion priorities — "
             "25 enterprise brands × 21 Western-European markets. Ranked by illustrative "
             "annual opportunity value grounded in Planet's own observed revenue per served store.",
             _ss["Bs"]))

    # ── EXECUTIVE KPI BAND ──
    kpi=[(str(nb),"Brands ranked"),(_eur(tot_rev),"Our revenue "+revenue_window.split(" (")[0]),
         (f"{tot_served:,}","Served stores (CCL)"),(_eur(tot_opp),"Sized opp · priority mkts (illus.)"),
         (f"{n_sized} / {n_review}","Sized / Review"),(f"{c_rel} / {c_high+c_low}","Reliable / flagged cells")]
    kt=Table([[Paragraph(v,_ss["KV"]) for v,_ in kpi],
              [Paragraph(l,_ss["KL"]) for _,l in kpi]],colWidths=[CW/6]*6)
    kt.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),BB),("BOX",(0,0),(-1,-1),0.4,BL),
        ("INNERGRID",(0,0),(-1,-1),0.2,colors.white),("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("TOPPADDING",(0,0),(-1,0),3),("BOTTOMPADDING",(0,1),(-1,1),3)]))
    s.append(Spacer(1,2)); s.append(kt)

    # ── METHOD NOTE (honest, compact) ──
    s.append(Paragraph(
        "<b>How to read this:</b> Brands are ranked by <b>opportunity value = unserved sites × "
        "Planet's own observed revenue per served store</b> (an illustrative annual ceiling, not a "
        "forecast). Served footprint and revenue come from Planet's CCL systems and are resolved to each "
        "enterprise brand <b>including operator / banner mapping</b> (e.g. Höldur→Europcar in Iceland, "
        "GrandOptical &amp; Sunglass Hut→Luxottica, Sheraton/Westin→Marriott, Premier Inn→Whitbread). "
        "External market counts are <b>AI-adjudicated and non-sizing</b>: cells whose external count is "
        "implausible or below our own served count are flagged <font color='#c53030'>REQUIRES_REVIEW</font> "
        "and <b>excluded from sizing</b>. Every euro is illustrative (UNVERIFIED_ASSUMED_EUR), never booked revenue.",
        _ss["Bj"]))

    # ── COMMERCIAL ACTION TABLE — ALL 25 BRANDS ──
    s.append(_hr())
    s.append(Paragraph("Commercial action plan — all 25 enterprise brands, ranked by opportunity value",_ss["H"]))
    aw=[13,54,40,30,22,22,22,20,30,32,30,28]; aw.append(CW-sum(aw))
    hdr=["#","Brand","Priority mkt","Rev TTM","Serv*","Ext*","Gap*","Pen*","€/store","Opp.*","Rel.","Status","Recommended commercial action"]
    arows=[]
    for _,r in ob.iterrows():
        sized=r.get("OPPORTUNITY_STATUS")=="SIZED_OPPORTUNITY"
        prio=(r.get("PRIORITY_COUNTRY") or "—")
        prio=prio.title() if isinstance(prio,str) else "—"
        pen=_num(r.get("PM_PEN"))
        rsc=_num(r.get("RELIABILITY_SCORE"))
        rel=f"{int(rsc)} {str(r.get('RELIABILITY_TIER') or '')[:1]}" if rsc is not None else "—"
        arows.append([
            str(int(_num(r.get("OPPORTUNITY_RANK")) or 0)),
            r["BRAND"], prio, _eur(r.get("REV_TTM_EUR")),
            _intc(r.get("PM_SERVED")), _intc(r.get("PM_EXTERNAL")),
            (_intc(r.get("PM_GAP")) if sized else "—"),
            (f"{pen:.0f}%" if pen is not None else "—"),
            _eur(r.get("REV_PER_STORE_EUR")),
            (_eur(r.get("PM_EV")) if sized else "—"),
            rel,
            ("SIZED" if sized else "REVIEW"),
            _rec_action(r)])
    s.append(_tbl(hdr,arows,aw))
    s.append(Paragraph(
        "<b>*</b> = priority-market values — the single market with the largest reliable opportunity for each brand. "
        "<b>Opp.*</b> = opportunity in that priority market only, and reconciles exactly as Gap* × €/store. "
        "Brands are ranked by <b>Opp.*</b>. All figures are computed only from Planet's data across the "
        "<b>21 in-scope Western-European markets</b> (Austria, Belgium, Czechia, Denmark, Finland, France, Germany, "
        "Greece, Iceland, Ireland, Italy, Luxembourg, Monaco, Netherlands, Norway, Poland, Portugal, Spain, Sweden, "
        "Switzerland, UK) — not global. "
        "<b>Rev TTM</b> and <b>€/store</b> are brand-level, from Planet CCL revenue. "
        "<b>Rel.</b> = data-reliability index 0–100 (H/M/L): coverage 40% + source confidence 25% + "
        "economic basis 20% + corroboration 15%. "
        "<b>REVIEW</b> = external footprint failed the reliability gate; opportunity withheld pending Option-A verification. "
        "The per-country build-up of each brand's opportunity is available interactively in the app.",
        _ss["Cap"]))

    # ── DONUTS: data quality + revenue by vertical ──
    s.append(_hr())
    s.append(Paragraph("Portfolio lenses",_ss["H"]))
    qd_lab=["Reliable","Undercounted (pen>100%)","Implausible-high","No external"]
    qd_val=[c_rel,c_low,c_high,c_none]
    qd_clr=[QUAL_C["RELIABLE"],QUAL_C["UNDERCOUNTED_LOW"],QUAL_C["IMPLAUSIBLE_HIGH"],QUAL_C["NO_EXTERNAL"]]
    keep=[(l,v,c) for l,v,c in zip(qd_lab,qd_val,qd_clr) if v>0]
    d1=_donut([k[0] for k in keep],[k[1] for k in keep],[k[2] for k in keep],
              "External data quality (brand×country cells)")
    ob["_V"]=ob["BRAND"].map(_vert)
    rv=ob.groupby("_V")["REV_TTM_EUR"].sum().sort_values(ascending=False)
    d2=_donut([f"{k}" for k in rv.index],[int(round(v/1000)) for v in rv.values],
              [VC.get(k,"#718096") for k in rv.index],"Our revenue by vertical (€K, TTM)")
    s.append(_2c(_img(d1,w=COL),_img(d2,w=COL)))

    # ── MAP (full width) then COUNTRY TABLE (below) — reliable sized gap only ──
    s.append(_hr())
    s.append(Paragraph("European opportunity map (reliable unserved sites)",_ss["H"]))
    s.append(Paragraph("Choropleth of reliable unserved sites (gap) by country. Darker red = larger "
             "verified opportunity. Cells with implausible or undercounted external data are excluded.",_ss["Cap"]))
    ca=(ov.groupby("COUNTRY")
          .agg(total_gap=("GAP_STORES_SIZED",lambda x:float(np.nansum(x))),
               served=("SERVED_STORES","sum"),
               rev=("REV_TTM_EUR","sum"),
               ext_rel=("EXTERNAL_STORES",lambda x:0),
               opp=("EV_ILLUSTRATIVE_EUR",lambda x:float(np.nansum(x))),
               brands=("BRAND","nunique"))
          .reset_index())
    rel=(ov[ov["EXTERNAL_QUALITY"]=="RELIABLE"].groupby("COUNTRY")["EXTERNAL_STORES"].sum())
    ca["ext_rel"]=ca["COUNTRY"].map(rel).fillna(0)
    rvw=(ov[ov["EXTERNAL_QUALITY"].isin(["IMPLAUSIBLE_HIGH","UNDERCOUNTED_LOW"])]
            .groupby("COUNTRY")["BRAND"].nunique())
    ca["review"]=ca["COUNTRY"].map(rvw).fillna(0)
    cap=ca[ca["total_gap"]>0].copy()
    if not cap.empty:
        s.append(_pimg(_emap(cap,""),w=CW))

    s.append(Spacer(1,2))
    s.append(Paragraph("Country ranking (by reliable unserved sites &amp; our revenue)",_ss["Hs"]))
    cas=ca.sort_values(["total_gap","rev"],ascending=False)
    cw_h=[50,16,30,40,24,24,20]; cw_h[0]+=int(COL-sum(cw_h))
    hdr_c=["Country","Br","Served","Rev TTM","Ext*","Gap*","Rev?"]
    def _crow(r):
        return [str(r["COUNTRY"]).title(),f'{int(r["brands"])}',f'{int(r["served"]):,}',
                _eur(r["rev"]),f'{int(r["ext_rel"]):,}',f'{int(r["total_gap"]):,}',f'{int(r["review"])}']
    rows_all=[_crow(r) for _,r in cas.iterrows()]
    half=(len(rows_all)+1)//2
    s.append(_2c(_tbl(hdr_c,rows_all[:half],cw_h),_tbl(hdr_c,rows_all[half:],cw_h)))
    s.append(Paragraph("Ext* = reliable external only. Gap* = reliable unserved sites. "
             "Rev? = brands in that country with external data flagged for review.",_ss["Cap"]))

    # ── BAR CHARTS: opportunity vs revenue (two lenses) ──
    s.append(_hr())
    s.append(Paragraph("Two lenses — expansion upside vs current value",_ss["H"]))
    sz=ob[ob["OPPORTUNITY_STATUS"]=="SIZED_OPPORTUNITY"].sort_values("PM_EV",ascending=True).tail(12)
    b1=_bar(sz["BRAND"].tolist(),[int(round(v/1000)) for v in sz["PM_EV"].fillna(0)],
            "Top priority-market opportunity (€K)",[VC.get(_vert(b),"#718096") for b in sz["BRAND"]])
    rvb=ob.sort_values("REV_TTM_EUR",ascending=True).tail(12)
    b2=_bar(rvb["BRAND"].tolist(),[int(round(v/1000)) for v in rvb["REV_TTM_EUR"].fillna(0)],
            "Top current revenue (€K, TTM)",[VC.get(_vert(b),"#718096") for b in rvb["BRAND"]])
    s.append(_2c(_img(b1,w=COL),_img(b2,w=COL)))

    # top-5 opportunity markets per brand (by EV) — drives the heatmap and the appendix
    _t5=ov[ov["EV_ILLUSTRATIVE_EUR"]>0].copy()
    _t5["_rk"]=_t5.groupby("BRAND")["EV_ILLUSTRATIVE_EUR"].rank(ascending=False,method="first")
    _t5=_t5[_t5["_rk"]<=5].copy()

    # ── HEATMAP (top-5 reliable markets per brand) ──
    s.append(_hr())
    s.append(Paragraph("Brand × country opportunity heatmap — top 5 markets per brand",_ss["H"]))
    s.append(Paragraph("Each brand's top 5 reliable opportunity markets (by revenue opportunity). "
             "Light blue = small · deep red = large unserved.",_ss["Cap"]))
    hdf=_t5[["BRAND","COUNTRY","GAP_STORES_SIZED"]].rename(columns={"GAP_STORES_SIZED":"GAP"}).copy()
    hdf["COUNTRY"]=hdf["COUNTRY"].str.title()
    if not hdf.empty: s.append(_img(_heatmap(hdf,"Top-5 Brand × Country Opportunity"),w=CW))

    # ── APPENDIX: top 5 opportunity markets per brand (one brand per row) ──
    s.append(_hr())
    s.append(Paragraph("Appendix — top 5 opportunity markets per brand",_ss["H"]))
    s.append(Paragraph(
        "One row per brand (ordered top-to-bottom by its single largest opportunity). The five cells to the right "
        "are that brand's <b>top 5 markets</b>, ranked left-to-right by illustrative annual revenue opportunity "
        "(reliable gap × €/store); each cell shows the country, its revenue opportunity, and the site counts "
        "(serv = stores we already serve; gap = reliable unserved sites). Brands with fewer than five "
        "reliable markets show a dash in the empty slots; brands with no reliable sized market are omitted. The "
        "complete 525-cell grid (all 25 brands × 21 countries) is in the app and its CSV export.",_ss["Cap"]))
    _a("MC",fontSize=5.5,leading=6.8,textColor=T1,fontName="Helvetica",alignment=TA_CENTER)
    _a("MB",fontSize=6,leading=7.2,textColor=NY,fontName="Helvetica-Bold")
    bmax=_t5.groupby("BRAND")["EV_ILLUSTRATIVE_EUR"].max().sort_values(ascending=False)
    bw=92; cw=(CW-bw)/5
    mdata=[[Ph("Brand"),Ph("#1 market"),Ph("#2"),Ph("#3"),Ph("#4"),Ph("#5")]]
    for b in bmax.index:
        sub=_t5[_t5["BRAND"]==b].sort_values("EV_ILLUSTRATIVE_EUR",ascending=False)
        cells=[Paragraph(str(b),_ss["MB"])]
        for k in range(5):
            if k<len(sub):
                rr=sub.iloc[k]
                cells.append(Paragraph(
                    f'<b>{str(rr["COUNTRY"]).title()}</b><br/>'
                    f'<font size="5" color="#4a5568">{_eur(rr["EV_ILLUSTRATIVE_EUR"])}</font><br/>'
                    f'<font size="4.5" color="#718096">serv {_intc(rr["SERVED_STORES"])} · gap {_intc(rr["GAP_STORES_SIZED"])}</font>',
                    _ss["MC"]))
            else:
                cells.append(Paragraph('<font color="#a0aec0">—</font>',_ss["MC"]))
        mdata.append(cells)
    mt=Table(mdata,colWidths=[bw]+[cw]*5,repeatRows=1)
    mt.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),NY),("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("GRID",(0,0),(-1,-1),0.2,BD),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,BG]),
        ("BACKGROUND",(0,1),(0,-1),BB),
        ("TOPPADDING",(0,0),(-1,-1),2),("BOTTOMPADDING",(0,0),(-1,-1),2),
        ("LEFTPADDING",(0,0),(-1,-1),2.5),("RIGHTPADDING",(0,0),(-1,-1),2.5)]))
    s.append(mt)

    # ── DATA QUALITY & METHODOLOGY ──
    s.append(_hr())
    s.append(Paragraph("Data quality, methodology &amp; honest limitations",_ss["H"]))
    s.append(_hb())

    # Flagged implausible cells — named explicitly
    s.append(Paragraph("Rejected AI footprint outliers (excluded from sizing)",_ss["Hs"]))
    hi=ov[ov["EXTERNAL_QUALITY"]=="IMPLAUSIBLE_HIGH"].sort_values("EXTERNAL_STORES",ascending=False)
    if not hi.empty:
        hw=[70,52,40,34,CW-70-52-40-34]
        hrows=[[r["BRAND"],str(r["COUNTRY"]).title(),f'{int(r["EXTERNAL_STORES"]):,}',
                f'{_num(r["CONFIDENCE"]) or 0:.2f}',str(r["SOURCE"])] for _,r in hi.iterrows()]
        s.append(_tbl(["Brand","Country","AI external","Conf","Source"],hrows,hw))
    s.append(Paragraph(
        f"These {c_high} cell(s) are clear AI hallucinations (e.g. Luxottica/Czech ≈ 8,939 and "
        f"Europcar/Iceland ≈ 8,000 stores at confidence ≤ 0.15) — they dominated a naïve gap-only "
        f"ranking and are now <b>excluded</b>. A further <b>{c_low}</b> cell(s) show the external count "
        f"<i>below</i> our own served count (penetration &gt; 100%), because served = COUNT(DISTINCT CCL "
        f"ADDRESS) counts payment points, which exceed physical sites for multi-outlet venues (hotels). "
        f"Those are flagged REQUIRES_REVIEW rather than sized — we do not invent opportunity.",_ss["B"]))
    s.append(Spacer(1,2))

    # Operator/banner resolution + definitions side by side
    s.append(Paragraph("Brand / operator resolution &amp; definitions",_ss["Hs"]))
    adj=Paragraph(
        "<b>Operator / banner resolution:</b> each CCL record is matched to one of the 25 brands across "
        "<i>brand + customer name + account</i> so franchisee- and banner-operated estates are credited "
        "correctly: <b>Höldur → Europcar</b> (Iceland master franchisee, 22 sites previously invisible), "
        "<b>GrandOptical / Sunglass Hut / David Clulow / Vision Express → Luxottica</b>, "
        "Sheraton/Westin/Moxy → Marriott, Holiday Inn/Crowne Plaza → IHG, Premier Inn → Whitbread, "
        "King Food → Burger King. Decommissioned / test terminals are dropped.<br/><br/>"
        "<b>Revenue basis:</b> Planet product revenue per served store (trailing 12 months to Mar-2025) "
        "from the CCL revenue master; it is realised Planet economics, not the merchant's turnover, and "
        "carries status UNVERIFIED_ASSUMED_EUR (no net/gross or currency field upstream).<br/><br/>"
        "<b>Honesty:</b> opportunity value is an illustrative <i>full-capture ceiling</i> (no win-rate "
        "applied); gap depends on AI external counts and is directional. Served counts can over-state "
        "physical sites (hotels) and under-state partner-served estates.",_ss["B"])
    defs=[["Opportunity value","Unserved sites × our revenue/served-store for the brand — illustrative annual ceiling (non-sizing)"],
          ["Rev TTM","Planet product revenue from the brand, trailing 12 months to Mar-2025 (our realised economics)"],
          ["€/store","Brand revenue ÷ served stores — the per-site economics used to value the gap"],
          ["Served","COUNT(DISTINCT CCL address), operator/banner-resolved — a payment-point proxy for served sites"],
          ["External","AI-adjudicated public store count (market size). NON-SIZING; gated for reliability"],
          ["Gap / Unserved","External − Served, counted only where external is reliable"],
          ["Priority mkt","The brand's single market with the largest reliable opportunity"],
          ["SIZED","Opportunity backed by reliable external + our revenue benchmark"],
          ["REQUIRES_REVIEW","External footprint implausible or undercounted → opportunity withheld"],
          ["Reliability index","0–100 glass-box data/analysis score: coverage reliability 40% + source confidence 25% + economic-basis robustness 20% + corroboration 15%. Tiers: High ≥65 · Medium ≥45 · Low <45"]]
    s.append(_2c(adj,_tbl(["Term","Definition"],defs,[60,COL-60])))
    s.append(Spacer(1,3))

    # Source callout
    ccl_note=Paragraph(
        "<b>Planet source data (fully-qualified):</b> served footprint from "
        "<font face='Courier'>PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER</font>; revenue from "
        "<font face='Courier'>PROD_PRESENTATION.CURATED.CURATED_CCL_REVENUE</font>. Resolved to 25 brands "
        "by <font face='Courier'>DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.RESOLVE_BRAND25()</font> "
        "and materialised as "
        "<font face='Courier'>…FOOTPRINT_OPPORTUNITY_VALUE</font> (brand×country) and "
        "<font face='Courier'>…FOOTPRINT_OPPORTUNITY_BRAND</font> (ranking). External counts from "
        "<font face='Courier'>…FOOTPRINT_ADJUDICATED</font> (AI Mode + Google, non-sizing).",
        ParagraphStyle("ccl",fontSize=5.5,leading=7.5,textColor=NY,fontName="Helvetica",
                       backColor=BB,borderWidth=0.4,borderColor=BL,borderPadding=5,spaceBefore=2,spaceAfter=3))
    s.append(ccl_note)

    s.append(Paragraph("All Snowflake source tables (database.schema.table)",_ss["Hs"]))
    sw=[CW*0.50, CW*0.34, CW*0.16]
    src_rows=[
        ["PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER","Served locations — CCL customer master (primary internal source)","Production / RO"],
        ["PROD_PRESENTATION.CURATED.CURATED_CCL_REVENUE","Planet product revenue & transactions per UID × product × month","Production / RO"],
        ["PROD_PRESENTATION.DATAMART.DIM_CCC_CUSTOMER","3C / gateway customer dimension (cross-check)","Production / RO"],
        ["PROD_CORE.PREPARATION.PREP_MAS_ACQUIRER","Merchant acquiring service acquirers (cross-check)","Production / RO"],
        ["DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.RESOLVE_BRAND25()","Operator/banner → 25-brand resolution UDF","Derived (ours)"],
        ["DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_OPPORTUNITY_VALUE",
         f"Brand×country served + revenue + external + EV ({len(ov)} cells)","Derived (ours)"],
        ["DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_OPPORTUNITY_BRAND",
         f"Brand-level ranking ({nb} brands, {n_sized} sized / {n_review} review)","Derived (ours)"],
        ["DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_ADJUDICATED","AI-adjudicated external footprint (non-sizing)","Derived (ours)"],
    ]
    s.append(_tbl(["Snowflake table (database.schema.table)","Description","Status"],src_rows,sw))
    s.append(Spacer(1,2))

    # ── AUTHENTICATION + DISCLAIMER ──
    s.append(_hr())
    s.append(Paragraph("Report authentication",_ss["Hs"]))
    auth=[[Pb("Generated"),P(ts)],
          [Pb("Authors"),P("Rodrigo Waddington (Sr. Manager DS&A), Ali Abbasi (Sr. Data Scientist)")],
          [Pb("Addressed to"),P((addressed_to or "—")+((" — "+addressed_title) if addressed_title else ""))],
          [Pb("SHA-256"),P(f"<font face='Courier' size='5'>{dig}</font>")]]
    at=Table(auth,colWidths=[60,CW-60])
    at.setStyle(TableStyle([("GRID",(0,0),(-1,-1),0.2,BD),("BACKGROUND",(0,0),(0,-1),BG),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("TOPPADDING",(0,0),(-1,-1),1.5),("BOTTOMPADDING",(0,0),(-1,-1),1.5),
        ("LEFTPADDING",(0,0),(-1,-1),3)]))
    s.append(at)
    s.append(Spacer(1,2))
    s.append(Paragraph(
        "<b>Disclosure:</b> Illustrative prioritisation, not an audited sizing. Revenue is Planet's "
        "realised CCL economics (UNVERIFIED_ASSUMED_EUR); opportunity value is a full-capture ceiling. "
        "External store counts are AI-derived and directional — verify SIZED priority markets via brand "
        "store-locator / Option-A sources, and resolve REQUIRES_REVIEW markets before committing targets.",
        _ss["Warn"]))
    s.append(Spacer(1,3))
    s.append(Paragraph("Tooling scope &amp; planned improvements",_ss["Hs"]))
    s.append(Paragraph(
        "<b>Important — search tooling limitation:</b> This exploration was <b>not</b> performed with "
        "top-tier / premium search engines or enterprise AI-based research tools. External footprint "
        "discovery relied on <b>ordinary, general-purpose web search</b> (and AI-synthesised answers over "
        "that same open web), which is the root cause of the reliability caveats above — partial coverage, "
        "occasional hallucinated counts, and cells left as REQUIRES_REVIEW. The served footprint and "
        "revenue figures (from Planet's CCL systems) are unaffected by this limitation. "
        "<b>As requested, a follow-up study will use substantially better tooling</b> — licensed location / "
        "POI datasets, premium and enterprise-grade search, and grounded AI research with per-figure "
        "citations — to materially improve the accuracy and coverage of the external counts and the "
        "resulting opportunity sizing.",
        _ss["Warn"]))
    s.append(Spacer(1,3))
    s.append(Paragraph(
        f"<b>{report_title}</b> | Planet DS&amp;A | {ts} | Confidential — internal use only.",
        ParagraphStyle("ft",fontSize=5,leading=6.5,textColor=T3,alignment=TA_CENTER)))

    # ── BUILD ──
    def _pg(canvas,doc):
        canvas.saveState()
        canvas.setStrokeColor(BD);canvas.setLineWidth(0.2)
        canvas.line(M,H-7*mm,W-M,H-7*mm)
        canvas.setFont("Helvetica",5);canvas.setFillColor(T3)
        canvas.drawString(M,5*mm,"Planet — Footprint Cross-Sell Opportunity")
        canvas.drawRightString(W-M,5*mm,f"Page {doc.page}")
        canvas.restoreState()

    doc.build(s,onFirstPage=_pg,onLaterPages=_pg)
    pdf_bytes=buf.getvalue()

    if password:
        try:
            from pypdf import PdfReader, PdfWriter
            r=PdfReader(io.BytesIO(pdf_bytes))
            w=PdfWriter()
            for p in r.pages: w.add_page(p)
            w.encrypt(user_password=password,owner_password=password+"_own",algorithm="AES-256")
            eb=io.BytesIO();w.write(eb);pdf_bytes=eb.getvalue()
        except Exception: pass

    return pdf_bytes
