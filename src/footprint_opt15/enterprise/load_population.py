"""Enterprise population loader for Option 1.5.

Parses the CONFIDENTIAL workbook (external_docs/Enterprise_brands.xlsx) and loads its
two useful sheets into the OPT15 schema:

  * ENTERPRISE_BOOK_RAW       <- sheet "enterprise (S2R+BB)"  (brand, AE owner, revenue)
  * ENTERPRISE_BRAND_MAP_RAW  <- sheet "gen_brand_enterprise" (brand -> SF, counts, flags)

This is the ONLY module that reads the xlsx. The workbook is git-ignored; its rows live
only in Snowflake. Run the DDL (sql/option15/02_enterprise_population.sql) first so the
tables + the cleaned ENTERPRISE_POPULATION view exist, then:

    python -m footprint_opt15.enterprise.load_population \
        --path external_docs/Enterprise_brands.xlsx [--connection EHJCFME-DS90480]
"""
from __future__ import annotations

import argparse
import re

from .. import config

BOOK_SHEET_PREFIX = "enterprise"          # "enterprise (S2R+BB)"
MAP_SHEET_NAME = "gen_brand_enterprise"

BOOK_TABLE = "ENTERPRISE_BOOK_RAW"
MAP_TABLE = "ENTERPRISE_BRAND_MAP_RAW"

BOOK_COLS = ["source_tab", "brand", "owner_ae", "total_revenue"]
MAP_COLS = [
    "enterprise_brand", "enterprise_flag_yn", "brand", "sf_account_id",
    "sf_account_name", "ccc_revenue", "internal_store_count", "to_salesforce",
    "branded_flag", "enterprise_flag_col",
]


def _norm_header(text) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _header_index(header_row) -> dict[str, int]:
    return {_norm_header(cell): idx for idx, cell in enumerate(header_row) if cell is not None}


def _find_header(rows, required: set[str]) -> dict[str, int]:
    """Advance `rows` (a generator) to the first real header row (some sheets have a
    stray total/title above it) and return its normalized-name -> column-index map.
    Leaves `rows` positioned on the first data row."""
    for row in rows:
        idx = _header_index(row)
        if required.issubset(idx):
            return idx
    raise ValueError(f"header with columns {sorted(required)} not found")


def _as_text(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _as_number(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).replace(",", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _as_int(value):
    number = _as_number(value)
    return None if number is None else int(round(number))


def parse_workbook(path) -> dict[str, list[tuple]]:
    """Return {'book': [rows...], 'brand_map': [rows...]} as positional tuples
    matching BOOK_COLS / MAP_COLS. Pure parse, no Snowflake."""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    book_name = next(
        (n for n in wb.sheetnames if n.lower().startswith(BOOK_SHEET_PREFIX)), None
    )
    map_name = next((n for n in wb.sheetnames if n == MAP_SHEET_NAME), None)
    if book_name is None or map_name is None:
        raise ValueError(
            f"Expected sheets '{BOOK_SHEET_PREFIX}...' and '{MAP_SHEET_NAME}'; "
            f"found {wb.sheetnames}"
        )

    book = _parse_book(wb[book_name])
    brand_map = _parse_brand_map(wb[map_name])
    wb.close()
    return {"book": book, "brand_map": brand_map}


def _parse_book(ws) -> list[tuple]:
    rows = ws.iter_rows(values_only=True)
    idx = _find_header(rows, {"brand"})
    tab_i = idx.get("tab", 0)
    brand_i = idx.get("brand", 1)
    owner_i = idx.get("owner", 2)
    total_i = idx.get("total", 3)
    out: list[tuple] = []
    for row in rows:
        brand = _as_text(_get(row, brand_i))
        if not brand:
            continue
        out.append((
            _as_text(_get(row, tab_i)),
            brand,
            _as_text(_get(row, owner_i)),
            _as_number(_get(row, total_i)),
        ))
    return out


def _parse_brand_map(ws) -> list[tuple]:
    rows = ws.iter_rows(values_only=True)
    idx = _find_header(rows, {"brand"})
    ent_brand_i = idx.get("enterprisebrand")
    ent_yn_i = idx.get("enterpriseyn")
    brand_i = idx.get("brand")
    sf_id_i = idx.get("sfaccountid")
    sf_name_i = idx.get("sfaccountname")
    rev_i = idx.get("sumcccrev")
    cnt_i = idx.get("count")
    to_sf_i = idx.get("tosalesforce")
    branded_i = idx.get("brandedandsalesforce")
    ent_flag_i = idx.get("enterpriseflag")
    if brand_i is None:
        raise ValueError(f"gen_brand_enterprise: no BRAND column in {list(idx)}")
    out: list[tuple] = []
    for row in rows:
        brand = _as_text(_get(row, brand_i))
        if not brand:
            continue
        out.append((
            _as_text(_get(row, ent_brand_i)),
            _as_text(_get(row, ent_yn_i)),
            brand,
            _as_text(_get(row, sf_id_i)),
            _as_text(_get(row, sf_name_i)),
            _as_number(_get(row, rev_i)),
            _as_int(_get(row, cnt_i)),
            _as_text(_get(row, to_sf_i)),
            _as_text(_get(row, branded_i)),
            _as_text(_get(row, ent_flag_i)),
        ))
    return out


def _get(row, index):
    if index is None or index >= len(row):
        return None
    return row[index]


def _load_table(conn, table: str, cols: list[str], rows: list[tuple]) -> int:
    target = config.fqn(config.SCHEMA_OPT15, table)
    placeholders = ", ".join(["%s"] * len(cols))
    insert_sql = f"INSERT INTO {target} ({', '.join(cols)}) VALUES ({placeholders})"
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE TABLE IF EXISTS {target}")
        if rows:
            cur.executemany(insert_sql, rows)
    return len(rows)


def load(path=None, *, connection_name=None, conn=None) -> dict[str, int]:
    """Parse the workbook and (re)load both RAW tables. Idempotent (TRUNCATE+INSERT)."""
    path = path or (config.REPO_ROOT / "external_docs" / "Enterprise_brands.xlsx")
    parsed = parse_workbook(path)
    from ..io import snowflake_io

    own = conn is None
    conn = conn or snowflake_io.get_connection(connection_name)
    try:
        counts = {
            BOOK_TABLE: _load_table(conn, BOOK_TABLE, BOOK_COLS, parsed["book"]),
            MAP_TABLE: _load_table(conn, MAP_TABLE, MAP_COLS, parsed["brand_map"]),
        }
    finally:
        if own:
            conn.close()
    return counts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Load Enterprise_brands.xlsx into OPT15.")
    parser.add_argument("--path", help="Path to Enterprise_brands.xlsx")
    parser.add_argument("--connection", help="Snowflake connection name")
    args = parser.parse_args(argv)
    counts = load(args.path, connection_name=args.connection)
    for table, n in counts.items():
        print(f"loaded {n} row(s) -> OPT15.{table}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
