"""Reproducible build: run the sql/footprint_intel/*.sql files in order, then verify.

`python -m footprint_intel build`  — (re)creates all objects in the two
                                     FOOTPRINT_INTELLIGENCE schemas from the SQL files.
`python -m footprint_intel verify` — row-count sanity checks.
`python -m footprint_intel eval`   — precision/recall/MAE vs GOLD_EVAL_LABELS (footprint_intel.eval).
"""
from __future__ import annotations

from . import config
from .io.snowflake_io import get_connection, run


def _statements(sql_text: str) -> list[str]:
    """Split a SQL file into executable statements.

    A small tokenizer that splits on ';' only at top level — never inside a
    ``$$ ... $$`` block (stored-procedure bodies), never inside a '...' string
    literal, and after skipping ``--`` line comments (which may themselves contain
    ';' or '--'). Keeps SP_FI_PLAN / SP_FI_EXTRACT intact.
    """
    body = sql_text
    stmts: list[str] = []
    buf: list[str] = []
    i, n = 0, len(body)
    in_dollar = in_str = False
    while i < n:
        two = body[i:i + 2]
        if not in_str and two == "$$":
            in_dollar = not in_dollar
            buf.append("$$")
            i += 2
            continue
        if in_dollar:
            buf.append(body[i])
            i += 1
            continue
        ch = body[i]
        if in_str:
            buf.append(ch)
            if ch == "'":
                if body[i + 1:i + 2] == "'":   # escaped '' inside a string
                    buf.append("'")
                    i += 2
                    continue
                in_str = False
            i += 1
            continue
        if ch == "'":
            in_str = True
            buf.append(ch)
            i += 1
            continue
        if two == "--":                         # line comment -> skip to EOL
            j = body.find("\n", i)
            i = n if j == -1 else j
            continue
        if ch == ";":
            s = "".join(buf).strip()
            if s:
                stmts.append(s)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


def build(connection_name: str | None = None) -> list[str]:
    conn = get_connection(connection_name)
    done: list[str] = []
    try:
        for fname in config.SQL_FILES:
            for stmt in _statements((config.SQL_DIR / fname).read_text(encoding="utf-8")):
                run(conn, stmt)
            done.append(fname)
    finally:
        conn.close()
    return done


def refresh(connection_name: str | None = None) -> str:
    """Rebuild only the external reconcile + gap marts (09).

    Run after n8n lands SerpApi results and SP_FI_EXTRACT grains them — this picks
    up the new FACT_EXTERNAL_EVIDENCE rows into INT_EXTERNAL_FOOTPRINT, MART_GAP_CELL,
    MART_BRAND_SOW and MART_NEXT_BEST_ACTION. Internal layers are untouched.
    Scheduled equivalent: TASK_FI_REFRESH (13) calls SP_FI_REFRESH, which wraps the same
    09 unit; build creates that task SUSPENDED (see 13_recurring.sql to resume it).
    """
    fname = "09_reconcile_marts.sql"
    conn = get_connection(connection_name)
    try:
        for stmt in _statements((config.SQL_DIR / fname).read_text(encoding="utf-8")):
            run(conn, stmt)
    finally:
        conn.close()
    return fname


VERIFY_QUERIES = {
    "brands": f"SELECT COUNT(*) FROM {config.CORE}.DIM_BRAND",
    "countries": f"SELECT COUNT(*) FROM {config.CORE}.DIM_COUNTRY",
    "grid_cells": f"SELECT COUNT(*) FROM {config.CORE}.BRAND_COUNTRY_GRID",
    "served_cells": f"SELECT COUNT(*) FROM {config.CORE}.INT_INTERNAL_FOOTPRINT WHERE served_stores>0",
    "operators": f"SELECT COUNT(*) FROM {config.CORE}.OPERATOR_MAP",
    "cross_brand_operators": f"SELECT COUNT(*) FROM {config.CORE}.OPERATOR_PORTFOLIO WHERE is_cross_brand_operator",
    "nba_rows": f"SELECT COUNT(*) FROM {config.PRES}.MART_NEXT_BEST_ACTION",
    "jobs_approved": f"SELECT COUNT(*) FROM {config.JOBS_TABLE} WHERE status='APPROVED'",
    "external_cells": f"SELECT COUNT(*) FROM {config.CORE}.INT_EXTERNAL_FOOTPRINT",
}


def verify(connection_name: str | None = None) -> dict[str, int]:
    conn = get_connection(connection_name)
    out: dict[str, int] = {}
    try:
        for key, q in VERIFY_QUERIES.items():
            out[key] = run(conn, q)[0][0]
    finally:
        conn.close()
    return out
