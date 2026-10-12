{{ config(materialized='table', tags=['footprint_v2']) }}

-- =============================================================================
-- int_revenue_uid_product_month  —  observed revenue at SOURCE UID grain.
--
-- Grain: source_system x uid x product x month x revenue country (duplicate source
-- rows are summed, source_row_count keeps the evidence). Named at UID grain on
-- purpose: a UID is a payment point, not a physical site, and no approved
-- UID-to-site bridge exists.
--
-- Attribution (footprint_attribute_revenue): a UID resolved to one PoC merchant is
-- UNIQUE_MERCHANT; a UID resolved to several is MULTI_MERCHANT_UNRESOLVED with
-- merchant NULL - a visible residual, never credited to every brand and never
-- equally allocated. Only UIDs present in int_brand_resolution are in scope.
--
-- Nothing is dropped silently: placeholder rows without product/month are
-- excluded and counted in mart_run_context, non-country rows (e.g. EUROPEAN
-- UNION) stay with is_country_attributable = false. No currency or net/gross
-- column exists upstream, so amounts carry currency_status UNVERIFIED_ASSUMED_EUR.
--
-- in_common_window marks the common reference window used for every v2 total:
-- var('lookback_months') months ending at the EARLIEST product data-through month,
-- so products whose feeds end at different months are never mixed as
-- contemporaneous actuals. Month completeness is NOT verified (no Finance control).
-- =============================================================================

with revenue as (
    select
        source_system,
        uid,
        product,
        datemonth,
        country                                       as country_raw,
        {{ normalize_country('country') }}            as country,
        sum(total_revenue)                            as revenue_amount_eur,
        sum(value_transactions)                       as transaction_value,
        sum(count_transactions)                       as transaction_count,
        count(*)                                      as source_row_count,
        count_if(total_revenue < 0)                   as negative_source_rows,
        count_if(total_revenue = 0)                   as zero_source_rows
    from {{ ref('stg_ccl_revenue') }}
    where product is not null
      and datemonth is not null
    group by 1, 2, 3, 4, 5
),

attributed as (
    {{ footprint_attribute_revenue('revenue', ref('int_brand_resolution')) }}
),

product_through as (
    select product, max(datemonth) as product_data_through
    from attributed
    group by 1
),

common_window as (
    select
        dateadd('month', -({{ var('lookback_months', 12) }} - 1), min(product_data_through)) as window_start,
        min(product_data_through)                                                           as window_end,
        max(product_data_through)                                                           as data_through_max
    from product_through
)

select
    a.source_system,
    a.uid,
    a.product,
    a.datemonth,
    a.country_raw,
    a.country,
    (a.country is not null)                                        as is_country_attributable,
    a.revenue_amount_eur,
    a.transaction_value,
    a.transaction_count,
    a.source_row_count,
    a.negative_source_rows,
    a.zero_source_rows,
    a.attribution_status,
    a.merchant,
    a.candidate_merchants,
    a.candidate_merchant_count,
    a.resolution_data_sources,
    pt.product_data_through,
    w.window_start,
    w.window_end,
    w.data_through_max,
    (a.datemonth between w.window_start and w.window_end)          as in_common_window,
    'SOURCE_UID'                                                   as grain,
    'UNVERIFIED_ASSUMED_EUR'                                       as currency_status,
    'NOT_IN_SOURCE'                                                as accounting_basis_status,
    'UNVERIFIED'                                                   as month_completeness_status
from attributed a
join product_through pt
    on pt.product = a.product
cross join common_window w
