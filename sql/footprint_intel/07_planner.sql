-- ============================================================================
-- Footprint Intelligence (LIMITED) — 07: SP_FI_PLAN (the Cortex Planner)
-- Anti-brute-force: scores every brand x country cell by a transparent
-- Value-of-Information gate (whitespace x economic-basis x country-reachability),
-- selects the top cells, and uses Cortex AI_COMPLETE to author ONE tailored,
-- vertical-aware search query per cell — localised to the market's primary language and
-- biased to official/primary sources (store locator, annual report, IR, register) from
-- attempt 1. Each cell gets TWO jobs sharing that query:
-- a PRIMARY job on P_ENGINE and a CORROBORATING job on a different engine (own
-- job_id, so n8n runs it unchanged). Done cells are NOT blindly re-run: a lane is
-- re-queued (attempt_no + 1, max 2, escalated query) only when the cell's latest
-- evidence is ABSTAINED / CONFLICTED / SINGLE_SOURCE, and only once every lane of
-- the cell is DONE; past the max it is marked EXHAUSTED_<why> and left DONE.
-- Native Cortex only — no external key, runnable now. EXECUTE AS CALLER (needs
-- SNOWFLAKE.CORTEX_USER, which the DATA_SCIENTIST role already has).
-- ============================================================================
CREATE OR REPLACE PROCEDURE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_PLAN(
    P_MODEL   VARCHAR DEFAULT 'claude-sonnet-4-5',
    P_TOP_N   NUMBER  DEFAULT 3,        -- cells per brand (VoI-ranked); 2 jobs (lanes) per cell
    P_MIN_VOI FLOAT   DEFAULT 0.0,
    P_ENGINE  VARCHAR DEFAULT 'google_ai_mode',   -- PRIMARY lane engine
    P_KIND    VARCHAR DEFAULT 'FOOTPRINT_COUNT',
    P_BRAND   VARCHAR DEFAULT NULL      -- NULL = all 25; else scope to one brand (testing)
)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Footprint Intelligence Planner: VoI-gate cells + Cortex-author queries -> RESEARCH_JOBS (APPROVED), PRIMARY + CORROBORATING lane per cell; escalates weak evidence up to attempt 2.'
EXECUTE AS CALLER
AS
$$
DECLARE
  v_n NUMBER DEFAULT 0;
  v_q NUMBER DEFAULT 0;
