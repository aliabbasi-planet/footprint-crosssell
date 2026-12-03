"""Where the app reads its data from.

The two medallion databases and the shared schema are resolved in this order,
so the same code runs anywhere:

  1. Environment variables (FOOTPRINT_CORE_DB / FOOTPRINT_PRES_DB /
     FOOTPRINT_SCHEMA) -- how a local run gets them, via `footprint env export`.
  2. app_config.json next to the app -- how a Streamlit-in-Snowflake deploy gets
     them; `footprint deploy apps` writes this file from your chosen environment
     before upload, because env vars aren't available inside Snowflake.
  3. The reference defaults below -- so the app still imports and runs with no
     configuration at all.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_DEFAULTS = {
    "core_db": "DEV_CORE_AAB",
    "pres_db": "DEV_PRESENTATION_AAB",
    "schema": "FOOTPRINT_ENTERPRISE",
}


def _resolve() -> dict[str, str]:
    cfg = dict(_DEFAULTS)

    # app_config.json (written at deploy time; present when hosted in Snowflake).
    config_file = Path(__file__).resolve().parent.parent / "app_config.json"
    if config_file.exists():
        try:
            loaded = json.loads(config_file.read_text(encoding="utf-8"))
            cfg.update({k: v for k, v in loaded.items() if v})
        except (ValueError, OSError):
            pass  # a malformed file falls back to defaults rather than crashing the app

    # Environment wins (a local run that has exported its config).
    cfg["core_db"] = os.environ.get("FOOTPRINT_CORE_DB", cfg["core_db"])
    cfg["pres_db"] = os.environ.get("FOOTPRINT_PRES_DB", cfg["pres_db"])
    cfg["schema"] = os.environ.get("FOOTPRINT_SCHEMA", cfg["schema"])
    return cfg


_C = _resolve()

CORE_DB: str = _C["core_db"]
PRES_DB: str = _C["pres_db"]
SCHEMA: str = _C["schema"]

# Fully-qualified schema prefixes the app interpolates into its SQL.
CORE = f"{CORE_DB}.{SCHEMA}"   # bronze/silver: internal + external footprint, evidence, feedback
PRES = f"{PRES_DB}.{SCHEMA}"   # gold: marts and views the app charts

# Legacy head-to-head benchmark. Intentionally absent in the enterprise build;
# the app's benchmark panel degrades gracefully when the table does not exist.
OPT15 = f"{PRES}.BENCHMARK_OPT15"
