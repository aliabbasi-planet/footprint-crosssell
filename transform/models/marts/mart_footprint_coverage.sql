-- Portfolio coverage per merchant: what Planet serves today vs the brand's
-- published global footprint. One row per merchant. All external figures carry
-- their source + as-of for review; those fields alone do not make a claim verified.
--
-- Contract footprint-v2.0 (columns kept for the app's legacy path; new columns
-- appended):
--   * planet_stores counts PAYMENT POINTS (distinct source UIDs), not shops or
--     hotels, so store_coverage_pct is NULL (store_coverage_status explains why)
--     until an approved UID-to-site bridge exists.
--   * country_coverage_pct / country_whitespace_count are SET-based
--     (int_country_set_coverage) and NULL unless the brand country list is
--     complete and admissible - never a ratio of two independent counts, never
--     capped at 100, unknown never rendered as 0.
--   * the brand total row is the selected assertion from int_external_evidence
--     (one applicable publication per merchant; publishers are never summed).
with internal as (
    select
        merchant,
        max(vertical)                                   as vertical,
        count(distinct iff(internal_stores > 0, country, null)) as planet_countries,
        count(distinct iff(internal_stores = 0 and former_stores > 0, country, null)) as former_only_countries,
        sum(internal_stores)                            as planet_stores,
        sum(former_stores)                              as former_stores,
        sum(shared_location_stores)                     as shared_location_stores,
        sum(internal_stores_3c)                         as planet_stores_3c,
        sum(internal_stores_mas)                        as planet_stores_mas,
        sum(stores_in_open_opportunity)                 as planet_stores_in_open_opp
    from {{ ref('int_internal_footprint') }}
    group by 1
),

ext_country as (
    select
        merchant,
        count(distinct country)                     as external_known_countries,
        sum(value_number)                           as external_known_units
    from {{ ref('int_external_evidence') }}
    where metric = 'COUNTRY_UNITS'
      and is_selected
    group by 1
),

selected_brand_row as (
    select merchant, source_url, as_of_period, source_kind
    from {{ ref('int_external_evidence') }}
    where seed_name = 'ext_brand_totals'
      and is_selected
    qualify row_number() over (
        partition by merchant
        order by iff(metric = 'BRAND_TOTAL_UNITS', 0, 1)
    ) = 1
),

totals as (
    select t.*, s.source_kind as selected_source_kind
    from {{ ref('ext_brand_totals') }} t
    join selected_brand_row s
        on s.merchant = t.merchant
       and s.source_url = t.source_url
       and s.as_of_period = t.as_of_period
),

coverage as (
    select * from {{ ref('int_country_set_coverage') }}
)

select
    t.merchant,
    coalesce(i.vertical, 'Unknown')                                             as vertical,
    t.unit_type,
    t.operating_model,
    t.brand_total_units,
    t.brand_total_countries,
    coalesce(i.planet_countries, 0)                                             as planet_countries,
    coalesce(i.planet_stores, 0)                                                as planet_stores,
    coalesce(i.shared_location_stores, 0)                                       as shared_location_stores,
    coalesce(i.former_stores, 0)                                                as former_stores,
    coalesce(i.former_only_countries, 0)                                        as former_only_countries,
    coalesce(i.planet_stores_3c, 0)                                             as planet_stores_3c,
    coalesce(i.planet_stores_mas, 0)                                            as planet_stores_mas,
    coalesce(i.planet_stores_in_open_opp, 0)                                    as planet_stores_in_open_opp,
    ec.external_known_countries,
    ec.external_known_units,
    cast(null as number(38, 1))                                                 as store_coverage_pct,
    c.country_coverage_pct,
    c.country_whitespace_count,
    t.source_name                                                               as brand_source_name,
    t.source_url                                                                as brand_source_url,
    t.as_of_period                                                              as brand_as_of_period,
    t.source_tier                                                               as brand_source_tier,
    -- v2 contract columns ---------------------------------------------------
    coalesce(i.planet_stores, 0)                                                as active_payment_points,
    'SOURCE_UID'                                                                as payment_point_grain,
    'NOT_COMPARABLE_PAYMENT_POINTS_VS_PHYSICAL_UNITS'                           as store_coverage_status,
    c.country_coverage_status,
    c.country_list_status,
    c.country_list_review_state,
    c.listed_unserved_country_count,
    c.served_countries_not_in_list,
    c.served_exceeds_published_countries,
    -- Observed-list coverage: reliable subset ratio over the countries the source
    -- names, never >100, NULL only when no list exists. Distinct from the gated
    -- global country_coverage_pct above.
    c.observed_list_country_count,
    c.observed_list_admissibility,
    c.observed_list_as_of_period,
    c.served_in_observed_list,
    c.served_outside_observed_list,
    c.listed_unserved_in_observed_list,
    c.listed_unserved_observed_countries,
    c.observed_list_coverage_pct,
    c.observed_list_coverage_status,
    t.units_qualifier                                                           as brand_units_qualifier,
    t.countries_qualifier                                                       as brand_countries_qualifier,
    t.country_definition                                                        as brand_country_definition,
    c.brand_units_admissibility,
    c.brand_countries_admissibility,
    t.selected_source_kind                                                      as brand_source_kind
from totals t
left join internal i on t.merchant = i.merchant
left join ext_country ec on t.merchant = ec.merchant
left join coverage c on t.merchant = c.merchant
