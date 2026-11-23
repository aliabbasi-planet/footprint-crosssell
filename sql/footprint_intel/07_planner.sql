-- ============================================================================
-- Footprint Intelligence (LIMITED) — 07: SP_FI_PLAN (the Cortex Planner)
-- Anti-brute-force: scores every brand x country cell by a transparent
-- Value-of-Information gate (whitespace x economic-basis x country-reachability),
-- selects the top cells, and uses Cortex AI_COMPLETE to author ONE tailored,
-- vertical-aware search query per cell. Writes them to RESEARCH_JOBS as APPROVED.
-- Native Cortex only — no external key, runnable now. EXECUTE AS CALLER (needs
-- SNOWFLAKE.CORTEX_USER, which the DATA_SCIENTIST role already has).
-- ============================================================================
CREATE OR REPLACE PROCEDURE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_PLAN(
    P_MODEL   VARCHAR DEFAULT 'claude-sonnet-4-5',
    P_TOP_N   NUMBER  DEFAULT 3,        -- jobs per brand (VoI-ranked)
    P_MIN_VOI FLOAT   DEFAULT 0.0,
    P_ENGINE  VARCHAR DEFAULT 'google_ai_mode',
    P_KIND    VARCHAR DEFAULT 'FOOTPRINT_COUNT',
    P_BRAND   VARCHAR DEFAULT NULL      -- NULL = all 25; else scope to one brand (testing)
)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Footprint Intelligence Planner: VoI-gate cells + Cortex-author queries -> RESEARCH_JOBS (APPROVED).'
EXECUTE AS CALLER
AS
$$
DECLARE
  v_n NUMBER DEFAULT 0;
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
    authored AS (
      SELECT s.*,
        CASE country
          WHEN 'AUSTRIA' THEN 'AT' WHEN 'BELGIUM' THEN 'BE' WHEN 'CZECH REPUBLIC' THEN 'CZ'
          WHEN 'DENMARK' THEN 'DK' WHEN 'FINLAND' THEN 'FI' WHEN 'FRANCE' THEN 'FR'
          WHEN 'GERMANY' THEN 'DE' WHEN 'GREECE' THEN 'GR' WHEN 'ICELAND' THEN 'IS'
          WHEN 'IRELAND' THEN 'IE' WHEN 'ITALY' THEN 'IT' WHEN 'LUXEMBOURG' THEN 'LU'
          WHEN 'MONACO' THEN 'MC' WHEN 'NETHERLANDS' THEN 'NL' WHEN 'NORWAY' THEN 'NO'
          WHEN 'POLAND' THEN 'PL' WHEN 'PORTUGAL' THEN 'PT' WHEN 'SPAIN' THEN 'ES'
          WHEN 'SWEDEN' THEN 'SE' WHEN 'SWITZERLAND' THEN 'CH' WHEN 'UNITED KINGDOM' THEN 'GB'
          ELSE NULL END AS region_code,
        LEFT(TRIM(REPLACE(REPLACE(
          AI_COMPLETE(
            model => :P_MODEL,
            prompt =>
              'Write EXACTLY ONE concise web-search question (no preamble, no quotes) to find how many '
              || s.brand || ' '
              || CASE s.vertical
                   WHEN 'Hotels' THEN 'hotels or properties'
                   WHEN 'F&B / QSR' THEN 'outlets, restaurants or cafes'
                   WHEN 'Travel / Mobility' THEN 'rental locations or branches'
                   ELSE 'stores or boutiques' END
              || ' are CURRENTLY OPERATING in ' || INITCAP(s.country)
              || ' right now (the current total, NOT newly opened or planned), '
              || 'and ask for the year and a source URL. Output only the question on one line.',
            model_parameters => { 'temperature': 0, 'max_tokens': 120 }
          ), '\n', ' '), '\r', ' ')), 500) AS query
      FROM selected s
    )
    SELECT UPPER(brand) || '::' || UPPER(country) || '::' || :P_KIND || '::' || :P_ENGINE AS job_id,
           brand, country, region_code, NULL AS search_area, :P_ENGINE AS engine,
           :P_KIND AS question_kind, query, voi_score,
           ROW_NUMBER() OVER (ORDER BY voi_score DESC) AS priority, 'APPROVED' AS status
    FROM authored
  ) s
  ON t.job_id = s.job_id
  WHEN MATCHED THEN UPDATE SET
    query = s.query, voi_score = s.voi_score, priority = s.priority, status = 'APPROVED',
    engine = s.engine, question_kind = s.question_kind, region_code = s.region_code
  WHEN NOT MATCHED THEN INSERT
    (job_id, brand, country, region_code, search_area, engine, question_kind, query, voi_score, priority, status)
    VALUES (s.job_id, s.brand, s.country, s.region_code, s.search_area, s.engine, s.question_kind,
            s.query, s.voi_score, s.priority, s.status);

  v_n := SQLROWCOUNT;
  RETURN 'OK jobs_enqueued=' || v_n;
END;
$$;
