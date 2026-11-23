-- ============================================================================
-- 03_discovery_jobs_cols.sql  —  add grounding columns to FOOTPRINT_DISCOVERY_JOBS
--
-- The discovery job list is now seeded from the Enterprise population x the countries
-- Option A has evidenced (preferred) or the brand's HQ country (fallback). These two
-- columns carry that grounding onto every job so the landing + marts can tell a
-- sized-eligible job from an unverified HQ bootstrap.
-- ============================================================================
USE ROLE DATA_SCIENTIST;
USE SCHEMA DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15;

ALTER TABLE FOOTPRINT_DISCOVERY_JOBS
    ADD COLUMN IF NOT EXISTS country_basis VARCHAR
        COMMENT 'OPTION_A_EVIDENCED (country has an Option A source_url) | HQ_FALLBACK_UNVERIFIED (brand HQ guess, needs a source)';

ALTER TABLE FOOTPRINT_DISCOVERY_JOBS
    ADD COLUMN IF NOT EXISTS enterprise_flag VARCHAR
        COMMENT 'Y / N from the Enterprise population, so Enterprise=Y jobs can be prioritised';
