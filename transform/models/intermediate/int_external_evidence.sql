{{ config(materialized='table', tags=['footprint_v2']) }}

-- =============================================================================
-- int_external_evidence  —  one row per external ASSERTION, classified.
--
-- Assertions: per-country unit counts (registry-gated int_external_footprint),
-- brand-published global totals (units and countries are separate assertions)
-- and operator-of-record mappings. Each row keeps its own citation.
--
-- source_admissibility comes ONLY from known metadata (registry row of the
-- declared source_id + publisher policy matched on the URL host), independent
-- of any confidence score: footprint_classify_sources (macros/footprint_evidence.sql).
--
-- Selection: exactly one applicable assertion per (metric, merchant, country,
-- operator) is flagged is_selected — best admissibility, then human review, then
-- most recent as-of. Publishers are never summed and provenance is never mixed
-- across rows. Two admissible assertions with the same as-of but different
-- values are a CONFLICT (explicit, never silently resolved). Region totals are
-- REGION_UNITS and can never become a country value.
-- =============================================================================

with country_units as (
    select
        'ext_country_units'                                         as seed_name,
        iff(granularity = 'country', 'COUNTRY_UNITS', 'REGION_UNITS') as metric,
        merchant,
        country,
        country_raw,
        cast(null as varchar)                                       as operator_name,
        cast(null as varchar)                                       as operator_role,
        cast(external_units as number(38, 0))                       as value_number,
        cast(null as varchar)                                       as value_text,
        value_qualifier,
        cast(null as varchar)                                       as unit_type,
        cast(null as varchar)                                       as country_definition,
        granularity,
        source_id, source_kind, source_name, source_url, as_of_period, as_of_basis, source_tier, review_state
    from {{ ref('int_external_footprint') }}
),

brand_units as (
    select
        'ext_brand_totals'                                          as seed_name,
        'BRAND_TOTAL_UNITS'                                         as metric,
        merchant,
        cast(null as varchar)                                       as country,
        cast(null as varchar)                                       as country_raw,
        cast(null as varchar)                                       as operator_name,
        cast(null as varchar)                                       as operator_role,
        cast(brand_total_units as number(38, 0))                    as value_number,
        cast(null as varchar)                                       as value_text,
        units_qualifier                                             as value_qualifier,
        unit_type,
        cast(null as varchar)                                       as country_definition,
        'global'                                                    as granularity,
        source_id, source_kind, source_name, source_url, as_of_period, as_of_basis, source_tier, review_state
    from {{ ref('ext_brand_totals') }}
    where brand_total_units is not null
),

brand_countries as (
    select
        'ext_brand_totals'                                          as seed_name,
        'BRAND_TOTAL_COUNTRIES'                                     as metric,
        merchant,
        cast(null as varchar)                                       as country,
        cast(null as varchar)                                       as country_raw,
        cast(null as varchar)                                       as operator_name,
        cast(null as varchar)                                       as operator_role,
        cast(brand_total_countries as number(38, 0))                as value_number,
        cast(null as varchar)                                       as value_text,
        countries_qualifier                                         as value_qualifier,
        unit_type,
        country_definition,
        'global'                                                    as granularity,
        source_id, source_kind, source_name, source_url, as_of_period, as_of_basis, source_tier, review_state
    from {{ ref('ext_brand_totals') }}
    where brand_total_countries is not null
),

operators as (
    select
        'ext_operator_map'                                          as seed_name,
        'OPERATOR_OF_RECORD'                                        as metric,
        merchant,
        country,
        country                                                     as country_raw,
        operator_name,
        operator_role,
        cast(null as number(38, 0))                                 as value_number,
        operator_name                                               as value_text,
        cast(null as varchar)                                       as value_qualifier,
        cast(null as varchar)                                       as unit_type,
        cast(null as varchar)                                       as country_definition,
        iff(country = 'GLOBAL', 'global', 'country')                as granularity,
        source_id, source_kind, source_name, source_url, as_of_period, as_of_basis,
        cast(null as varchar)                                       as source_tier,
        review_state
    from {{ ref('ext_option_a_operators') }}
),

unioned as (
    select * from country_units
    union all select * from brand_units
    union all select * from brand_countries
    union all select * from operators
),

