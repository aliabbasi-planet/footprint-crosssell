-- ============================================================================
-- 12_enterprise_sweep_jobs.sql  —  Option 1.5 AI-Mode FULL ENTERPRISE sweep seed
--
-- WHY: coverage was far too narrow. The original job seeder (discovery/seeds.py)
-- only emits a job for a brand that already has Option-A evidence or an HQ seed
-- (~28 brands); every other enterprise brand fell into a silent backlog with NO
-- job. The result: only ~28 of the 191 enterprise brands were ever queried, so the
-- analytics views (VW_UNCOVERED_BY_COUNTRY / VW_UNCOVERED_BY_BRAND) were starved.
--
-- The AI-Mode lane does NOT need Option-A evidence to run — it only needs a job per
-- brand. This script seeds ONE brand-level DISCOVERY job for EVERY enterprise brand
-- (ENTERPRISE_POPULATION.enterprise_flag='Y') that does not already have an APPROVED
-- job. Paired with the reworded FOOTPRINT_COUNT question (build_ai_mode_workflow.py),
-- each job asks AI Mode for a COUNTRY-BY-COUNTRY breakdown — which countries the brand
-- operates in and the current operating TOTAL in each — plus the commercial question
-- (providers, domain, operating model, revenue). The Cortex extractor fans one answer
-- into one COUNTRY-grain fact per country (geo_name), so the per-country uncovered math
-- in VW_UNCOVERED_BY_COUNTRY populates for all 191 brands.
--
-- country here is only a LOCALE hint (drives n8n gl/hl so AI Mode surfaces local-language
-- sources); it is the brand HQ where known (EXT_BRAND_HQ), else 'GLOBAL'. The question is
-- brand-level and asks for ALL countries regardless. region_code = ISO-3166 alpha-2 of HQ.
--
-- Idempotent: skips any brand that already has an APPROVED job, so re-running never
-- double-seeds. After an n8n run marks these DONE, re-running this script re-queues a
-- fresh sweep (a full refresh). JOB_ID is IDENTITY (auto).
--
-- SCOPE: writes ONLY to DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15. No other schema.
--        ENTERPRISE_POPULATION / EXT_BRAND_HQ / DIM_COUNTRY_REGION are read-only here.
-- COST  : ~191 jobs x 2 questions ≈ 382 SerpApi google_ai_mode calls per full run.
-- ============================================================================
USE ROLE SCH_FULL_DEV_AAB;
USE SCHEMA DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15;

-- One brand-level ENTERPRISE_SWEEP discovery job per enterprise brand with no APPROVED job.
INSERT INTO DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS
    (merchant, country, region_code, enterprise_flag, country_basis, status)
WITH ent AS (
    -- one row per canonical enterprise brand (guard against two names -> same canon)
    SELECT merchant, canon
    FROM (
        SELECT p.brand                                                              AS merchant,
               DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(p.brand) AS canon
        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.ENTERPRISE_POPULATION p
        WHERE p.enterprise_flag = 'Y'
          AND p.brand IS NOT NULL AND TRIM(p.brand) <> ''
    )
    QUALIFY ROW_NUMBER() OVER (PARTITION BY canon ORDER BY merchant) = 1
),
hq AS (
    -- one HQ country per canonical brand (locale hint only)
    SELECT DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(brand) AS canon,
           MAX(hq_country)                                                     AS hq_country
    FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.EXT_BRAND_HQ
    WHERE hq_country IS NOT NULL AND TRIM(hq_country) <> ''
    GROUP BY 1
),
reg AS (
    SELECT UPPER(TRIM(country_canonical)) AS country_canon,
           MAX(UPPER(TRIM(iso2)))         AS iso2
    FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.DIM_COUNTRY_REGION
    WHERE iso2 IS NOT NULL AND TRIM(iso2) <> ''
    GROUP BY 1
)
SELECT
    e.merchant,
    COALESCE(h.hq_country, 'GLOBAL') AS country,
    r.iso2                           AS region_code,
    'Y'                              AS enterprise_flag,
    'ENTERPRISE_SWEEP'               AS country_basis,
    'APPROVED'                       AS status
FROM ent e
LEFT JOIN hq  h ON h.canon = e.canon
LEFT JOIN reg r ON r.country_canon = UPPER(TRIM(h.hq_country))
WHERE NOT EXISTS (
    SELECT 1 FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS j
    WHERE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(j.merchant) = e.canon
      AND j.status = 'APPROVED'
);

-- Verify every enterprise brand now has an APPROVED job (expect 191 distinct):
--   SELECT COUNT(DISTINCT FP_CANON_BRAND(merchant))
--   FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS
--   WHERE status='APPROVED';

-- ----------------------------------------------------------------------------
-- RE-RUN STEPS (cloud n8n; needs the SerpApi key in the n8n credential, not here):
--   1. Run this script to queue one APPROVED discovery job per enterprise brand.
--   2. In cloud n8n, run fp_ai_mode_discovery (regenerated from build_ai_mode_workflow.py).
--      It queries ONLY status='APPROVED' jobs with the brand-level country-by-country
--      question, lands RAW + SIGNAL under a new ai-<ts> run, CALLs SP_AI_MODE_EXTRACT
--      (one COUNTRY fact per country, count_basis-aware) and SP_AI_MODE_COUNT_BASIS, then
--      marks the jobs DONE.
--   3. The live views populate for all 191 brands (no dbt run):
--        SELECT brand, country, external_units, uncovered_units, coverage_state
--        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_UNCOVERED_BY_COUNTRY
--        ORDER BY brand, country;
--        SELECT brand, n_countries_with_signal, total_uncovered_units,
--               revenue_value, revenue_currency, products_they_use
--        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_UNCOVERED_BY_BRAND
--        ORDER BY total_uncovered_units DESC NULLS LAST;
-- Honest expectation: AI Mode returns the brand's main markets, not always every country;
-- figures are candidate / non-sizing (qualifies_for_sizing=FALSE) and citation-gated.
-- Where Option-A country counts exist they still outrank AI in the views.
-- ----------------------------------------------------------------------------
