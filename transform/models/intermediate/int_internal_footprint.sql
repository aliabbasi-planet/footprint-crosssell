{{ config(alias="INT_INTERNAL_FOOTPRINT") }}

-- The measured internal half of the footprint: served sites, terminals, cities,
-- TTM Planet revenue + processed volume, and revenue-per-store, per brand x
-- country. Served counts come from the CCL customer master, revenue from the
-- curated CCL feed; both are already brand-resolved and country-scoped in
-- staging. Everything is LEFT JOINed onto the full grid so every cell has a row
-- (served = 0 where we are absent). 100% internal -- no external data, no API.

WITH served AS (
    SELECT
        brand,
        country,
        COUNT(DISTINCT address) AS served_stores,
        COUNT(DISTINCT uid)     AS served_terminals,
        COUNT(DISTINCT city)    AS served_cities
    FROM {{ ref('stg_ccl_customer') }}
    WHERE brand IS NOT NULL
    GROUP BY brand, country
),

served_ss AS (
    -- Single-source (3C) served: distinct UIDs from the churn fact, mirroring the
    -- commercial headline count. Separate lane, separate definition.
    SELECT brand, country, COUNT(DISTINCT uid) AS served_singlesource
    FROM {{ ref('stg_ccl_revenue_churn') }}
    GROUP BY brand, country
),

rev AS (
    SELECT
        brand,
        country,
        SUM(total_revenue)      AS rev_ttm_eur,
        SUM(value_transactions) AS volume_ttm_eur,
        SUM(count_transactions) AS txns_ttm
    FROM {{ ref('stg_ccl_revenue') }}
    WHERE brand IS NOT NULL
    GROUP BY brand, country
)

SELECT
    g.brand,
    g.vertical,
    g.country,
    COALESCE(s.served_stores, 0)        AS served_stores,
    COALESCE(s.served_terminals, 0)     AS served_terminals,
    COALESCE(s.served_cities, 0)        AS served_cities,
    COALESCE(ss.served_singlesource, 0) AS served_singlesource,
    COALESCE(r.rev_ttm_eur, 0)      AS rev_ttm_eur,
    COALESCE(r.volume_ttm_eur, 0)   AS volume_ttm_eur,
    COALESCE(r.txns_ttm, 0)         AS txns_ttm,
    IFF(COALESCE(s.served_stores, 0) > 0, r.rev_ttm_eur / s.served_stores, NULL) AS rev_per_store_eur,
    IFF(COALESCE(s.served_stores, 0) > 0, 'SERVED', 'UNSERVED_INTERNAL')         AS internal_state,
    'UNVERIFIED_ASSUMED_EUR' AS currency_status
FROM {{ ref('brand_country_grid') }} g
LEFT JOIN served    s  ON s.brand = g.brand AND s.country = g.country
LEFT JOIN served_ss ss ON ss.brand = g.brand AND ss.country = g.country
LEFT JOIN rev       r  ON r.brand = g.brand AND r.country = g.country
