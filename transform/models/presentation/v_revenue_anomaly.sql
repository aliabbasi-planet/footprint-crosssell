{{ config(alias="V_REVENUE_ANOMALY") }}

-- Zero-cost, glass-box sanity check on the internal revenue feed. It never drops
-- or edits data -- it only flags brands whose revenue vs footprint looks
-- inconsistent, so they are reviewed before the figures drive priority:
--   REV_WITHOUT_FOOTPRINT   revenue booked but zero served stores
--   FOOTPRINT_WITHOUT_REV   served stores but no revenue
--   REV_PER_STORE_HIGH/LOW  rev/store is an extreme outlier (>10x or <0.1x the
--                           vertical median among served brands)

WITH base AS (
    SELECT
        brand, vertical,
        COALESCE(served_stores, 0)    AS served_stores,
        COALESCE(served_terminals, 0) AS served_terminals,
        rev_ttm_eur, volume_ttm_eur, rev_per_store_eur
    FROM {{ ref('mart_brand_sow') }}
),

vmed AS (
    SELECT
        b.*,
        MEDIAN(IFF(served_stores > 0 AND rev_per_store_eur > 0, rev_per_store_eur, NULL))
            OVER (PARTITION BY vertical) AS vertical_median_rpp
    FROM base b
),

flagged AS (
    SELECT
        v.*,
        IFF(vertical_median_rpp > 0 AND rev_per_store_eur > 0,
            rev_per_store_eur / vertical_median_rpp, NULL) AS rpp_ratio,
        (rev_ttm_eur > 0 AND served_stores = 0)              AS f_rev_without_footprint,
        (served_stores > 0 AND COALESCE(rev_ttm_eur, 0) <= 0) AS f_footprint_without_rev,
        (served_stores > 0 AND rev_per_store_eur > 0 AND vertical_median_rpp > 0
            AND rev_per_store_eur > 10 * vertical_median_rpp) AS f_rpp_high,
        (served_stores > 0 AND rev_per_store_eur > 0 AND vertical_median_rpp > 0
            AND rev_per_store_eur < 0.1 * vertical_median_rpp) AS f_rpp_low
    FROM vmed v
)

SELECT
    brand, vertical, served_stores, served_terminals, rev_ttm_eur, volume_ttm_eur,
    rev_per_store_eur,
    ROUND(vertical_median_rpp, 2) AS vertical_median_rpp,
    ROUND(rpp_ratio, 2)           AS rpp_ratio,
    f_rev_without_footprint, f_footprint_without_rev, f_rpp_high, f_rpp_low,
    (f_rev_without_footprint OR f_footprint_without_rev OR f_rpp_high OR f_rpp_low) AS revenue_anomaly_flag,
    NULLIF(TRIM(
        IFF(f_rev_without_footprint, 'REV_WITHOUT_FOOTPRINT ', '') ||
        IFF(f_footprint_without_rev, 'FOOTPRINT_WITHOUT_REV ', '') ||
        IFF(f_rpp_high, 'REV_PER_STORE_HIGH_OUTLIER ', '') ||
        IFF(f_rpp_low, 'REV_PER_STORE_LOW_OUTLIER ', '')
    ), '') AS anomaly_reasons
FROM flagged
