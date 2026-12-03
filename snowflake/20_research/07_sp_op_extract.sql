-- ===========================================================================
-- SP_OP_EXTRACT -- the operator-discovery Verifier.
--
-- Grains LANDING_OPERATOR_RAW answers into citation-gated operator facts in
-- FACT_OPERATOR_EVIDENCE via AI_COMPLETE. Mirrors SP_FI_EXTRACT: strict JSON
-- schema, source_url resolved from the answer's own references[] and MANDATORY,
-- idempotent per (run, job, fact). It deliberately prefers the LOCAL operating
-- company over the global brand owner, so a franchised market resolves to the
-- franchisee, not the brand. An n8n ABSTAINED_OPERATOR flag halves the fact's
-- confidence (never drops it) and is recorded for the planner's escalation.
-- ===========================================================================
CREATE OR REPLACE PROCEDURE ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.SP_OP_EXTRACT(
    P_RUN_ID VARCHAR,
    P_MODEL  VARCHAR DEFAULT '${FOOTPRINT_CORTEX_MODEL}',
    P_LIMIT  NUMBER  DEFAULT 0,
    P_FORCE  BOOLEAN DEFAULT FALSE
)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Operator-discovery Verifier: grain LANDING_OPERATOR_RAW -> FACT_OPERATOR_EVIDENCE via AI_COMPLETE. Citation-gated, idempotent per (run,job,fact).'
EXECUTE AS CALLER
AS
$$
DECLARE
  v_merged NUMBER DEFAULT 0;
