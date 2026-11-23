-- ============================================================================
-- 09_apollo_enrichment.sql  —  Option 1.5 Apollo lead-gen raw audit, opt15 only
--
-- Run as SCH_FULL_DEV_AAB. Lives ONLY in DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.
--
-- The fp_lead_enrichment n8n workflow calls Apollo (org enrich -> people api_search ->
-- people match) and lands:
--   * LANDING_APOLLO_RAW  — the raw Apollo payloads per brand x run (org / people /
--                           match), kept verbatim for audit. Contact PII lives here and
--                           in LEAD_ENRICHMENT.fields_json ONLY, under a recorded lawful
--                           basis (LEGITIMATE_INTEREST_B2B). The structured, provenance-
--                           wrapped record is MERGEd into the existing LEAD_ENRICHMENT
--                           table (created by 04_lead_enrichment.sql).
--
-- Discipline: Tier B / UNREVIEWED / qualifies_for_sizing = FALSE. Firmographics and
-- revenue are CANDIDATE lead HINTS for the mid-market track, NEVER a sizing input.
-- Revenue arrives in USD (annual_revenue) and is converted to EUR via FX_RATES with a
-- dated, cited rate. Domain is resolved from the AI-Mode DOMAIN facts / Places website,
-- never guessed. The Apollo key lives in an n8n credential, never in the workflow JSON.
-- ============================================================================
USE ROLE SCH_FULL_DEV_AAB;
USE WAREHOUSE DATA_SCIENCE;

CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_APOLLO_RAW (
    enrichment_run_id    VARCHAR        COMMENT 'Batch id for this enrichment run',
    brand                VARCHAR        COMMENT 'Enterprise/mid-market seed brand enriched',
    brand_key            VARCHAR        COMMENT 'Normalized brand key (dedupe; joins population)',
    domain               VARCHAR        COMMENT 'Resolved company domain used for Apollo (no www/@)',
    domain_source        VARCHAR        COMMENT 'Where the domain came from: AI_MODE_DOMAIN_FACT | PLACES_WEBSITE | SEED',
    domain_source_url    VARCHAR        COMMENT 'Citation for the domain (the AI-Mode fact / Places URL)',
    org_json             VARCHAR        COMMENT 'Raw organizations/enrich payload (firmographics), for audit',
    people_json          VARCHAR        COMMENT 'Raw mixed_people/api_search payload (net-new people; no emails)',
    match_json           VARCHAR        COMMENT 'Raw people/match payload for the selected contact (work email)',
    annual_revenue_usd   FLOAT          COMMENT 'Apollo annual_revenue (USD) — LEAD HINT only, never sizing',
    employees            NUMBER         COMMENT 'Apollo estimated_num_employees — LEAD HINT only',
    people_found         NUMBER         COMMENT 'Count of people returned by api_search',
    contact_admitted     BOOLEAN        DEFAULT FALSE COMMENT 'TRUE only if a verified-provider contact survived the gate',
    api_calls            NUMBER         COMMENT 'Apollo calls made for this brand (org + search + match)',
    source_id            VARCHAR        DEFAULT 'opt_b_apollo',
    source_tier          VARCHAR        DEFAULT 'B',
    source_kind          VARCHAR        DEFAULT 'VERIFIED_PROVIDER',
    source_name          VARCHAR        DEFAULT 'Apollo.io (organizations/enrich + mixed_people/api_search + people/match)',
    retrieval_timestamp  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    as_of_basis          VARCHAR        DEFAULT 'RETRIEVAL_DATE',
    review_state         VARCHAR        DEFAULT 'UNREVIEWED',
    qualifies_for_sizing BOOLEAN        DEFAULT FALSE COMMENT 'ALWAYS false; enrichment is non-sizing',
    dq_flags             VARCHAR        COMMENT 'Pipe-delimited: NO_DOMAIN | ORG_NOT_FOUND | NO_PEOPLE | NO_EMAIL | API_ERROR',
    CONSTRAINT pk_landing_apollo_raw PRIMARY KEY (enrichment_run_id, brand_key)
)
COMMENT = 'Option 1.5 Apollo lead-gen raw payloads per brand x run (org/people/match). Tier B / UNREVIEWED / non-sizing. Structured record -> LEAD_ENRICHMENT; contact PII under lawful basis only.';
