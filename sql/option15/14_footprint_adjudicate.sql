-- Footprint Adjudication: Multi-source adjudication with Cortex AI
-- Run: Execute this entire file in Snowflake

CREATE OR REPLACE PROCEDURE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.SP_FOOTPRINT_ADJUDICATE(
    P_TIER3_RUN VARCHAR DEFAULT 'tier3-eu-%',
    P_FUSION_RUN VARCHAR DEFAULT 'fusion-%',
    P_MODEL VARCHAR DEFAULT 'claude-sonnet-4-6'
)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT = 'Adjudicate store counts from multiple sources using Cortex AI_COMPLETE.'
AS
DECLARE
    row_count NUMBER;
    with_count NUMBER;
BEGIN
    -- Step 1: Collect all candidates from all sources
    CREATE OR REPLACE TEMPORARY TABLE _fp_candidates AS
    WITH
    ai_mode AS (
        SELECT UPPER(TRIM(merchant)) AS brand, UPPER(TRIM(geo_name)) AS country,
               value_number AS store_count, confidence, source_url, 'AI_MODE' AS source_name
        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
        WHERE ai_run_id LIKE :P_TIER3_RUN
          AND fact_type = 'FOOTPRINT_COUNT' AND geo_grain = 'COUNTRY' AND count_basis = 'TOTAL'
          AND value_number IS NOT NULL AND value_number > 0
        QUALIFY ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(merchant)), UPPER(TRIM(geo_name))
            ORDER BY confidence DESC NULLS LAST, value_number DESC) = 1
    ),
    planet AS (
        SELECT CASE WHEN UPPER(TRIM(merchant)) = 'BURGER KING / KING FOODS' THEN 'BURGER KING'
                    ELSE UPPER(TRIM(merchant)) END AS brand,
               UPPER(TRIM(country)) AS country,
               CASE WHEN UPPER(TRIM(merchant)) IN ('MARRIOTT','SCANDIC HOTELS','RADISSON','IHG HOTELS',
                         'NH HOTEL GROUP','ROSEWOOD HOTELS','MANDARIN ORIENTAL')
                      THEN ROUND(internal_stores / 1.5)
                    WHEN UPPER(TRIM(merchant)) IN ('LUXOTTICA','DOLCE & GABBANA','SUBDUED')
                      THEN ROUND(internal_stores / 5.0)
                    ELSE ROUND(internal_stores / 3.0) END AS store_count,
               0.5 AS confidence, NULL AS source_url, 'PLANET_ESTIMATE' AS source_name
        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.INT_INTERNAL_FOOTPRINT
        WHERE internal_stores > 0
    ),
    eu AS (
        SELECT UPPER(TRIM(country_canonical)) AS country
        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.DIM_COUNTRY_REGION
        WHERE region = 'EUROPE'
    ),
    brands AS (
        SELECT UPPER(TRIM(brand)) AS brand
        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.BENCHMARK_BRANDS
    )
    SELECT c.* FROM (
        SELECT * FROM ai_mode
        UNION ALL
        SELECT * FROM planet
    ) c
    INNER JOIN eu ON c.country = eu.country
    INNER JOIN brands ON c.brand = brands.brand;

    -- Append Tier 4 Google search results if available
    INSERT INTO _fp_candidates
    SELECT brand, country, extracted_count, confidence, source_url, 'GOOGLE_SEARCH'
    FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_GOOGLE_SEARCH_RAW
    WHERE run_id LIKE :P_FUSION_RUN AND search_type = 'GOOGLE_SEARCH' AND extracted_count > 0;

    -- Step 2: Clear and rebuild adjudicated table
    DELETE FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_ADJUDICATED;

    -- Step 3: Adjudicate each brand x country with AI_COMPLETE
    INSERT INTO DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_ADJUDICATED
        (brand, country, adjudicated_store_count, source_winner, confidence,
         source_url, planet_terminals, planet_est_stores, gap, coverage_category,
         all_candidates_json, adjudication_reasoning)
    WITH grouped AS (
        SELECT brand, country,
               ARRAY_AGG(OBJECT_CONSTRUCT(
                   'source', source_name, 'count', store_count,
                   'confidence', confidence
               )) AS candidates
        FROM _fp_candidates
        GROUP BY brand, country
    ),
    adjudicated AS (
        SELECT g.brand, g.country, g.candidates,
               AI_COMPLETE(:P_MODEL,
                   'Pick the most credible store count for ' || g.brand || ' in ' || g.country
                   || '. CANDIDATES: ' || g.candidates::VARCHAR
                   || '. RULES: Reject hotel room counts (>500). Reject car fleet sizes (>1000). '
                   || 'If 10x larger than others, reject. Prefer Wikipedia sources. '
                   || 'Reply ONLY JSON: {"count":<number>,"source":"<name>","confidence":<0-1>,"reasoning":"<sentence>"}'
               ) AS ai_resp
        FROM grouped g
    ),
    parsed AS (
        SELECT a.brand, a.country,
               TRY_CAST(TRY_PARSE_JSON(a.ai_resp):count AS NUMBER) AS adj_count,
               TRY_PARSE_JSON(a.ai_resp):source::VARCHAR AS src_winner,
               TRY_CAST(TRY_PARSE_JSON(a.ai_resp):confidence AS FLOAT) AS conf,
               TRY_PARSE_JSON(a.ai_resp):reasoning::VARCHAR AS reasoning,
               a.candidates::VARCHAR AS all_cands
        FROM adjudicated a
    ),
    planet_ref AS (
        SELECT CASE WHEN UPPER(TRIM(merchant)) = 'BURGER KING / KING FOODS' THEN 'BURGER KING'
                    ELSE UPPER(TRIM(merchant)) END AS brand,
               UPPER(TRIM(country)) AS country,
               internal_stores AS terminals,
               CASE WHEN UPPER(TRIM(merchant)) IN ('MARRIOTT','SCANDIC HOTELS','RADISSON','IHG HOTELS',
                         'NH HOTEL GROUP','ROSEWOOD HOTELS','MANDARIN ORIENTAL')
                      THEN ROUND(internal_stores / 1.5)
                    WHEN UPPER(TRIM(merchant)) IN ('LUXOTTICA','DOLCE & GABBANA','SUBDUED')
                      THEN ROUND(internal_stores / 5.0)
                    ELSE ROUND(internal_stores / 3.0) END AS est_stores
        FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.INT_INTERNAL_FOOTPRINT
        WHERE internal_stores > 0
    )
    SELECT p.brand, p.country, p.adj_count, p.src_winner, p.conf,
           (SELECT c.source_url FROM _fp_candidates c
            WHERE c.brand = p.brand AND c.country = p.country
              AND c.source_name = p.src_winner LIMIT 1),
           pr.terminals, pr.est_stores,
           GREATEST(COALESCE(p.adj_count, 0) - COALESCE(pr.est_stores, 0), 0),
           CASE WHEN p.adj_count > 0 AND COALESCE(pr.terminals, 0) = 0 THEN 'WHITESPACE'
                WHEN COALESCE(pr.terminals, 0) > 0 THEN 'DEPTH'
                ELSE 'NO_EXTERNAL' END,
           p.all_cands, p.reasoning
    FROM parsed p
    LEFT JOIN planet_ref pr ON p.brand = pr.brand AND p.country = pr.country;

    -- Step 4: Report
    row_count := (SELECT COUNT(*) FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_ADJUDICATED);
    with_count := (SELECT COUNT(*) FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_ADJUDICATED WHERE adjudicated_store_count IS NOT NULL);
    RETURN 'Adjudicated ' || :row_count || ' brand x country pairs (' || :with_count || ' with store counts)';
END;
