{{ config(alias="MART_BRAND_SCORE") }}

-- Glass-box brand scoring, deliberately transparent and never a probability.
--   reliability_score (0-100): internal economic basis (ln-scaled served stores,
--     saturating near ~1,000 stores) weighted 0.60, plus internal market coverage
--     (served countries / 21) weighted 0.40.
--   priority_score (0-100): measured TTM revenue as a share of the top brand's --
--     a provisional value proxy that holds until the external gap is factored in
--     by the next-best-action mart.
-- The reliability and priority weights live here, in plain arithmetic, so anyone
-- can read exactly how a score is produced.

WITH base AS (
    SELECT brand, vertical, served_stores, served_countries, rev_ttm_eur
    FROM {{ ref('mart_brand_sow') }}
),

scored AS (
    SELECT
        brand, vertical, served_stores, served_countries, rev_ttm_eur,
        ROUND(100 * (0.60 * LEAST(1, LN(1 + served_stores) / LN(1001)) + 0.40 * (served_countries / 21.0))) AS reliability_score,
        ROUND(100 * COALESCE(rev_ttm_eur, 0) / NULLIF(MAX(rev_ttm_eur) OVER (), 0))                          AS priority_score,
        RANK() OVER (ORDER BY rev_ttm_eur DESC NULLS LAST)                                                   AS priority_rank
    FROM base
)

SELECT
    scored.*,
    CASE WHEN reliability_score >= 65 THEN 'High'
         WHEN reliability_score >= 45 THEN 'Medium'
         ELSE 'Low' END AS reliability_tier,
    'INTERNAL_ONLY_PENDING_EXTERNAL'        AS reliability_basis,
    'PROVISIONAL_REVENUE_PROXY_PENDING_GAP' AS priority_basis
FROM scored