BEGIN
  IF (P_FORCE) THEN
    DELETE FROM ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FACT_OPERATOR_EVIDENCE WHERE run_id = :P_RUN_ID;
  END IF;

  MERGE INTO ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FACT_OPERATOR_EVIDENCE AS t
  USING (
    WITH raw AS (
      SELECT r.run_id, r.job_id, r.brand, r.country, r.references_json,
             COALESCE(r.answer_markdown, r.answer_text) AS answer,
             COALESCE(SPLIT_PART(r.job_id, '::', 4), 'ENGINE') AS source_lane,
             NULLIF(ARRAY_TO_STRING(REGEXP_SUBSTR_ALL(r.dq_flags, 'ABSTAINED_[A-Z_]+'), '|'), '') AS abstain_reason
      FROM ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.LANDING_OPERATOR_RAW r
      WHERE r.run_id = :P_RUN_ID
        AND COALESCE(r.answer_markdown, r.answer_text) IS NOT NULL
        AND r.references_json IS NOT NULL AND r.references_json <> '[]'
        AND NOT EXISTS (
          SELECT 1 FROM ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FACT_OPERATOR_EVIDENCE f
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
      SELECT c.run_id, c.job_id, c.brand, c.country, c.references_json, c.source_lane, c.abstain_reason,
             AI_COMPLETE(
               model => :P_MODEL,
               prompt =>
                 'You extract ONLY operator / ownership facts explicitly supported by one of the numbered SOURCES below. '
                 || 'Return JSON {"facts":[...]}. For each fact set source_ref to the [n] number of the SOURCE that supports it. '
                 || 'Never invent operators, company names, parent groups or URLs. '
                 || 'operator_name = the LOCAL company that actually owns, operates, franchises or manages ' || c.brand || ' sites in ' || c.country || ' on the ground (the franchisee, master franchisee, licensee or local management company). '
                 || 'relationship_type is one of: COMPANY_OWNED (the brand owner operates directly), '
                 || 'MASTER_FRANCHISEE (holds the country master franchise), FRANCHISED (a franchisee/operator), '
                 || 'SUB_FRANCHISEE, JOINT_VENTURE, LICENSEE, or UNKNOWN. '
                 || 'CRITICAL: prefer the LOCAL operating company. Do NOT return ' || c.brand || ' itself, or its global brand owner / franchisor, as the operator unless the source EXPLICITLY states the brand owner operates its ' || c.brand || ' sites in ' || c.country || ' DIRECTLY (company-owned) rather than through a franchisee or partner. If ' || c.brand || ' is franchised or run by a partner in ' || c.country || ', operator_name MUST be that partner and relationship_type MUST NOT be COMPANY_OWNED. '
                 || 'parent_group = the ultimate parent / holding group of the operator, if the source names one. '
                 || 'Use geo_name = "' || c.country || '" ONLY when the source states the operator for ' || c.country
                 || '; a global or different-country operator must NOT be labelled as ' || c.country || '. '
                 || 'claimed_sites = number of ' || c.brand || ' sites the source attributes to this operator in that country (omit if not stated). '
                 || 'Put the exact supporting sentence in snippet. If any source names an operating company, franchise partner or parent for ' || c.brand || ' in ' || c.country || ' -- even briefly -- extract it with its [n] source; only return {"facts":[]} when NO source supports any operator.'
                 || '\n\nBRAND: ' || c.brand || '\nCOUNTRY: ' || c.country
                 || '\n\nSOURCES:\n' || s.sources_block || '\n\nANSWER:\n' || LEFT(c.answer, 20000),
               model_parameters => { 'temperature': 0, 'max_tokens': 8192 },
               response_format => { 'type': 'json', 'schema': {
                   'type': 'object',
                   'properties': { 'facts': { 'type': 'array', 'items': { 'type': 'object', 'properties': {
                       'operator_name':     { 'type': 'string' },
                       'relationship_type': { 'type': 'string', 'enum': ['COMPANY_OWNED','MASTER_FRANCHISEE','FRANCHISED','SUB_FRANCHISEE','JOINT_VENTURE','LICENSEE','UNKNOWN'] },
                       'parent_group':      { 'type': 'string' },
                       'geo_name':          { 'type': 'string' },
                       'claimed_sites':     { 'type': 'number' },
                       'as_of_year':        { 'type': 'string' },
                       'source_ref':        { 'type': 'integer' },
                       'snippet':           { 'type': 'string' },
                       'confidence':        { 'type': 'number' }
                     }, 'required': ['operator_name','relationship_type','geo_name','source_ref','snippet'] } } },
                   'required': ['facts'] } }
             ) AS extracted
      FROM capped c JOIN sources s USING (run_id, job_id)
    ),
    exploded AS (
      SELECT l.run_id, l.job_id, l.brand, l.country, l.references_json, l.source_lane, l.abstain_reason,
             fct.value AS fact
      FROM llm l, LATERAL FLATTEN(input => TRY_PARSE_JSON(TO_VARCHAR(l.extracted)):facts) fct
    ),
    resolved AS (
      SELECT e.run_id, e.job_id, e.brand, e.country, e.source_lane, e.abstain_reason,
             e.fact:operator_name::string              AS operator_name,
             UPPER(e.fact:relationship_type::string)   AS relationship_type,
             e.fact:parent_group::string               AS parent_group,
             e.fact:geo_name::string                   AS geo_name,
             TRY_TO_DOUBLE(e.fact:claimed_sites::string) AS claimed_sites,
             e.fact:as_of_year::string                 AS as_of_year,
             e.fact:source_ref::int                    AS source_ref,
             LEFT(e.fact:snippet::string, 1000)        AS snippet,
             IFF(CONTAINS('|' || COALESCE(e.abstain_reason, '') || '|', '|ABSTAINED_OPERATOR|'),
                 ROUND(COALESCE(TRY_TO_DOUBLE(e.fact:confidence::string), 0.5) * 0.5, 3),
                 TRY_TO_DOUBLE(e.fact:confidence::string)) AS confidence,
             TRY_PARSE_JSON(e.references_json)[GREATEST(e.fact:source_ref::int, 1) - 1]:url::string   AS source_url,
             TRY_PARSE_JSON(e.references_json)[GREATEST(e.fact:source_ref::int, 1) - 1]:title::string AS citation_title
      FROM exploded e
    ),
    gated AS (
      SELECT r.*,
             UPPER(COALESCE(r.operator_name, '')) || '|' || COALESCE(r.relationship_type, '') || '|'
               || UPPER(COALESCE(r.parent_group, '')) || '|' || UPPER(COALESCE(r.geo_name, ''))
               || '|' || UPPER(COALESCE(r.source_lane, '')) AS fact_key
      FROM resolved r
      WHERE r.source_url IS NOT NULL AND TRIM(r.source_url) <> ''
        AND r.operator_name IS NOT NULL AND TRIM(r.operator_name) <> ''
    )
    SELECT run_id, job_id, brand, country, geo_name, operator_name, relationship_type, parent_group,
           claimed_sites, as_of_year, source_ref, source_url, citation_title, snippet, confidence,
           :P_MODEL AS extract_model, fact_key, source_lane
    FROM gated
  ) AS s
  ON t.run_id = s.run_id AND t.job_id = s.job_id AND t.fact_key = s.fact_key
  WHEN NOT MATCHED THEN INSERT
    (run_id, job_id, brand, country, geo_name, operator_name, relationship_type, parent_group,
     claimed_sites, as_of_year, source_ref, source_url, citation_title, snippet, confidence,
     extract_model, fact_key, source_lane)
    VALUES (s.run_id, s.job_id, s.brand, s.country, s.geo_name, s.operator_name, s.relationship_type, s.parent_group,
     s.claimed_sites, s.as_of_year, s.source_ref, s.source_url, s.citation_title, s.snippet, s.confidence,
     s.extract_model, s.fact_key, s.source_lane);

  v_merged := SQLROWCOUNT;

  UPDATE ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.RESEARCH_OPERATOR_JOBS j
     SET abstain_reason = a.abstain_reason
    FROM (
      SELECT r.job_id,
             NULLIF(ARRAY_TO_STRING(REGEXP_SUBSTR_ALL(r.dq_flags, 'ABSTAINED_[A-Z_]+'), '|'), '') AS abstain_reason
      FROM ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.LANDING_OPERATOR_RAW r
      WHERE r.job_id IN (SELECT job_id FROM ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.LANDING_OPERATOR_RAW WHERE run_id = :P_RUN_ID)
      QUALIFY ROW_NUMBER() OVER (PARTITION BY r.job_id ORDER BY r.landed_at DESC) = 1
    ) a
   WHERE j.job_id = a.job_id AND NOT EQUAL_NULL(j.abstain_reason, a.abstain_reason);

  RETURN 'OK run_id=' || :P_RUN_ID || ' operator_facts_merged=' || v_merged;
END;
$$;
