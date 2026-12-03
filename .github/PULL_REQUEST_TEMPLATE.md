## Summary

<!-- What does this change do, and why? One or two sentences. -->

## Changes

<!-- The notable changes, grouped by area (transform / snowflake / apps / agent / config). -->
-

## How it was tested

- [ ] `make check` passes locally (ruff, compile, sqlfluff, `dbt parse`, pytest)
- [ ] For transformation changes: `dbt build --target dev` is green and the
      `V_BUILD_INVARIANTS` gate passes
- [ ] For mart logic changes: `data_diff` vs the previous marts reviewed (expected
      differences explained below)

## Deployment notes

<!-- Does this need a native apply (functions/research), an app redeploy, or an
     agent/semantic-view redeploy? Any new config keys or secrets? -->
-

## Data-impact / correctness

<!-- Does the headline gap number change? Which marts move, and is it expected?
     Link the data_diff or invariant output if relevant. -->
-
