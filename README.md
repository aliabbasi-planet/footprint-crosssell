# Planet Footprint Cross-Sell

Quantify the cross-sell opportunity for Planet across **191 enterprise brands x
21 Western-European markets (4,011 brand-country cells)**: where Planet already
serves a brand (measured from internal CCL data) versus where that brand actually
operates (citation-gated external evidence), and the resulting gap, penetration,
operator relationships, and next best action.

Everything is either **measured** from Planet's internal data or **externally
grounded** through a verify-or-abstain research loop. External figures are
citation-confirmed, grain-corrected, authority-tiered, and plausibility-guarded;
weak evidence is flagged, never trusted silently. Nothing is guessed.

## What's in the box

- **A reproducible raw -> gold pipeline** — dbt owns the transformation DAG; a
  clone + config + `dbt build` reproduces every mart.
- **Two Streamlit apps** — an analyst dashboard (`footprint_intel`) and a
  director command center (`footprint_command`), runnable locally and deployable
  to Streamlit-in-Snowflake.
- **A Cortex agent + semantic view** — ask the footprint study questions in
  natural language.
- **A research loop** — Snowflake Cortex plans and verifies; n8n does the web
  lookups in between.

Every destination (databases, schema, warehouse, agent location, stage) is
**config-driven**, so anyone who clones this repo and fills in one environment
file can build the whole thing — pipeline, apps, and agent — in **their own**
Snowflake workspace.

## Architecture at a glance

```
 PROD CCL  ─┐                              ┌─ apps/footprint_intel  (Streamlit)
 (served)   │   dbt: staging ─ intermediate ─ marts ─ views        ┌─ apps/footprint_command
            ├──────────────────────────────────────────────────────┤
 n8n research│  (raw -> silver -> gold, in the medallion databases)  └─ Cortex agent + semantic view
 (external) ─┘            ▲                         ▲
                          │                         │
          snowflake/ native: UDFs, research blackboard + Cortex planner/verifier
          procedures, scheduled refresh task
```

- **dbt** (`transform/`) collapses hundreds of hard-coded schema references to a
  handful of config values via `ref()` / `source()`, and owns the validated
  reconcile logic (the EUR 9.2M headline gap, the plausibility guard, warm-intro,
  the re-research worklist).
- **Native Snowflake SQL** (`snowflake/`) owns the parts dbt shouldn't: the
  scalar UDFs the models call, the n8n-fed blackboard, the Cortex research
  procedures, and the semantic view + agent.

See [docs/architecture.md](docs/architecture.md) for the full picture.

## Repository layout

```
transform/     dbt project: staging -> intermediate -> marts -> presentation views, seeds, tests
snowflake/     native SQL: 00 setup · 10 functions · 20 research · 40 semantic (SV + agent) · 90 orchestration
apps/          footprint_intel + footprint_command (Streamlit; local + Streamlit-in-Snowflake)
src/footprint/ the operator CLI: config loader, SQL apply, app/agent deploy, seed generator, eval harness
pipelines/n8n/ the external research workflows (builders + generated JSON)
config/        config/environments/<env>.yaml — the one file you edit per workspace
docs/          architecture, data contracts, deployment, reproducibility, methodology
tests/         unit + offline smoke tests (the CI gate)
```

## Quickstart

```bash
# 1. Install the operator CLI + dev tooling.
python -m pip install -e ".[dev]"

# 2. Point it at YOUR workspace: copy the example and edit the destinations.
cp config/environments/dev.example.yaml config/environments/dev.yaml
cp connections.toml.example ~/.snowflake/connections.toml      # fill in your account/creds
$EDITOR config/environments/dev.yaml

# 3. Load the resolved config into your shell (bash/zsh).
eval "$(footprint env export --env dev)"

# 4. Run the offline gate (no Snowflake needed).
make check            # ruff, compile, sqlfluff, dbt parse, pytest
```

Build into your workspace (needs a Snowflake connection):

```bash
footprint apply --layer functions --env dev    # UDFs the dbt models call
footprint apply --layer research  --env dev    # empty research blackboard + procedures
cd transform && dbt seed && dbt build           # raw -> gold, then run the tests
footprint deploy apps  --env dev                # both Streamlit apps
footprint deploy agent --env dev                # semantic view + Cortex agent
```

Full, ordered instructions (including the scheduled refresh) are in
[docs/deployment.md](docs/deployment.md); the clone-to-reproduce walkthrough is in
[docs/reproducibility.md](docs/reproducibility.md).

## Running the apps locally

```bash
pip install -r apps/footprint_intel/requirements.txt
eval "$(footprint env export --env dev)"
streamlit run apps/footprint_intel/app.py
```

The apps detect their runtime: the active Snowpark session when hosted in
Snowflake, `st.connection("snowflake")` when local. See
[apps/README.md](apps/README.md).

## Status / guardrails

- Nothing is deployed by cloning. The connected steps are explicit (`footprint
  apply` / `deploy`, `dbt build`) and read your config.
- `config/environments/*.yaml`, `connections.toml`, and `.env` are git-ignored;
  only the `*.example` variants are committed.
- Revenue and gap values are illustrative and explicitly unverified (assumed
  EUR) — see [docs/data_contracts.md](docs/data_contracts.md).
