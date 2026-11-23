{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['staging', 'option15']) }}

-- =============================================================================
-- stg_ai_mode_facts_opt15  —  grained, citation-gated Google AI Mode facts.
--
-- Reads LANDING_AI_MODE_FACT (landed at INGESTION by the AI-Mode workflow's Cortex
-- "extract facts" node / SP_AI_MODE_EXTRACT). Keeps the LATEST run per
-- (job, fact_type, fact_key) and re-asserts the anti-fabrication contract: a fact with no
-- source_url is dropped here too. Every row is Tier B / AI_SYNTHESIS / UNREVIEWED /
-- qualifies_for_sizing = FALSE. Unlike stg_ai_mode_signals_opt15 (brittle regex), these
-- facts carry an explicit geo_grain (GLOBAL/REGION/COUNTRY/CITY) so a global total is never
-- mistaken for a country count. Builds only when tier 'B' is enabled (opt15 target).
-- =============================================================================
with raw as (
    select * from {{ source('ai_mode_landing', 'landing_ai_mode_fact') }}
),

latest as (
    select *
    from raw
    where source_url is not null and trim(source_url) <> ''
    qualify row_number() over (
        partition by job_id, fact_type, fact_key
        order by retrieval_timestamp desc nulls last, ai_run_id desc
    ) = 1
)

select
    ai_run_id,
    job_id,
    merchant,
    brand_key,
    country,
    question_kind,
    fact_type,
    geo_grain,
    geo_name,
    product_family,
    provider,
    value_number,
    value_text,
    value_unit,
    currency,
    as_of_year,
    source_url,
    citation_title,
    snippet,
    confidence,
    extract_model,
    method,
    coalesce(as_of_basis, 'RETRIEVAL_DATE')                 as as_of_basis,
    cast('opt_b_google_ai_mode' as varchar)                 as source_id,
    cast('AI_SYNTHESIS' as varchar)                         as source_kind,
    cast('Google AI Mode (SerpApi google_ai_mode engine)' as varchar) as source_name,
    cast('B' as varchar)                                    as source_tier,
    coalesce(review_state, 'UNREVIEWED')                    as review_state,
    false                                                   as qualifies_for_sizing
from latest