assertions as (
    select
        {{ dbt_utils.generate_surrogate_key(['seed_name', 'metric', 'merchant', 'country', 'operator_name', 'source_url', 'as_of_period']) }} as assertion_id,
        u.*,
        case
            when regexp_like(as_of_period, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') then try_to_date(as_of_period, 'YYYY-MM-DD')
            when regexp_like(as_of_period, '^[0-9]{4}-[0-9]{2}$')         then last_day(try_to_date(as_of_period || '-01', 'YYYY-MM-DD'))
            when regexp_like(as_of_period, '^[0-9]{4}$')                   then try_to_date(as_of_period || '-12-31', 'YYYY-MM-DD')
        end                                                         as as_of_date
    from unioned u
),

classified as (
    {{ footprint_classify_sources('assertions', ref('external_source_registry'), ref('source_publisher_policy')) }}
),

flagged as (
    select
        c.*,
        (c.source_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')
         and coalesce(c.review_state, 'UNREVIEWED') <> 'REJECTED')  as is_admissible,
        coalesce(c.country, '~')                                    as country_key,
        coalesce(c.operator_name, '~')                              as operator_key
    from classified c
),

ranked as (
    select
        f.*,
        row_number() over (
            partition by f.metric, f.merchant, f.country_key, f.operator_key
            order by
                iff(coalesce(f.review_state, 'UNREVIEWED') = 'REJECTED', 1, 0),
                case f.source_admissibility
                    when 'ADMISSIBLE_PRIMARY'      then 1
                    when 'ADMISSIBLE_REGISTER'     then 2
                    when 'OPERATOR_SCOPE_ONLY'     then 3
                    when 'REQUIRES_REVIEW'         then 4
                    when 'QUARANTINED_SECONDARY'   then 5
                    when 'INADMISSIBLE_MISLABELED' then 6
                    else 7
                end,
                iff(f.review_state = 'APPROVED', 0, 1),
                f.as_of_date desc nulls last,
                f.source_url
        )                                                           as selection_rank
    from flagged f
),

selected_as_of as (
    select metric, merchant, country_key, operator_key, as_of_date as selected_as_of_date
    from ranked
    where selection_rank = 1
      and is_admissible
),

conflicts as (
    select
        r.metric, r.merchant, r.country_key, r.operator_key,
        count(distinct coalesce(to_varchar(r.value_number), r.value_text)) as admissible_values_at_selected_as_of
    from ranked r
    join selected_as_of s
        on s.metric = r.metric
       and s.merchant = r.merchant
       and s.country_key = r.country_key
       and s.operator_key = r.operator_key
       and equal_null(s.selected_as_of_date, r.as_of_date)
    where r.is_admissible
    group by 1, 2, 3, 4
)

select
    r.assertion_id,
    r.seed_name,
    r.metric,
    r.merchant,
    r.country,
    r.country_raw,
    r.operator_name,
    r.operator_role,
    r.value_number,
    r.value_text,
    r.value_qualifier,
    r.unit_type,
    r.country_definition,
    r.granularity,
    r.source_id,
    r.source_kind,
    r.source_name,
    r.source_url,
    r.source_host,
    r.as_of_period,
    r.as_of_date,
    r.as_of_basis,
    r.source_tier,
    r.review_state,
    r.registry_enabled,
    r.registry_qualifies_for_sizing,
    r.policy_domain,
    r.publisher_name,
    r.publisher_kind,
    r.source_admissibility,
    r.admissibility_reason,
    r.is_admissible,
    r.selection_rank,
    (r.selection_rank = 1)                                          as is_selected,
    coalesce(c.admissible_values_at_selected_as_of, 0) > 1          as has_conflict,
    case
        when r.is_admissible and coalesce(c.admissible_values_at_selected_as_of, 0) > 1 then 'CONFLICT'
        when coalesce(r.review_state, 'UNREVIEWED') = 'REJECTED'                        then 'REJECTED_BY_REVIEW'
        when r.is_admissible and r.value_number = 0                                     then 'SOURCED_ZERO'
        when r.source_admissibility = 'ADMISSIBLE_PRIMARY'                              then 'SOURCED_PRIMARY'
        when r.source_admissibility = 'ADMISSIBLE_REGISTER'                             then 'SOURCED_REGISTER'
        when r.source_admissibility = 'OPERATOR_SCOPE_ONLY'                             then 'SOURCED_OPERATOR_SCOPE'
        when r.source_admissibility = 'QUARANTINED_SECONDARY'                           then 'SOURCED_SECONDARY'
        when r.source_admissibility = 'REQUIRES_REVIEW'                                  then 'SOURCED_REQUIRES_REVIEW'
        else 'INELIGIBLE'
    end                                                             as evidence_status,
    datediff('month', r.as_of_date, current_date())                 as evidence_age_months,
    case
        when r.as_of_date is null then 'UNKNOWN_AS_OF'
        when r.as_of_basis not in ('PERIOD_END', 'PUBLICATION_DATE') then 'UNKNOWN_AS_OF_BASIS'
        when r.as_of_date > current_date() then 'FUTURE_AS_OF'
        {%- if var('evidence_max_age_months', none) is none %}
        else 'NO_APPROVED_POLICY'
        {%- else %}
        when datediff('month', r.as_of_date, current_date()) <= {{ var('evidence_max_age_months') }} then 'FRESH'
        else 'STALE'
        {%- endif %}
    end                                                             as freshness_status
from ranked r
left join conflicts c
    on c.metric = r.metric
   and c.merchant = r.merchant
   and c.country_key = r.country_key
   and c.operator_key = r.operator_key
   and r.selection_rank = 1