BEGIN
  MERGE INTO DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_JOBS t
  USING (
    WITH bstat AS (
      SELECT brand, MEDIAN(rev_per_store_eur) AS rpe
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT
      WHERE served_stores > 0 GROUP BY brand
    ),
    cstat AS (
      SELECT country, SUM(served_stores) AS c_served
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT GROUP BY country
    ),
    cells AS (
      SELECT f.brand, f.vertical, f.country, f.served_stores,
             IFF(f.served_stores = 0, 1.0, 0.3)          AS whitespace,
             COALESCE(b.rpe, 0)                          AS rpe,
             COALESCE(c.c_served, 0)                     AS c_served
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT f
      LEFT JOIN bstat b ON b.brand = f.brand
      LEFT JOIN cstat c ON c.country = f.country
      WHERE (:P_BRAND IS NULL OR f.brand = :P_BRAND)
    ),
    scored AS (
      SELECT brand, vertical, country, served_stores, whitespace,
             DIV0(rpe, MAX(rpe) OVER ())           AS econ,
             DIV0(c_served, MAX(c_served) OVER ()) AS cwt
      FROM cells
    ),
    voi AS (
      SELECT *, ROUND(0.5*whitespace + 0.3*econ + 0.2*cwt, 4) AS voi_score FROM scored
    ),
    selected AS (
      SELECT * FROM voi
      WHERE voi_score >= :P_MIN_VOI
      QUALIFY ROW_NUMBER() OVER (PARTITION BY brand ORDER BY voi_score DESC, served_stores ASC) <= :P_TOP_N
    ),
    -- CORROBORATING must be a different engine; google_maps is place_id-only, never a count lane.
    lanes AS (
      SELECT 'PRIMARY' AS source_lane, :P_ENGINE AS engine
      UNION ALL
      SELECT 'CORROBORATING', IFF(:P_ENGINE = 'google_ai_mode', 'google', 'google_ai_mode')
    ),
    cand AS (
      SELECT s.brand, s.vertical, s.country, s.voi_score, l.source_lane, l.engine,
             UPPER(s.brand) || '::' || UPPER(s.country) || '::' || :P_KIND || '::' || l.engine AS job_id
      FROM selected s CROSS JOIN lanes l
    ),
    cur AS (
      SELECT c.*, j.job_id IS NOT NULL AS job_exists, j.status AS cur_status,
             COALESCE(j.attempt_no, 1) AS cur_attempt
      FROM cand c
      LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_JOBS j ON j.job_id = c.job_id
    ),
    -- n8n abstain flag of each job's latest answer (ABSTAINED_* never lands in LANDING_SERP_SIGNAL).
    abst AS (
      SELECT r.job_id,
             NULLIF(ARRAY_TO_STRING(REGEXP_SUBSTR_ALL(r.dq_flags, 'ABSTAINED_[A-Z_]+'), '|'), '') AS abstain_reason
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.LANDING_SERP_RAW r
      JOIN cand c ON c.job_id = r.job_id
      QUALIFY ROW_NUMBER() OVER (PARTITION BY r.job_id ORDER BY r.landed_at DESC) = 1
    ),
    -- Latest extracted country-total counts of each job (abstained values are kept, down-weighted, in 08).
    ev AS (
      SELECT c.brand, c.country, f.source_url, f.value_number
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE f
      JOIN cand c ON c.job_id = f.job_id
      WHERE f.fact_type = 'FOOTPRINT_COUNT' AND f.geo_grain = 'COUNTRY'
        AND f.count_basis = 'TOTAL' AND f.value_number IS NOT NULL
      QUALIFY f.run_id = FIRST_VALUE(f.run_id) OVER (PARTITION BY f.job_id ORDER BY f.extracted_at DESC)
    ),
    cell_ev AS (
      SELECT brand, country,
             COUNT(DISTINCT source_url)                                        AS n_sources,
             DIV0(MAX(value_number) - MIN(value_number), MAX(value_number))    AS spread
      FROM ev GROUP BY 1, 2
    ),
    cell_done AS (
      SELECT brand, country,
             MIN(IFF(COALESCE(cur_status, 'NEW') IN ('DONE', 'EXTRACTED'), 1, 0)) = 1 AS all_done
      FROM cur GROUP BY 1, 2
    ),
    weak AS (   -- why this lane's evidence is weak (NULL = good enough); abstain is per lane, the rest per cell
      SELECT c.*, a.abstain_reason, d.all_done,
             CASE WHEN a.abstain_reason IS NOT NULL      THEN 'ABSTAINED'
                  WHEN COALESCE(e.spread, 0) > 0.25      THEN 'CONFLICTED'      -- >25% max-min spread
                  WHEN COALESCE(e.n_sources, 0) < 2      THEN 'SINGLE_SOURCE'   -- <2 distinct URLs (incl. none)
             END AS weak_reason
      FROM cur c
      JOIN cell_done d ON d.brand = c.brand AND d.country = c.country
      LEFT JOIN abst a ON a.job_id = c.job_id
      LEFT JOIN cell_ev e ON e.brand = c.brand AND e.country = c.country
    ),
    decided AS (
      SELECT w.*,
             CASE WHEN NOT w.job_exists                                     THEN 'NEW_LANE'
                  WHEN COALESCE(w.cur_status, 'NEW') NOT IN ('DONE', 'EXTRACTED') THEN 'REFRESH'
                  WHEN w.all_done AND w.weak_reason IS NOT NULL AND w.cur_attempt < 2 THEN 'ESCALATE'
                  WHEN w.all_done AND w.weak_reason IS NOT NULL             THEN 'EXHAUST'
                  ELSE 'KEEP' END AS action    -- KEEP = resolved, or waiting on the cell's other lane
      FROM weak w
    ),
    todo AS (   -- cells needing a (re)written query; one AI call per cell, shared by its lanes
      SELECT brand, vertical, country, MAX(IFF(action = 'ESCALATE', weak_reason, NULL)) AS esc_reason
      FROM decided WHERE action IN ('NEW_LANE', 'REFRESH', 'ESCALATE')
      GROUP BY 1, 2, 3
    ),
    authored AS (
      SELECT t.brand, t.country,
        LEFT(TRIM(REPLACE(REPLACE(
          AI_COMPLETE(
            model => :P_MODEL,
            prompt =>
              'Write EXACTLY ONE concise web-search question (no preamble, no quotes) to find how many '
              || t.brand || ' '
              || CASE t.vertical
                   WHEN 'Hotels' THEN 'hotels or properties'
                   WHEN 'F&B / QSR' THEN 'outlets, restaurants or cafes'
                   WHEN 'Travel / Mobility' THEN 'rental locations or branches'
                   ELSE 'stores or boutiques' END
              || ' are CURRENTLY OPERATING in ' || INITCAP(t.country)
              || ' right now (the current total, NOT newly opened or planned), '
              || 'and ask for the year and a source URL. '
              -- Localisation: author in the market's primary business language for better in-country
              -- recall; keep the brand name verbatim (never translate it). English for UK / Ireland.
              || 'Write the question in the primary business language of ' || INITCAP(t.country)
              || ' (use English for the United Kingdom and Ireland), but keep the brand name "'
              || t.brand || '" exactly as written. '
              -- Authoritative-source bias from the FIRST attempt (Option-A primary sources), not only on re-query.
              || 'Prefer an official / primary source: the brand''s own store locator or site-count page, its '
              || 'latest annual report or investor-relations page, or an official national business register. '
              || IFF(t.esc_reason IS NULL, '',
                   'This is a RE-QUERY because earlier evidence was '
                   || CASE t.esc_reason WHEN 'ABSTAINED'  THEN 'not verifiable against its citation'
                                        WHEN 'CONFLICTED' THEN 'conflicting between sources'
                                        ELSE 'from a single source' END
                   || ': target an OFFICIAL source (the brand''s store locator, annual report or investor '
                   || 'relations page) and ask for its as-of date. ')
              || 'Output only the question on one line.',
            model_parameters => { 'temperature': 0, 'max_tokens': 160 }
          ), '\n', ' '), '\r', ' ')), 500) AS query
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
           NULL AS search_area, d.engine, :P_KIND AS question_kind, a.query, d.voi_score,
           ROW_NUMBER() OVER (ORDER BY d.voi_score DESC, d.source_lane DESC) AS priority,  -- PRIMARY first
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
    (job_id, brand, country, region_code, search_area, engine, question_kind, query, voi_score, priority, status,
     source_lane, attempt_no, abstain_reason, escalation_state)
    VALUES (s.job_id, s.brand, s.country, s.region_code, s.search_area, s.engine, s.question_kind,
            s.query, s.voi_score, s.priority, s.status,
            s.source_lane, s.attempt_no, s.abstain_reason, s.escalation_state);

  v_n := SQLROWCOUNT;
  SELECT COUNT(*) INTO :v_q FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.RESEARCH_JOBS WHERE status = 'APPROVED';
  RETURN 'OK jobs_merged=' || v_n || ' approved_queue=' || v_q;
END;
$$;
