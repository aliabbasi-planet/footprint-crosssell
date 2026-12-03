# transform/ — dbt transformation project

dbt owns the transformation DAG from raw sources to the gold marts. It does
**not** own the UDFs, the n8n research blackboard, or the Cortex agent — those
are native Snowflake objects under [`../snowflake`](../snowflake), created before
`dbt run`.

## Layers

| Layer          | Path                     | Materialization | Database        |
| -------------- | ------------------------ | --------------- | --------------- |
| staging        | `models/staging`         | view            | core            |
| intermediate   | `models/intermediate`    | table           | core            |
| marts          | `models/marts`           | table           | presentation    |
| presentation   | `models/presentation`    | view            | presentation    |
| seeds          | `seeds`                  | table           | core            |

Databases, schema, and warehouse all come from environment variables (see the
repo-root `.env.example`), so one project builds into any workspace. The marts
override the database to the presentation one via `dbt_project.yml`.

## Build order (important)

dbt models call native UDFs (e.g. `FP_SOURCE_TIER`) and read reference seeds, so
there is a required ordering the first time you build a workspace:

```
1. dbt seed                     # load reference dims (UDFs depend on dim_operator_alias)
2. footprint apply --layer functions   # create the native UDFs
3. footprint apply --layer research    # create the (empty) blackboard + research procs
4. dbt run                      # build staging -> intermediate -> marts -> views
5. dbt test                     # run schema tests + the build-invariants gate
```

`make dbt-build` runs steps 4-5 together once 1-3 exist. The research blackboard
tables are created empty, so the project parses and builds cleanly before any
research has run — the marts simply show PENDING_EXTERNAL until evidence lands.

## Offline checks

`dbt parse` runs with no warehouse connection (the Jinja templater stubs
`ref`/`source`). `make dbt-parse` is part of the CI gate.

## Tests

- Generic tests (not_null / unique / accepted_values / relationships) live in the
  `_*.yml` files next to the models.
- Singular tests in `tests/` encode the cross-mart guarantees: the gap value
  reconciles between marts, the cell grain stays unique, and the whole
  `V_BUILD_INVARIANTS` self-check passes.
