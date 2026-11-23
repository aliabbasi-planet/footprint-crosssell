-- ============================================================================
-- 06_ai_mode_discovery.sql  —  Option 1.5 Google AI Mode discovery (merchant-seeded)
--
-- Run as SCH_FULL_DEV_AAB (owner of the isolated OPT15 schema). Three tables, all
-- in DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15:
--   * LANDING_AI_MODE_RAW    — one row per (run, job, question): the Google AI Mode
--                              answer (markdown/text) + the references[] citations,
--                              exactly as retrieved. Audit trail; signals read here.
--   * LANDING_AI_MODE_SIGNAL — citation-gated typed signals extracted from the answer
--                              (FOOTPRINT_COUNT / PRODUCT_PRESENCE / PRODUCT_PROVIDER /
--                              REVENUE_HINT). Every row MUST carry source_url.
--   * AI_MODE_RUNS           — run log (coverage, cost, status) for observability.
--
-- Discipline: every row Tier B / AI_SYNTHESIS / UNREVIEWED / qualifies_for_sizing =
-- FALSE. Footprint counts corroborate and EXTEND coverage into Option-A-silent
-- countries but land as REQUIRES_REVIEW and NEVER size (Option A always outranks them
-- in int_external_evidence). Product/provider answers feed the eligibility-gated
-- cross-sell only. The SerpApi google_ai_mode call runs at INGESTION (footprint_opt15
-- ai-mode), never inside the candidate dbt build. Keys come from the secret store.
-- ============================================================================
USE ROLE SCH_FULL_DEV_AAB;
USE WAREHOUSE DATA_SCIENCE;

-- ----------------------------------------------------------------------------
-- Step 1 landing: the AI Mode answer exactly as retrieved, plus its citation list.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_RAW (
    ai_run_id            VARCHAR        COMMENT 'Batch id for this AI Mode discovery run',
    job_id               NUMBER         COMMENT 'FOOTPRINT_DISCOVERY_JOBS.job_id (merchant x country)',
    merchant             VARCHAR        COMMENT 'Enterprise seed merchant this job searched for',
    brand_key            VARCHAR        COMMENT 'Normalized merchant key (joins eligibility/population)',
    country              VARCHAR        COMMENT 'Internal canonical country (UPPERCASE)',
    enterprise_flag      VARCHAR        COMMENT 'Y/N from the job (uncovered-footprint vs mid-market)',
    question_kind        VARCHAR        COMMENT 'FOOTPRINT_COUNT | COMMERCIAL',
    question             VARCHAR        COMMENT 'The natural-language question put to Google AI Mode',
    engine               VARCHAR        DEFAULT 'google_ai_mode' COMMENT 'SerpApi engine used',
    answer_markdown      VARCHAR        COMMENT 'reconstructed_markdown (full AI Mode answer)',
    answer_text          VARCHAR        COMMENT 'Flattened text_blocks snippet text',
    references_json      VARCHAR        COMMENT 'JSON array of citations [{index,url,title,source}]',
    citation_count       NUMBER         COMMENT 'Distinct citation URLs returned',
    ai_mode_url          VARCHAR        COMMENT 'search_metadata.google_ai_mode_url (the AI Mode SERP)',
    search_id            VARCHAR        COMMENT 'SerpApi search_metadata.id (resolvable archive)',
    source_id            VARCHAR        DEFAULT 'opt_b_google_ai_mode',
    source_tier          VARCHAR        DEFAULT 'B',
    source_kind          VARCHAR        DEFAULT 'AI_SYNTHESIS',
    source_name          VARCHAR        DEFAULT 'Google AI Mode (SerpApi google_ai_mode engine)',
    retrieval_timestamp  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    as_of_basis          VARCHAR        DEFAULT 'RETRIEVAL_DATE',
    review_state         VARCHAR        DEFAULT 'UNREVIEWED' COMMENT 'UNREVIEWED | APPROVED | REJECTED (human gate)',
    qualifies_for_sizing BOOLEAN        DEFAULT FALSE COMMENT 'ALWAYS false; AI synthesis is non-sizing',
    dq_flags             VARCHAR        COMMENT 'Pipe-delimited: EMPTY_ANSWER | NO_CITATIONS',
    raw_payload          VARCHAR        COMMENT 'Full JSON of the SerpApi response, for audit',
    CONSTRAINT pk_landing_ai_mode_raw PRIMARY KEY (ai_run_id, job_id, question_kind)
)
COMMENT = 'Option 1.5 Google AI Mode answers + citations per run x job x question. Tier B / AI_SYNTHESIS / UNREVIEWED / non-sizing.';

