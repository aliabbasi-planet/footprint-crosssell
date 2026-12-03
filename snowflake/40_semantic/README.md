# snowflake/40_semantic/ — semantic view + Cortex agent (as code)

Two code-authored Cortex objects that let anyone query the footprint study in
natural language, deployable into **your own** workspace from config:

| File                               | Object                      | Purpose                                            |
| ---------------------------------- | --------------------------- | -------------------------------------------------- |
| `SV_FOOTPRINT_ENTERPRISE.sv.yaml`  | Semantic view               | Business layer over the gold marts for Cortex Analyst. |
| `AGENT_FOOTPRINT_ENTERPRISE.agent.yaml` | Cortex agent           | A single-tool analyst agent that queries the view. |
| `cortex-project.yaml`              | Deploy manifest             | Lists both objects and their config-driven FQNs.   |

The `${...}` tokens are substituted from your environment at deploy time (same
templating as the rest of `snowflake/`). The view and agent land in
`FOOTPRINT_CORTEX_DB.FOOTPRINT_CORTEX_SCHEMA` (defaults to the gold schema).

## Prerequisites

The gold marts must already be built (`dbt build`) — the semantic view reads
`MART_BRAND_SOW`, `MART_GAP_CELL`, `MART_NEXT_BEST_ACTION`, and
`MART_OPERATOR_INTEL`.

## Deploy

`footprint deploy agent --env <env>` runs the steps below after substituting the
placeholders. To do it by hand:

**1. Validate + create the semantic view.** Render the YAML (replace `${...}`),
then validate and create it:

```sql
-- Validate (parse only; returns errors if the YAML is malformed):
SELECT SYSTEM$WRITE_SEMANTIC_MODEL_YAML('<rendered yaml>', TRUE);

-- Create (or replace) the semantic view from the rendered YAML:
CALL SYSTEM$CREATE_SEMANTIC_VIEW_FROM_YAML(
  'FOOTPRINT_CORTEX_DB.FOOTPRINT_CORTEX_SCHEMA',   -- target schema
  '<rendered yaml>'
);
```

Or, with the Snowflake CLI (handles rendering + tracking):

```bash
cortex agent-studio sv-deploy \
  --file-path SV_FOOTPRINT_ENTERPRISE.sv.yaml \
  --fqn "$FOOTPRINT_CORTEX_DB.$FOOTPRINT_CORTEX_SCHEMA.SV_FOOTPRINT_ENTERPRISE"
```

**2. Create the agent** (its Analyst tool references the view from step 1):

```bash
cortex agent-studio agent-deploy \
  --file-path AGENT_FOOTPRINT_ENTERPRISE.agent.yaml \
  --fqn "$FOOTPRINT_CORTEX_DB.$FOOTPRINT_CORTEX_SCHEMA.AGENT_FOOTPRINT_ENTERPRISE"
```

**3. Grant access** so the right role (and Snowflake Intelligence / CoWork) can use it:

```sql
GRANT USAGE ON AGENT FOOTPRINT_CORTEX_DB.FOOTPRINT_CORTEX_SCHEMA.AGENT_FOOTPRINT_ENTERPRISE
  TO ROLE <your_consumer_role>;
```

## Point it at a different workspace

Change nothing in these files — set `cortex.database` / `cortex.schema` /
`cortex.model` in `config/environments/<env>.yaml` (or the `FOOTPRINT_CORTEX_*`
env vars) and redeploy. The semantic view's `base_table` database/schema and the
agent's `semantic_view` FQN both follow from those values.

## Smoke test

```bash
cortex agents run "$FOOTPRINT_CORTEX_DB.$FOOTPRINT_CORTEX_SCHEMA.AGENT_FOOTPRINT_ENTERPRISE" \
  "What is the total illustrative cross-sell gap value?"
```
