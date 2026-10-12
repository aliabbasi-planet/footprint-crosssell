-- Historical illustrative whitespace, not verified physical-site economics.
-- One row per selected merchant/country assertion, with unreviewed and secondary
-- sources explicitly labelled. The legacy benchmark is per reporting UID with
-- blended fallback; neither it nor a physical-unit gap is qualified.
--
-- Contract footprint-v2.0: every value in this mart is the LEGACY ILLUSTRATIVE
-- scenario (scenario_status = ILLUSTRATIVE_LEGACY, qualification_status =
-- WITHHELD). It subtracts payment points (UIDs) from brand-published physical
-- units and values them with revenue per reporting UID, so it is not a forecast,
-- floor or qualified estimate. It is kept, unchanged in method, so the old
-- scenario stays reproducible next to the qualified ledger (mart_value_ledger),
-- which references these rows by economic_opportunity_id. The external count is
-- the single selected assertion per merchant x country (int_external_evidence),
-- never a sum across publishers with mixed provenance.
with external_country as (
    select
        merchant,
        country,
        value_number                        as external_units,
        source_name,
        source_url,
        as_of_period,
        source_tier,
        source_kind,
        source_admissibility,
        evidence_status,
        review_state
    from {{ ref('int_external_evidence') }}
    where metric = 'COUNTRY_UNITS'
      and is_selected
),

internal as (
    select
        merchant,
        country,
        sum(internal_stores) as internal_stores,
        sum(former_stores)   as former_stores
    from {{ ref('int_internal_footprint') }}
    group by 1, 2
),

merchant_vertical as (
    select merchant, max(vertical) as vertical
    from {{ ref('int_internal_footprint') }}
    group by 1
),

country_bench as (
    select merchant, country, revenue_per_store_eur
    from {{ ref('int_value_benchmark') }}
),

merchant_bench as (
    select
        merchant,
        div0(sum(ttm_revenue_eur), sum(revenue_stores)) as blended_revenue_per_store_eur
    from {{ ref('int_value_benchmark') }}
    group by 1
),

combined as (
    select
        e.merchant,
        mv.vertical,
        e.country,
        reg.region,
        e.external_units,
        coalesce(i.internal_stores, 0)                                      as internal_stores,
        coalesce(i.former_stores, 0)                                        as former_planet_stores,
        greatest(e.external_units - coalesce(i.internal_stores, 0), 0)      as gap_units,
        (coalesce(i.internal_stores, 0) = 0)                               as is_whitespace,
        case
            when coalesce(i.internal_stores, 0) > 0 then 'DEPTH'
            when coalesce(i.former_stores, 0) > 0   then 'WIN_BACK'
            else 'NEW_COUNTRY'
        end                                                                 as gap_kind,
        coalesce(cb.revenue_per_store_eur, mb.blended_revenue_per_store_eur) as benchmark_per_store_eur,
        case when cb.revenue_per_store_eur is not null then 'COUNTRY_REALISED'
             else 'MERCHANT_BLENDED' end                                    as benchmark_basis,
        e.source_name,
        e.source_url,
        e.as_of_period,
        e.source_tier,
        e.source_kind,
        e.source_admissibility,
        e.evidence_status,
        e.review_state
    from external_country e
    left join internal i on e.merchant = i.merchant and e.country = i.country
    left join merchant_vertical mv on e.merchant = mv.merchant
    left join country_bench cb on e.merchant = cb.merchant and e.country = cb.country
    left join merchant_bench mb on e.merchant = mb.merchant
    left join {{ ref('dim_country_region') }} reg on e.country = reg.country_canonical
)

select
    merchant,
    vertical,
    country,
    region,
    external_units,
    internal_stores,
    former_planet_stores,
    gap_units,
    is_whitespace,
    gap_kind,
    round(benchmark_per_store_eur, 2)                       as benchmark_per_store_eur,
    benchmark_basis,
    round(gap_units * benchmark_per_store_eur, 0)           as value_full_eur,
    round(gap_units * benchmark_per_store_eur * 0.25, 0)    as value_25pct_eur,
    round(gap_units * benchmark_per_store_eur * 0.10, 0)    as value_10pct_eur,
    source_name,
    source_url,
    as_of_period,
    source_tier,
    -- v2 contract columns ---------------------------------------------------
    {{ footprint_economic_opportunity_id('merchant', 'country') }} as economic_opportunity_id,
    'ILLUSTRATIVE_LEGACY'                                   as scenario_status,
    'EXTERNAL_UNITS_MINUS_PAYMENT_POINTS'                   as gap_units_basis,
    'REVENUE_PER_REPORTING_UID_TTM'                         as benchmark_method,
    'UNVERIFIED_ASSUMED_EUR'                                as currency_status,
    source_kind,
    source_admissibility,
    evidence_status,
    review_state,
    'WITHHELD'                                              as qualification_status
from combined