-- ----------------------------------------------------------------------------
-- Step 2 signals: conservative, CITATION-GATED typed values. source_url is the
-- citation the value was attributed to; a value with no citation is never landed.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_SIGNAL (
    ai_run_id            VARCHAR        COMMENT 'Batch id (joins LANDING_AI_MODE_RAW / AI_MODE_RUNS)',
    job_id               NUMBER         COMMENT 'FOOTPRINT_DISCOVERY_JOBS.job_id',
    merchant             VARCHAR,
    brand_key            VARCHAR,
    country              VARCHAR,
    signal_type          VARCHAR        COMMENT 'FOOTPRINT_COUNT | PRODUCT_PRESENCE | PRODUCT_PROVIDER | REVENUE_HINT',
    product_family       VARCHAR        COMMENT 'Family for product signals; NULL for footprint/revenue',
    signal_key           VARCHAR        COMMENT 'product_family or ALL — PK component (never null)',
    value_number         FLOAT          COMMENT 'Candidate numeric (e.g. site count); NEVER a sized figure',
    value_text           VARCHAR        COMMENT 'Text value (provider name, revenue phrase, presence sentence)',
    value_unit           VARCHAR        COMMENT 'e.g. locations_candidate | currency_text',
    source_url           VARCHAR        NOT NULL COMMENT 'MANDATORY citation URL the value is attributed to',
    citation_title       VARCHAR,
    snippet              VARCHAR        COMMENT 'The answer sentence the value came from (human review)',
    confidence           FLOAT          COMMENT 'Candidate EVIDENCE confidence (0..1), NOT a probability',
    method               VARCHAR        DEFAULT 'AI_MODE_SYNTHESIS',
    as_of_period         VARCHAR        COMMENT 'Answer date (search_metadata.created_at) or retrieval date',
    as_of_basis          VARCHAR        DEFAULT 'RETRIEVAL_DATE',
    source_id            VARCHAR        DEFAULT 'opt_b_google_ai_mode',
    source_tier          VARCHAR        DEFAULT 'B',
    source_kind          VARCHAR        DEFAULT 'AI_SYNTHESIS',
    source_name          VARCHAR        DEFAULT 'Google AI Mode (SerpApi google_ai_mode engine)',
    review_state         VARCHAR        DEFAULT 'UNREVIEWED',
    qualifies_for_sizing BOOLEAN        DEFAULT FALSE COMMENT 'ALWAYS false; AI synthesis is non-sizing',
    retrieval_timestamp  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    dq_flags             VARCHAR,
    CONSTRAINT pk_landing_ai_mode_signal PRIMARY KEY (ai_run_id, job_id, signal_type, signal_key)
)
COMMENT = 'Option 1.5 Google AI Mode typed signals (citation-gated). Tier B / AI_SYNTHESIS / UNREVIEWED / non-sizing. source_url mandatory.';

-- ----------------------------------------------------------------------------
-- Run log: one row per AI Mode run. Coverage (cited vs withheld), calls, est cost.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.AI_MODE_RUNS (
    ai_run_id            VARCHAR        COMMENT 'Batch id',
    engine               VARCHAR        COMMENT 'SerpApi engine (google_ai_mode)',
    jobs_requested       NUMBER,
    jobs_processed       NUMBER,
    questions_asked      NUMBER,
    signals_grounded     NUMBER         COMMENT 'Signals landed with a citation',
    signals_withheld     NUMBER         COMMENT 'Question answers that yielded no cited signal',
    api_calls            NUMBER,
    est_cost_usd         FLOAT          COMMENT 'Rough estimated cost of the run',
    started_at           TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    ended_at             TIMESTAMP_NTZ,
    status               VARCHAR        DEFAULT 'RUNNING' COMMENT 'RUNNING | COMPLETE | FAILED',
    notes                VARCHAR,
    CONSTRAINT pk_ai_mode_runs PRIMARY KEY (ai_run_id)
)
COMMENT = 'Option 1.5 Google AI Mode run log: per-run coverage, calls and estimated cost.';
