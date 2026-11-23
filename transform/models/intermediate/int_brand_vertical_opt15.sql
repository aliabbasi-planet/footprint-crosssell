{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- Option 1.5 — vertical per population brand (OUR data only).
--
-- Vertical gates the mid-market track (product eligibility + fit relevance). The
-- Enterprise workbook has NO vertical, so we derive it ONLY from our own sources:
--   1. KNOWN_SEED      — poc_target_merchants (the brands we have already scoped)
--   2. DISCOVERED_PLACES — the modal vertical of a brand's Google Places types
--                          (our n8n/discover output), via dim_place_type_vertical
-- Where neither exists the vertical is NULL (WITHHELD) — never guessed. As discovery
-- runs, more brands gain a DISCOVERED_PLACES vertical with zero rework.
--
-- Builds only when tier 'B' is enabled (opt15 target); disabled under Option A.
-- =============================================================================
with population as (
    select distinct brand_key
    from {{ source('enterprise', 'enterprise_population') }}
    where brand_key is not null and brand_key <> ''
),

known as (
    select distinct
        trim(regexp_replace(upper(split_part(merchant, '/', 1)), '[^A-Z0-9]+', ' ')) as brand_key,
        vertical
    from {{ ref('poc_target_merchants') }}
    where vertical is not null
),

place_types as (
    select
        trim(regexp_replace(upper(l.merchant_id), '[^A-Z0-9]+', ' ')) as brand_key,
        lower(trim(t.value::string))                                 as place_type
    from {{ source('places_landing', 'landing_ext_places') }} l,
         lateral flatten(input => split(coalesce(l.place_types, ''), ',')) t
    where l.merchant_id is not null
      and trim(t.value::string) <> ''
),

discovered_counts as (
    select pt.brand_key, x.vertical, count(*) as n
    from place_types pt
    join {{ ref('dim_place_type_vertical') }} x
        on pt.place_type = lower(x.place_type)
    group by 1, 2
),

discovered_modal as (
    select brand_key, vertical
    from discovered_counts
    qualify row_number() over (partition by brand_key order by n desc, vertical) = 1
)

select
    p.brand_key,
    coalesce(k.vertical, d.vertical)                               as vertical,
    case
        when k.vertical is not null then 'KNOWN_SEED'
        when d.vertical is not null then 'DISCOVERED_PLACES'
        else 'WITHHELD_UNKNOWN'
    end                                                            as vertical_basis
from population p
left join known k            on k.brand_key = p.brand_key
left join discovered_modal d on d.brand_key = p.brand_key
