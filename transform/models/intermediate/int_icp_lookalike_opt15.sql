{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_icp_lookalike_opt15  —  net-new ICP-lookalike score (CANDIDATE, NON-SIZING).
--
-- Reads the landed AI_SIMILARITY scores (footprint_opt15 lookalike). Keeps the
-- latest run per brand. This is a NET-NEW prioritization signal only (scenario 8):
-- how closely an unknown brand resembles the known mid-market ICP. It never feeds
-- sizing and never overrides relationship evidence for already-served brands.
-- Builds only under tier 'B' (opt15). Degrades gracefully: empty until scored.
-- =============================================================================
with scored as (
    select
        brand_key,
        nearest_icp,
        icp_lookalike_score,
        vertical,
        embed_model,
        basis,
        scored_at,
        lookalike_run_id
    from {{ source('icp_lookalike', 'landing_icp_lookalike') }}
),

latest as (
    select *
    from scored
    qualify row_number() over (
        partition by brand_key order by scored_at desc nulls last, lookalike_run_id desc
    ) = 1
)

select
    brand_key,
    nearest_icp,
    icp_lookalike_score,
    vertical,
    embed_model,
    basis,
    scored_at,
    cast('CANDIDATE_NON_SIZING' as varchar) as status,
    cast(false as boolean)                  as qualifies_for_sizing
from latest
