{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['external', 'option_b', 'option15']) }}

-- =============================================================================
-- ext_google_ai_mode  —  Option B, Google AI Mode (SerpApi).  OPTION 1.5 CANDIDATE.
--
-- Builds ONLY when `enabled_source_tiers` includes 'B' (the opt15 target). Under
-- Option A / dev / uat / prod this model is DISABLED and the AI Mode landing is never
-- touched, so Option A behaviour is unchanged.
--
-- Shapes the per-country candidate site counts the AI Mode answers asserted (each with
-- its citation) into the int_external_footprint contract. It PREFERS the grain-correct
-- Cortex facts (stg_ai_mode_facts_opt15: geo_grain = COUNTRY, so a GLOBAL total can never
-- be mislabelled as a country count) and FALLS BACK to the brittle regex signals
-- (stg_ai_mode_signals_opt15) only where no Cortex fact exists — a strictly
-- non-regressive improvement that keeps the same output columns.
--
-- Every row is Tier B / AI_SYNTHESIS / UNREVIEWED, and the registry row
-- opt_b_google_ai_mode has qualifies_for_sizing = FALSE. In int_external_evidence an
-- AI_SYNTHESIS kind can only ever classify as REQUIRES_REVIEW, so these counts
-- CORROBORATE and EXTEND coverage into Option-A-silent countries but are NEVER selected
-- over an admissible Option A figure and NEVER feed a qualified/sized number.
--
-- One row per merchant x country (largest cited candidate count wins).
-- =============================================================================
with fact_country as (
    -- Grain-correct Cortex facts: COUNTRY grain only, and only when the fact is about
    -- the job country (geo_name matches), so global/other-country totals are excluded.
    select
        merchant,
        country,
        value_number,
        source_url,
        as_of_year     as as_of_period,
        as_of_basis,
        review_state
    from {{ ref('stg_ai_mode_facts_opt15') }}
    where fact_type = 'FOOTPRINT_COUNT'
      and geo_grain = 'COUNTRY'
      and value_number is not null
      and merchant is not null
      and country is not null
      and upper(trim(geo_name)) = upper(trim(country))
    qualify row_number() over (partition by merchant, country order by value_number desc nulls last) = 1
),

signal_country as (
    -- Regex fallback (unchanged behaviour), used only where no Cortex fact exists.
    select
        merchant,
        country,
        value_number,
        source_url,
        as_of_period,
        as_of_basis,
        review_state
    from {{ ref('stg_ai_mode_signals_opt15') }}
    where signal_type = 'FOOTPRINT_COUNT'
      and value_number is not null
      and merchant is not null
      and country is not null
    qualify row_number() over (partition by merchant, country order by value_number desc nulls last) = 1
),

footprint as (
    select
        coalesce(f.merchant, s.merchant)           as merchant,
        coalesce(f.country, s.country)             as country,
        coalesce(f.value_number, s.value_number)   as value_number,
        coalesce(f.source_url, s.source_url)       as source_url,
        coalesce(f.as_of_period, s.as_of_period)   as as_of_period,
        coalesce(f.as_of_basis, s.as_of_basis)     as as_of_basis,
        coalesce(f.review_state, s.review_state)   as review_state
    from fact_country f
    full outer join signal_country s
        on f.merchant = s.merchant and f.country = s.country
)

select
    merchant,
    country,
    country                                             as country_raw,
    cast(round(value_number) as number(38, 0))          as external_units,
    cast('AI_SYNTHESIS_COUNT' as varchar)               as value_qualifier,
    cast('country' as varchar)                          as granularity,
    cast('opt_b_google_ai_mode' as varchar)             as source_id,
    cast('AI_SYNTHESIS' as varchar)                     as source_kind,
    cast('Google AI Mode (SerpApi google_ai_mode engine)' as varchar) as source_name,
    source_url,
    as_of_period,
    coalesce(as_of_basis, 'RETRIEVAL_DATE')             as as_of_basis,
    cast('B' as varchar)                                as source_tier,
    coalesce(review_state, 'UNREVIEWED')                as review_state
from footprint
where value_number is not null
