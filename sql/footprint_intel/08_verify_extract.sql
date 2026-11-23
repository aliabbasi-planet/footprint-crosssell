-- ============================================================================
-- Footprint Intelligence (LIMITED) — 08: SP_FI_EXTRACT (the Cortex Verifier)
-- Grains the landed raw answers into citation-gated facts, telling a COUNTRY TOTAL
-- apart from a GLOBAL total and a stock count apart from a flow ("opened 50 this
-- year"). Mirrors opt15 SP_AI_MODE_EXTRACT: strict JSON schema, source_url resolved
-- from the answer's own references[] and MANDATORY, idempotent per (run, job, fact).
-- Runs on already-landed data (no SerpApi call); non-sizing (qualifies_for_sizing
-- defaults FALSE). The AI call runs HERE at ingestion, never in a dbt/candidate build.
-- ============================================================================
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE (
    run_id        VARCHAR,
    job_id        VARCHAR,
    brand         VARCHAR,
    country       VARCHAR        COMMENT 'Job country (the question was seeded for this country)',
    fact_type     VARCHAR        COMMENT 'FOOTPRINT_COUNT | PRODUCT_PRESENCE | PRODUCT_PROVIDER | REVENUE | DOMAIN | OPERATING_MODEL',
    geo_grain     VARCHAR        COMMENT 'GLOBAL | REGION | COUNTRY | CITY',
    geo_name      VARCHAR        COMMENT 'Place the fact is about (GLOBAL total is NOT the country count)',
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
    extracted_at  TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_fact_external_evidence PRIMARY KEY (run_id, job_id, fact_key)
);

CREATE OR REPLACE PROCEDURE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_EXTRACT(
    P_RUN_ID VARCHAR,
    P_MODEL  VARCHAR DEFAULT 'claude-sonnet-4-5',
    P_LIMIT  NUMBER  DEFAULT 0,
    P_FORCE  BOOLEAN DEFAULT FALSE
)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Footprint Intelligence Verifier: grain LANDING_SERP_RAW -> FACT_EXTERNAL_EVIDENCE via AI_COMPLETE. Citation-gated, non-sizing, idempotent per (run,job,fact).'
EXECUTE AS CALLER
AS
$$
DECLARE
  v_merged NUMBER DEFAULT 0;
BEGIN
  IF (P_FORCE) THEN
    DELETE FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE WHERE run_id = :P_RUN_ID;
  END IF;

  MERGE INTO DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE AS t
  USING (
    WITH raw AS (
      SELECT r.run_id, r.job_id, r.brand, r.country, r.question_kind, r.references_json,
             COALESCE(r.answer_markdown, r.answer_text) AS answer
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.LANDING_SERP_RAW r
      WHERE r.run_id = :P_RUN_ID
        AND COALESCE(r.answer_markdown, r.answer_text) IS NOT NULL
        AND r.references_json IS NOT NULL AND r.references_json <> '[]'
        AND NOT EXISTS (
          SELECT 1 FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE f
          WHERE f.run_id = r.run_id AND f.job_id = r.job_id)
    ),
    capped AS (
      SELECT * FROM raw
      QUALIFY (:P_LIMIT = 0) OR (ROW_NUMBER() OVER (ORDER BY job_id) <= :P_LIMIT)
    ),
    sources AS (
      SELECT c.run_id, c.job_id,
             LISTAGG('[' || (f.index + 1) || '] ' || COALESCE(f.value:title::string, '')
                       || ' -- ' || f.value:url::string, '\n') WITHIN GROUP (ORDER BY f.index) AS sources_block
      FROM capped c, LATERAL FLATTEN(input => TRY_PARSE_JSON(c.references_json)) f
      GROUP BY 1, 2
    ),
    llm AS (
      SELECT c.run_id, c.job_id, c.brand, c.country, c.question_kind, c.references_json,
             AI_COMPLETE(
               model => :P_MODEL,
               prompt =>
                 'You extract ONLY facts explicitly supported by one of the numbered SOURCES below. '
                 || 'Return JSON {"facts":[...]}. For each fact set source_ref to the [n] number of the SOURCE that supports it. '
                 || 'Never invent facts, numbers or URLs. Set geo_grain to GLOBAL, REGION, COUNTRY or CITY and geo_name to the place the fact is about. '
                 || 'Use geo_name="' || c.country || '" ONLY when the text states the fact for ' || c.country
                 || '; a GLOBAL total or a different-country number must NOT be labelled as ' || c.country || '. '
                 || 'fact_type is one of: FOOTPRINT_COUNT (count of outlets/stores/hotels/locations; set value_number and set count_basis: '
                 || 'TOTAL = total CURRENTLY OPERATING at geo_name; OPENINGS_PERIOD = opened/added during a period; '
                 || 'PIPELINE = planned/announced/under construction; CLOSURES = closed; NET_CHANGE = net change; UNKNOWN if unclear. '
                 || 'A sentence like "opened 50 this year" is OPENINGS_PERIOD, NEVER the total), '
                 || 'PRODUCT_PRESENCE (brand offers a capability; product_family in TAX_FREE/DCC/ACQUIRING/GATEWAY/PMS/TOKENIZATION/FRAUD/OTHER), '
                 || 'PRODUCT_PROVIDER (named provider the brand uses; set provider + product_family), '
                 || 'REVENUE (most recent annual revenue; value_number in MILLIONS, currency ISO, value_unit "MILLIONS", as_of_year 4-digit), '
                 || 'DOMAIN (official website domain; value_text), OPERATING_MODEL (company-owned/franchised/mixed; value_text). '
                 || 'Put the exact supporting sentence in snippet. If nothing is supported, return {"facts":[]}.'
                 || '\n\nBRAND: ' || c.brand || '\nJOB_COUNTRY: ' || c.country
                 || '\nQUESTION_KIND: ' || c.question_kind || '\n\nSOURCES:\n' || s.sources_block
                 || '\n\nANSWER:\n' || LEFT(c.answer, 20000),
               model_parameters => { 'temperature': 0, 'max_tokens': 8192 },
               response_format => { 'type': 'json', 'schema': {
                   'type': 'object',
                   'properties': { 'facts': { 'type': 'array', 'items': { 'type': 'object', 'properties': {
                       'fact_type':      { 'type': 'string', 'enum': ['FOOTPRINT_COUNT','PRODUCT_PRESENCE','PRODUCT_PROVIDER','REVENUE','DOMAIN','OPERATING_MODEL'] },
                       'geo_grain':      { 'type': 'string', 'enum': ['GLOBAL','REGION','COUNTRY','CITY'] },
                       'geo_name':       { 'type': 'string' },
                       'count_basis':    { 'type': 'string', 'enum': ['TOTAL','OPENINGS_PERIOD','PIPELINE','CLOSURES','NET_CHANGE','UNKNOWN'] },
                       'product_family': { 'type': 'string', 'enum': ['DCC','ACQUIRING','TOKENIZATION','TAX_FREE','GATEWAY','PMS','FRAUD','OTHER'] },
                       'provider':       { 'type': 'string' },
                       'value_number':   { 'type': 'number' },
                       'value_text':     { 'type': 'string' },
                       'value_unit':     { 'type': 'string' },
                       'currency':       { 'type': 'string' },
                       'as_of_year':     { 'type': 'string' },
                       'source_ref':     { 'type': 'integer' },
                       'snippet':        { 'type': 'string' },
                       'confidence':     { 'type': 'number' }
                     }, 'required': ['fact_type','geo_grain','geo_name','source_ref','snippet'] } } },
                   'required': ['facts'] } }
             ) AS extracted
      FROM capped c JOIN sources s USING (run_id, job_id)
    ),
    exploded AS (
      SELECT l.run_id, l.job_id, l.brand, l.country, l.references_json, fct.value AS fact
      FROM llm l, LATERAL FLATTEN(input => TRY_PARSE_JSON(TO_VARCHAR(l.extracted)):facts) fct
    ),
    resolved AS (
      SELECT e.run_id, e.job_id, e.brand, e.country,
             UPPER(e.fact:fact_type::string)   AS fact_type,
             UPPER(e.fact:geo_grain::string)   AS geo_grain,
             e.fact:geo_name::string           AS geo_name,
             UPPER(e.fact:count_basis::string) AS count_basis,
             e.fact:product_family::string     AS product_family,
             e.fact:provider::string           AS provider,
             TRY_TO_DOUBLE(e.fact:value_number::string) AS value_number,
             e.fact:value_text::string         AS value_text,
             e.fact:value_unit::string         AS value_unit,
             e.fact:currency::string           AS currency,
             e.fact:as_of_year::string         AS as_of_year,
             e.fact:source_ref::int            AS source_ref,
             LEFT(e.fact:snippet::string, 1000) AS snippet,
             TRY_TO_DOUBLE(e.fact:confidence::string) AS confidence,
             TRY_PARSE_JSON(e.references_json)[GREATEST(e.fact:source_ref::int, 1) - 1]:url::string   AS source_url,
             TRY_PARSE_JSON(e.references_json)[GREATEST(e.fact:source_ref::int, 1) - 1]:title::string AS citation_title
      FROM exploded e
    ),
    gated AS (
      SELECT r.*,
             r.fact_type || '|' || r.geo_grain || '|' || UPPER(COALESCE(r.geo_name, '')) || '|'
               || UPPER(COALESCE(r.product_family, '')) || '|' || UPPER(COALESCE(r.provider, '')) AS fact_key
      FROM resolved r
      WHERE r.source_url IS NOT NULL AND TRIM(r.source_url) <> '' AND r.fact_type IS NOT NULL
    )
    SELECT run_id, job_id, brand, country, fact_type, geo_grain, geo_name, count_basis,
           product_family, provider, value_number, value_text, value_unit, currency, as_of_year,
           source_ref, source_url, citation_title, snippet, confidence, :P_MODEL AS extract_model, fact_key
    FROM gated
  ) AS s
  ON t.run_id = s.run_id AND t.job_id = s.job_id AND t.fact_key = s.fact_key
  WHEN NOT MATCHED THEN INSERT
    (run_id, job_id, brand, country, fact_type, geo_grain, geo_name, count_basis, product_family, provider,
     value_number, value_text, value_unit, currency, as_of_year, source_ref, source_url, citation_title,
     snippet, confidence, extract_model, fact_key)
    VALUES (s.run_id, s.job_id, s.brand, s.country, s.fact_type, s.geo_grain, s.geo_name, s.count_basis,
     s.product_family, s.provider, s.value_number, s.value_text, s.value_unit, s.currency, s.as_of_year,
     s.source_ref, s.source_url, s.citation_title, s.snippet, s.confidence, s.extract_model, s.fact_key);

  v_merged := SQLROWCOUNT;
  RETURN 'OK run_id=' || :P_RUN_ID || ' facts_merged=' || v_merged;
END;
$$;
