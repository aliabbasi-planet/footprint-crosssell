{{ config(materialized='table', tags=['footprint_v2']) }}

-- =============================================================================
-- int_benchmark_v2  —  benchmark DIAGNOSTICS per merchant x country x product.
--
-- Two DISTINCT revenue figures live here, never to be conflated:
--
-- 1. observed_annual_rate_* — Planet's OWN realised annual revenue per active
--    payment point (and per reporting UID) at this cell's grain, annualised over
--    the window. These are ACTUAL, reproducible unit economics (currency assumed
--    EUR). They are a realised rate, NOT an independently-verified comparable
--    benchmark, and must NEVER be multiplied by a physical-site count: the grain
--    is the source UID (payment point), so size any expansion in payment points.
--    rate_support_status flags cells with too few reporting UIDs to be stable.
--
-- 2. comparable_*_rate_eur — the Finance-grade comparable cohort rate = reconciled
--    product revenue / independently verified eligible site-month exposure over
--    identical sites, products and months. No independent exposure source exists
--    (a UID-month without a revenue row is missing, not zero), UIDs are payment
--    points rather than physical sites, and currency / net-gross / month
--    completeness are not established upstream. So every comparable rate stays
--    NULL with benchmark_status = WITHHELD and the exact reasons.
--
-- The p50/p90/stddev figures describe the dispersion of the EXISTING cohort; they
-- are not a forecast interval for a new point.
--
-- The grid is driven by SERVED countries x the merchant's observed products, so
-- a served country with no revenue rows (e.g. a missing feed) appears as
-- revenue_status = NO_REVENUE_ROWS with NULL revenue - never as zero.
-- Window: the common reference window of int_revenue_uid_product_month.
-- =============================================================================

with fact as (
    select *
    from {{ ref('int_revenue_uid_product_month') }}
    where in_common_window
),

window_bounds as (
    select
        max(window_start)      as window_start,
        max(window_end)        as window_end,
        max(data_through_max)  as data_through_max
    from {{ ref('int_revenue_uid_product_month') }}
),

product_through as (
    select product, max(product_data_through) as product_data_through
    from {{ ref('int_revenue_uid_product_month') }}
    group by 1
),

unique_rows as (
    select *
    from fact
    where attribution_status = 'UNIQUE_MERCHANT'
      and is_country_attributable
),

served as (
    select merchant, country, internal_stores as active_payment_points
    from {{ ref('int_internal_footprint') }}
    where internal_stores > 0
),

merchant_products as (
    select distinct merchant, product, source_system
    from unique_rows
),

grid as (
    select s.merchant, s.country, mp.product, mp.source_system
    from served s
    join merchant_products mp
        on mp.merchant = s.merchant
    union
    select distinct merchant, country, product, source_system
    from unique_rows
),

uid_totals as (
    select
        merchant, country, product, source_system, uid,
        sum(revenue_amount_eur)                                       as uid_window_revenue_eur,
        count(distinct datemonth)                                     as uid_months,
        count(distinct iff(revenue_amount_eur = 0, datemonth, null))  as zero_months,
        count(distinct iff(revenue_amount_eur < 0, datemonth, null))  as negative_months
    from unique_rows
    group by 1, 2, 3, 4, 5
),

uid_ranked as (
    select
        u.*,
        row_number() over (
            partition by merchant, country, product, source_system
            order by uid_window_revenue_eur desc, uid
        )                                                             as revenue_rank,
        count(*) over (partition by merchant, country, product, source_system) as cohort_uids
    from uid_totals u
),

cohort_stats as (
    select
        merchant, country, product, source_system,
        count(*)                                                      as reporting_uids,
        sum(uid_months)                                               as reporting_uid_months,
        sum(zero_months)                                              as zero_revenue_uid_months,
        sum(negative_months)                                          as negative_revenue_uid_months,
        sum(uid_window_revenue_eur)                                   as revenue_sum_eur,
        median(uid_window_revenue_eur)                                as uid_revenue_p50_eur,
        percentile_cont(0.9) within group (order by uid_window_revenue_eur) as uid_revenue_p90_eur,
        stddev_samp(uid_window_revenue_eur)                           as uid_revenue_stddev_eur,
        sum(iff(revenue_rank <= ceil(cohort_uids * 0.1), uid_window_revenue_eur, 0))
            / nullif(sum(uid_window_revenue_eur), 0)                  as top_decile_revenue_share
    from uid_ranked
    group by 1, 2, 3, 4
),

merchants as (
    select merchant from {{ ref('merchant_scope') }}
),

