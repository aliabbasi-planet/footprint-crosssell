{{ config(enabled=source_tier_enabled('B'), tags=['option15']) }}

-- Non-sizing contract for the LEAD_GEN footprint + mid-market study. Every row across
-- the signal model and both marts must be CANDIDATE / NON-SIZING / Tier B / UNREVIEWED.
-- Gated to tier 'B' so it never runs under Option A. Returns offending rows -> empty = pass.
with violations as (
    select cast('int_leadgen_signal_opt15' as varchar) as model, place_id as detail
    from {{ ref('int_leadgen_signal_opt15') }}
    where qualifies_for_sizing <> false or source_tier <> 'B' or review_state <> 'UNREVIEWED'

    union all
    select cast('mart_leadgen_market_gap_opt15' as varchar), country || ' | ' || vertical
    from {{ ref('mart_leadgen_market_gap_opt15') }}
    where qualifies_for_sizing <> false or source_tier <> 'B'
       or review_state <> 'UNREVIEWED' or qualification_status <> 'WITHHELD'

    union all
    select cast('mart_leadgen_midmarket_crosssell_opt15' as varchar), brand_key || ' | ' || product_family
    from {{ ref('mart_leadgen_midmarket_crosssell_opt15') }}
    where qualifies_for_sizing <> false or source_tier <> 'B'
       or review_state <> 'UNREVIEWED' or revenue_basis <> 'AI_THIRD_PARTY_HINT_NON_SIZING'
)

select * from violations
