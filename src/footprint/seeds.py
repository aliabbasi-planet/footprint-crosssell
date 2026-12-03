"""Regenerate the brand seeds + the brand-resolution UDF from the source workbook.

The 191-brand universe lives in a confidential workbook (git-ignored). This
module turns that workbook into the three committed artifacts the build needs:

  * transform/seeds/seed_brand_vertical.csv   (brand, vertical)
  * transform/seeds/dim_enterprise.csv        (brand, enterprise_flag, ae_owner, internal_ccc_revenue)
  * snowflake/10_functions/fp_resolve_brand.sql  (FP_RESOLVE_BRAND, parameterized)

dim_country.csv is static (the 21 markets) and is not regenerated here. Edit the
curation maps below (or the workbook) and re-run `footprint seeds`; never hand-edit
the generated files.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from . import config as _config

DEFAULT_XLSX = _config.REPO_ROOT / "external_doc" / "Enterprise_brands.xlsx"
SEEDS_DIR = _config.REPO_ROOT / "transform" / "seeds"
RESOLVER_SQL = _config.REPO_ROOT / "snowflake" / "10_functions" / "fp_resolve_brand.sql"

# --- Curated banner/parent patterns. Legacy-overlap brands use the EXACT legacy
#     patterns so reconciliation reproduces the legacy served counts; the top new
#     brands are curated for match quality. ---
CURATED: dict[str, list[str]] = {
    "MARRIOTT": ["marriott", "ritz-carlton", "ritz carlton", "sheraton", "westin", "st. regis",
                 "st regis", "le meridien", "le méridien", "renaissance hotel", "courtyard",
                 "residence inn", "four points", "autograph", "moxy", "ac hotel", "aloft",
                 "w hotel", "bulgari hotel", "edition hotel", "delta hotels"],
    "IHG HOTELS": ["intercontinental", "holiday inn", "hiex", "crowne plaza", "kimpton", "hotel indigo",
                   "staybridge", "candlewood", " voco", "regent hotel", "even hotel", "hualuxe", "ihg"],
    "RADISSON": ["radisson", "park inn", "country inn", "art'otel", "prizeotel"],
    "SCANDIC HOTELS": ["scandic"],
    "NH HOTEL GROUP": ["nh collection", "nhow", "nh hotel"],
    "ROSEWOOD": ["rosewood"],
    "SOHO HOUSE": ["soho house", "soho works", "mollie's"],
    "WHITBREAD": ["premier inn", "whitbread", "beefeater", "brewers fayre", "table table", "cookhouse"],
    "STARBUCKS": ["starbucks"],
    "SSP": ["ssp ", "ssp|", "select service partner"],
    "LUXOTTICA": ["sunglass hut", "luxottica", "lenscrafters", "grandoptical", "grand optical",
                  "david clulow", "salmoiraghi", "pearle", "lexum", "vision express"],
    "SUBDUED": ["subdued"],
    "ISABEL MARANT": ["isabel marant"],
    "APM MONACO": ["apm monaco"],
    "EUROPCAR": ["europcar", "holdur", "höldur", "bilaleiga", "goldcar", "interrent", "ubeeqo"],
    "GLH HOTELS": ["glh", "guoman", "thistle", "every hotel", "the tower hotel"],
    "ACCOR": ["accor", "ibis", "novotel", "sofitel", "mercure", "pullman", "mgallery", "swissotel",
              "raffles", "fairmont", "movenpick", "mövenpick", "mama shelter", "adagio "],
    "HILTON": ["hilton", "doubletree", "double tree", "hampton by", "hampton inn", "waldorf",
               "conrad", "canopy by", "curio collection", "tapestry collection", "embassy suites",
               "homewood suites", "home2 suites", "tru by hilton", "lxr hotels", "motto by", "signia"],
    "HYATT": ["hyatt", "andaz", "thompson hotel", "alila ", "park hyatt", "grand hyatt"],
    "CAFFE NERO": ["caffe nero", "caffè nero"],
    "PRET A MANAGER": ["pret a manger", "pret a manager", "pret à manger"],
    "FOUR SEASONS HOTEL": ["four seasons"],
    "KEMPINSKI HOTEL & RESIDENCES": ["kempinski"],
    "GUCCI": ["gucci"],
    "ARMANI": ["armani", "emporio armani", "giorgio armani"],
    "BALENCIAGA": ["balenciaga"],
    "BOTTEGA VENETA": ["bottega veneta"],
    "WYNDHAM HOTELS": ["wyndham", "ramada", "days inn", "super 8", "howard johnson", "tryp by",
                       "la quinta", "wingate", "microtel", "baymont", "travelodge by"],
    "THON HOTELS": ["thon hotel", "thon hotels"],
    "PESTANA": ["pestana"],
    "NATIONAL CAR PARKS": ["national car park", "ncp "],
    "AMREST": ["amrest"],
    "DUFRY": ["dufry", "world duty free", "hudson news"],
    "AGODA": ["agoda"],
    "ELIE SAAB": ["elie saab"],
    "STELLA MCCARTNEY": ["stella mccartney"],
    "BROCHNER HOTELS": ["brochner", "brøchner"],
    "CABINN HOTELS": ["cabinn"],
    "CENTER HOTELS": ["center hotels", "centerhotel"],
}

AE_OWNER: dict[str, str] = {
    "APM MONACO": "Pamela Palaco", "EUROPCAR": "Thomas Lindberg", "GLH HOTELS": "Matthew Camille",
    "IHG HOTELS": "Francesca Guido", "ISABEL MARANT": "Blandine Pyskir", "LUXOTTICA": "Martin Cockell",
    "MARRIOTT": "Reza Ali Khan", "NH HOTEL GROUP": "Francisco Martinez", "RADISSON": "Francesca Guido",
    "ROSEWOOD": "Francisco Martinez", "SCANDIC HOTELS": "Gustav Fridén", "SOHO HOUSE": "Matthew Camille",
    "SSP": "Stephen Isaac", "STARBUCKS": "Stephen Isaac", "SUBDUED": "Francesca Bertolino",
    "WHITBREAD": "Martin Cockell",
}

VERTICAL_OVERRIDE: dict[str, str] = {
    "STARBUCKS": "F&B / QSR", "CAFFE NERO": "F&B / QSR", "PRET A MANAGER": "F&B / QSR",
    "AMREST": "F&B / QSR", "KING FOODS": "F&B / QSR", "SSP": "F&B / QSR", "ARAMARK": "F&B / QSR",
    "GUCCI": "Luxury / Retail", "ARMANI": "Luxury / Retail", "BALENCIAGA": "Luxury / Retail",
    "BOTTEGA VENETA": "Luxury / Retail", "APM MONACO": "Luxury / Retail", "ISABEL MARANT": "Luxury / Retail",
    "LUXOTTICA": "Luxury / Retail", "SUBDUED": "Luxury / Retail", "KITON": "Luxury / Retail",
    "ELIE SAAB": "Luxury / Retail", "STELLA MCCARTNEY": "Luxury / Retail", "CP COMPANY": "Luxury / Retail",
    "CREED": "Luxury / Retail", "RAQUEL DINIZ": "Luxury / Retail", "TIMPSON": "Luxury / Retail",
    "CARROLL'S IRISH GIFTS": "Luxury / Retail",
    "EUROPCAR": "Travel / Mobility", "AGODA": "Travel / Mobility", "DUFRY": "Travel / Mobility",
    "NATIONAL CAR PARKS": "Travel / Mobility", "PARKOPEDIA": "Travel / Mobility",
    "PARKMOBILE": "Travel / Mobility", "SKIDATA": "Travel / Mobility",
}

_HOTEL_RE = re.compile(r"\b(HOTEL|HOTELS|INN|RESORT|RESIDENCE|HOSTEL)\b")
_HOTEL_BRANDS = {"ACCOR", "HILTON", "HYATT", "IHG HOTELS", "MARRIOTT", "RADISSON", "NH HOTEL GROUP",
                 "ROSEWOOD", "SOHO HOUSE", "WHITBREAD", "FOUR SEASONS HOTEL", "KEMPINSKI HOTEL & RESIDENCES",
                 "PESTANA", "WYNDHAM HOTELS", "WYNDHAM HOTEL", "THE NED", "CHAMPNEYS", "MAISON VIKTORIA"}

# Brands whose bare name is too generic to auto-match (curate, else leave unmatched).
GENERIC_BLOCK = {"south", "coin", "indigo", "richmond", "creed", "kiton", "subdued", "soho",
                 "the ned", "first hotels", "first hotelss", "park first", "one parking"}
# Banner names already owned by a curated parent in the 191 -> absorbed, not auto-matched.
BANNER_ABSORBED = {"holiday inn"}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).strip()).lower()


def _sql_lit(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def _vertical_for(brand: str) -> str:
    if brand in VERTICAL_OVERRIDE:
        return VERTICAL_OVERRIDE[brand]
    if _HOTEL_RE.search(brand) or brand in _HOTEL_BRANDS:
        return "Hotels"
    return "Other"


def _load_brands(xlsx: Path) -> list[dict]:
    import pandas as pd

    g = pd.read_excel(xlsx, sheet_name="gen_brand_enterprise", header=1)
    g.columns = [str(c).strip() for c in g.columns]
    y = g[g["Enterprise Y/N"].astype(str).str.strip() == "Y"].copy()
    y = y[~y["Enterprise_Brand"].astype(str).str.strip().str.lower().isin(["nan", "#n/a", "none", ""])]
    y["rev"] = pd.to_numeric(y["SUM(CCC_REV)"], errors="coerce").fillna(0).round().astype(int)
    out, seen = [], set()
    for _, r in y.sort_values("rev", ascending=False).iterrows():
        brand = str(r["Enterprise_Brand"]).strip().upper()
        if brand in seen:
            continue
        seen.add(brand)
        out.append({"brand": brand, "rev": int(r["rev"])})
    return out


def _resolver_sql(brands: list[dict]) -> str:
    whens: list[str] = []
    for brand, pats in CURATED.items():
        if not pats:
            continue
        ors = " OR ".join(f"tt LIKE {_sql_lit('%' + p + '%')}" for p in pats)
        whens.append(f"    WHEN {ors} THEN {_sql_lit(brand)}")
    for row in brands:
        brand = row["brand"]
        nm = _norm(brand)
        if brand in CURATED or nm in GENERIC_BLOCK or nm in BANNER_ABSORBED or len(nm) < 6:
            continue
        whens.append(f"    WHEN tt LIKE {_sql_lit('%' + nm + '%')} THEN {_sql_lit(brand)}")
    body = "\n".join(whens)
    return f"""-- ===========================================================================
