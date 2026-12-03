-- ===========================================================================
-- Scheduled refresh (created SUSPENDED).
--
-- In this architecture a "refresh" is `dbt build`: dbt owns the marts, so there
-- is no hand-written rebuild procedure to call. There are two equivalent ways to
-- run it on a schedule -- pick ONE:
--
--   * Native (this file): a Snowflake task that runs EXECUTE DBT PROJECT against
--     a dbt project object created from transform/. Best when you want the
--     schedule to live in Snowflake with no external runner.
--   * External: the GitHub Actions deploy workflow (.github/workflows/deploy.yml)
--     runs `dbt build` on a schedule or on demand. Best when CI already deploys.
--
-- Everything here is created SUSPENDED and is inert until you create the dbt
-- project object and run ALTER TASK ... RESUME. Research (SP_FI_PLAN / SP_OP_PLAN
-- and their verifiers) is driven by n8n, not by this task.
-- ===========================================================================

-- Prerequisite (run once, after the transform/ project is uploaded to a stage or
-- connected in a Snowflake workspace). This registers the dbt project as a
-- Snowflake object the task can execute. The FROM location depends on where you
-- stage the project, so it is left as a template to fill in:
--
--   CREATE DBT PROJECT ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FOOTPRINT_DBT
--     FROM '@${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.${FOOTPRINT_STAGE}/dbt/';
--
-- See docs/deployment.md for the upload step.

-- The scheduled build. CREATE OR ALTER leaves an existing schedule untouched on
-- redeploy; a new task is SUSPENDED until you explicitly resume it. A user-managed
-- warehouse is required (serverless tasks cannot run EXECUTE DBT PROJECT).
CREATE OR ALTER TASK ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.TASK_FOOTPRINT_REFRESH
  WAREHOUSE = ${FOOTPRINT_WAREHOUSE}
  SCHEDULE  = 'USING CRON 0 6 * * * UTC'   -- daily 06:00 UTC; adjust to your SLA
  COMMENT   = 'Rebuild the footprint marts by running the dbt project (build). Created suspended.'
AS
  EXECUTE DBT PROJECT ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FOOTPRINT_DBT
    args = 'build --target dev';

-- When you are ready to let it run:
--   ALTER TASK ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.TASK_FOOTPRINT_REFRESH RESUME;
