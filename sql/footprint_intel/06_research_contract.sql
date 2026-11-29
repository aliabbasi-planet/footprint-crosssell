-- ============================================================================
-- Footprint Intelligence (LIMITED) — 06: Phase-2 research contract (DDL only)
-- The blackboard between the Snowflake agents (Planner/Verifier) and the n8n
-- Researcher. Built FIRST so n8n has something to read/write; empty until the
-- Planner enqueues jobs and n8n (or the synthetic validator) lands results.
-- Column names/keys match the n8n MERGEs in build_fi_research_workflow.py exactly.
-- Governance columns are DEFAULT-filled so a landed row can never self-label as
-- sizing-grade. Google Maps -> place_id ONLY (LRCSD-3362).
-- ============================================================================

-- Queue: the Planner writes APPROVED jobs here; n8n reads them.
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_JOBS (
    job_id         VARCHAR    COMMENT 'Deterministic key brand::country::kind::engine',
    brand          VARCHAR,
    country        VARCHAR,
    region_code    VARCHAR    COMMENT 'ISO-2 locale hint for n8n (gl/hl)',
    search_area    VARCHAR    COMMENT 'Optional city for tiling; usually NULL (country grain)',
    engine         VARCHAR    COMMENT 'google_ai_mode | google | google_maps',
    question_kind  VARCHAR    COMMENT 'FOOTPRINT_COUNT | COMMERCIAL | PLACE_DISCOVERY',
    query          VARCHAR    COMMENT 'Planner-authored search query',
    voi_score      FLOAT      COMMENT 'Value-of-information gate score (transparent)',
    priority       NUMBER     COMMENT 'Rank hint for n8n ordering',
    status         VARCHAR    DEFAULT 'NEW' COMMENT 'NEW | APPROVED | DONE | EXTRACTED',
    run_id         VARCHAR,
    created_at     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_research_jobs PRIMARY KEY (job_id)
);

-- Raw answers (organic/AI synthesis). For google_maps, raw_payload holds ONLY place_ids.
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.LANDING_SERP_RAW (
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
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.LANDING_SERP_SIGNAL (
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

-- Google Maps matches: place_id ONLY (no name/address/coords) — compliance.
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.LANDING_PLACE_MATCH (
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
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_RUNS (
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

-- Dual-lane research + escalation state. Added by ALTER, never by editing the CREATE
-- DDL above: those tables are IF NOT EXISTS, so a DDL edit is a no-op where they exist.
-- source_lane = PRIMARY | CORROBORATING (a different engine than PRIMARY);
-- attempt_no = 1 initial, +1 per escalation (max 2); abstain_reason = the n8n
-- ABSTAINED_* dq_flag of the job's latest answer (set by SP_FI_EXTRACT);
-- escalation_state = INITIAL | ESCALATED_<why> | EXHAUSTED_<why> (set by SP_FI_PLAN).
-- One column per ALTER: a multi-column ADD COLUMN IF NOT EXISTS only guards the first
-- column and errors on the rest when they already exist (not re-runnable).
ALTER TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_JOBS ADD COLUMN IF NOT EXISTS source_lane STRING;
ALTER TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_JOBS ADD COLUMN IF NOT EXISTS attempt_no INT;
ALTER TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_JOBS ADD COLUMN IF NOT EXISTS abstain_reason STRING;
ALTER TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_JOBS ADD COLUMN IF NOT EXISTS escalation_state STRING;
-- FACT_EXTERNAL_EVIDENCE is created in 08: IF EXISTS keeps a fresh in-order deploy safe
-- (08 repeats the source_lane ALTER right after its CREATE). source_url is already in
-- the 08 CREATE, so its ALTER is a guarded no-op kept for older copies of the table.
ALTER TABLE IF EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE ADD COLUMN IF NOT EXISTS source_lane STRING;
ALTER TABLE IF EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE ADD COLUMN IF NOT EXISTS source_url STRING;