-- FP_RESOLVE_BRAND -- resolve a CCL row to one of the 191 enterprise brands.
-- Generated from the authoritative workbook by `footprint seeds`; edit the
-- workbook or the curation maps in src/footprint/seeds.py, not this file.
-- Name-based (the workbook SF_ACCOUNT_ID is a generic placeholder). NULL means
-- the row is not one of the 191 in-scope brands.
-- ===========================================================================
CREATE OR REPLACE FUNCTION ${{FOOTPRINT_CORE_DB}}.${{FOOTPRINT_SCHEMA}}.FP_RESOLVE_BRAND(BRAND VARCHAR, CUST VARCHAR, ACCT VARCHAR)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Resolves a CCL row to one of the 191 enterprise brands (name-based). NULL = not in scope. Generated.'
AS $$
  (SELECT CASE
{body}
    ELSE NULL END
  FROM (SELECT LOWER(COALESCE(brand,'')||' | '||COALESCE(cust,'')||' | '||COALESCE(acct,'')) AS tt))
$$;
"""


def generate(workbook: str | None = None) -> list[Path]:
    """Read the workbook and write the brand seeds + resolver UDF. Returns the files written."""
    xlsx = Path(workbook) if workbook else DEFAULT_XLSX
    if not xlsx.exists():
        raise FileNotFoundError(
            f"source workbook not found: {xlsx}. It is confidential and git-ignored; "
            f"place it there or pass --workbook. The committed seeds are the last generated snapshot."
        )
    brands = _load_brands(xlsx)
    SEEDS_DIR.mkdir(parents=True, exist_ok=True)

    brand_csv = SEEDS_DIR / "seed_brand_vertical.csv"
    with brand_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["brand", "vertical"])
        for b in brands:
            w.writerow([b["brand"], _vertical_for(b["brand"])])

    ent_csv = SEEDS_DIR / "dim_enterprise.csv"
    with ent_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["brand", "enterprise_flag", "ae_owner", "internal_ccc_revenue"])
        for b in brands:
            w.writerow([b["brand"], "Y", AE_OWNER.get(b["brand"], ""), b["rev"]])

    RESOLVER_SQL.write_text(_resolver_sql(brands), encoding="utf-8")
    return [brand_csv, ent_csv, RESOLVER_SQL]
