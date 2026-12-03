"""Environment configuration: one YAML file -> the variables every layer reads.

`config/environments/<env>.yaml` is the single source of truth for where the
project runs. This module loads it, applies safe defaults, and exposes the
values both as a typed object and as the environment-variable contract that dbt,
the native SQL templating, the apps, and the agent all consume.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_DIR = REPO_ROOT / "config" / "environments"

# Reference defaults -- also the values baked into the *.example files, so the
# project is usable before anyone writes their own environment file.
_DEFAULTS = {
    "connection": "FOOTPRINT_DEV",
    "warehouse": "DATA_SCIENCE",
    "role": "",
    "core_db": "DEV_CORE_AAB",
    "pres_db": "DEV_PRESENTATION_AAB",
    "schema": "FOOTPRINT_ENTERPRISE",
    "stage": "STG_STREAMLIT",
    "cortex_db": "DEV_PRESENTATION_AAB",
    "cortex_schema": "FOOTPRINT_ENTERPRISE",
    "cortex_model": "claude-sonnet-4-5",
    "source_db": "PROD_PRESENTATION",
}


@dataclass(frozen=True)
class Config:
    """Resolved destinations for one environment."""

    environment: str
    connection: str
    warehouse: str
    role: str
    core_db: str
    pres_db: str
    schema: str
    stage: str
    cortex_db: str
    cortex_schema: str
    cortex_model: str
    source_db: str

    def env_vars(self) -> dict[str, str]:
        """The environment-variable contract read by dbt, the SQL templating, and the apps."""
        return {
            "SNOWFLAKE_CONNECTION_NAME": self.connection,
            "FOOTPRINT_WAREHOUSE": self.warehouse,
            "FOOTPRINT_ROLE": self.role,
            "FOOTPRINT_CORE_DB": self.core_db,
            "FOOTPRINT_PRES_DB": self.pres_db,
            "FOOTPRINT_SCHEMA": self.schema,
            "FOOTPRINT_STAGE": self.stage,
            "FOOTPRINT_CORTEX_DB": self.cortex_db,
            "FOOTPRINT_CORTEX_SCHEMA": self.cortex_schema,
            "FOOTPRINT_CORTEX_MODEL": self.cortex_model,
            "FOOTPRINT_SOURCE_DB": self.source_db,
        }


def load(env: str = "dev") -> Config:
    """Load config/environments/<env>.yaml, falling back to <env>.example.yaml, then defaults."""
    values = dict(_DEFAULTS)

    path = ENV_DIR / f"{env}.yaml"
    if not path.exists():
        path = ENV_DIR / f"{env}.example.yaml"
    if path.exists():
        import yaml  # imported lazily so `--help` works without PyYAML installed

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        sf = raw.get("snowflake", {})
        dbs = raw.get("databases", {})
        cortex = raw.get("cortex", {})
        _set(values, "connection", sf.get("connection"))
        _set(values, "warehouse", sf.get("warehouse"))
        _set(values, "role", sf.get("role"))
        _set(values, "core_db", dbs.get("core"))
        _set(values, "pres_db", dbs.get("presentation"))
        _set(values, "schema", raw.get("schema"))
        _set(values, "stage", (raw.get("streamlit") or {}).get("stage"))
        _set(values, "cortex_db", cortex.get("database"))
        _set(values, "cortex_schema", cortex.get("schema"))
        _set(values, "cortex_model", cortex.get("model"))
        _set(values, "source_db", (raw.get("sources") or {}).get("database"))

    return Config(environment=env, **values)


def _set(values: dict, key: str, candidate) -> None:
    """Overwrite a default only with a non-empty value (so blanks keep the default)."""
    if candidate not in (None, ""):
        values[key] = str(candidate)


def export_lines(cfg: Config) -> list[str]:
    """Shell `export KEY=VALUE` lines for `footprint env export`."""
    return [f'export {k}="{v}"' for k, v in cfg.env_vars().items()]


def apply_to_environ(cfg: Config) -> None:
    """Set the resolved variables on the current process (used before apply/deploy)."""
    for key, value in cfg.env_vars().items():
        os.environ[key] = value
