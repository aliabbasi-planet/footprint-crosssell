"""Deploy the Streamlit apps and the Cortex semantic view + agent.

These wrap the Snowflake CLI (`snow`, `cortex agent-studio`) and the native
SYSTEM$ procedures with the resolved config, so a cloner runs one command per
target instead of hand-editing manifests. Nothing here runs until you call it;
pass ``dry_run=True`` to see the planned actions without touching Snowflake.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from . import config as _config
from . import sql as _sql
from .io import get_connection, run

APPS_DIR = _config.REPO_ROOT / "apps"
SEMANTIC_DIR = _config.REPO_ROOT / "snowflake" / "40_semantic"
APPS = ["footprint_intel", "footprint_command"]


def write_app_config(app: str, cfg: _config.Config) -> Path:
    """Write app_config.json next to an app so the hosted build reads the right databases."""
    path = APPS_DIR / app / "app_config.json"
    path.write_text(
        json.dumps({"core_db": cfg.core_db, "pres_db": cfg.pres_db, "schema": cfg.schema}, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def deploy_apps(cfg: _config.Config, *, dry_run: bool = False) -> list[str]:
    """Write each app's config, then `snow streamlit deploy` into the gold schema."""
    actions: list[str] = []
    for app in APPS:
        write_app_config(app, cfg)
        cmd = [
            "snow", "streamlit", "deploy", "--replace",
            "--database", cfg.pres_db, "--schema", cfg.schema,
        ]
        if cfg.role:
            cmd += ["--role", cfg.role]
        if cfg.connection:
            cmd += ["--connection", cfg.connection]
        actions.append(f"{app}: {' '.join(cmd)}")
        if not dry_run:
            subprocess.run(cmd, cwd=APPS_DIR / app, check=True)
    return actions


def deploy_agent(cfg: _config.Config, *, dry_run: bool = False) -> list[str]:
    """Create the semantic view from YAML, then deploy the agent that queries it."""
    variables = cfg.env_vars()
    actions: list[str] = []

    def _render(name: str) -> str:
        return _sql.render((SEMANTIC_DIR / name).read_text(encoding="utf-8"), variables)

    sv_yaml = _render("SV_FOOTPRINT_ENTERPRISE.sv.yaml")
    agent_yaml = _render("AGENT_FOOTPRINT_ENTERPRISE.agent.yaml")
    schema = cfg.cortex_schema
    sv_fqn = f"{cfg.cortex_db}.{schema}.SV_FOOTPRINT_ENTERPRISE"
    agent_fqn = f"{cfg.cortex_db}.{schema}.AGENT_FOOTPRINT_ENTERPRISE"

    actions.append(f"create semantic view {sv_fqn} via SYSTEM$CREATE_SEMANTIC_VIEW_FROM_YAML")
    actions.append(f"deploy agent {agent_fqn} via cortex agent-studio agent-deploy")
    if dry_run:
        return actions

    # 1) Semantic view: validate then create from the rendered YAML.
    conn = get_connection(cfg.connection)
    try:
        run(conn, f"SELECT SYSTEM$WRITE_SEMANTIC_MODEL_YAML($${sv_yaml}$$, TRUE)")
        run(conn, f"CALL SYSTEM$CREATE_SEMANTIC_VIEW_FROM_YAML('{cfg.cortex_db}.{schema}', $${sv_yaml}$$)")
    finally:
        conn.close()

    # 2) Agent: hand the rendered spec to the agent-studio CLI.
    with tempfile.NamedTemporaryFile("w", suffix=".agent.yaml", delete=False, encoding="utf-8") as fh:
        fh.write(agent_yaml)
        spec_path = fh.name
    cmd = ["cortex", "agent-studio", "agent-deploy", "--file-path", spec_path, "--fqn", agent_fqn]
    if cfg.connection:
        cmd += ["--connection", cfg.connection]
    subprocess.run(cmd, check=True)
    return actions
