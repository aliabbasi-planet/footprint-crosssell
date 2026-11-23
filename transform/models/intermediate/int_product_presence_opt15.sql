{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_product_presence_opt15  —  what Planet ALREADY sells each merchant ("holdings").
--
-- A product family is HELD if it shows UNIQUE_MERCHANT revenue in the common TTM
-- window (int_revenue_uid_product_month, OBSERVED from CCL). Improves on the legacy
-- data_source mapping by capturing DCC (a revenue-only line the legacy map missed).
-- PMS is not a CCL revenue line, so it is never HELD here -> UNOBSERVED, never a
-- false zero. Grain: merchant x product_family. Builds only under tier 'B' (opt15).
-- =============================================================================
with rev as (
    select merchant, country, product, uid, revenue_amount_eur
    from {{ ref('int_revenue_uid_product_month') }}
    where attribution_status = 'UNIQUE_MERCHANT'
      and in_common_window
      and merchant is not null
      and coalesce(revenue_amount_eur, 0) > 0
),

mapped as (
    select
        r.merchant,
        trim(regexp_replace(upper(r.merchant), '[^A-Z0-9]+', ' ')) as brand_key,
        d.product_family,
        r.country,
        r.uid,
        r.revenue_amount_eur
    from rev r
    join {{ ref('dim_product_family') }} d
        on d.ccl_revenue_product is not null and d.ccl_revenue_product <> ''
       and r.product = d.ccl_revenue_product
)

select
    merchant,
    brand_key,
    product_family,
    count(distinct uid)                 as location_count,
    count(distinct country)             as country_count,
    round(sum(revenue_amount_eur), 2)   as ttm_revenue_eur,
    cast(true as boolean)               as currently_uses,
    cast('OBSERVED_CCL_REVENUE' as varchar)    as presence_basis,
    cast('UNVERIFIED_ASSUMED_EUR' as varchar)  as currency_status
from mapped
group by 1, 2, 3
