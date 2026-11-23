{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['external', 'option_b', 'option15']) }}

-- =============================================================================
-- Option B — Google Places API (New).  OPTION 1.5 (standard-tier, CANDIDATE).
--
-- Builds ONLY when `enabled_source_tiers` includes 'B' (the opt15 target). Under
-- Option A / dev / uat / prod (tier 'A' only) this model is DISABLED and the
-- Places landing table is never touched, so Option A behaviour is unchanged.
--
-- Aggregates the n8n / discover-CLI landing (LANDING_EXT_PLACES) to merchant x
-- country CANDIDATE location counts, in the int_external_footprint contract. Every
-- row is Tier B / LICENSED_POI / review_state UNREVIEWED, and the registry row
-- opt_b_google_places has qualifies_for_sizing = FALSE, so these counts can corroborate
-- and triage but NEVER feed a qualified/sized figure until the premium tier is
-- licensed and a human flips review_state.
--
-- Countable = brand resolved, operational, in-country, geocoded, own_store/concession.
-- =============================================================================
with landing as (
    select * from {{ source('places_landing', 'landing_ext_places') }}
),

countable as (
    select *
    from landing
    where merchant_id is not null
      and location_kind in ('own_store', 'concession')
      and (
          dq_flags is null
          or (
              dq_flags not like '%COUNTRY_MISMATCH%'
              and dq_flags not like '%NO_GEO%'
              and dq_flags not like '%MATCH_UNRESOLVED%'
              and dq_flags not like '%NOT_OPERATIONAL%'
          )
      )
)

select
    merchant_id                                  as merchant,
    resolved_country                             as country,
    any_value(requested_country)                 as country_raw,
    count(distinct place_id)                     as external_units,
    cast('CANDIDATE_COUNT' as varchar)           as value_qualifier,
    cast('location' as varchar)                  as granularity,
    cast('opt_b_google_places' as varchar)       as source_id,
    cast('LICENSED_POI' as varchar)              as source_kind,
    cast('Google Places API (New)' as varchar)   as source_name,
    any_value(source_url)                        as source_url,
    to_varchar(max(retrieval_timestamp)::date)   as as_of_period,
    cast('RETRIEVAL_DATE' as varchar)            as as_of_basis,
    cast('B' as varchar)                         as source_tier,
    cast('UNREVIEWED' as varchar)                as review_state
from countable
group by merchant_id, resolved_country
