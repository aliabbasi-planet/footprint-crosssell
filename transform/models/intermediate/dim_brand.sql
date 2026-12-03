{{ config(alias="DIM_BRAND") }}

-- The 191 enterprise brands with their vertical, enriched with the enterprise
-- flag, AE owner, and CRM book-revenue reference carried over for the brands that
-- overlap the legacy study. Brands with no enterprise record are kept and simply
-- flagged UNKNOWN rather than dropped, so the grid always covers the full universe.
--
-- The brand list and verticals are generated from the authoritative workbook by
-- `footprint seeds` (src/footprint/gen_enterprise_seeds.py); edit the workbook and
-- regenerate rather than hand-editing the seed CSVs.

SELECT
    s.brand,
    s.vertical,
    COALESCE(ep.enterprise_flag, 'UNKNOWN') AS enterprise_flag,
    ep.ae_owner,
    ep.internal_ccc_revenue                 AS book_ccc_revenue_ref
FROM {{ ref('seed_brand_vertical') }} s
LEFT JOIN {{ ref('dim_enterprise') }} ep
    ON UPPER(TRIM(ep.brand)) = s.brand
