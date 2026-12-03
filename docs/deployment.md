# Deployment

Everything is config-driven: set `config/environments/<env>.yaml` (and a matching
`connections.toml` entry) and every step below targets that workspace. Nothing
runs until you run it.

## Prerequisites

- A Snowflake account and a named connection in `~/.snowflake/connections.toml`
  (copy `connections.toml.example`). The name must match `snowflake.connection`
  in your env file.
- The CCL source data readable at `FOOTPRINT_SOURCE_DB` (default
  `PROD_PRESENTATION`): `DATAMART.DIM_CCL_CUSTOMER`,
  `CURATED.CURATED_CCL_REVENUE`, `CURATED.CURATED_SALESFORCE_ACCOUNT`.
- `pip install -e ".[dev]"` and `eval "$(footprint env export --env <env>)"`.

## First-time build (ordered)

The dbt models call native UDFs and read the research/feedback tables as sources,
so the first build of a fresh workspace follows this order:

```bash
# 1. Setup: databases, schema, warehouse, Streamlit stage.
footprint apply --layer setup --env dev

# 2. UDFs the dbt models call (brand resolution, source tiering, ...).
footprint apply --layer functions --env dev

# 3. The research blackboard + feedback tables (created empty) + the Cortex
#    planner/verifier procedures.
footprint apply --layer research --env dev

# 4. Build raw -> gold and run the governance tests.
cd transform
cp profiles.example.yml profiles.yml        # or keep your own ~/.dbt/profiles.yml
dbt seed --profiles-dir .                    # reference dims (brands, countries, aliases, gold)
dbt build --profiles-dir .                   # staging -> intermediate -> marts -> views + tests
cd ..

# 5. Quick confidence check.
footprint verify --env dev
```

`dbt build` runs the schema tests plus the singular tests — the cross-mart gap
reconciliation, the cell-grain uniqueness, and the whole `V_BUILD_INVARIANTS`
gate. A green build means the marts are internally consistent.

> Note on `dbt` auth: dbt authenticates in its own right (not via
> connections.toml). Set `SNOWFLAKE_ACCOUNT` / `SNOWFLAKE_USER` and one auth
> method for the profile — see `transform/profiles.example.yml`.

## Deploy the apps

```bash
footprint deploy apps --env dev
```

This writes each app's `app_config.json` from your environment, then runs
`snow streamlit deploy` into `FOOTPRINT_PRES_DB.FOOTPRINT_SCHEMA`. The apps then
read their gold marts from there. Run them locally instead with
`streamlit run apps/footprint_intel/app.py`.

## Deploy the semantic view + Cortex agent

```bash
footprint deploy agent --env dev
```

This validates and creates the semantic view from
`snowflake/40_semantic/SV_FOOTPRINT_ENTERPRISE.sv.yaml`
(`SYSTEM$CREATE_SEMANTIC_VIEW_FROM_YAML`), then deploys the agent from
`AGENT_FOOTPRINT_ENTERPRISE.agent.yaml` (`cortex agent-studio agent-deploy`). See
`snowflake/40_semantic/README.md` for the manual equivalents and a smoke test.

## CI/CD (GitHub Actions)

Two workflows under `.github/workflows/`:

- `ci.yml` — the offline gate (lint, `dbt parse`, tests). No Snowflake, no secrets; runs on every PR.
- `deploy.yml` — the connected deploy, manual (`workflow_dispatch`). Defaults to the
  `dsworkspace` environment (`DS_WORKSPACE.FOOTPRINT_AAB`) and `build`; also does
  `deploy-apps`. It authenticates as a **key-pair** service user, so set these on a
  `dsworkspace` GitHub Environment (Settings → Secrets and variables → Actions):

  | Secret | Value |
  | --- | --- |
  | `SNOWFLAKE_ACCOUNT` | account identifier (e.g. `EHJCFME-DS90480`) |
  | `SNOWFLAKE_USER` | CI service user (e.g. `SVC_GITHUB_ACTIONS`) |
  | `SNOWFLAKE_PRIVATE_KEY` | the service user's PEM private key |

  dbt runs with `--target prod` (the key-pair profile target). The `deploy-agent` step
  shells out to the Cortex Code CLI (`cortex agent-studio`), which isn't on a vanilla
  runner — run `footprint deploy agent` locally or on a self-hosted runner that has it.

  Create the service user once (needs `USERADMIN`):

  ```sql
  CREATE USER SVC_GITHUB_ACTIONS TYPE = SERVICE
    DEFAULT_ROLE = DATA_SCIENTIST
    RSA_PUBLIC_KEY = '<public key body>'
    COMMENT = 'GitHub Actions CI deploy (key-pair)';
  GRANT ROLE DATA_SCIENTIST TO USER SVC_GITHUB_ACTIONS;
  ```

## Scheduled refresh (optional, native)

Refresh = `dbt build`. To run it inside Snowflake on a schedule, register the dbt
project as an object once, then resume the task:

```sql
-- One-time: stage the transform/ project, then register it.
CREATE DBT PROJECT FOOTPRINT_CORE_DB.FOOTPRINT_SCHEMA.FOOTPRINT_DBT
  FROM '@FOOTPRINT_CORE_DB.FOOTPRINT_SCHEMA.STG_STREAMLIT/dbt/';

-- The task is created SUSPENDED by `footprint apply --layer orchestration`.
ALTER TASK FOOTPRINT_CORE_DB.FOOTPRINT_SCHEMA.TASK_FOOTPRINT_REFRESH RESUME;
```

Or orchestrate externally with the scheduled branch of
`.github/workflows/deploy.yml`.

## Grants (optional)

If a separate role consumes the gold layer, set `snowflake.role` in your env file
and run `footprint apply --layer setup` — it includes `snowflake/00_setup/02_grants.sql`.
With no role set, that file is skipped (single-owner deploy).

## Verifying a migration against the legacy marts

When migrating from the legacy build, prove equivalence with `data_diff` between
the dbt-built marts and the previously validated marts (expect zero differences
on the internal columns; external columns depend on evidence present at build
time):

```
data_diff "snowflake://<conn>/PRES_DB/SCHEMA" MART_GAP_CELL \
          "snowflake://<conn>/LEGACY_PRES_DB/SCHEMA" MART_GAP_CELL -k brand -k country -c %
```
