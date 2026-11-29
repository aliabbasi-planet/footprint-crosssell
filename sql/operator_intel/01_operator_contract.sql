-- ============================================================================
-- Operator Intelligence (study: 25 brands x 21 Western-European markets) — 01: research contract
-- ----------------------------------------------------------------------------
-- A SEPARATE blackboard + medallion for high-confidence EXTERNAL operator /
-- franchisee discovery, isolated from the footprint-count study (sql/footprint_intel/*).
--
-- WHY THIS STUDY EXISTS (the problem it fixes):
--   Our internal operator view (OPERATOR_MAP, from DIM_CCL_CUSTOMER.sf_account_name)
--   is the LOCAL account on the specific terminals Planet serves — NOT the brand's
--   real franchise structure. Example (verified):
--     Burger King FRANCE — internal : "Autogrill Cote France SaS", 3 sites (a concession)
--     Burger King FRANCE — truth    : Groupe Bertrand, master-franchisee, ~640 restaurants
--   This study discovers and VERIFIES, from authoritative external sources, who actually
--   owns / operates / master-franchises each brand in each market, then cross-checks it
--   against the internal view and flags contradictions.
--
-- Agents (RUNTIME Cortex, never app-dev): SP_OP_PLAN (Planner) -> n8n Researcher
--   (separate operator_discovery workflow) -> SP_OP_EXTRACT (Verifier) -> SP_OP_RECONCILE
--   (Adjudicator). Verify-or-abstain: a fact lands only with a mandatory source_url;
--   a brand x country operator is published only when corroborated (>=2 independent
--   hosts) OR from a HIGH-authority source, else flagged NEEDS_VERIFICATION.
--
-- Separate tables (same schema, distinct names) so the count study + its apps are untouched.
-- ============================================================================

-- Queue: SP_OP_PLAN writes APPROVED operator-discovery jobs here; the n8n operator
-- workflow reads them. Dual-lane (PRIMARY + CORROBORATING on a different engine).
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_OPERATOR_JOBS (
    job_id         VARCHAR    COMMENT 'Deterministic key brand::country::OPERATOR_DISCOVERY::engine',
    brand          VARCHAR,
    country        VARCHAR,
    region_code    VARCHAR    COMMENT 'ISO-2 locale hint for n8n (gl/hl)',
    search_area    VARCHAR    COMMENT 'Optional city for tiling; usually NULL (country grain)',
    engine         VARCHAR    COMMENT 'google_ai_mode | google (count study lanes reused)',
    question_kind  VARCHAR    DEFAULT 'OPERATOR_DISCOVERY',
    query          VARCHAR    COMMENT 'Planner-authored, localized, official-source-biased operator question',
    voi_score      FLOAT      COMMENT 'Value-of-information gate score (transparent)',
    priority       NUMBER     COMMENT 'Rank hint for n8n ordering',
    status         VARCHAR    DEFAULT 'NEW' COMMENT 'NEW | APPROVED | DONE | EXTRACTED',
    run_id         VARCHAR,
    source_lane    VARCHAR    COMMENT 'PRIMARY | CORROBORATING (a different engine than PRIMARY)',
    attempt_no     INT        COMMENT '1 initial, +1 per escalation (max 2)',
    abstain_reason VARCHAR    COMMENT 'n8n ABSTAINED_* dq_flag of the latest answer (set by SP_OP_EXTRACT)',
    escalation_state VARCHAR  COMMENT 'INITIAL | ESCALATED_<why> | EXHAUSTED_<why> (set by SP_OP_PLAN)',
    created_at     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_research_operator_jobs PRIMARY KEY (job_id)
);

-- Raw answers from the n8n operator workflow (organic / AI synthesis + citations).
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.LANDING_OPERATOR_RAW (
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
    dq_flags        VARCHAR    COMMENT 'n8n data-quality flags, e.g. ABSTAINED_OPERATOR',
    raw_payload     VARCHAR,
    landed_at       TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    source_tier     VARCHAR    DEFAULT 'EXTERNAL_SEARCH',
    review_state    VARCHAR    DEFAULT 'UNREVIEWED'
);

-- Citation-gated operator facts (source_url MANDATORY). One row per named operator/relationship
-- the Verifier can support against a numbered source. Non-sizing: these are structure facts,
-- not footprint counts (claimed_sites is the source's own claim, kept for context only).
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_OPERATOR_EVIDENCE (
    run_id            VARCHAR,
    job_id            VARCHAR,
    brand             VARCHAR,
    country           VARCHAR        COMMENT 'Job country (the market the question was seeded for)',
    geo_name          VARCHAR        COMMENT 'Place the fact is about (should match country for a clean fact)',
    operator_name     VARCHAR        COMMENT 'The operating company / franchisee named by the source',
    relationship_type VARCHAR        COMMENT 'COMPANY_OWNED | FRANCHISED | MASTER_FRANCHISEE | SUB_FRANCHISEE | JOINT_VENTURE | LICENSEE | UNKNOWN',
    parent_group      VARCHAR        COMMENT 'Ultimate parent / group of the operator, if the source names one',
    claimed_sites     FLOAT          COMMENT 'Restaurants/stores the source attributes to this operator in this market (context only, non-sizing)',
    as_of_year        VARCHAR,
    source_ref        NUMBER         COMMENT 'The [n] index of the supporting numbered source',
    source_url        VARCHAR        NOT NULL,
    citation_title    VARCHAR,
    snippet           VARCHAR        COMMENT 'The exact supporting sentence',
    confidence        FLOAT,
    fact_key          VARCHAR        COMMENT 'operator|relationship|parent|geo|lane (idempotent MERGE key)',
    extract_model     VARCHAR,
    method            VARCHAR        DEFAULT 'OP_CORTEX_EXTRACT',
    review_state      VARCHAR        DEFAULT 'UNREVIEWED',
    source_lane       VARCHAR,
    extracted_at      TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_fact_operator_evidence PRIMARY KEY (run_id, job_id, fact_key)
);

-- Run log for the operator research workflow.
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_OPERATOR_RUNS (
    run_id         VARCHAR,
    engine         VARCHAR,
    jobs_requested NUMBER,
    jobs_processed NUMBER,
    api_calls      NUMBER,
    facts_landed   NUMBER,
    est_cost_usd   FLOAT,
    status         VARCHAR,
    started_at     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    ended_at       TIMESTAMP_NTZ,
    CONSTRAINT pk_research_operator_runs PRIMARY KEY (run_id)
);
