-- ============================================================================
-- 04_lead_enrichment.sql  —  Option 1.5 lead-gen enrichment (run as DATA_SCIENTIST)
--
-- In-here replacement for the other team's n8n enrichment loop. Three tables in
-- the ISOLATED Option 1.5 schema:
--   * LANDING_LEAD_ENRICHMENT_RAW — step 1: per brand x run grounded answer
--                                   (Gemini + Google Search) + citations, audit raw.
--   * LEAD_ENRICHMENT             — step 2: typed firmographics/contacts with
--                                   FIELD-LEVEL provenance (fields_json).
--   * LEAD_ENRICHMENT_RUNS        — run log (coverage, cost, model) for observability.
--
-- Discipline: every row Tier B / UNREVIEWED / qualifies_for_sizing = FALSE. This
-- feeds the MID-MARKET track only. Revenue / store-count are LEAD HINTS, NEVER a
-- sizing input. Contact fields are PERSONAL DATA and live only inside fields_json,
-- admitted solely from a verified provider with a recorded lawful basis.
-- ============================================================================
USE ROLE DATA_SCIENTIST;
USE WAREHOUSE DATA_SCIENCE;

-- ----------------------------------------------------------------------------
-- Step 1 landing: the grounded answer exactly as retrieved, plus the citation
-- allowlist. This is the audit trail; structured extraction reads from here.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_LEAD_ENRICHMENT_RAW (
    enrichment_run_id    VARCHAR        COMMENT 'Batch id for this enrichment run',
    brand                VARCHAR        COMMENT 'Enterprise seed brand enriched',
    brand_key            VARCHAR        COMMENT 'Normalized brand key (dedupe)',
    model                VARCHAR        COMMENT 'Gemini model used for the grounded retrieve',
    grounding_enabled    BOOLEAN        DEFAULT TRUE COMMENT 'Google Search grounding on for this call',
    prompt               VARCHAR        COMMENT 'Question asked of the AI mode',
    grounded_text        VARCHAR        COMMENT 'Grounded answer text (pre-structuring)',
    citations_json       VARCHAR        COMMENT 'JSON array of citation {url,title} from groundingMetadata',
    citation_count       NUMBER         COMMENT 'Number of distinct source URLs returned',
    source_id            VARCHAR        DEFAULT 'opt_b_gemini_grounded',
    source_tier          VARCHAR        DEFAULT 'B',
    source_kind          VARCHAR        DEFAULT 'GROUNDED_AI',
    source_name          VARCHAR        DEFAULT 'Gemini grounded (Google Search)',
    retrieval_timestamp  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    as_of_basis          VARCHAR        DEFAULT 'RETRIEVAL_DATE',
    review_state         VARCHAR        DEFAULT 'UNREVIEWED' COMMENT 'UNREVIEWED | APPROVED | REJECTED (human gate)',
    qualifies_for_sizing BOOLEAN        DEFAULT FALSE COMMENT 'ALWAYS false; enrichment is non-sizing',
    dq_flags             VARCHAR        COMMENT 'Pipe-delimited: NO_CITATIONS | EMPTY_ANSWER | API_ERROR',
    raw_payload          VARCHAR        COMMENT 'Full JSON of the Gemini response, for audit',
    CONSTRAINT pk_landing_lead_enrichment_raw PRIMARY KEY (enrichment_run_id, brand_key)
)
COMMENT = 'Option 1.5 lead-gen step 1: grounded AI answers + citations per brand x run. Tier B / UNREVIEWED / non-sizing.';

