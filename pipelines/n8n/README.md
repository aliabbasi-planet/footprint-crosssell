# pipelines/n8n/ — external research loop

n8n is the researcher in the research loop. Snowflake plans and verifies; n8n
does the actual web lookups in between:

```
SP_FI_PLAN / SP_OP_PLAN   (Snowflake)  enqueue APPROVED jobs in RESEARCH_*_JOBS
          |
          v
n8n workflow              read APPROVED jobs -> SerpApi -> land answers+citations
          |                                              into LANDING_*  (idempotent MERGE)
          v
SP_FI_EXTRACT / SP_OP_EXTRACT (Snowflake, fired by n8n)  grain -> FACT_*_EVIDENCE
          |
          v
dbt build                 (CI / schedule)  refresh the marts from the new evidence
```

Everything n8n reads or writes is a table created by `snowflake/20_research`, so
the workflow only needs a Snowflake credential and a SerpApi credential — no
bespoke schema.

## Files

| File                             | What it is                                                        |
| -------------------------------- | ----------------------------------------------------------------- |
| `build_fi_research_workflow.py`  | Generates the footprint-count workflow JSON.                      |
| `build_op_research_workflow.py`  | Generates the operator-discovery workflow JSON.                   |
| `fi_research_discovery.json`     | A generated footprint workflow (reference, targets the defaults). |
| `operator_discovery.json`        | A generated operator workflow (reference).                        |

## Generate a workflow for your workspace

The builders read `FOOTPRINT_CORE_DB` / `FOOTPRINT_SCHEMA` so the SQL inside the
generated workflow targets your schema:

```bash
eval "$(footprint env export --env dev)"
python pipelines/n8n/build_fi_research_workflow.py  > fi_research_discovery.json
python pipelines/n8n/build_op_research_workflow.py  > operator_discovery.json
```

Then import the JSON into n8n (Workflows -> Import from File).

## Credentials (set in n8n, never in this repo)

The workflows reference two n8n credentials by name — create them in n8n and map
them when you import:

- **Snowflake** (`snowflakeApi`): a least-privilege service role that can read
  `RESEARCH_*_JOBS`, write the `LANDING_*` tables, and call `SP_*_EXTRACT`.
- **SerpApi** (query-auth / predefined): your SerpApi key for the web lookups.

See `.env.example` for the variable names if you drive n8n from environment
variables rather than the credential store.
