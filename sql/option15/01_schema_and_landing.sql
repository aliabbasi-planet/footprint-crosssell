-- ============================================================================
-- 01_schema_and_landing.sql  —  Option 1.5 one-time setup (run as DATA_SCIENTIST)
--
-- Creates the ISOLATED Option 1.5 schema and the two n8n-facing tables:
--   * FOOTPRINT_DISCOVERY_JOBS  — enterprise-seeded job list (brand x country)
--   * LANDING_EXT_PLACES        — Google Places candidates (standard API via n8n)
--
-- Isolation: this schema is separate from CROSSSELL_FOOTPRINT (shared marts) and
-- CROSSSELL_FOOTPRINT_OPTA (Option A). Option 1.5 = Tier A directories (sizing)
-- + Tier B Google Places (standard API, CANDIDATE / NON-SIZING until the premium
-- tier is licensed and a human reviews each row). qualifies_for_sizing stays FALSE.
-- ============================================================================
USE ROLE DATA_SCIENTIST;
USE WAREHOUSE DATA_SCIENCE;

CREATE SCHEMA IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15
  COMMENT = 'Option 1.5 footprint intelligence: Tier A directories + Tier B Google Places (standard API, candidate/non-sizing). Isolated from CROSSSELL_FOOTPRINT (shared) and CROSSSELL_FOOTPRINT_OPTA (Option A).';

-- ----------------------------------------------------------------------------
-- Google Places candidates. Every row lands Tier B / LICENSED_POI / UNREVIEWED /
-- non-sizing. Promotion to a qualified figure requires (1) the premium licence
-- and (2) a human flipping review_state = APPROVED after confirming brand match,
-- location kind, country and non-duplication.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_EXT_PLACES (
    discovery_run_id     VARCHAR        COMMENT 'Batch id from n8n / local discovery run',
    requested_merchant   VARCHAR        COMMENT 'Enterprise brand this job searched for',
    requested_country    VARCHAR        COMMENT 'Internal canonical country requested',
    search_area          VARCHAR,
    place_id             VARCHAR        COMMENT 'Stable Google Place id (dedupe key)',
    matched_name         VARCHAR,
    brand_match_score    FLOAT          COMMENT '0..1 brand-match confidence (alias/fuzzy)',
    brand_match_method   VARCHAR        COMMENT 'alias_substring | fuzzy_jaro_winkler | operator_map | no_match',
    merchant_id          VARCHAR        COMMENT 'Resolved canonical merchant id (null if unresolved)',
    formatted_address    VARCHAR,
    resolved_country     VARCHAR        COMMENT 'Country from Places addressComponents (UPPERCASE)',
    resolved_city        VARCHAR,
    latitude             FLOAT,
    longitude            FLOAT,
    location_kind        VARCHAR        COMMENT 'own_store | concession | airport | unknown',
    business_status      VARCHAR        COMMENT 'OPERATIONAL | CLOSED_TEMPORARILY | CLOSED_PERMANENTLY',
    place_types          VARCHAR,
    website              VARCHAR,
    source_id            VARCHAR        DEFAULT 'opt_b_google_places',
    source_tier          VARCHAR        DEFAULT 'B',
    source_kind          VARCHAR        DEFAULT 'LICENSED_POI',
    source_name          VARCHAR        DEFAULT 'Google Places API (New)',
    source_url           VARCHAR        COMMENT 'googleMapsUri for the place (resolvable evidence)',
    retrieval_timestamp  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    as_of_basis          VARCHAR        DEFAULT 'RETRIEVAL_DATE',
    review_state         VARCHAR        DEFAULT 'UNREVIEWED' COMMENT 'UNREVIEWED | APPROVED | REJECTED (human gate)',
    qualifies_for_sizing BOOLEAN        DEFAULT FALSE COMMENT 'ALWAYS false for Option 1.5 standard-tier Places',
    dq_flags             VARCHAR        COMMENT 'Pipe-delimited: BRAND_MATCH_LOW | COUNTRY_MISMATCH | NO_GEO | NOT_OPERATIONAL | MATCH_UNRESOLVED',
    raw_payload          VARCHAR        COMMENT 'JSON text of the Places result, for audit',
    CONSTRAINT pk_landing_ext_places PRIMARY KEY (discovery_run_id, place_id)
)
COMMENT = 'Option 1.5 Google Places candidates (standard API via n8n). Every row Tier B / LICENSED_POI / UNREVIEWED / non-sizing until human review + licence.';

-- ----------------------------------------------------------------------------
-- Discovery jobs. Seeded from enterprise brands x the countries we need to locate
-- (gap marts / Enterprise_brands.xlsx), NOT from city sweeps. One row per
-- brand x country (x optional search_area to tile large countries).
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS (
    job_id        NUMBER AUTOINCREMENT START 1 INCREMENT 1,
    merchant      VARCHAR        COMMENT 'Enterprise seed brand; must resolve to merchant_scope canonical',
    brand_aliases VARCHAR        COMMENT 'Pipe-delimited match aliases, e.g. starbucks|starbucks coffee',
    text_query    VARCHAR        COMMENT 'Places textQuery stem, e.g. Starbucks',
    country       VARCHAR        COMMENT 'Internal canonical country (UPPERCASE), e.g. TURKEY',
    region_code   VARCHAR        COMMENT 'ISO-3166 alpha-2 for Places regionCode, e.g. TR',
    search_area   VARCHAR        COMMENT 'Optional city/zone to tile large countries past the ~60-result cap',
    included_type VARCHAR        COMMENT 'Optional Places includedType to reduce noise, e.g. cafe',
    status        VARCHAR        DEFAULT 'APPROVED' COMMENT 'APPROVED | DONE | SKIP',
    run_id        VARCHAR,
    created_at    TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_footprint_discovery_jobs PRIMARY KEY (job_id)
)
COMMENT = 'Option 1.5 discovery job list, seeded from enterprise brands x target countries (not city sweeps).';