-- ----------------------------------------------------------------------------
-- Step 2 structured output: typed fields with per-field provenance in fields_json
-- ({value, source_url, as_of, confidence, method, grounded}). Headline firmographic
-- columns are surfaced flat for convenience; PII contacts stay inside fields_json
-- only, under the recorded lawful basis. Uncited values are WITHHELD (not stored).
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LEAD_ENRICHMENT (
    enrichment_run_id    VARCHAR        COMMENT 'Batch id (joins to LANDING_LEAD_ENRICHMENT_RAW / _RUNS)',
    brand                VARCHAR,
    brand_key            VARCHAR,
    legal_name           VARCHAR        COMMENT 'Headline firmographic (also in fields_json w/ provenance)',
    hq_country           VARCHAR,
    hq_city              VARCHAR,
    website              VARCHAR,
    primary_vertical     VARCHAR,
    operating_model      VARCHAR        COMMENT 'DIRECT | FRANCHISE | MIXED | UNKNOWN (candidate)',
    revenue_band         VARCHAR        COMMENT 'LEAD HINT ONLY — never a sizing input',
    store_count_hint     VARCHAR        COMMENT 'LEAD HINT ONLY — never a sizing input',
    fields_json          VARCHAR        COMMENT 'Full typed record: per-field {value,source_url,as_of,confidence,method,grounded}',
    fields_grounded      NUMBER         COMMENT 'Count of fields backed by a citation',
    fields_withheld      NUMBER         COMMENT 'Count of fields WITHHELD (no admissible source)',
    has_contact_pii      BOOLEAN        DEFAULT FALSE COMMENT 'TRUE only if a verified-provider contact survived the gate',
    pii_lawful_basis     VARCHAR        COMMENT 'Recorded basis for any admitted contact PII',
    pii_policy           VARCHAR        DEFAULT 'contacts_verified_provider_only',
    source_id            VARCHAR        DEFAULT 'opt_b_gemini_grounded',
    source_tier          VARCHAR        DEFAULT 'B',
    source_kind          VARCHAR        DEFAULT 'GROUNDED_AI',
    source_name          VARCHAR        DEFAULT 'Gemini grounded (Google Search) + Apollo contacts',
    as_of_basis          VARCHAR        DEFAULT 'RETRIEVAL_DATE',
    extracted_timestamp  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    review_state         VARCHAR        DEFAULT 'UNREVIEWED' COMMENT 'UNREVIEWED | APPROVED | REJECTED (human gate)',
    qualifies_for_sizing BOOLEAN        DEFAULT FALSE COMMENT 'ALWAYS false; feeds mid-market, not footprint sizing',
    CONSTRAINT pk_lead_enrichment PRIMARY KEY (enrichment_run_id, brand_key)
)
COMMENT = 'Option 1.5 lead-gen step 2: typed firmographics/contacts with field-level provenance. Tier B / UNREVIEWED / non-sizing. Revenue/store-count are lead hints only.';

-- ----------------------------------------------------------------------------
-- Run log: one row per enrichment run. Observability that the n8n flow lacked —
-- field coverage (grounded vs withheld), contacts admitted, calls and est. cost.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LEAD_ENRICHMENT_RUNS (
    enrichment_run_id      VARCHAR        COMMENT 'Batch id',
    model                  VARCHAR        COMMENT 'Gemini model used',
    grounding_enabled      BOOLEAN        DEFAULT TRUE,
    apollo_enabled         BOOLEAN        DEFAULT FALSE COMMENT 'Whether verified-contact enrichment ran',
    brands_requested       NUMBER,
    brands_processed       NUMBER,
    fields_grounded_total  NUMBER         COMMENT 'Sum of grounded fields across brands',
    fields_withheld_total  NUMBER         COMMENT 'Sum of WITHHELD fields across brands',
    contacts_admitted      NUMBER         DEFAULT 0 COMMENT 'Count of brands with admissible contact PII',
    api_calls              NUMBER         COMMENT 'Total external calls made',
    est_cost_usd           FLOAT          COMMENT 'Rough estimated cost of the run',
    started_at             TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    ended_at               TIMESTAMP_NTZ,
    status                 VARCHAR        DEFAULT 'RUNNING' COMMENT 'RUNNING | COMPLETE | FAILED',
    notes                  VARCHAR,
    CONSTRAINT pk_lead_enrichment_runs PRIMARY KEY (enrichment_run_id)
)
COMMENT = 'Option 1.5 lead-gen run log: per-run coverage, contacts admitted, calls and estimated cost.';
