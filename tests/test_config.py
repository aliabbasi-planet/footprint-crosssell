"""Config loader + the environment-variable contract."""
from __future__ import annotations

from footprint import config


def test_defaults_resolve_without_an_env_file():
    cfg = config.load("does_not_exist")
    assert cfg.core_db and cfg.pres_db and cfg.schema
    # Core and presentation are distinct databases in the reference layout.
    assert cfg.core_db != cfg.pres_db


def test_example_env_loads():
    cfg = config.load("dev")  # falls back to dev.example.yaml
    assert cfg.schema == "FOOTPRINT_ENTERPRISE"
    assert cfg.connection


def test_env_var_contract_is_complete():
    cfg = config.load("dev")
    keys = set(cfg.env_vars())
    assert keys == {
        "SNOWFLAKE_CONNECTION_NAME", "FOOTPRINT_WAREHOUSE", "FOOTPRINT_ROLE",
        "FOOTPRINT_CORE_DB", "FOOTPRINT_PRES_DB", "FOOTPRINT_SCHEMA", "FOOTPRINT_STAGE",
        "FOOTPRINT_CORTEX_DB", "FOOTPRINT_CORTEX_SCHEMA", "FOOTPRINT_CORTEX_MODEL",
        "FOOTPRINT_SOURCE_DB",
    }
    # No value is left as a raw ${placeholder}.
    assert not any(v.startswith("${") for v in cfg.env_vars().values())


def test_export_lines_are_shell_exports():
    lines = config.export_lines(config.load("dev"))
    assert all(line.startswith("export ") and "=" in line for line in lines)
