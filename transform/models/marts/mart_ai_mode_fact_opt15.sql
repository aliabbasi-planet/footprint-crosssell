{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- mart_ai_mode_fact_opt15  —  the grained Google AI Mode "complete table" deliverable.
--
-- The flat, analytics-ready fact set the Cortex extract produces from the AI Mode answers:
-- one row per merchant x (geo_grain, geo_name) x fact_type, each with its value, provider/
-- currency where relevant, the exact citation (source_url + snippet) and an explainability
-- object. This is the grained companion to mart_ai_mode_discovery_opt15 (which is the
-- country FOOTPRINT_COUNT headline): here you can read city/region footprint breakdowns,
-- per-capability providers, revenue with currency+year, the official domain and the
-- operating model — all citation-gated.
--
-- Discipline (unchanged): every row is CANDIDATE / NON-SIZING. qualifies_for_sizing is
-- FALSE and qualification_status is WITHHELD; AI synthesis never overrides Option A and
-- never feeds a sized figure. Builds only under tier 'B' (opt15).
-- =============================================================================
with facts as (
    select * from {{ ref('stg_ai_mode_facts_opt15') }}
)

select
    merchant,
    brand_key,
    country                                                 as job_country,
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
    confidence,
    source_url,
    citation_title,
    snippet,
    source_id,
    source_kind,
    source_name,
    source_tier,
    review_state,
    extract_model,
    method,
    as_of_basis,
    qualifies_for_sizing,
    cast('WITHHELD' as varchar)                             as qualification_status,
    to_json(object_construct(
        'merchant', merchant,
        'fact_type', fact_type,
        'geo_grain', geo_grain,
        'geo_name', geo_name,
        'product_family', product_family,
        'provider', provider,
        'value_number', value_number,
        'value_text', value_text,
        'currency', currency,
        'as_of_year', as_of_year,
        'source_url', source_url,
        'snippet', snippet,
        'review_state', review_state,
        'qualifies_for_sizing', qualifies_for_sizing,
        'qualification_status', 'WITHHELD'
    ))                                                      as explainability
from facts
