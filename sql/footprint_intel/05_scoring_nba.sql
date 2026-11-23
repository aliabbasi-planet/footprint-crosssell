-- ============================================================================
-- Footprint Intelligence (LIMITED study) — 05: scoring & next best action
-- Glass-box, reliability-gated. Phase-1 scoring is INTERNAL-only and honestly
-- flagged PENDING_EXTERNAL: priority uses measured revenue as the value proxy
-- until the external gap lands (Phase 2); reliability reflects internal economic
-- basis + internal coverage.
-- ============================================================================

-- MART_BRAND_SCORE — reliability index (0-100) + provisional priority (0-100).
CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SCORE AS
WITH base AS (
  SELECT brand, vertical, served_stores, served_countries, rev_ttm_eur
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW
),
scored AS (
  SELECT brand, vertical, served_stores, served_countries, rev_ttm_eur,
         ROUND(100*(0.60*LEAST(1, LN(1+served_stores)/LN(1001)) + 0.40*(served_countries/21.0))) AS reliability_score,
         ROUND(100*COALESCE(rev_ttm_eur,0)/NULLIF(MAX(rev_ttm_eur) OVER (),0))                   AS priority_score,
         RANK() OVER (ORDER BY rev_ttm_eur DESC NULLS LAST)                                      AS priority_rank
  FROM base
)
SELECT scored.*,
       CASE WHEN reliability_score>=65 THEN 'High'
            WHEN reliability_score>=45 THEN 'Medium' ELSE 'Low' END AS reliability_tier,
       'INTERNAL_ONLY_PENDING_EXTERNAL'        AS reliability_basis,
       'PROVISIONAL_REVENUE_PROXY_PENDING_GAP' AS priority_basis
FROM scored;

-- MART_NEXT_BEST_ACTION — per brand: who to contact, warm-intro operator, scores, action.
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
)
SELECT w.brand, w.vertical, w.enterprise_flag, w.ae_owner, cov.coverage_state,
       w.served_stores, w.served_countries, w.rev_ttm_eur, w.rev_per_store_eur,
       sc.reliability_score, sc.reliability_tier, sc.priority_score, sc.priority_rank,
       t.top_cross_brand_operator, t.operator_brand_count,
       CASE
         WHEN w.ae_owner IS NULL
           THEN 'Assign an AE owner (ownership gap), then review expansion'
         WHEN t.top_cross_brand_operator IS NOT NULL
           THEN 'Warm intro via ' || t.top_cross_brand_operator
                || ' (already serves ' || t.operator_brand_count || ' of our brands)'
         ELSE 'Review for expansion; external gap pending (Phase 2)'
       END AS recommended_action,
       'PROVISIONAL_PENDING_EXTERNAL' AS nba_state
FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW w
JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SCORE sc ON sc.brand = w.brand
JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_COMMERCIAL_COVERAGE cov ON cov.brand = w.brand
LEFT JOIN topop t ON t.brand = w.brand;
