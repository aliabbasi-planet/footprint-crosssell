{{ config(alias="MART_COMMERCIAL_COVERAGE") }}

-- AE ownership coverage: every brand with its owner (or the ownership gap) and
-- its served footprint. Feeds the "assign an owner first" branch of the
-- next-best-action logic.

SELECT
    b.brand, b.vertical, b.enterprise_flag, b.ae_owner,
    IFF(b.ae_owner IS NULL, 'OWNERSHIP_GAP', 'ASSIGNED') AS coverage_state,
    COALESCE(f.served_stores, 0)      AS served_stores,
    ROUND(COALESCE(f.rev_ttm_eur, 0)) AS rev_ttm_eur
FROM {{ ref('dim_brand') }} b
LEFT JOIN (
    SELECT brand, SUM(served_stores) AS served_stores, SUM(rev_ttm_eur) AS rev_ttm_eur
    FROM {{ ref('int_internal_footprint') }}
    GROUP BY brand
) f ON f.brand = b.brand
