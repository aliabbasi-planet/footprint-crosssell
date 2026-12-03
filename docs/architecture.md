# Architecture

## The decision: dbt for transforms, native SQL for the rest

The project is a **hybrid**. dbt owns the transformation DAG from raw sources to
the gold marts; native Snowflake SQL owns everything that isn't a transformation.

**Why dbt owns the transforms.** The legacy build hard-coded fully-qualified
names (`DEV_CORE_AAB.FOOTPRINT_ENTERPRISE.X`) hundreds of times across its SQL.
dbt collapses all of that to a handful of config values: models reference each
other with `ref()` and reference raw inputs with `source()`, and the databases /
schema come from the profile and `dbt_project.yml`. Point the profile at a
different workspace and the entire DAG follows, with lineage and tests for free.

**Why native SQL owns the rest.** Some objects are not transformations and don't
belong in a dbt model: the scalar UDFs the models call, the n8n-fed research
blackboard (append-only, created empty), the Cortex planner/verifier procedures,
and the Cortex agent + semantic view. These live in `snowflake/` with `${...}`
placeholders substituted from the same config.

The validated analytics logic was carried **verbatim** out of the legacy stored
procedures into dbt models — reorganized and parameterized, never re-derived — so
the numbers are inherited, not reinvented. See
[methodology.md](methodology.md#parity-with-the-legacy-build) for the parity map.

## Medallion layout

Two databases carry different access grants; one schema name is reused in both.

| Layer          | Where                              | Materialization | Built by |
| -------------- | ---------------------------------- | --------------- | -------- |
| bronze/landing | `CORE_DB.SCHEMA`                   | tables/views    | seeds + native research DDL |
| silver         | `CORE_DB.SCHEMA`                   | views + tables  | dbt staging + intermediate |
| gold           | `PRESENTATION_DB.SCHEMA`          | tables          | dbt marts |
| reporting      | `PRESENTATION_DB.SCHEMA`          | views           | dbt presentation views |

## The DAG

```
sources (native + prod)                    dbt
─────────────────────────                  ────────────────────────────────────────────
PROD CCL (customer, revenue, SF accounts)  staging:   stg_ccl_customer, stg_ccl_revenue,
seeds (brand, country, aliases, gold)                 v_ae_feedback_latest, v_operator_review_latest
blackboard (fact_external_evidence,        intermediate: dim_brand, brand_country_grid,
            fact_operator_evidence,                      int_internal_footprint, operator_map,
            landing_serp_raw)                            operator_portfolio, dim_operator_resolution,
                                                         int_external_footprint,
                                                         int_operator_candidates, int_brand_operator
                                           marts:     mart_gap_cell, mart_brand_sow, mart_brand_score,
                                                      mart_commercial_coverage, mart_next_best_action,
                                                      mart_operator_intel, mart_operator_network,
                                                      mart_operator_opportunities
                                           presentation (views): v_unified_cell, v_unified_brand,
                                                      v_cell_priority, v_external_needs_review,
                                                      v_operator_candidates, v_operator_network_canon,
                                                      v_warmintro_flow, v_target_operator,
                                                      v_target_playbook, v_brand_priority,
                                                      v_revenue_anomaly, v_build_invariants
```

The DAG is acyclic. `mart_brand_score` reads `mart_brand_sow`; `mart_brand_sow`
reads `mart_gap_cell`; `mart_gap_cell` reads the two footprint intermediates;
`mart_next_best_action` reads the SoW, score, coverage, gap, operator map, and
feedback. The operator reconcile (`int_operator_candidates` -> `int_brand_operator`
-> `mart_operator_intel`) is a parallel branch.

## Object inventory (≈ 24 dbt models + ≈ 14 native objects)

| Kind                         | Count | Where |
| ---------------------------- | ----- | ----- |
| dbt staging models           | 4     | `transform/models/staging` |
| dbt intermediate models      | 9     | `transform/models/intermediate` |
| dbt marts                    | 8     | `transform/models/marts` |
| dbt presentation views       | 12    | `transform/models/presentation` |
| dbt seeds                    | 9     | `transform/seeds` |
| native UDFs                  | 6     | `snowflake/10_functions` |
| native research procedures   | 4     | `snowflake/20_research` (SP_FI_PLAN/EXTRACT, SP_OP_PLAN/EXTRACT) |
| native blackboard/feedback tables | 10 | `snowflake/20_research` |
| semantic view + agent        | 2     | `snowflake/40_semantic` |
| scheduled refresh task       | 1     | `snowflake/90_orchestration` |

## The config contract

One environment file (`config/environments/<env>.yaml`) resolves to ten
environment variables that every layer reads:

```
SNOWFLAKE_CONNECTION_NAME  FOOTPRINT_WAREHOUSE  FOOTPRINT_ROLE
FOOTPRINT_CORE_DB  FOOTPRINT_PRES_DB  FOOTPRINT_SCHEMA  FOOTPRINT_STAGE
FOOTPRINT_CORTEX_DB  FOOTPRINT_CORTEX_SCHEMA  FOOTPRINT_CORTEX_MODEL
```

dbt reads them via `env_var()`; the native scripts via `${...}` substitution in
`footprint apply`; the apps via `app_config.json` (written at deploy) or the
environment; the agent + semantic view via the same substitution.

## Refresh model

A "refresh" is `dbt build`. New external evidence lands in the blackboard
(research loop), then `dbt build` rebuilds the marts from it. This can be run by
CI (`deploy.yml`), from a laptop, or natively in Snowflake by the suspended task
in `snowflake/90_orchestration` (which runs `EXECUTE DBT PROJECT`). There is no
hand-written mart-rebuild procedure — the marts have exactly one definition, in
dbt.
