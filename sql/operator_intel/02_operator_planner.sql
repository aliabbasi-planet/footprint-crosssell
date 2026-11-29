-- ============================================================================
-- Operator Intelligence — 02: SP_OP_PLAN (the Operator Planner agent)
-- Enqueues ONE localized, official-source-biased operator-discovery question per
-- brand x country cell into RESEARCH_OPERATOR_JOBS, as a PRIMARY job on P_ENGINE and
-- a CORROBORATING job on a different engine (cross-engine corroboration). Covers the
-- whole 25 x 21 grid by default (P_TOP_N = 0 = all 21 countries per brand; the
-- director asked for EXTENSIVE coverage). Done cells are not blindly re-run: a lane is
-- re-queued (attempt +1, max 2, escalated query) only when the cell's latest evidence
-- is ABSTAINED or SINGLE_SOURCE (<2 independent hosts). Native Cortex only.
-- ============================================================================
CREATE OR REPLACE PROCEDURE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_OP_PLAN(
    P_MODEL   VARCHAR DEFAULT 'claude-sonnet-4-5',
    P_ENGINE  VARCHAR DEFAULT 'google_ai_mode',
    P_TOP_N   NUMBER  DEFAULT 0,       -- 0 = all 21 countries per brand; else top-N by served_stores
    P_BRAND   VARCHAR DEFAULT NULL     -- NULL = all 25 brands; else scope to one brand
)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Operator Intelligence Planner: enqueue localized, official-source-biased operator-discovery jobs (brand x country), PRIMARY + CORROBORATING lane; escalate ABSTAINED/SINGLE_SOURCE cells up to attempt 2.'
EXECUTE AS CALLER
AS
$$
DECLARE
  v_n NUMBER DEFAULT 0;
  v_q NUMBER DEFAULT 0;
