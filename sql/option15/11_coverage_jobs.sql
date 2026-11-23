-- ============================================================================
-- 11_coverage_jobs.sql  —  Option 1.5 AI-Mode COVERAGE re-run seed (priority markets)
--
-- WHY: the 20-brand priority-market deliverable had 12 brand x country cells with
-- NO usable external TOTAL, for one of two reasons:
--   * the brand x (priority) country was NEVER queried by the AI-Mode lane
--     (brand absent entirely, or only a different country was a job), or
--   * it WAS queried but the prose carried only a GLOBAL total or an openings /
--     pipeline number (now correctly excluded by the count_basis=TOTAL gate).
-- Rather than hand-seed Option A (strict brand-published per-country totals mostly
-- are not published), we fill these through the SAME citation-gated AI-Mode pipeline,
-- re-run with a SHARPENED question that demands the CURRENT TOTAL OPERATING count in
-- the country (never openings / pipeline / global). The P2 count_basis gate makes the
-- re-run safe: any flow/global number the model returns is tagged and ignored by the
-- presence/uncovered views.
--
-- These rows are seeded with status='APPROVED'; the AI-Mode lane
-- (src/footprint_opt15/n8n/fp_ai_mode_discovery.json) queries ONLY status='APPROVED'
-- jobs, so a re-run processes exactly these 12 and then marks them DONE. JOB_ID is an
-- IDENTITY column (auto). Idempotent: skips any (merchant,country) that already has an
-- APPROVED job, so re-running this script never creates duplicate work.
--
-- SCOPE: writes ONLY to DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15. No other schema.
-- ============================================================================
USE ROLE SCH_FULL_DEV_AAB;
USE SCHEMA DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15;

-- The 12 priority-market gaps (brand, canonical country, ISO-3166 alpha-2 for gl/hl).
-- ACCOR-FR / GUCCI-IT / SSP-UK are RE-ASKS (prior job returned no TOTAL); the other 9
-- are brand x country pairs never queried before.
INSERT INTO DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS
    (merchant, country, region_code, enterprise_flag, country_basis, status)
SELECT v.merchant, v.country, v.region_code, 'Y', 'PRIORITY_MARKET_SEED', 'APPROVED'
FROM VALUES
    ('ACCOR','FRANCE','FR'),
    ('MARRIOTT','UNITED KINGDOM','GB'),
    ('RADISSON','GERMANY','DE'),
    ('HILTON','FRANCE','FR'),
    ('SOHO HOUSE','UNITED KINGDOM','GB'),
    ('ROSEWOOD HOTELS','UNITED KINGDOM','GB'),
    ('SCANDIC HOTELS','SWEDEN','SE'),
    ('PRET A MANGER','UNITED KINGDOM','GB'),
    ('CAFFE NERO','UNITED KINGDOM','GB'),
    ('SSP','UNITED KINGDOM','GB'),
    ('GUCCI','ITALY','IT'),
    ('AVOLTA','SPAIN','ES')
    AS v(merchant, country, region_code)
WHERE NOT EXISTS (
    SELECT 1 FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS j
    WHERE j.merchant = v.merchant AND j.country = v.country AND j.status = 'APPROVED'
);

-- Verify the 12 are queued:
--   SELECT job_id, merchant, country, region_code, status
--   FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS
--   WHERE status='APPROVED' ORDER BY merchant, country;

-- ----------------------------------------------------------------------------
-- RE-RUN STEPS (cloud n8n; needs the SerpApi key in the n8n credential, not here):
--   1. Run this script to queue the 12 APPROVED jobs (above).
--   2. In cloud n8n, run the workflow fp_ai_mode_discovery (regenerated from
--      build_ai_mode_workflow.py). It will:
--        - query ONLY the 12 APPROVED jobs with the sharpened TOTAL-operating question,
--        - land LANDING_AI_MODE_RAW + LANDING_AI_MODE_SIGNAL under a new ai-<ts> run,
--        - CALL SP_AI_MODE_EXTRACT(run)      -> grained, citation-gated facts (count_basis-aware),
--        - CALL SP_AI_MODE_COUNT_BASIS(run)  -> backfill count_basis for any left NULL,
--        - mark the 12 jobs DONE.
--   3. The 5 live views pick up the new TOTAL country facts automatically (no dbt run).
--   4. Re-check coverage:
--        SELECT brand, country, external_units, external_basis, coverage_state
--        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_UNCOVERED_BY_COUNTRY
--        WHERE brand IN ('ACCOR','MARRIOTT','RADISSON','HILTON','SOHO HOUSE','ROSEWOOD HOTELS',
--                        'SCANDIC HOTELS','PRET A MANGER','CAFFE NERO','SSP','GUCCI','AVOLTA');
-- Honest expectation: most fill; Accor-FR, Avolta-ES and SSP-UK may still come back
-- without a clean country TOTAL (ungrained prose / ambiguous travel-retail "store"),
-- in which case they stay WITHHELD rather than take a flow/global number.
-- ----------------------------------------------------------------------------
