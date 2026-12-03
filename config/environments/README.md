# Environment configuration

This folder holds one file per deployment target. Each file describes **where**
the pipeline runs — databases, schema, warehouse, and where the Cortex agent
lives — for one Snowflake workspace. Credentials are *not* here; they live in a
Snowflake named connection (see `connections.toml.example` at the repo root).

## How it fits together

```
config/environments/dev.yaml      # you create this (git-ignored)
          |
          v
  footprint env export --env dev   # turns YAML into shell env vars
          |
          +--> dbt            (profiles.example.yml reads env_var(...))
          +--> native SQL     (snowflake/ scripts: ${FOOTPRINT_CORE_DB} etc.)
          +--> Streamlit apps (read FOOTPRINT_PRES_DB / FOOTPRINT_SCHEMA)
          +--> Cortex agent   (deployed to FOOTPRINT_CORTEX_DB.SCHEMA)
```

There is exactly one source of truth per environment. Change a database name in
the YAML and every layer follows, because they all read the same handful of
environment variables.

## Getting started

```bash
# 1. Create your own dev config from the example and edit the destinations.
cp dev.example.yaml dev.yaml

# 2. Point SNOWFLAKE_CONNECTION_NAME at a connection in your connections.toml.
#    (Edit dev.yaml -> snowflake.connection.)

# 3. Load it into your shell (bash/zsh):
eval "$(footprint env export --env dev)"
#    PowerShell:
footprint env export --env dev | Out-String | Invoke-Expression
```

## Files

| File               | Committed? | Purpose                                      |
| ------------------ | ---------- | -------------------------------------------- |
| `dev.example.yaml` | yes        | Template with safe placeholder destinations. |
| `dev.yaml`         | no         | Your real dev workspace (copy of the above). |
| `prod.yaml`        | no         | Your production workspace (same shape).      |

Only `*.example.yaml` is committed; your resolved `dev.yaml` / `prod.yaml` are
git-ignored so one checkout can target several workspaces without leaking them.
