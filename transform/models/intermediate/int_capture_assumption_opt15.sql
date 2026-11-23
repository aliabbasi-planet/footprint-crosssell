{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_capture_assumption_opt15  —  capture / success band per brand x country.
--
-- Keyed on relationship_strength (warmer -> higher) from int_relationship_graph_opt15,
-- bands from dim_capture_band (mirrors config.CAPTURE_BANDS). This is a LABELLED
-- ASSUMPTION (ASSUMPTION_UNFIT) — never a modelled probability — until a real
-- win/loss feed exists. Mirrors analytics/capture.py. Builds only under tier 'B'.
-- =============================================================================
with rel as (
    select brand_key, country, relationship_strength, scenario_code, opportunity_type
    from {{ ref('int_relationship_graph_opt15') }}
),

fallback as (
    select capture_low, capture_mid, capture_high
    from {{ ref('dim_capture_band') }}
    where relationship_strength = 'UNKNOWN'
)

select
    r.brand_key,
    r.country,
    r.relationship_strength,
    r.scenario_code,
    r.opportunity_type,
    coalesce(b.capture_low, f.capture_low)   as capture_low,
    coalesce(b.capture_mid, f.capture_mid)   as capture_mid,
    coalesce(b.capture_high, f.capture_high) as capture_high,
    cast('ASSUMPTION_UNFIT' as varchar)      as capture_label,
    cast('Differentiated by relationship strength; assumption only, no fitted win/loss model yet.' as varchar) as capture_basis
from rel r
left join {{ ref('dim_capture_band') }} b on r.relationship_strength = b.relationship_strength
cross join fallback f
