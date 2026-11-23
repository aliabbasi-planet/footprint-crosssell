-- ============================================================================
-- 07_ai_mode_cortex_extract.sql  —  Option 1.5 Google AI Mode: Cortex grained extract
--
-- Run as SCH_FULL_DEV_AAB (owner of the isolated OPT15 schema). Everything here lives
-- ONLY in DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15 — no other schema is touched.
--
-- WHY: the n8n "Parse + gate signals" node uses brittle regex. It cannot tell a GLOBAL
-- total from a COUNTRY count (e.g. an Accor/FRANCE answer states a 5,857 GLOBAL hotel
-- total but NO France figure — regex grabs 5,857 and mislabels it FRANCE). This step
-- "stages the searched answer and runs Cortex over it to make a complete table":
--   * LANDING_AI_MODE_FACT    — grained, CITATION-GATED facts (COUNTRY / CITY / REGION /
--                               GLOBAL), one row per supported fact, extracted by
--                               AI_COMPLETE from the already-landed LANDING_AI_MODE_RAW.
--   * SP_AI_MODE_EXTRACT(run) — the extractor proc: reads RAW for a run, calls AI_COMPLETE
--                               with a strict JSON schema, resolves each fact's citation
--                               from references_json, and MERGEs the gated facts.
--
-- DISCIPLINE (unchanged): the AI call runs HERE, at INGESTION (invoked from n8n or run
-- standalone) — NEVER inside the candidate dbt build (the opt15 isolation check forbids
-- AI_* side effects). Every fact is Tier B / AI_SYNTHESIS / UNREVIEWED / qualifies_for_
-- sizing = FALSE and carries a mandatory source_url (NOT NULL) resolved from the answer's
-- own references[]; a fact the model cannot attribute to a listed source is DROPPED
-- (WITHHELD), never stored. Re-processes stored raw with NO new SerpApi call, idempotent
-- per (run, job, fact). Cortex over Bedrock: data + provenance stay in Snowflake.
-- ============================================================================
USE ROLE SCH_FULL_DEV_AAB;
USE WAREHOUSE DATA_SCIENCE;

-- ----------------------------------------------------------------------------
-- Grained, citation-gated fact table. source_url is MANDATORY (NOT NULL); the
-- governance columns are DEFAULT-filled so the MERGE can never relabel a fact as
-- sizing-grade. One row per (run, job) x distinct fact (fact_key).
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT (
    ai_run_id            VARCHAR        COMMENT 'Batch id (joins LANDING_AI_MODE_RAW / AI_MODE_RUNS)',
    job_id               NUMBER         COMMENT 'FOOTPRINT_DISCOVERY_JOBS.job_id (merchant x country)',
    merchant             VARCHAR,
    brand_key            VARCHAR,
    country              VARCHAR        COMMENT 'Job country (the question was seeded for this country)',
    question_kind        VARCHAR        COMMENT 'Question the fact was extracted from',
    fact_type            VARCHAR        COMMENT 'FOOTPRINT_COUNT | PRODUCT_PRESENCE | PRODUCT_PROVIDER | REVENUE | DOMAIN | OPERATING_MODEL',
    geo_grain            VARCHAR        COMMENT 'GLOBAL | REGION | COUNTRY | CITY — the grain the fact actually applies to',
    geo_name             VARCHAR        COMMENT 'Place the fact is about (may differ from the job country; GLOBAL totals are NOT the country count)',
    count_basis          VARCHAR        COMMENT 'FOOTPRINT_COUNT grain: TOTAL (current operating stock) | OPENINGS_PERIOD | PIPELINE | CLOSURES | NET_CHANGE | UNKNOWN. Only TOTAL is a usable country/city count; "opened 50 this year" is OPENINGS_PERIOD, NOT the total.',
    product_family       VARCHAR        COMMENT 'DCC | ACQUIRING | TOKENIZATION | TAX_FREE | GATEWAY | PMS | FRAUD | OTHER (product facts); else NULL',
    provider             VARCHAR        COMMENT 'Named payment/tax-free provider (PRODUCT_PROVIDER); else NULL',
    value_number         FLOAT          COMMENT 'Candidate numeric (site count / revenue amount); NEVER a sized figure',
    value_text           VARCHAR        COMMENT 'Text value (provider, domain, operating model, revenue phrase)',
    value_unit           VARCHAR        COMMENT 'MILLIONS (revenue, in stated currency) | locations_candidate | domain | model_text ...',
    currency             VARCHAR        COMMENT 'ISO currency for REVENUE facts (USD, EUR, GBP, ...); else NULL',
    as_of_year           VARCHAR        COMMENT 'Year the fact refers to, if the answer stated one',
    source_ref           NUMBER         COMMENT '1-based index into the answer references[] the model attributed the fact to',
    source_url           VARCHAR        NOT NULL COMMENT 'MANDATORY citation URL, resolved from references_json[source_ref-1]',
    citation_title       VARCHAR,
    snippet              VARCHAR        COMMENT 'The answer sentence the fact came from (human review)',
    confidence           FLOAT          COMMENT 'Candidate EVIDENCE confidence (0..1), NOT a probability',
    fact_key             VARCHAR        COMMENT 'Dedupe key within (run, job): fact_type|geo_grain|geo_name|family|provider',
    extract_model        VARCHAR        COMMENT 'Cortex model used for the extraction (audit)',
    method               VARCHAR        DEFAULT 'AI_MODE_CORTEX_EXTRACT',
    source_id            VARCHAR        DEFAULT 'opt_b_google_ai_mode',
    source_tier          VARCHAR        DEFAULT 'B',
    source_kind          VARCHAR        DEFAULT 'AI_SYNTHESIS',
    source_name          VARCHAR        DEFAULT 'Google AI Mode (SerpApi google_ai_mode engine)',
    as_of_basis          VARCHAR        DEFAULT 'RETRIEVAL_DATE',
    review_state         VARCHAR        DEFAULT 'UNREVIEWED' COMMENT 'UNREVIEWED | APPROVED | REJECTED (human gate)',
    qualifies_for_sizing BOOLEAN        DEFAULT FALSE COMMENT 'ALWAYS false; AI synthesis is non-sizing',
    retrieval_timestamp  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    dq_flags             VARCHAR,
    CONSTRAINT pk_landing_ai_mode_fact PRIMARY KEY (ai_run_id, job_id, fact_key)
)
COMMENT = 'Option 1.5 Google AI Mode grained Cortex-extracted facts (citation-gated). Tier B / AI_SYNTHESIS / UNREVIEWED / non-sizing. source_url mandatory.';

