"""Row-count sanity checks on the built marts.

A quick post-build confidence check: the grid is the expected size, the marts
are populated, and the structural invariants pass. Not a substitute for
`dbt test` (which runs the full governance gate) -- just a fast smoke check.
"""
from __future__ import annotations

from . import config as _config
from .io import get_connection, run


def run_checks(cfg: _config.Config) -> dict[str, object]:
    core = f"{cfg.core_db}.{cfg.schema}"
    pres = f"{cfg.pres_db}.{cfg.schema}"
    queries = {
        "brands": f"SELECT COUNT(*) FROM {core}.DIM_BRAND",
        "countries": f"SELECT COUNT(*) FROM {core}.DIM_COUNTRY",
        "grid_cells": f"SELECT COUNT(*) FROM {core}.BRAND_COUNTRY_GRID",
        "internal_served_cells": f"SELECT COUNT(*) FROM {core}.INT_INTERNAL_FOOTPRINT WHERE served_stores > 0",
        "operators": f"SELECT COUNT(*) FROM {core}.OPERATOR_MAP",
        "gap_cells": f"SELECT COUNT(*) FROM {pres}.MART_GAP_CELL",
        "nba_rows": f"SELECT COUNT(*) FROM {pres}.MART_NEXT_BEST_ACTION",
        "invariant_failures": f"SELECT COUNT(*) FROM {pres}.V_BUILD_INVARIANTS WHERE result = 'FAIL'",
    }
    conn = get_connection(cfg.connection)
    out: dict[str, object] = {}
    try:
        for key, sql in queries.items():
            try:
                out[key] = run(conn, sql)[0][0]
            except Exception as exc:  # noqa: BLE001 - report, don't abort the whole check
                out[key] = f"ERROR: {type(exc).__name__}: {exc}"
    finally:
        conn.close()
    return out
