# The research loop (n8n)

The external "operates" side of the footprint is filled by a research loop in
which Snowflake plans and verifies and n8n does the web lookups in between. The
loop is deliberately split so the AI calls (planning queries, grading evidence)
run natively in Snowflake Cortex, and only the actual web search runs outside.

```
SP_FI_PLAN / SP_OP_PLAN   enqueue APPROVED jobs (a value-of-information gate picks
   (Snowflake Cortex)     the cells worth researching and authors one localized,
                          official-source-biased query per cell)
          |
          v
n8n workflow              read APPROVED jobs -> SerpApi -> land answers + citations
                          into LANDING_* (idempotent), then fire the verifier
          |
          v
SP_FI_EXTRACT /           grain the landed answers into citation-gated facts in
SP_OP_EXTRACT (Cortex)    FACT_*_EVIDENCE (verify-or-abstain, source_url mandatory)
          |
          v
dbt build                 rebuild the marts from the new evidence
```

Weak evidence (abstained / conflicting / single-source) is re-queried up to a
bounded number of attempts with an escalated, official-source-biased query; a
cell that stays weak is marked EXHAUSTED and left as-is. The prioritised worklist
(`V_EXTERNAL_NEEDS_REVIEW`) tells the loop which cells matter most.

The workflows, their builders, and the credential setup live in
[`../pipelines/n8n`](../pipelines/n8n/README.md). The blackboard tables they read
and write are created by `snowflake/20_research`; see
[data_contracts.md](data_contracts.md) for their grains.