-- Idempotent migration for tables created before count_basis existed (stock-vs-flow fix).
ALTER TABLE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
  ADD COLUMN IF NOT EXISTS count_basis VARCHAR
  COMMENT 'FOOTPRINT_COUNT grain: TOTAL (current operating stock) | OPENINGS_PERIOD | PIPELINE | CLOSURES | NET_CHANGE | UNKNOWN. Only TOTAL is a usable country/city count; "opened 50 this year" is OPENINGS_PERIOD, NOT the total.';

-- ----------------------------------------------------------------------------
-- Extractor procedure. EXECUTE AS CALLER so it runs with the caller's role (which
-- must hold SNOWFLAKE.CORTEX_USER + write on OPT15). Args:
--   P_AI_RUN_ID : the run to extract (LANDING_AI_MODE_RAW.ai_run_id)
--   P_MODEL     : Cortex model (default claude-sonnet-4-6 for high schema adherence;
--                 override to e.g. 'llama3.3-70b' for a cheaper/faster pass)
--   P_LIMIT     : 0 = all raw rows for the run; >0 = cap (smoke test)
--   P_FORCE     : TRUE = delete this run's existing facts first (full re-extract)
-- Idempotent: by default skips (run, job, question) already extracted.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.SP_AI_MODE_EXTRACT(
    P_AI_RUN_ID  VARCHAR,
    P_MODEL      VARCHAR DEFAULT 'claude-sonnet-4-6',
    P_LIMIT      NUMBER  DEFAULT 0,
    P_FORCE      BOOLEAN DEFAULT FALSE
)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Option 1.5: extract grained, citation-gated facts from LANDING_AI_MODE_RAW into LANDING_AI_MODE_FACT via AI_COMPLETE. Ingestion-time (never in the dbt build); non-sizing; source_url mandatory.'
EXECUTE AS CALLER
AS
$$
DECLARE
  v_auth   VARIANT;
  v_merged NUMBER DEFAULT 0;
