-- ============================================================================
-- Footprint Intelligence (LIMITED study) — 02: internal footprint (CCL)
-- INT_INTERNAL_FOOTPRINT: the MEASURED internal half — served sites, terminals,
-- cities, TTM Planet revenue + processed volume, and rev/store, per brand x country.
-- Source: PROD DIM_CCL_CUSTOMER (served) + CURATED_CCL_REVENUE (revenue), the
-- unified internal master across all 12 source systems. Operator/banner-resolved
-- via RESOLVE_BRAND25 (reused from OPT15). TTM = datemonth >= 2024-04-01.
-- LEFT-joined onto the 525-cell grid so every cell has a row (served=0 where absent).
-- 100% measured / internal — no external data, no API.
-- ============================================================================
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT AS
WITH served AS (
  SELECT brand, country,
         COUNT(DISTINCT address) AS served_stores,
         COUNT(DISTINCT uid)     AS served_terminals,
         COUNT(DISTINCT city)    AS served_cities
  FROM (
    SELECT DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.RESOLVE_BRAND25(brand,customer_name,sf_account_name) AS brand,
           UPPER(TRIM(country)) AS country, address, uid, city
    FROM PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER
    WHERE UPPER(TRIM(country)) IN (SELECT country FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY)
  )
  WHERE brand IS NOT NULL
  GROUP BY brand, country
),
rev AS (
  SELECT brand, country,
         SUM(total_revenue)      AS rev_ttm_eur,
         SUM(value_transactions) AS volume_ttm_eur,
         SUM(count_transactions) AS txns_ttm
  FROM (
    SELECT DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.RESOLVE_BRAND25(brand,cust_name,cust_name) AS brand,
           UPPER(TRIM(country)) AS country, total_revenue, value_transactions, count_transactions
    FROM PROD_PRESENTATION.CURATED.CURATED_CCL_REVENUE
    WHERE datemonth >= '2024-04-01'
      AND UPPER(TRIM(country)) IN (SELECT country FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY)
  )
  WHERE brand IS NOT NULL
  GROUP BY brand, country
)
SELECT g.brand, g.vertical, g.country,
       COALESCE(s.served_stores,0)    AS served_stores,
       COALESCE(s.served_terminals,0) AS served_terminals,
       COALESCE(s.served_cities,0)    AS served_cities,
       COALESCE(r.rev_ttm_eur,0)      AS rev_ttm_eur,
       COALESCE(r.volume_ttm_eur,0)   AS volume_ttm_eur,
       COALESCE(r.txns_ttm,0)         AS txns_ttm,
       IFF(COALESCE(s.served_stores,0) > 0, r.rev_ttm_eur / s.served_stores, NULL) AS rev_per_store_eur,
       IFF(COALESCE(s.served_stores,0) > 0, 'SERVED', 'UNSERVED_INTERNAL')         AS internal_state,
       'UNVERIFIED_ASSUMED_EUR' AS currency_status
FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.BRAND_COUNTRY_GRID g
LEFT JOIN served s ON s.brand = g.brand AND s.country = g.country
LEFT JOIN rev    r ON r.brand = g.brand AND r.country = g.country;
