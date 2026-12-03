-- ===========================================================================
-- Footprint research blackboard (DDL only).
--
-- The contract between the Snowflake Cortex procedures (planner/verifier) and
-- the n8n researcher. Built empty so dbt can read it as a source and the marts
-- parse and build before any research has run -- cells simply show
-- PENDING_EXTERNAL until evidence lands. Column names/keys match the n8n MERGEs
-- in pipelines/n8n exactly.
--
-- Everything is CREATE TABLE IF NOT EXISTS: these tables are append-only and
-- persistent, so a redeploy never drops accumulated evidence. Governance columns
-- are DEFAULT-filled so a landed row can never self-label as sizing-grade.
-- ===========================================================================

-- Queue: the planner writes APPROVED jobs here; n8n reads them. The dual-lane +
-- escalation columns (source_lane, attempt_no, abstain_reason, escalation_state)
-- support cross-engine corroboration and bounded re-query of weak evidence.
CREATE TABLE IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.RESEARCH_JOBS (
    job_id           VARCHAR    COMMENT 'Deterministic key brand::country::kind::engine',
    brand            VARCHAR,
    country          VARCHAR,
    region_code      VARCHAR    COMMENT 'ISO-2 locale hint for n8n (gl/hl)',
    search_area      VARCHAR    COMMENT 'Optional city for tiling; usually NULL (country grain)',
    engine           VARCHAR    COMMENT 'google_ai_mode | google | google_maps',
    question_kind    VARCHAR    COMMENT 'FOOTPRINT_COUNT | COMMERCIAL | PLACE_DISCOVERY',
    query            VARCHAR    COMMENT 'Planner-authored search query',
    voi_score        FLOAT      COMMENT 'Value-of-information gate score (transparent)',
    priority         NUMBER     COMMENT 'Rank hint for n8n ordering',
    status           VARCHAR    DEFAULT 'NEW' COMMENT 'NEW | APPROVED | DONE | EXTRACTED',
    run_id           VARCHAR,
    source_lane      VARCHAR    COMMENT 'PRIMARY | CORROBORATING (a different engine than PRIMARY)',
    attempt_no       INT        COMMENT '1 initial, +1 per escalation (max 2)',
    abstain_reason   VARCHAR    COMMENT 'n8n ABSTAINED_* dq_flag of the latest answer (set by SP_FI_EXTRACT)',
    escalation_state VARCHAR    COMMENT 'INITIAL | ESCALATED_<why> | EXHAUSTED_<why> (set by SP_FI_PLAN)',
    created_at       TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_research_jobs PRIMARY KEY (job_id)
);

-- Raw answers (organic / AI synthesis). For google_maps, raw_payload holds ONLY place_ids.
CREATE TABLE IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.LANDING_SERP_RAW (
    run_id          VARCHAR,
    job_id          VARCHAR,
    brand           VARCHAR,
    country         VARCHAR,
    engine          VARCHAR,
    question_kind   VARCHAR,
    query           VARCHAR,
    answer_markdown VARCHAR,
    answer_text     VARCHAR,
    references_json VARCHAR    COMMENT 'JSON array of {url,title,source} citations',
    citation_count  NUMBER,
    result_url      VARCHAR,
    search_id       VARCHAR,
    dq_flags        VARCHAR,
    raw_payload     VARCHAR    COMMENT 'Full payload (google/ai_mode) or {place_ids:[...]} only (maps)',
    landed_at       TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    source_tier     VARCHAR    DEFAULT 'EXTERNAL_SEARCH',
    review_state    VARCHAR    DEFAULT 'UNREVIEWED',
    qualifies_for_sizing BOOLEAN DEFAULT FALSE
);

-- Citation-gated, source-confirmed signals (source_url mandatory).
CREATE TABLE IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.LANDING_SERP_SIGNAL (
    run_id          VARCHAR,
    job_id          VARCHAR,
    brand           VARCHAR,
    country         VARCHAR,
    signal_type     VARCHAR    COMMENT 'FOOTPRINT_COUNT | PRODUCT_PRESENCE | PRODUCT_PROVIDER | REVENUE_HINT',
    product_family  VARCHAR,
    signal_key      VARCHAR,
    value_number    FLOAT,
    value_text      VARCHAR,
    value_unit      VARCHAR,
    source_url      VARCHAR    NOT NULL,
    citation_title  VARCHAR,
    snippet         VARCHAR,
    reliability_state VARCHAR  COMMENT 'SOURCE_CONFIRMED | CITATION_PRESENT (ABSTAINED never lands)',
    confidence      FLOAT,
    method          VARCHAR,
    as_of_period    VARCHAR,
    dq_flags        VARCHAR,
    landed_at       TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Google Maps matches: place_id ONLY (no name/address/coords) -- compliance.
CREATE TABLE IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.LANDING_PLACE_MATCH (
    run_id        VARCHAR,
    job_id        VARCHAR,
    brand         VARCHAR,
    country       VARCHAR,
    place_id      VARCHAR,
    match_method  VARCHAR,
    as_of_period  VARCHAR,
    landed_at     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Run log.
CREATE TABLE IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.RESEARCH_RUNS (
    run_id         VARCHAR,
    engine         VARCHAR,
    jobs_requested NUMBER,
    jobs_processed NUMBER,
    api_calls      NUMBER,
    signals_landed NUMBER,
    est_cost_usd   FLOAT,
    status         VARCHAR,
    started_at     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    ended_at       TIMESTAMP_NTZ,
    CONSTRAINT pk_research_runs PRIMARY KEY (run_id)
);

-- Citation-gated external facts (footprint counts, operating model, ...). Written
-- by SP_FI_EXTRACT, read by the dbt reconcile models. source_url is mandatory and
-- qualifies_for_sizing defaults FALSE so a landed fact can never self-promote.
CREATE TABLE IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FACT_EXTERNAL_EVIDENCE (
    run_id        VARCHAR,
    job_id        VARCHAR,
    brand         VARCHAR,
    country       VARCHAR        COMMENT 'Job country (the question was seeded for this country)',
    fact_type     VARCHAR        COMMENT 'FOOTPRINT_COUNT | PRODUCT_PRESENCE | PRODUCT_PROVIDER | REVENUE | DOMAIN | OPERATING_MODEL',
    geo_grain     VARCHAR        COMMENT 'GLOBAL | REGION | COUNTRY | CITY',
    geo_name      VARCHAR        COMMENT 'Place the fact is about (a GLOBAL total is NOT the country count)',
    count_basis   VARCHAR        COMMENT 'TOTAL | OPENINGS_PERIOD | PIPELINE | CLOSURES | NET_CHANGE | UNKNOWN (only TOTAL is a usable count)',
    product_family VARCHAR,
    provider      VARCHAR,
    value_number  FLOAT,
    value_text    VARCHAR,
    value_unit    VARCHAR,
    currency      VARCHAR,
    as_of_year    VARCHAR,
    source_ref    NUMBER,
    source_url    VARCHAR        NOT NULL,
    citation_title VARCHAR,
    snippet       VARCHAR,
    confidence    FLOAT,
    fact_key      VARCHAR,
    extract_model VARCHAR,
    method        VARCHAR        DEFAULT 'FI_CORTEX_EXTRACT',
    review_state  VARCHAR        DEFAULT 'UNREVIEWED',
    qualifies_for_sizing BOOLEAN DEFAULT FALSE,
    source_lane   VARCHAR        COMMENT 'PRIMARY / CORROBORATING lane of the job, part of fact_key',
    extracted_at  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_fact_external_evidence PRIMARY KEY (run_id, job_id, fact_key)
);
