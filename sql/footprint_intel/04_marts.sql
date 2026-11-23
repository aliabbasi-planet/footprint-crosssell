-- ============================================================================
-- Footprint Intelligence (LIMITED study) — 04: presentation marts
-- DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE (gold layer).
-- Internal backbone now; gap / external-SoW columns are PENDING_EXTERNAL until
-- Phase 2 (Option A / D&B / SerpApi) fills them.
-- ============================================================================

-- MART_BRAND_SOW — brand-level share-of-wallet backbone (served + revenue +
-- rev/store), with external gap/penetration scaffolded for Phase 2.
CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW AS
WITH f AS (
  SELECT brand, vertical,
         SUM(served_stores)                              AS served_stores,
         SUM(served_terminals)                           AS served_terminals,
         SUM(rev_ttm_eur)                                AS rev_ttm_eur,
         SUM(volume_ttm_eur)                             AS volume_ttm_eur,
         COUNT(DISTINCT IFF(served_stores>0,country,NULL)) AS served_countries
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT
  GROUP BY brand, vertical
)
SELECT f.brand, f.vertical, b.enterprise_flag, b.ae_owner,
       f.served_stores, f.served_terminals, f.served_countries,
       ROUND(f.rev_ttm_eur)    AS rev_ttm_eur,
       ROUND(f.volume_ttm_eur) AS volume_ttm_eur,
       IFF(f.served_stores>0, ROUND(f.rev_ttm_eur/f.served_stores), NULL) AS rev_per_store_eur,
       CAST(NULL AS NUMBER)    AS external_sites,     -- Phase 2
       CAST(NULL AS NUMBER)    AS gap_sites,          -- Phase 2
       CAST(NULL AS FLOAT)     AS penetration_pct,    -- Phase 2
       'PENDING_EXTERNAL'      AS sow_state,
       'UNVERIFIED_ASSUMED_EUR' AS currency_status
FROM f JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND b ON b.brand = f.brand;

-- MART_OPERATOR_OPPORTUNITIES — who to contact; cross-brand = warm-intro leverage.
CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_OPPORTUNITIES AS
SELECT operator, brands_served, countries_served, total_sites,
       brands, countries, is_cross_brand_operator,
       TRUE AS planet_already_serves,
       IFF(is_cross_brand_operator,'CROSS_BRAND_WARM_INTRO','SINGLE_BRAND') AS opportunity_type
FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_PORTFOLIO;

-- MART_COMMERCIAL_COVERAGE — AE ownership + gaps (brands with opportunity, no owner).
CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_COMMERCIAL_COVERAGE AS
SELECT b.brand, b.vertical, b.enterprise_flag, b.ae_owner,
       IFF(b.ae_owner IS NULL,'OWNERSHIP_GAP','ASSIGNED') AS coverage_state,
       COALESCE(f.served_stores,0) AS served_stores,
       ROUND(COALESCE(f.rev_ttm_eur,0)) AS rev_ttm_eur
FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND b
LEFT JOIN (
  SELECT brand, SUM(served_stores) AS served_stores, SUM(rev_ttm_eur) AS rev_ttm_eur
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT GROUP BY brand
) f ON f.brand = b.brand;
