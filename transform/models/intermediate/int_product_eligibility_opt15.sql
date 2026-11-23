{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_product_eligibility_opt15  —  eligible product families vs HELD -> cross-sell GAP.
--
-- "What we could sell them." Eligible = product_eligibility (per vertical) x the
-- brand's vertical from int_brand_vertical_opt15 (OUR data: KNOWN_SEED / DISCOVERED_
-- PLACES, else WITHHELD so no eligibility is asserted without a known vertical).
-- is_gap = eligible AND not currently held. Grain: brand_key x product_family.
-- CANDIDATE / NON-SIZING; builds only under tier 'B' (opt15).
-- =============================================================================
with brand_vertical as (
    select brand_key, vertical
    from {{ ref('int_brand_vertical_opt15') }}
    where vertical is not null
),

eligible as (
    select
        bv.brand_key,
        bv.vertical,
        pe.product_family,
        pe.rationale as eligibility_rationale
    from brand_vertical bv
    join {{ ref('product_eligibility') }} pe
        on lower(bv.vertical) = lower(pe.vertical)
    where upper(cast(pe.is_eligible as varchar)) in ('TRUE', '1', 'YES')
),

held as (
    select distinct brand_key, product_family
    from {{ ref('int_product_presence_opt15') }}
)

select
    e.brand_key,
    e.vertical,
    e.product_family,
    e.eligibility_rationale,
    (h.product_family is not null)            as currently_uses,
    (h.product_family is null)                as is_gap,
    cast('OBSERVED_HOLDINGS_VS_ELIGIBILITY' as varchar) as basis
from eligible e
left join held h
    on e.brand_key = h.brand_key and e.product_family = h.product_family
