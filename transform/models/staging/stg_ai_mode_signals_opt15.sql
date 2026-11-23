{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['staging', 'option15']) }}

-- =============================================================================
-- stg_ai_mode_signals_opt15  —  merchant-seeded Google AI Mode signals, normalized.
--
-- Reads the citation-gated LANDING_AI_MODE_SIGNAL (landed by `footprint_opt15 ai-mode`
-- from SerpApi's google_ai_mode engine). Keeps the LATEST run per (job, signal_type,
-- signal_key) and re-asserts the anti-fabrication contract: a signal with no
-- source_url is dropped here too. Every row is Tier B / AI_SYNTHESIS / UNREVIEWED /
-- qualifies_for_sizing = FALSE. Builds only when tier 'B' is enabled (opt15 target);
-- degrades gracefully to empty until the AI Mode run lands, with zero rework.
-- =============================================================================
with raw as (
    select * from {{ source('ai_mode_landing', 'landing_ai_mode_signal') }}
),

latest as (
    select *
    from raw
    where source_url is not null and trim(source_url) <> ''
    qualify row_number() over (
        partition by job_id, signal_type, signal_key
        order by retrieval_timestamp desc nulls last, ai_run_id desc
    ) = 1
)

select
    ai_run_id,
    job_id,
    merchant,
    brand_key,
    country,
    signal_type,
    product_family,
    value_number,
    value_text,
    value_unit,
    source_url,
    citation_title,
    snippet,
    confidence,
    method,
    as_of_period,
    coalesce(as_of_basis, 'RETRIEVAL_DATE')                 as as_of_basis,
    cast('opt_b_google_ai_mode' as varchar)                 as source_id,
    cast('AI_SYNTHESIS' as varchar)                         as source_kind,
    cast('Google AI Mode (SerpApi google_ai_mode engine)' as varchar) as source_name,
    cast('B' as varchar)                                    as source_tier,
    coalesce(review_state, 'UNREVIEWED')                    as review_state,
    false                                                   as qualifies_for_sizing
from latest
