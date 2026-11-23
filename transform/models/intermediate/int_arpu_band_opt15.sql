{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_arpu_band_opt15  —  ROBUST ARPU band per merchant x country x vertical.
--
-- Commercial best practice: a mean revenue-per-store (div0(sum, count), as in
-- the legacy int_value_benchmark) is outlier-sensitive and overstates skewed
-- books. This model computes the distribution of observed TTM revenue PER
-- SERVED PAYMENT POINT (UID) and reports a robust band:
--   arpu_p25_eur (low) / arpu_median_eur (base) / arpu_p75_eur (high)
-- plus the mean for continuity with the legacy benchmark.
--
-- GRAIN: per UID = payment point, NOT a physical site (no approved UID->site
--   bridge). Carry that caveat downstream; never treat ARPU-per-point as
--   ARPU-per-site without the grain bridge (int_grain_bridge_opt15).
-- CURRENCY: no currency / net-gross column exists upstream -> UNVERIFIED_ASSUMED_EUR.
-- Revenue is attributed to a merchant via the corrected UID resolution
--   (int_brand_resolution), consistent with the footprint counts.
--
-- Option 1.5 only (tag option15, tier 'B'); the legacy int_value_benchmark is
-- left untouched so the Option A build is unchanged.
-- =============================================================================
with revenue as (
    select
        uid,
        {{ normalize_country('country') }} as country,
        datemonth,
        total_revenue
    from {{ ref('stg_ccl_revenue') }}
),

bounds as (
    select max(datemonth) as max_month from revenue
),

ttm as (
    select r.uid, r.country, r.total_revenue
    from revenue r
    cross join bounds b
    where r.datemonth > dateadd('month', -{{ var('lookback_months', 12) }}, b.max_month)
      and r.total_revenue is not null
),

resolved as (
    select distinct uid, merchant, vertical
    from {{ ref('int_brand_resolution') }}
),

-- Net TTM revenue per served UID (refunds net within the UID). This is the
-- unit whose distribution we summarise; percentiles are taken ACROSS uids.
per_uid as (
    select
        res.merchant,
        res.vertical,
        ttm.country,
        ttm.uid,
        sum(ttm.total_revenue) as uid_ttm_revenue_eur
    from ttm
    join resolved res on ttm.uid = res.uid
    where ttm.country is not null
    group by 1, 2, 3, 4
)

select
    merchant,
    vertical,
    country,
    count(*)                                                                   as revenue_stores,
    round(avg(uid_ttm_revenue_eur), 2)                                         as arpu_mean_eur,
    round(percentile_cont(0.25) within group (order by uid_ttm_revenue_eur), 2) as arpu_p25_eur,
    round(percentile_cont(0.50) within group (order by uid_ttm_revenue_eur), 2) as arpu_median_eur,
    round(percentile_cont(0.75) within group (order by uid_ttm_revenue_eur), 2) as arpu_p75_eur,
    'SOURCE_UID'                                                               as grain,
    'UNVERIFIED_ASSUMED_EUR'                                                   as currency_status,
    'Robust band (P25/median/P75) of observed TTM revenue per served payment point (UID).' as arpu_basis
from per_uid
group by 1, 2, 3
