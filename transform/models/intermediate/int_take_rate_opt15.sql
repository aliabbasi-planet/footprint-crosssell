{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_take_rate_opt15  —  OBSERVED take rate = Planet fee / processed value (TPV).
--
-- Per merchant x product family, plus a vertical benchmark band (P25/median/P75).
-- OBSERVED from CCL (int_revenue_uid_product_month), diagnostic and NON-SIZING.
-- NOT a cross-provider wallet share — CCL is Planet's own book, not a wallet
-- denominator. currency_status = UNVERIFIED_ASSUMED_EUR. Builds only under tier 'B'.
-- =============================================================================
with rev as (
    select
        r.merchant,
        trim(regexp_replace(upper(r.merchant), '[^A-Z0-9]+', ' ')) as brand_key,
        d.product_family,
        sum(r.revenue_amount_eur) as revenue_eur,
        sum(r.transaction_value)  as tpv_eur
    from {{ ref('int_revenue_uid_product_month') }} r
    join {{ ref('dim_product_family') }} d
        on d.ccl_revenue_product is not null and d.ccl_revenue_product <> ''
       and r.product = d.ccl_revenue_product
    where r.attribution_status = 'UNIQUE_MERCHANT'
      and r.in_common_window
      and r.merchant is not null
    group by 1, 2, 3
),

merchant_family as (
    select
        merchant, brand_key, product_family, revenue_eur, tpv_eur,
        case when tpv_eur > 0 then round(revenue_eur / tpv_eur, 6) end as take_rate_observed
    from rev
),

with_vertical as (
    select mf.*, bv.vertical
    from merchant_family mf
    left join {{ ref('int_brand_vertical_opt15') }} bv on mf.brand_key = bv.brand_key
),

vertical_band as (
    select
        vertical, product_family,
        percentile_cont(0.25) within group (order by take_rate_observed) as tr_p25,
        percentile_cont(0.50) within group (order by take_rate_observed) as tr_median,
        percentile_cont(0.75) within group (order by take_rate_observed) as tr_p75
    from with_vertical
    where take_rate_observed is not null
    group by 1, 2
)

select
    w.merchant,
    w.brand_key,
    w.vertical,
    w.product_family,
    round(w.revenue_eur, 2)                 as revenue_eur,
    round(w.tpv_eur, 2)                      as tpv_eur,
    w.take_rate_observed,
    vb.tr_p25                                as vertical_take_rate_p25,
    vb.tr_median                             as vertical_take_rate_median,
    vb.tr_p75                                as vertical_take_rate_p75,
    cast('OBSERVED' as varchar)              as take_rate_basis,
    cast('UNVERIFIED_ASSUMED_EUR' as varchar) as currency_status,
    cast('Planet fee / processed value (CCL); NOT a cross-provider wallet share.' as varchar) as note
from with_vertical w
left join vertical_band vb
    on coalesce(w.vertical, '') = coalesce(vb.vertical, '') and w.product_family = vb.product_family
