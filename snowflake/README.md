# snowflake/ — native SQL (what dbt doesn't own)

dbt owns the raw->gold transformation DAG. This directory owns everything else
that has to be native Snowflake: the UDFs the models call, the n8n research
blackboard, the Cortex research procedures, and the scheduled refresh task.

Every file uses `${FOOTPRINT_*}` placeholders instead of hard-coded database and
schema names. `footprint apply` substitutes them from your environment (see the
repo-root `.env.example` / `config/environments`), so the same scripts deploy to
any workspace.

## Layers

| Folder             | What it creates                                                       |
| ------------------ | --------------------------------------------------------------------- |
| `00_setup`         | Databases, schema, warehouse, Streamlit stage; optional role grants.  |
| `10_functions`     | Scalar UDFs: brand resolution, source tiering, agreement thresholds, operator name matching. |
| `20_research`      | The research blackboard (contract + landing + fact tables), the feedback tables, and the Cortex planner/verifier procedures. |
| `90_orchestration` | A suspended task that rebuilds the marts via `EXECUTE DBT PROJECT`.    |

## Apply order

```
footprint apply --layer setup       # 00_setup   (databases/schema/warehouse/stage)
footprint apply --layer functions   # 10_functions (UDFs the dbt models call)
footprint apply --layer research    # 20_research  (empty blackboard + procedures)
# ... then dbt seed + dbt run + dbt test (see ../transform) ...
footprint apply --layer orchestration  # 90_orchestration (suspended task; optional)
```

The UDFs must exist before `dbt run` (the models call them). The research and
feedback tables must exist before `dbt run` too (dbt reads them as sources), but
they are created empty, so the first build succeeds with zero evidence and the
marts simply report PENDING_EXTERNAL until the research lane fills them.

## What is deliberately NOT here

- The mart-building logic. In the legacy project this lived in `SP_FI_REFRESH` /
  `SP_OP_RECONCILE`; here it is dbt models, so "refresh" is `dbt build`.
- `FP_ALIAS_CANON`. It was defined in the legacy build but never called (the
  operator reconcile uses an alias join instead), so it was dropped.
- The semantic view and Cortex agent — those are authored as code under
  `../snowflake/40_semantic` (see that folder's runbook).
