{{ config(alias="MART_BRAND_SOW") }}

-- Brand-level share-of-wallet backbone: served sites/terminals, TTM revenue and
-- volume, rev/store, and -- where external facts exist -- the external estate,
-- gap, penetration, and illustrative gap value. Brands with no external evidence
-- yet are flagged PENDING_EXTERNAL rather than dropped.

WITH fin AS (
    SELECT
        brand, vertical,
        SUM(served_stores)       AS served_stores,
        SUM(served_terminals)    AS served_terminals,
        SUM(served_singlesource) AS served_singlesource,
        SUM(rev_ttm_eur)         AS rev_ttm_eur,
        SUM(volume_ttm_eur)      AS volume_ttm_eur,
        COUNT(DISTINCT IFF(served_stores > 0, country, NULL)) AS served_countries
    FROM {{ ref('int_internal_footprint') }}
    GROUP BY brand, vertical
),

ext AS (
    SELECT brand, SUM(external_sites) AS external_sites, COUNT(*) AS ext_countries
    FROM {{ ref('int_external_footprint') }}
    GROUP BY brand
),

gp AS (
    SELECT brand,
           SUM(gap_sites) AS gap_sites,
           SUM(gap_value_illustrative_eur) AS gap_value_eur,
           SUM(gap_sites_singlesource) AS gap_sites_singlesource,
           SUM(gap_value_illustrative_eur_singlesource) AS gap_value_singlesource
    FROM {{ ref('mart_gap_cell') }}
    GROUP BY brand
)

SELECT
    fin.brand, fin.vertical, b.enterprise_flag, b.ae_owner,
    fin.served_stores, fin.served_terminals, fin.served_singlesource, fin.served_countries,
    ROUND(fin.rev_ttm_eur)    AS rev_ttm_eur,
    ROUND(fin.volume_ttm_eur) AS volume_ttm_eur,
    IFF(fin.served_stores > 0, ROUND(fin.rev_ttm_eur / fin.served_stores), NULL) AS rev_per_store_eur,
    ext.external_sites,
    gp.gap_sites,
    IFF(ext.external_sites > 0, LEAST(ROUND(100.0 * fin.served_stores / ext.external_sites, 1), 100.0), NULL) AS penetration_pct,
    ROUND(gp.gap_value_eur) AS gap_value_illustrative_eur,
    gp.gap_sites_singlesource,
    IFF(ext.external_sites > 0, LEAST(ROUND(100.0 * fin.served_singlesource / ext.external_sites, 1), 100.0), NULL) AS penetration_pct_singlesource,
    ROUND(gp.gap_value_singlesource) AS gap_value_illustrative_eur_singlesource,
    IFF(ext.external_sites IS NULL, 'PENDING_EXTERNAL', 'EXTERNAL_PRESENT') AS sow_state,
    'UNVERIFIED_ASSUMED_EUR' AS currency_status
FROM fin
JOIN {{ ref('dim_brand') }} b ON b.brand = fin.brand
LEFT JOIN ext ON ext.brand = fin.brand
LEFT JOIN gp  ON gp.brand  = fin.brand
