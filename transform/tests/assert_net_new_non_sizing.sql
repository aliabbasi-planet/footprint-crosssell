{{ config(enabled=source_tier_enabled('B'), tags=['option15']) }}

-- Non-sizing contract for the net-new prospect dataset: every row must be candidate /
-- non-sizing (qualifies_for_sizing = false, Tier B, UNREVIEWED) and expose the AI /
-- third-party HINT basis for any revenue figure. Gated to tier 'B' so it never runs
-- (nor references a disabled model) under Option A. Returns offending rows -> empty = pass.
select
    prospect_id,
    qualifies_for_sizing,
    source_tier,
    review_state,
    revenue_basis
from {{ ref('mart_net_new_prospects_opt15') }}
where qualifies_for_sizing <> false
   or source_tier <> 'B'
   or review_state <> 'UNREVIEWED'
   or revenue_basis <> 'AI_THIRD_PARTY_HINT_NON_SIZING'
