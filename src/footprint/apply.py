"""Apply the native SQL layers under ``snowflake/`` to a workspace.

Each layer is a folder of templated ``.sql`` files. ``apply_layer`` renders the
``${FOOTPRINT_*}`` placeholders from the resolved config, splits each file into
statements, and runs them in file order. Pass ``dry_run=True`` to render and
split without connecting to Snowflake (used by the offline checks).
"""
from __future__ import annotations

from pathlib import Path

from . import config as _config
from . import sql as _sql
from .io import get_connection, run

SNOWFLAKE_DIR = _config.REPO_ROOT / "snowflake"

# CLI layer name -> folder. The semantic view + agent are deployed by
# `footprint deploy agent`, not here, because they are not plain SQL scripts.
LAYERS = {
    "setup": "00_setup",
    "functions": "10_functions",
    "research": "20_research",
    "orchestration": "90_orchestration",
}

# The order a full `--layer all` apply runs in.
ALL_ORDER = ["setup", "functions", "research", "orchestration"]


def layer_files(layer: str) -> list[Path]:
    return sorted((SNOWFLAKE_DIR / LAYERS[layer]).glob("*.sql"))


def apply_layer(layer: str, cfg: _config.Config, *, dry_run: bool = False) -> list[str]:
    """Render + run every statement in a layer. Returns the files applied."""
    if layer not in LAYERS:
        raise ValueError(f"unknown layer {layer!r}; choose from {sorted(LAYERS)}")
    variables = cfg.env_vars()
    conn = None if dry_run else get_connection(cfg.connection)
    applied: list[str] = []
    try:
        for path in layer_files(layer):
            # The grants file is only meaningful when a separate consumer role is set.
            if path.name == "02_grants.sql" and not cfg.role:
                continue
            rendered = _sql.render(path.read_text(encoding="utf-8"), variables)
            for stmt in _sql.split_statements(rendered):
                if not dry_run:
                    run(conn, stmt)
            applied.append(f"{LAYERS[layer]}/{path.name}")
    finally:
        if conn is not None:
            conn.close()
    return applied
