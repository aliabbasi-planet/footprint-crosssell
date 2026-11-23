-- ============================================================================
-- Footprint Intelligence (LIMITED) — 09: reconcile + gap marts
-- Turns citation-gated facts into the gap/share-of-wallet layer. Only COUNTRY-grain
-- TOTAL counts for in-scope brands/countries become external footprint; GLOBAL
-- totals and flow numbers (openings/pipeline) are excluded by construction.
-- The marts LEFT JOIN external, so they degrade gracefully to PENDING_EXTERNAL
-- where no fact exists yet and auto-populate where one does.
-- ============================================================================

-- Source-authority tier for a citation URL (brand-aware): HIGH / MEDIUM / LOW.
-- HIGH = official brand domain, investor/filing, company register, .gov.
-- LOW  = scrapers / social / blogs / marketing aggregators (flagged for review).
CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_SOURCE_TIER(url STRING, brand STRING)
RETURNS STRING
AS
$$
  CASE
    WHEN url IS NULL OR TRIM(url) = '' THEN 'LOW'
    WHEN REGEXP_LIKE(LOWER(url), '.*(scrapehero|statbase|companyprospect|sad-marketing|instagram|facebook|tiktok|pinterest|twitter|blogspot|wordpress|medium\\.com|/blog|/forum).*') THEN 'LOW'
    WHEN REGEXP_LIKE(LOWER(url), '.*(sec\\.gov|data\\.sec\\.gov|companieshouse|bundesanzeiger|/investor|investor\\.|annualreport|/annual|press-release|news-release|\\.gov/|/register|registo).*') THEN 'HIGH'
    WHEN LENGTH(REGEXP_REPLACE(LOWER(brand), '[^a-z]', '')) >= 5
         AND CONTAINS(LOWER(url), LEFT(REGEXP_REPLACE(LOWER(brand), '[^a-z]', ''), 7)) THEN 'HIGH'
    ELSE 'MEDIUM'
  END
$$;

-- INT_EXTERNAL_FOOTPRINT — one reconciled external site count per brand x country,
-- preferring the HIGHEST-AUTHORITY source (then recency, then confidence).
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_EXTERNAL_FOOTPRINT AS
WITH cand AS (
  SELECT e.brand, UPPER(TRIM(e.geo_name)) AS country, e.value_number AS ext,
         e.confidence, e.as_of_year, e.source_url,
         DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_SOURCE_TIER(e.source_url, e.brand) AS src_tier
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE e
  WHERE e.fact_type = 'FOOTPRINT_COUNT' AND e.geo_grain = 'COUNTRY'
    AND e.count_basis = 'TOTAL' AND e.value_number IS NOT NULL
),
inscope AS (
  SELECT c.* FROM cand c
  JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY d ON d.country = c.country
  JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND   b ON b.brand   = c.brand
),
ranked AS (
  SELECT *,
         ROW_NUMBER() OVER (PARTITION BY brand, country
           ORDER BY (CASE src_tier WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END) DESC,
                    TRY_TO_NUMBER(as_of_year) DESC NULLS LAST, confidence DESC NULLS LAST) AS rn,
         COUNT(DISTINCT source_url) OVER (PARTITION BY brand, country) AS n_sources,
         MIN(ext)    OVER (PARTITION BY brand, country) AS ext_low,
         MAX(ext)    OVER (PARTITION BY brand, country) AS ext_high,
         MEDIAN(ext) OVER (PARTITION BY brand, country) AS ext_median
  FROM inscope
)
SELECT brand, country,
       ext        AS external_sites,
       ext_low    AS external_sites_low,
       ext_high   AS external_sites_high,
       ext_median AS external_sites_median,
       n_sources, source_url, as_of_year,
       src_tier   AS source_tier,
       CASE
         WHEN src_tier = 'LOW'  THEN 'LOW_SOURCE_REVIEW'
         WHEN n_sources >= 2    THEN 'CORROBORATED'
         WHEN src_tier = 'HIGH' THEN 'HIGH_AUTHORITY'
         ELSE 'SINGLE_SOURCE'
       END AS external_reliability
FROM ranked WHERE rn = 1;

-- MART_GAP_CELL — brand x country whitespace/depth with illustrative opportunity value.
CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL AS
WITH brpe AS (
  SELECT brand, MEDIAN(rev_per_store_eur) AS brand_rpe
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT
  WHERE served_stores > 0 GROUP BY brand
)
SELECT g.brand, g.vertical, g.country,
       COALESCE(f.served_stores, 0)                         AS served_stores,
       f.rev_per_store_eur,
       COALESCE(f.rev_per_store_eur, br.brand_rpe)          AS rpe_used,
       e.external_sites, e.external_sites_low, e.external_sites_high,
       e.n_sources, e.source_url, e.as_of_year, e.external_reliability, e.source_tier,
       CASE WHEN e.external_sites IS NULL THEN NULL
            ELSE GREATEST(e.external_sites - COALESCE(f.served_stores, 0), 0) END AS gap_sites,
       CASE WHEN e.external_sites IS NULL OR e.external_sites = 0 THEN NULL
            ELSE ROUND(100.0 * COALESCE(f.served_stores, 0) / e.external_sites, 1) END AS penetration_pct,
       CASE WHEN e.external_sites IS NULL           THEN 'NO_EXTERNAL'
            WHEN COALESCE(f.served_stores,0) = 0    THEN 'WHITESPACE'
            WHEN f.served_stores < e.external_sites THEN 'PARTIAL'
            ELSE 'SATURATED' END                              AS coverage_state,
       CASE WHEN e.external_sites IS NULL OR COALESCE(f.rev_per_store_eur, br.brand_rpe) IS NULL THEN NULL
            ELSE ROUND(GREATEST(e.external_sites - COALESCE(f.served_stores,0), 0)
                       * COALESCE(f.rev_per_store_eur, br.brand_rpe)) END AS gap_value_illustrative_eur
FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.BRAND_COUNTRY_GRID g
LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT f ON f.brand = g.brand AND f.country = g.country
LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_EXTERNAL_FOOTPRINT e ON e.brand = g.brand AND e.country = g.country
LEFT JOIN brpe br ON br.brand = g.brand;

-- MART_BRAND_SOW — rebuilt: now external-aware (gap/penetration populate where facts exist).
CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW AS
WITH fin AS (
  SELECT brand, vertical, SUM(served_stores) AS served_stores, SUM(served_terminals) AS served_terminals,
         SUM(rev_ttm_eur) AS rev_ttm_eur, SUM(volume_ttm_eur) AS volume_ttm_eur,
         COUNT(DISTINCT IFF(served_stores > 0, country, NULL)) AS served_countries
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT GROUP BY brand, vertical
),
ext AS (
  SELECT brand, SUM(external_sites) AS external_sites, COUNT(*) AS ext_countries
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_EXTERNAL_FOOTPRINT GROUP BY brand
),
gp AS (
  SELECT brand, SUM(gap_sites) AS gap_sites, SUM(gap_value_illustrative_eur) AS gap_value_eur
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL GROUP BY brand
)
SELECT fin.brand, fin.vertical, b.enterprise_flag, b.ae_owner,
       fin.served_stores, fin.served_terminals, fin.served_countries,
       ROUND(fin.rev_ttm_eur) AS rev_ttm_eur, ROUND(fin.volume_ttm_eur) AS volume_ttm_eur,
       IFF(fin.served_stores > 0, ROUND(fin.rev_ttm_eur / fin.served_stores), NULL) AS rev_per_store_eur,
       ext.external_sites,
       gp.gap_sites,
       IFF(ext.external_sites > 0, ROUND(100.0 * fin.served_stores / ext.external_sites, 1), NULL) AS penetration_pct,
       ROUND(gp.gap_value_eur) AS gap_value_illustrative_eur,
       IFF(ext.external_sites IS NULL, 'PENDING_EXTERNAL', 'EXTERNAL_PRESENT') AS sow_state,
       'UNVERIFIED_ASSUMED_EUR' AS currency_status
FROM fin
JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND b ON b.brand = fin.brand
LEFT JOIN ext ON ext.brand = fin.brand
LEFT JOIN gp  ON gp.brand  = fin.brand;

-- MART_NEXT_BEST_ACTION — rebuilt: gap-aware priority + external-grounded actions.
CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_NEXT_BEST_ACTION AS
WITH topop AS (
  SELECT brand, operator AS top_cross_brand_operator, brands_served AS operator_brand_count
  FROM (
    SELECT m.brand, m.operator, m.sites, p.brands_served,
           ROW_NUMBER() OVER (PARTITION BY m.brand ORDER BY m.sites DESC, p.brands_served DESC) AS rn
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_MAP m
    JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_PORTFOLIO p ON p.operator = m.operator
    WHERE p.is_cross_brand_operator
  ) WHERE rn = 1
),
gp AS (
  SELECT brand, SUM(gap_sites) AS gap_sites, SUM(gap_value_illustrative_eur) AS gap_value_eur,
         COUNT_IF(external_sites IS NOT NULL) AS ext_cells,
         COUNT_IF(external_reliability = 'LOW_SOURCE_REVIEW') AS low_source_cells
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL GROUP BY brand
)
SELECT w.brand, w.vertical, w.enterprise_flag, w.ae_owner, cov.coverage_state,
       w.served_stores, w.served_countries, w.rev_ttm_eur, w.rev_per_store_eur,
       gp.gap_sites, ROUND(gp.gap_value_eur) AS gap_value_illustrative_eur, gp.low_source_cells,
       sc.reliability_score, sc.reliability_tier,
       COALESCE(gp.gap_value_eur, w.rev_ttm_eur) AS priority_value,
       RANK() OVER (ORDER BY COALESCE(gp.gap_value_eur, w.rev_ttm_eur) DESC NULLS LAST) AS priority_rank,
       t.top_cross_brand_operator, t.operator_brand_count,
       CASE
         WHEN w.ae_owner IS NULL
           THEN 'Assign an AE owner (ownership gap), then pursue the gap'
         WHEN gp.gap_sites IS NOT NULL AND t.top_cross_brand_operator IS NOT NULL
           THEN 'Pursue ~' || gp.gap_sites || ' unserved sites; warm intro via '
                || t.top_cross_brand_operator || ' (runs ' || t.operator_brand_count || ' of our brands)'
         WHEN gp.gap_sites IS NOT NULL
           THEN 'Pursue ~' || gp.gap_sites || ' unserved sites (external-grounded)'
         WHEN t.top_cross_brand_operator IS NOT NULL
           THEN 'Warm intro via ' || t.top_cross_brand_operator
                || ' (runs ' || t.operator_brand_count || ' of our brands); external gap pending'
         ELSE 'Review for expansion; external gap pending (Phase 2)'
       END AS recommended_action,
       IFF(gp.ext_cells > 0, 'EXTERNAL_GROUNDED', 'PROVISIONAL_PENDING_EXTERNAL') AS nba_state
FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW w
JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SCORE sc ON sc.brand = w.brand
JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_COMMERCIAL_COVERAGE cov ON cov.brand = w.brand
LEFT JOIN topop t ON t.brand = w.brand
LEFT JOIN gp ON gp.brand = w.brand;
