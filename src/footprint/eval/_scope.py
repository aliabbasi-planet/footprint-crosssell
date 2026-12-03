"""Resolved scope for the eval harness.

Rebuilds the handful of constants the harness needs -- the fully-qualified table
locations and the brand/country universe -- from the active environment and the
committed seeds, so the harness carries no hard-coded schema or brand list.
"""
from __future__ import annotations

import csv

from .. import config as _config

_C = _config.load()

CORE = f"{_C.core_db}.{_C.schema}"
PRES = f"{_C.pres_db}.{_C.schema}"
# Legacy benchmark table; absent in the enterprise build, so benchmark scoring
# degrades gracefully (the harness treats a missing table as "unavailable").
BENCHMARK = f"{_C.pres_db}.{_C.schema}.BENCHMARK_OPT15"
CORTEX_MODEL = _C.cortex_model

_SEEDS = _config.REPO_ROOT / "transform" / "seeds"


def _load_brands() -> dict[str, str]:
    path = _SEEDS / "seed_brand_vertical.csv"
    out: dict[str, str] = {}
    if path.exists():
        with path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                out[row["brand"]] = row["vertical"]
    return out


def _load_countries() -> list[str]:
    path = _SEEDS / "dim_country.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [row["country"] for row in csv.DictReader(fh)]


BRANDS = _load_brands()
COUNTRIES = _load_countries()