BEGIN
  -- (1) Cortex access preflight (README Part I). Best-effort: skip silently on error.
  BEGIN
    SELECT EXPLAIN_PRIVILEGES(statement => 'SELECT AI_COMPLETE(''llama3.1-8b'',''x'')', missing_only => true)
      INTO :v_auth;
    IF (v_auth IS NOT NULL AND v_auth:authorized::BOOLEAN = FALSE) THEN
      RETURN 'CORTEX_ACCESS_DENIED: role cannot call AI_COMPLETE (grant SNOWFLAKE.CORTEX_USER). detail=' || v_auth::VARCHAR;
    END IF;
  EXCEPTION
    WHEN OTHER THEN
      v_auth := NULL;  -- EXPLAIN_PRIVILEGES unavailable -> proceed best-effort
  END;

  -- (2) Optional full re-extract for the run.
  IF (P_FORCE) THEN
    DELETE FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
     WHERE ai_run_id = :P_AI_RUN_ID;
  END IF;

  -- (3) Extract + citation-gate + MERGE (idempotent per run x job x fact).
  MERGE INTO DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT AS t
  USING (
    WITH raw AS (
      SELECT r.ai_run_id, r.job_id, r.merchant, r.brand_key, r.country,
             r.question_kind, r.references_json,
             COALESCE(r.answer_markdown, r.answer_text) AS answer
      FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_RAW r
      WHERE r.ai_run_id = :P_AI_RUN_ID
        AND COALESCE(r.answer_markdown, r.answer_text) IS NOT NULL
        AND r.references_json IS NOT NULL
        AND r.references_json <> '[]'
        AND NOT EXISTS (
          SELECT 1
          FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT f
          WHERE f.ai_run_id = r.ai_run_id
            AND f.job_id = r.job_id
            AND f.question_kind = r.question_kind
        )
    ),
    capped AS (
      SELECT *
      FROM raw
      QUALIFY (:P_LIMIT = 0) OR (ROW_NUMBER() OVER (ORDER BY job_id, question_kind) <= :P_LIMIT)
    ),
    sources AS (
      SELECT c.ai_run_id, c.job_id, c.question_kind,
             LISTAGG('[' || (f.value:index::int + 1) || '] '
                       || COALESCE(f.value:title::string, '') || ' -- ' || f.value:url::string,
                     '\n') WITHIN GROUP (ORDER BY f.value:index::int) AS sources_block
      FROM capped c,
           LATERAL FLATTEN(input => TRY_PARSE_JSON(c.references_json)) f
      GROUP BY 1, 2, 3
    ),
    llm AS (
      SELECT c.ai_run_id, c.job_id, c.merchant, c.brand_key, c.country,
             c.question_kind, c.references_json,
             AI_COMPLETE(
               model => :P_MODEL,
               prompt =>
                 'You extract ONLY facts explicitly supported by one of the numbered SOURCES below. '
                 || 'Return a JSON object {"facts":[...]}. For each fact set source_ref to the [n] number of the '
                 || 'SOURCE that supports it. Never invent facts, numbers, or URLs. '
                 || 'Set geo_grain to GLOBAL, REGION, COUNTRY or CITY and geo_name to the place the fact is about. '
                 || 'Use geo_name="' || c.country || '" ONLY when the text states the fact for ' || c.country
                 || '; a GLOBAL total or a different-country number must NOT be labelled as ' || c.country || '. '
                 || 'fact_type is one of: FOOTPRINT_COUNT (count of outlets/stores/hotels/locations; set value_number, '
                  || 'and set count_basis to say WHAT the number counts: TOTAL = the total CURRENTLY OPERATING at geo_name; '
                  || 'OPENINGS_PERIOD = outlets opened/added/inaugurated during a period; PIPELINE = planned/announced/under construction/not yet open; '
                  || 'CLOSURES = closed/shut; NET_CHANGE = net change over a period; UNKNOWN if unclear. Only TOTAL is a stock count — '
                  || 'a sentence like "opened 50 hotels this year" or "20 new stores" is OPENINGS_PERIOD, NEVER the total), '
                  || 'PRODUCT_PRESENCE (brand offers a payment/tax-free capability; set product_family to ONE enum value: '
                  || 'tax-free/VAT refund=>TAX_FREE, dynamic currency conversion=>DCC, card acquiring/acceptance=>ACQUIRING, '
                  || 'online payment gateway=>GATEWAY, property management system=>PMS, tokenization/network token=>TOKENIZATION, '
                  || 'fraud/3DS/chargeback=>FRAUD, anything else=>OTHER), '
                  || 'PRODUCT_PROVIDER (a named payment or tax-free provider the brand uses; set provider to the vendor name and product_family to the matching enum), '
                  || 'REVENUE (most recent annual revenue; set value_number to the amount in MILLIONS of the currency '
                  || '(e.g. "EUR 26.2 billion" => 26200, "$36 billion" => 36000), set currency to the ISO code, '
                  || 'set value_unit to "MILLIONS", and as_of_year to the 4-digit year), '
                  || 'DOMAIN (official website domain; set value_text), '
                 || 'OPERATING_MODEL (company-owned / franchised / mixed; set value_text). '
                 || 'Put the exact supporting sentence in snippet. If nothing is supported, return {"facts":[]}.'
                 || '\n\nBRAND: ' || c.merchant
                 || '\nJOB_COUNTRY: ' || c.country
                 || '\nQUESTION_KIND: ' || c.question_kind
                 || '\n\nSOURCES:\n' || s.sources_block
                 || '\n\nANSWER:\n' || LEFT(c.answer, 20000),
               model_parameters => { 'temperature': 0, 'max_tokens': 8192 },
               response_format => { 'type': 'json', 'schema': {
                   'type': 'object',
                   'properties': {
                     'facts': {
                       'type': 'array',
                       'items': {
                         'type': 'object',
                         'properties': {
                            'fact_type':      { 'type': 'string', 'enum': ['FOOTPRINT_COUNT','PRODUCT_PRESENCE','PRODUCT_PROVIDER','REVENUE','DOMAIN','OPERATING_MODEL'] },
                            'geo_grain':      { 'type': 'string', 'enum': ['GLOBAL','REGION','COUNTRY','CITY'] },
                             'geo_name':       { 'type': 'string' },
                             'count_basis':    { 'type': 'string', 'enum': ['TOTAL','OPENINGS_PERIOD','PIPELINE','CLOSURES','NET_CHANGE','UNKNOWN'] },
                             'product_family': { 'type': 'string', 'enum': ['DCC','ACQUIRING','TOKENIZATION','TAX_FREE','GATEWAY','PMS','FRAUD','OTHER'] },
                            'provider':       { 'type': 'string' },
                            'value_number':   { 'type': 'number' },
                            'value_text':     { 'type': 'string' },
                            'value_unit':     { 'type': 'string' },
                            'currency':       { 'type': 'string', 'enum': ['USD','EUR','GBP','CHF','JPY','CNY','AUD','CAD','SEK','NOK','DKK','SGD','AED','SAR','TRY','INR','BRL','MXN','OTHER'] },
                            'as_of_year':     { 'type': 'string' },
                           'source_ref':     { 'type': 'integer' },
                           'snippet':        { 'type': 'string' },
                           'confidence':     { 'type': 'number' }
                         },
                         'required': ['fact_type', 'geo_grain', 'geo_name', 'source_ref', 'snippet']
                       }
                     }
                   },
                   'required': ['facts']
               } }
             ) AS extracted
      FROM capped c
      JOIN sources s USING (ai_run_id, job_id, question_kind)
    ),
    exploded AS (
      SELECT l.ai_run_id, l.job_id, l.merchant, l.brand_key, l.country, l.question_kind,
             l.references_json,
             fct.value AS fact
      FROM llm l,
           LATERAL FLATTEN(input => TRY_PARSE_JSON(TO_VARCHAR(l.extracted)):facts) fct
    ),
    resolved AS (
      SELECT e.ai_run_id, e.job_id, e.merchant, e.brand_key, e.country, e.question_kind,
             UPPER(e.fact:fact_type::string)              AS fact_type,
             UPPER(e.fact:geo_grain::string)              AS geo_grain,
              e.fact:geo_name::string                      AS geo_name,
              UPPER(e.fact:count_basis::string)            AS count_basis,
              e.fact:product_family::string                AS product_family,
             e.fact:provider::string                      AS provider,
             TRY_TO_DOUBLE(e.fact:value_number::string)   AS value_number,
             e.fact:value_text::string                    AS value_text,
             e.fact:value_unit::string                    AS value_unit,
             e.fact:currency::string                      AS currency,
             e.fact:as_of_year::string                    AS as_of_year,
             e.fact:source_ref::int                       AS source_ref,
             LEFT(e.fact:snippet::string, 1000)           AS snippet,
             TRY_TO_DOUBLE(e.fact:confidence::string)     AS confidence,
             TRY_PARSE_JSON(e.references_json)[GREATEST(e.fact:source_ref::int, 1) - 1]:url::string   AS source_url,
             TRY_PARSE_JSON(e.references_json)[GREATEST(e.fact:source_ref::int, 1) - 1]:title::string AS citation_title
      FROM exploded e
    ),
    gated AS (
      SELECT r.*,
             r.fact_type || '|' || r.geo_grain || '|' || UPPER(COALESCE(r.geo_name, '')) || '|'
               || UPPER(COALESCE(r.product_family, '')) || '|' || UPPER(COALESCE(r.provider, '')) AS fact_key
      FROM resolved r
      WHERE r.source_url IS NOT NULL
        AND TRIM(r.source_url) <> ''
        AND r.fact_type IS NOT NULL
    )
    SELECT ai_run_id, job_id, merchant, brand_key, country, question_kind,
           fact_type, geo_grain, geo_name, count_basis, product_family, provider,
           value_number, value_text, value_unit, currency, as_of_year,
           source_ref, source_url, citation_title, snippet, confidence,
           :P_MODEL AS extract_model, fact_key
    FROM gated
  ) AS s
  ON  t.ai_run_id = s.ai_run_id
  AND t.job_id    = s.job_id
  AND t.fact_key  = s.fact_key
  WHEN NOT MATCHED THEN INSERT (
      ai_run_id, job_id, merchant, brand_key, country, question_kind,
      fact_type, geo_grain, geo_name, count_basis, product_family, provider,
      value_number, value_text, value_unit, currency, as_of_year,
      source_ref, source_url, citation_title, snippet, confidence,
      extract_model, fact_key
  ) VALUES (
      s.ai_run_id, s.job_id, s.merchant, s.brand_key, s.country, s.question_kind,
      s.fact_type, s.geo_grain, s.geo_name, s.count_basis, s.product_family, s.provider,
      s.value_number, s.value_text, s.value_unit, s.currency, s.as_of_year,
      s.source_ref, s.source_url, s.citation_title, s.snippet, s.confidence,
      s.extract_model, s.fact_key
  );

  v_merged := SQLROWCOUNT;
  RETURN 'OK ai_run_id=' || :P_AI_RUN_ID || ' facts_merged=' || v_merged;