BEGIN
  MERGE INTO DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_OPERATOR_JOBS t
  USING (
    WITH cells AS (
      SELECT DISTINCT f.brand, f.vertical, f.country, f.served_stores
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT f
      WHERE (:P_BRAND IS NULL OR f.brand = :P_BRAND)
    ),
    selected AS (
      SELECT * FROM cells
      QUALIFY (:P_TOP_N = 0)
           OR (ROW_NUMBER() OVER (PARTITION BY brand ORDER BY served_stores DESC, country) <= :P_TOP_N)
    ),
    lanes AS (
      SELECT 'PRIMARY' AS source_lane, :P_ENGINE AS engine
      UNION ALL
      SELECT 'CORROBORATING', IFF(:P_ENGINE = 'google_ai_mode', 'google', 'google_ai_mode')
    ),
    cand AS (
      SELECT s.brand, s.vertical, s.country, s.served_stores, l.source_lane, l.engine,
             UPPER(s.brand) || '::' || UPPER(s.country) || '::OPERATOR_DISCOVERY::' || l.engine AS job_id
      FROM selected s CROSS JOIN lanes l
    ),
    cur AS (
      SELECT c.*, j.job_id IS NOT NULL AS job_exists, j.status AS cur_status,
             COALESCE(j.attempt_no, 1) AS cur_attempt
      FROM cand c
      LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_OPERATOR_JOBS j ON j.job_id = c.job_id
    ),
    abst AS (
      SELECT r.job_id,
             NULLIF(ARRAY_TO_STRING(REGEXP_SUBSTR_ALL(r.dq_flags, 'ABSTAINED_[A-Z_]+'), '|'), '') AS abstain_reason
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.LANDING_OPERATOR_RAW r
      JOIN cand c ON c.job_id = r.job_id
      QUALIFY ROW_NUMBER() OVER (PARTITION BY r.job_id ORDER BY r.landed_at DESC) = 1
    ),
    ev AS (   -- distinct source hosts per cell from the latest usable operator facts
      SELECT c.brand, c.country,
             COUNT(DISTINCT REGEXP_SUBSTR(LOWER(f.source_url), '^https?://(www\\.)?([^/:?#]+)', 1, 1, 'e', 2)) AS n_hosts
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_OPERATOR_EVIDENCE f
      JOIN cand c ON c.job_id = f.job_id
      WHERE f.operator_name IS NOT NULL AND UPPER(COALESCE(f.relationship_type, 'UNKNOWN')) <> 'UNKNOWN'
      GROUP BY 1, 2
    ),
    cell_done AS (
      SELECT brand, country, MIN(IFF(COALESCE(cur_status, 'NEW') IN ('DONE', 'EXTRACTED'), 1, 0)) = 1 AS all_done
      FROM cur GROUP BY 1, 2
    ),
    weak AS (
      SELECT c.*, a.abstain_reason, d.all_done,
             CASE WHEN a.abstain_reason IS NOT NULL   THEN 'ABSTAINED'
                  WHEN COALESCE(e.n_hosts, 0) < 2     THEN 'SINGLE_SOURCE'
             END AS weak_reason
      FROM cur c
      JOIN cell_done d ON d.brand = c.brand AND d.country = c.country
      LEFT JOIN abst a ON a.job_id = c.job_id
      LEFT JOIN ev e ON e.brand = c.brand AND e.country = c.country
    ),
    decided AS (
      SELECT w.*,
             CASE WHEN NOT w.job_exists                                            THEN 'NEW_LANE'
                  WHEN COALESCE(w.cur_status, 'NEW') NOT IN ('DONE', 'EXTRACTED')  THEN 'REFRESH'
                  WHEN w.all_done AND w.weak_reason IS NOT NULL AND w.cur_attempt < 2 THEN 'ESCALATE'
                  WHEN w.all_done AND w.weak_reason IS NOT NULL                    THEN 'EXHAUST'
                  ELSE 'KEEP' END AS action
      FROM weak w
    ),
    todo AS (
      SELECT brand, vertical, country, MAX(IFF(action = 'ESCALATE', weak_reason, NULL)) AS esc_reason
      FROM decided WHERE action IN ('NEW_LANE', 'REFRESH', 'ESCALATE')
      GROUP BY 1, 2, 3
    ),
    authored AS (
      SELECT t.brand, t.country,
        NULLIF(LEFT(TRIM(REGEXP_REPLACE(REGEXP_REPLACE(
          AI_COMPLETE(
            model => :P_MODEL,
            prompt =>
              'Write EXACTLY ONE concise web-search question (no preamble, no quotes) to find WHO owns and operates '
              || t.brand || ' in ' || INITCAP(t.country) || ': the operating company, '
              || CASE t.vertical
                   WHEN 'Hotels' THEN 'hotel owner, management company or franchise partner'
                   WHEN 'F&B / QSR' THEN 'franchisee or master franchisee'
                   WHEN 'Travel / Mobility' THEN 'operating company or franchise partner'
                   ELSE 'operator, distributor or franchise partner' END
              || ', and its ultimate parent group. '
              || 'Ask whether the brand is company-owned or franchised there, and for a source URL. '
              || 'Write the question in the primary business language of ' || INITCAP(t.country)
              || ' (use English for the United Kingdom and Ireland), but keep the brand name "'
              || t.brand || '" exactly as written. '
              || 'Prefer an official / primary source: the operator''s own website, the brand''s official '
              || 'franchise or press page, or an official company register. '
              || IFF(t.esc_reason IS NULL, '',
                   'This is a RE-QUERY because earlier evidence was '
                   || CASE t.esc_reason WHEN 'ABSTAINED' THEN 'not verifiable against its citation'
                                        ELSE 'from a single source' END
                   || ': insist on an OFFICIAL source and name the master franchisee / parent group explicitly. ')
              || 'Output only the question on one line.',
            model_parameters => { 'temperature': 0, 'max_tokens': 160 }
          ), '(\\r|\\n|---).*$', '', 1, 1, 's'), '\\s+', ' ')), 500), '') AS query
      FROM todo t
    )
    SELECT d.job_id, d.brand, d.country,
           CASE d.country
             WHEN 'AUSTRIA' THEN 'AT' WHEN 'BELGIUM' THEN 'BE' WHEN 'CZECH REPUBLIC' THEN 'CZ'
             WHEN 'DENMARK' THEN 'DK' WHEN 'FINLAND' THEN 'FI' WHEN 'FRANCE' THEN 'FR'
             WHEN 'GERMANY' THEN 'DE' WHEN 'GREECE' THEN 'GR' WHEN 'ICELAND' THEN 'IS'
             WHEN 'IRELAND' THEN 'IE' WHEN 'ITALY' THEN 'IT' WHEN 'LUXEMBOURG' THEN 'LU'
             WHEN 'MONACO' THEN 'MC' WHEN 'NETHERLANDS' THEN 'NL' WHEN 'NORWAY' THEN 'NO'
             WHEN 'POLAND' THEN 'PL' WHEN 'PORTUGAL' THEN 'PT' WHEN 'SPAIN' THEN 'ES'
             WHEN 'SWEDEN' THEN 'SE' WHEN 'SWITZERLAND' THEN 'CH' WHEN 'UNITED KINGDOM' THEN 'GB'
             ELSE NULL END AS region_code,
           NULL AS search_area, d.engine, 'OPERATOR_DISCOVERY' AS question_kind, a.query,
           d.served_stores AS voi_score,
           ROW_NUMBER() OVER (ORDER BY d.served_stores DESC, d.source_lane DESC) AS priority,
           IFF(d.action = 'EXHAUST', d.cur_status, 'APPROVED') AS status,
           d.source_lane,
           CASE d.action WHEN 'NEW_LANE' THEN 1 WHEN 'ESCALATE' THEN d.cur_attempt + 1
                         ELSE d.cur_attempt END AS attempt_no,
           d.abstain_reason,
           CASE d.action WHEN 'NEW_LANE' THEN 'INITIAL'
                         WHEN 'ESCALATE' THEN 'ESCALATED_' || d.weak_reason
                         WHEN 'EXHAUST'  THEN 'EXHAUSTED_' || d.weak_reason END AS escalation_state
    FROM decided d
    LEFT JOIN authored a ON a.brand = d.brand AND a.country = d.country
    WHERE d.action <> 'KEEP'
  ) s
  ON t.job_id = s.job_id
  WHEN MATCHED THEN UPDATE SET
    query = COALESCE(s.query, t.query), voi_score = s.voi_score, priority = s.priority, status = s.status,
    engine = s.engine, question_kind = s.question_kind, region_code = s.region_code,
    source_lane = s.source_lane, attempt_no = s.attempt_no, abstain_reason = s.abstain_reason,
    escalation_state = COALESCE(s.escalation_state, t.escalation_state)
  WHEN NOT MATCHED THEN INSERT
    (job_id, brand, country, region_code, search_area, engine, question_kind, query, voi_score, priority,
     status, source_lane, attempt_no, abstain_reason, escalation_state)
    VALUES (s.job_id, s.brand, s.country, s.region_code, s.search_area, s.engine, s.question_kind, s.query,
            s.voi_score, s.priority, s.status, s.source_lane, s.attempt_no, s.abstain_reason, s.escalation_state);

  v_n := SQLROWCOUNT;
  SELECT COUNT(*) INTO :v_q FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_OPERATOR_JOBS WHERE status = 'APPROVED';
  RETURN 'OK jobs_merged=' || v_n || ' approved_queue=' || v_q;
END;
$$;