shared_residual as (
    select
        m.merchant, f.country, f.product, f.source_system,
        count(distinct f.uid)                                         as shared_uids,
        sum(f.revenue_amount_eur)                                     as shared_uid_revenue_residual_eur
    from fact f
    join merchants m
        on position(' + ' || m.merchant || ' + ' in ' + ' || f.candidate_merchants || ' + ') > 0
    where f.attribution_status = 'MULTI_MERCHANT_UNRESOLVED'
      and f.is_country_attributable
    group by 1, 2, 3, 4
)

select
    g.merchant,
    g.country,
    g.product,
    g.source_system,
    w.window_start,
    w.window_end,
    {{ var('lookback_months', 12) }}                                 as window_months,
    pt.product_data_through,
    coalesce(s.active_payment_points, 0)                              as active_payment_points,
    coalesce(cs.reporting_uids, 0)                                    as reporting_uids,
    coalesce(cs.reporting_uid_months, 0)                              as reporting_uid_months,
    coalesce(cs.zero_revenue_uid_months, 0)                           as zero_revenue_uid_months,
    coalesce(cs.negative_revenue_uid_months, 0)                       as negative_revenue_uid_months,
    iff(coalesce(cs.reporting_uids, 0) > 0, 'OBSERVED', 'NO_REVENUE_ROWS') as revenue_status,
    cs.revenue_sum_eur,
    cs.revenue_sum_eur / nullif(cs.reporting_uids, 0)                 as diagnostic_revenue_per_reporting_uid_eur,
    cs.uid_revenue_p50_eur,
    cs.uid_revenue_p90_eur,
    cs.uid_revenue_stddev_eur,
    cs.top_decile_revenue_share,
    coalesce(cs.reporting_uids, 0) / nullif(s.active_payment_points, 0) as diagnostic_reporting_share_of_active_points,
    -- Observed REALISED economics at this cell's grain (payment points, assumed
    -- EUR, annualised over the window). Planet's own realised revenue per active
    -- payment point - NOT the Finance comparable benchmark (which stays WITHHELD
    -- below). Never multiply this UID-grain rate by a physical-site count.
    cs.revenue_sum_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0)      as observed_annual_revenue_eur,
    (cs.revenue_sum_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0))
        / nullif(s.active_payment_points, 0)                                      as observed_annual_rate_per_active_point_eur,
    (cs.revenue_sum_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0))
        / nullif(cs.reporting_uids, 0)                                            as observed_annual_rate_per_reporting_uid_eur,
    cs.uid_revenue_p50_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0)   as observed_annual_uid_p50_eur,
    cs.uid_revenue_p90_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0)   as observed_annual_uid_p90_eur,
    cs.uid_revenue_stddev_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0) as observed_annual_uid_stddev_eur,
    'OBSERVED_REVENUE_PER_ACTIVE_PAYMENT_POINT'                                    as rate_basis,
    'SOURCE_UID_NOT_PHYSICAL_SITE'                                                 as rate_grain_status,
    iff(coalesce(cs.reporting_uids, 0) >= {{ var('benchmark_min_reporting_uids', 3) }}
        and coalesce(s.active_payment_points, 0) > 0 and cs.revenue_sum_eur is not null,
        'OBSERVED_RATE', 'WITHHELD_LOW_SUPPORT')                                   as rate_support_status,
    coalesce(r.shared_uids, 0)                                        as shared_uids_excluded,
    r.shared_uid_revenue_residual_eur,
    'NOT_AVAILABLE_NO_INDEPENDENT_EXPOSURE'                           as exposure_status,
    cast(null as number(38, 0))                                       as eligible_site_months,
    cast(null as float)                                               as comparable_monthly_rate_eur,
    cast(null as float)                                               as comparable_annual_rate_eur,
    'UID_NOT_PHYSICAL_SITE'                                           as grain_status,
    'UNVERIFIED_ASSUMED_EUR'                                          as currency_status,
    'NOT_IN_SOURCE'                                                   as accounting_basis_status,
    'UNVERIFIED'                                                      as month_completeness_status,
    'WITHHELD'                                                        as benchmark_status,
    'NO_INDEPENDENT_EXPOSURE|UID_NOT_PHYSICAL_SITE|CURRENCY_UNVERIFIED|ACCOUNTING_BASIS_UNVERIFIED|MONTH_COMPLETENESS_UNVERIFIED'
                                                                      as benchmark_withheld_reasons
from grid g
cross join window_bounds w
left join product_through pt
    on pt.product = g.product
left join served s
    on s.merchant = g.merchant
   and s.country = g.country
left join cohort_stats cs
    on cs.merchant = g.merchant
   and cs.country = g.country
   and cs.product = g.product
   and cs.source_system = g.source_system
left join shared_residual r
    on r.merchant = g.merchant
   and r.country = g.country
   and r.product = g.product
   and r.source_system = g.source_system