END;
$$;

-- ----------------------------------------------------------------------------
-- Usage (ingestion-time; invoked from the n8n "Cortex extract" node or run here):
--   CALL ...SP_AI_MODE_EXTRACT('ai-20261103-093000');                 -- all rows, default model
--   CALL ...SP_AI_MODE_EXTRACT('ai-20261103-093000', 'claude-sonnet-4-6', 5, FALSE);  -- smoke test 5 rows
-- Verify (every fact carries a citation; nothing sizes):
--   SELECT fact_type, geo_grain, geo_name, value_number, source_url, qualifies_for_sizing
--   FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
--   WHERE ai_run_id = 'ai-20261103-093000' ORDER BY job_id, fact_type;
-- ----------------------------------------------------------------------------


-- ============================================================================
-- SP_AI_MODE_COUNT_BASIS  —  surgical stock-vs-flow backfill for FOOTPRINT_COUNT.
--
-- WHY: facts extracted before count_basis existed cannot tell a TOTAL (current
-- operating stock) from a FLOW number (e.g. Accor/FRANCE "50 hôtels inaugurés
-- cette année" = 50 OPENED this year, not the ~1,600 France total). This proc
-- reads each already-stored FOOTPRINT_COUNT snippet and classifies count_basis
-- with AI_COMPLETE — WITHOUT re-running SerpApi and WITHOUT touching any other
-- fact or fact_type, so the verified 678-fact set is preserved. Idempotent: only
-- rows with count_basis IS NULL are updated; re-runnable in P_LIMIT chunks.
--   P_AI_RUN_ID : NULL = all runs; else restrict to one run
--   P_MODEL     : Cortex model (default claude-sonnet-4-6)
--   P_LIMIT     : 0 = all remaining unclassified; >0 = cap this call (timeout-safe chunking)
-- ============================================================================
CREATE OR REPLACE PROCEDURE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.SP_AI_MODE_COUNT_BASIS(
    P_AI_RUN_ID  VARCHAR DEFAULT NULL,
    P_MODEL      VARCHAR DEFAULT 'claude-sonnet-4-6',
    P_LIMIT      NUMBER  DEFAULT 0
)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Option 1.5: classify count_basis (TOTAL vs OPENINGS_PERIOD/PIPELINE/...) for already-stored FOOTPRINT_COUNT facts via AI_COMPLETE. Preserves all other facts; idempotent on count_basis IS NULL; chunk with P_LIMIT.'
EXECUTE AS CALLER
AS
$$
DECLARE
  v_auth    VARIANT;
  v_updated NUMBER DEFAULT 0;
BEGIN
  -- Cortex access preflight (best-effort; skip silently if EXPLAIN_PRIVILEGES unavailable).
  BEGIN
    SELECT EXPLAIN_PRIVILEGES(statement => 'SELECT AI_COMPLETE(''llama3.1-8b'',''x'')', missing_only => true)
      INTO :v_auth;
    IF (v_auth IS NOT NULL AND v_auth:authorized::BOOLEAN = FALSE) THEN
      RETURN 'CORTEX_ACCESS_DENIED: role cannot call AI_COMPLETE (grant SNOWFLAKE.CORTEX_USER). detail=' || v_auth::VARCHAR;
    END IF;
  EXCEPTION
    WHEN OTHER THEN
      v_auth := NULL;
  END;

  UPDATE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT t
  SET count_basis = UPPER(TRIM(COALESCE(
        TRY_PARSE_JSON(TO_VARCHAR(
          AI_COMPLETE(
            model => :P_MODEL,
            prompt =>
              'A FOOTPRINT_COUNT fact says brand ' || COALESCE(t.merchant, '') || ' has the number '
              || COALESCE(TO_VARCHAR(t.value_number), '?') || ' at ' || COALESCE(t.geo_name, '')
              || ' (' || COALESCE(t.geo_grain, '') || '). Decide WHAT that number counts, using ONLY the SENTENCE. '
              || 'Return JSON {"count_basis": X} where X is exactly one of: '
              || 'TOTAL = the total number CURRENTLY OPERATING there; '
              || 'OPENINGS_PERIOD = outlets opened/added/inaugurated during a period; '
              || 'PIPELINE = planned/announced/under construction/not yet open; '
              || 'CLOSURES = closed/shut; NET_CHANGE = net change over a period; UNKNOWN if the sentence does not say. '
              || 'A sentence like "opened 50 this year" or "20 new stores" is OPENINGS_PERIOD, NEVER TOTAL.'
              || '\n\nSENTENCE: ' || COALESCE(t.snippet, ''),
            model_parameters => { 'temperature': 0, 'max_tokens': 100 },
            response_format => { 'type': 'json', 'schema': {
                'type': 'object',
                'properties': { 'count_basis': { 'type': 'string',
                    'enum': ['TOTAL','OPENINGS_PERIOD','PIPELINE','CLOSURES','NET_CHANGE','UNKNOWN'] } },
                'required': ['count_basis']
            } }
          )
        )):count_basis::string,
        'UNKNOWN')))
  WHERE t.fact_type = 'FOOTPRINT_COUNT'
    AND t.count_basis IS NULL
    AND (:P_AI_RUN_ID IS NULL OR t.ai_run_id = :P_AI_RUN_ID)
    AND ( :P_LIMIT = 0 OR (t.ai_run_id, t.job_id, t.fact_key) IN (
            SELECT ai_run_id, job_id, fact_key
            FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
            WHERE fact_type = 'FOOTPRINT_COUNT'
              AND count_basis IS NULL
              AND (:P_AI_RUN_ID IS NULL OR ai_run_id = :P_AI_RUN_ID)
            ORDER BY job_id, fact_key
            LIMIT :P_LIMIT ) );

  v_updated := SQLROWCOUNT;
  RETURN 'OK count_basis_updated=' || v_updated;
END;
$$;

-- Usage (surgical backfill, chunked for timeout safety):
--   CALL ...SP_AI_MODE_COUNT_BASIS('ai-20261103-095149', 'claude-sonnet-4-6', 80);  -- repeat until 0
-- Verify:
--   SELECT count_basis, COUNT(*) FROM ...LANDING_AI_MODE_FACT
--   WHERE fact_type='FOOTPRINT_COUNT' GROUP BY 1;  -- TOTAL feeds the views; flow is excluded
-- ----------------------------------------------------------------------------
