{{ config(enabled=source_tier_enabled('B'), tags=['option15']) }}

-- Non-sizing + anti-fabrication contract for the grained Google AI Mode Cortex-fact lane.
-- Gated to tier 'B' so it never runs (nor references a disabled model) under Option A.
-- Every landed fact is Tier B / AI_SYNTHESIS / UNREVIEWED / non-sizing, carries a citation
-- (source_url), and has a valid geo_grain. An uncited, sizing-flagged or mis-grained fact
-- is a defect. Returns offending rows -> empty = pass.
select
    cast('stg_ai_mode_facts_opt15' as varchar)                  as model,
    fact_type || ' | ' || coalesce(source_url, '(null)')        as detail
from {{ ref('stg_ai_mode_facts_opt15') }}
where qualifies_for_sizing <> false
   or source_tier <> 'B'
   or source_kind <> 'AI_SYNTHESIS'
   or source_url is null
   or trim(source_url) = ''
   or geo_grain not in ('GLOBAL', 'REGION', 'COUNTRY', 'CITY')
