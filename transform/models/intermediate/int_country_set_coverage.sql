{{ config(materialized='table', tags=['footprint_v2']) }}

-- Set-based country coverage per merchant, gated on country-list completeness
-- (logic: footprint_country_set_coverage in macros/footprint_evidence.sql).
--   coverage % = |served INTERSECT complete admissible list| / |list|
-- Partial, quarantined or missing lists give NULL coverage and NULL global
-- whitespace (unknown, never 0, never capped at 100). Known unserved countries
-- are reported for admissible lists only; quarantined lists stay research leads.
-- "Served" = canonical countries with at least one ACTIVE payment point (UID).

with merchants as (
    select merchant from {{ ref('merchant_scope') }}
),

list_rows as (
    select
        merchant,
        country,
        value_number    as units,
        source_admissibility,
        review_state,
        as_of_period,
        source_url
    from {{ ref('int_external_evidence') }}
    where metric = 'COUNTRY_UNITS'
      and is_selected
),

brand_evidence as (
    select
        merchant,
        max(iff(metric = 'BRAND_TOTAL_UNITS', value_number, null))             as brand_total_units,
        max(iff(metric = 'BRAND_TOTAL_UNITS', value_qualifier, null))          as brand_units_qualifier,
        max(iff(metric = 'BRAND_TOTAL_UNITS', source_admissibility, null))     as brand_units_admissibility,
        max(iff(metric = 'BRAND_TOTAL_UNITS', evidence_status, null))          as brand_units_evidence_status,
        max(iff(metric = 'BRAND_TOTAL_UNITS', review_state, null))             as brand_units_review_state,
        max(iff(metric = 'BRAND_TOTAL_UNITS', unit_type, null))                as brand_unit_type,
        max(iff(metric = 'BRAND_TOTAL_COUNTRIES', value_number, null))         as brand_total_countries,
        max(iff(metric = 'BRAND_TOTAL_COUNTRIES', value_qualifier, null))      as brand_countries_qualifier,
        max(iff(metric = 'BRAND_TOTAL_COUNTRIES', source_admissibility, null)) as brand_countries_admissibility,
        max(iff(metric = 'BRAND_TOTAL_COUNTRIES', evidence_status, null))      as brand_countries_evidence_status,
        max(iff(metric = 'BRAND_TOTAL_COUNTRIES', review_state, null))         as brand_countries_review_state,
        max(iff(metric = 'BRAND_TOTAL_COUNTRIES', country_definition, null))   as brand_country_definition,
        max(iff(metric = 'BRAND_TOTAL_UNITS', source_url, null))               as brand_source_url,
        max(iff(metric = 'BRAND_TOTAL_UNITS', as_of_period, null))             as brand_as_of_period,
        max(iff(metric = 'BRAND_TOTAL_UNITS', freshness_status, null))         as brand_freshness_status,
        -- No reviewed country-universe declaration has been supplied. A list
        -- summing to the published unit/country totals is not proof of completeness.
        'NOT_REVIEWED'                                                        as country_list_completeness_status
    from {{ ref('int_external_evidence') }}
    where metric in ('BRAND_TOTAL_UNITS', 'BRAND_TOTAL_COUNTRIES')
      and is_selected
    group by 1
),

served as (
    select merchant, country
    from {{ ref('int_internal_footprint') }}
    where internal_stores > 0
),

coverage as (
    {{ footprint_country_set_coverage('merchants', 'list_rows', 'brand_evidence', 'served') }}
)

select
    c.*,
    b.brand_total_units,
    b.brand_units_qualifier,
    b.brand_units_admissibility,
    b.brand_units_evidence_status,
    b.brand_units_review_state,
    b.brand_unit_type,
    b.brand_total_countries,
    b.brand_countries_qualifier,
    b.brand_countries_admissibility,
    b.brand_countries_evidence_status,
    b.brand_countries_review_state,
    b.brand_country_definition,
    b.brand_source_url,
    b.brand_as_of_period,
    b.brand_freshness_status
from coverage c
left join brand_evidence b
    on b.merchant = c.merchant
