-- ============================================================================
-- Footprint Intelligence (LIMITED) — 13: recurring refresh (TASK_FI_REFRESH)
-- A daily warehouse TASK whose body is CALL SP_FI_REFRESH() — the same 09
-- reconcile unit as `python -m footprint_intel refresh`. This file creates ONLY
-- the task: SP_FI_REFRESH lives in 09_reconcile_marts.sql (plan C-3), so the
-- scheduled and CLI refresh cannot diverge. Contract: SP_FI_REFRESH stays
-- callable with ZERO args (new params need a DEFAULT); list this file after 09.
--
-- Created SUSPENDED (plan C-11) — new tasks always start suspended and nothing
-- here resumes one, so `build` never starts a credit-spending schedule. IF NOT
-- EXISTS (not OR REPLACE) so re-running `build` never re-suspends a resumed task;
-- edits below therefore only land on a fresh task (DROP it, then re-run build).
--
-- Resuming (grants checked 2026-11-23): Snowflake checks EXECUTE TASK on the
-- task OWNER (whichever role ran `build` — DATA_SCIENTIST today), not on the role
-- issuing RESUME. DATA_SCIENTIST has no DIRECT grant but inherits it through
-- SCH_FULL_DEV_AR, so the owner can run:
--   ALTER TASK DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.TASK_FI_REFRESH RESUME;
--   EXECUTE TASK DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.TASK_FI_REFRESH;  -- one-off run
--   SELECT * FROM TABLE(DEV_CORE_AAB.INFORMATION_SCHEMA.TASK_HISTORY(
--     TASK_NAME => 'TASK_FI_REFRESH')) ORDER BY scheduled_time DESC;
-- If that inheritance goes away, grant EXECUTE TASK ON ACCOUNT to the owner, or
-- transfer ownership to a role holding it (e.g. SAFEGUARDING_ROLE) that can also
-- use DATA_SCIENCE and rebuild the 09 objects; resuming AS SAFEGUARDING_ROLE
-- while DATA_SCIENTIST owns the task does not help. Runs get no secondary roles.
--
-- Serverless is blocked: it needs EXECUTE MANAGED TASK, held only by ACCOUNTADMIN
-- and TASK_SP_OWNER_ROLE, neither reachable from DATA_SCIENTIST.
--
-- The research half (SP_FI_PLAN -> n8n/SerpApi -> SP_FI_EXTRACT) needs outbound
-- HTTP and no External Access Integration exists, so it cannot be a Snowflake
-- task. n8n alternative: in src/footprint_intel/n8n/build_fi_research_workflow.py
-- swap the "Manual Trigger" for a Schedule Trigger, preceded by CALL SP_FI_PLAN()
-- (n8n only pulls APPROVED jobs), finishing before 05:00 UTC — or append
-- CALL SP_FI_REFRESH() after SP_FI_EXTRACT and leave this task suspended.
-- ============================================================================
CREATE TASK IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.TASK_FI_REFRESH
  WAREHOUSE = DATA_SCIENCE
  SCHEDULE = 'USING CRON 0 5 * * * UTC'   -- daily, 05:00 UTC
  COMMENT = 'Footprint Intelligence: daily CALL SP_FI_REFRESH() (09 reconcile + gap marts). build creates it SUSPENDED - resume deliberately, see sql/footprint_intel/13_recurring.sql.'
AS
  CALL DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_REFRESH();
