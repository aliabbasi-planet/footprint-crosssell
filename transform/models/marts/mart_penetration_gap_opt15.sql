{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- Option 1.5 — penetration & footprint gap at merchant x country grain.
--
--   penetration    = internal served payment points / Option-A authoritative total
--   footprint_gap  = max(Option-A total - internal served, 0)
--   reconcile      = Google Places candidate count vs the Option-A total
--
-- SIZING DISCIPLINE: penetration / gap are computed ONLY on the Option-A total
-- (sizing-grade). Google Places is candidate presence (non-sizing) and is used as a
-- corroboration / lower-bound signal, never as a denominator. Where no Option-A
-- total exists the cell is WITHHELD (penetration/gap null), never zero-filled.
--
-- GRAIN CAVEAT: internal "stores" are payment points (source UIDs), not physical
-- sites; brand-published totals are sites. Treat penetration as indicative.
-- =============================================================================
with internal as (
    select
        merchant,
        country,
        sum(internal_stores) as internal_served_points
    from {{ ref('int_internal_footprint') }}
    group by 1, 2
),

option_a as (
    select
        f.merchant,
        f.country,
        sum(f.external_units) as option_a_total_units
    from {{ ref('ext_option_a_filings') }} f
    join {{ ref('external_source_registry') }} r
        on f.source_id = r.source_id
       and r.qualifies_for_sizing = true
    group by 1, 2
),

places as (
    select
        merchant,
        country,
        sum(external_units) as places_candidate_count
    from {{ ref('ext_google_places') }}
    group by 1, 2
),

keys as (
    select merchant, country from internal
    union
    select merchant, country from option_a
    union
    select merchant, country from places
)

select
    k.merchant,
    k.country,
    coalesce(i.internal_served_points, 0)            as internal_served_points,
    a.option_a_total_units,
    p.places_candidate_count,
    case
        when a.option_a_total_units is null or a.option_a_total_units = 0 then null
        else round(least(coalesce(i.internal_served_points, 0) / a.option_a_total_units, 1.0), 4)
    end                                              as penetration,
    case
        when a.option_a_total_units is null then null
        else greatest(a.option_a_total_units - coalesce(i.internal_served_points, 0), 0)
    end                                              as footprint_gap_units,
    case
        when a.option_a_total_units is null or a.option_a_total_units = 0 then 'OPTION_A_MISSING_WITHHELD'
        when p.places_candidate_count is null then 'NO_PLACES_CANDIDATES'
        when p.places_candidate_count > a.option_a_total_units * 1.25 then 'SOURCE_DISAGREEMENT_HIGH'
        when p.places_candidate_count < a.option_a_total_units * 0.75 then 'SOURCE_DISAGREEMENT_LOW'
        else 'SOURCE_AGREE'
    end                                              as reconcile_status,
    cast(false as boolean)                           as qualifies_for_sizing,
    cast('Penetration/gap on Option-A sizing; Google Places is candidate presence only (non-sizing).' as varchar) as methodology_note
from keys k
left join internal i on i.merchant = k.merchant and i.country = k.country
left join option_a a on a.merchant = k.merchant and a.country = k.country
left join places   p on p.merchant = k.merchant and p.country = k.country
