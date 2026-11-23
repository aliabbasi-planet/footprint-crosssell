-- ============================================================================
-- Footprint Intelligence (LIMITED study) — 03: operator resolution
-- OPERATOR_MAP: the operating entities (SF accounts) we already serve per
--   brand x country, placeholders stripped. "Who we serve" at the operator grain.
-- OPERATOR_PORTFOLIO: operator -> the distinct brands it runs across the 25
--   (surfaces cross-brand operators e.g. Select Service Partner, Welcome Break =
--   one relationship, several brands -> warm-intro leverage).
-- Honest note: SF accounts are a mix of parent operators and store-level rows;
-- deeper store->parent clustering is a D&B/Phase-2 refinement. This Phase-1 layer
-- is 100% internal and surfaces the shared-parent operators that matter.
-- ============================================================================

-- OPERATOR_MAP — operating entities served per brand x country.
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_MAP AS
WITH base AS (
  SELECT DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.RESOLVE_BRAND25(brand,customer_name,sf_account_name) AS brand,
         UPPER(TRIM(country)) AS country,
         TRIM(sf_account_name) AS operator,
         address, uid
  FROM PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER
  WHERE UPPER(TRIM(country)) IN (SELECT country FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY)
)
SELECT brand, country, operator,
       COUNT(DISTINCT address) AS sites,
       COUNT(DISTINCT uid)     AS terminals,
       TRUE                    AS planet_already_serves
FROM base
WHERE brand IS NOT NULL
  AND operator IS NOT NULL AND operator <> ''
  AND NOT ( UPPER(operator) LIKE '%GENERIC ACCOUNT%'
         OR UPPER(operator) LIKE '%DO NOT DELETE%'
         OR UPPER(operator) LIKE 'INDIRECT (%'
         OR UPPER(operator) LIKE 'GENERIC%' )
GROUP BY brand, country, operator;

-- OPERATOR_PORTFOLIO — operator -> brands/countries it runs (cross-brand leverage).
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_PORTFOLIO AS
SELECT operator,
       COUNT(DISTINCT brand)   AS brands_served,
       COUNT(DISTINCT country) AS countries_served,
       SUM(sites)              AS total_sites,
       ARRAY_AGG(DISTINCT brand)   AS brands,
       ARRAY_AGG(DISTINCT country) AS countries,
       IFF(COUNT(DISTINCT brand) >= 2, TRUE, FALSE) AS is_cross_brand_operator
FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_MAP
GROUP BY operator;
