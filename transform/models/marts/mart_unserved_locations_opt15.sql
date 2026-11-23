{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- Option 1.5 — candidate unserved / target locations (Google Places, standard API).
--
-- One row per countable candidate location, flagged by whether Planet already
-- serves the brand in that country (depth expansion) or not (new-country / net-new).
-- CANDIDATE / NON-SIZING: this is a triage target list, not a sized opportunity.
-- =============================================================================
with candidates as (
    select
        merchant_id          as merchant,
        resolved_country     as country,
        resolved_city        as city,
        place_id,
        matched_name,
        formatted_address,
        latitude,
        longitude,
        location_kind,
        brand_match_score,
        brand_match_method,
        source_url,
        discovery_run_id,
        retrieval_timestamp
    from {{ source('places_landing', 'landing_ext_places') }}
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
),

internal as (
    select merchant, country, sum(internal_stores) as internal_served_points
    from {{ ref('int_internal_footprint') }}
    group by 1, 2
)

select
    c.merchant,
    c.country,
    c.city,
    c.place_id,
    c.matched_name,
    c.formatted_address,
    c.latitude,
    c.longitude,
    c.location_kind,
    c.brand_match_score,
    c.brand_match_method,
    c.source_url,
    c.discovery_run_id,
    c.retrieval_timestamp,
    coalesce(i.internal_served_points, 0) as internal_served_points_in_country,
    case
        when coalesce(i.internal_served_points, 0) > 0 then 'FOOTPRINT_EXPANSION_DEPTH'
        else 'NEW_COUNTRY_OR_NET_NEW'
    end                                   as opportunity_hint,
    cast(false as boolean)                as qualifies_for_sizing,
    cast('Candidate location (Google Places, standard API). Non-sizing until human review.' as varchar) as evidence_note
from candidates c
left join internal i on i.merchant = c.merchant and i.country = c.country
