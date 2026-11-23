{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_grain_bridge_opt15  —  empirical payment-points <-> physical-site bridge.
--
-- The PHYSICAL_SITE_GRAIN gate blocks a qualified physical-unit sizing because
-- internal counts are payment points (UIDs) while brand/Places counts are
-- physical sites, and no approved UID->site bridge exists. Google Places gives
-- DEDUPED PHYSICAL SITES; overlaying them with internal UIDs per merchant x
-- country yields an EMPIRICAL points-per-site ratio.
--
-- This ratio is a CANDIDATE, NON-QUALIFYING estimator: it tightens the
-- illustrative sizing range and is the concrete evidence that could later lift
-- PHYSICAL_SITE_GRAIN, but it NEVER auto-qualifies the gate. Ratios from too few
-- sites are withheld (unstable); implausible ratios are flagged for review.
--
-- Degrades gracefully: until Places data lands (LANDING_EXT_PLACES), places_sites
-- is null and the ratio is WITHHELD. Option 1.5 only (tier 'B').
-- =============================================================================
with internal as (
    select merchant, country, sum(internal_stores) as internal_points
    from {{ ref('int_internal_footprint') }}
    where country is not null
    group by 1, 2
),

places as (
    select merchant, country, sum(external_units) as places_sites
    from {{ ref('ext_google_places') }}
    group by 1, 2
),

joined as (
    select
        coalesce(i.merchant, p.merchant) as merchant,
        coalesce(i.country, p.country)   as country,
        i.internal_points,
        p.places_sites
    from internal i
    full outer join places p
        on i.merchant = p.merchant and i.country = p.country
)

select
    merchant,
    country,
    internal_points,
    places_sites,
    case when places_sites is null or places_sites < {{ var('grain_bridge_min_sites', 5) }} or internal_points is null
         then null
         else round(internal_points / places_sites, 3)
    end                                                        as points_per_site,
    case
        when places_sites is null then 'WITHHELD_NO_PLACES'
        when places_sites < {{ var('grain_bridge_min_sites', 5) }} then 'WITHHELD_TOO_FEW_SITES'
        when internal_points is null then 'WITHHELD_NO_INTERNAL'
        when internal_points / places_sites between 0.2 and 5.0 then 'OK'
        else 'IMPLAUSIBLE_REVIEW'
    end                                                        as grain_bridge_flag,
    'CANDIDATE_NON_QUALIFYING'                                 as bridge_status,
    'Empirical payment-points-per-site = internal UIDs / deduped Places sites (same merchant x country). Informs PHYSICAL_SITE_GRAIN, never auto-qualifies.' as basis
from joined
