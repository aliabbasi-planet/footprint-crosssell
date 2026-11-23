{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_lead_enrichment_opt15  —  normalized lead-gen enrichment (CANDIDATE, NON-SIZING).
--
-- Reads the Python-structured LEAD_ENRICHMENT table (grounded firmographics with
-- field-level provenance; uncited values already WITHHELD at extraction, and PII
-- admitted only from a verified provider). Normalizes brand_key the SAME way as
-- int_brand_vertical_opt15 so it joins the Enterprise population and the mid-market
-- track, and keeps the latest run per brand.
--
-- revenue_band and store_count_hint are LEAD HINTS ONLY (revenue_is_sizing = false):
-- they triage mid-market / outreach fit; they NEVER feed footprint sizing, which
-- stays Option-A-gated. Vertical here is a free-text CANDIDATE and is deliberately
-- NOT wired into the eligibility-critical vertical model.
--
-- Builds only when tier 'B' is enabled (opt15 target); disabled under Option A.
-- Degrades gracefully: until enrichment lands, this is empty with zero rework.
-- =============================================================================
with enriched as (
    select
        trim(regexp_replace(upper(brand_key), '[^A-Z0-9]+', ' ')) as brand_key_norm,
        *
    from {{ source('lead_enrichment', 'lead_enrichment') }}
),

latest as (
    select *
    from enriched
    qualify row_number() over (
        partition by brand_key_norm
        order by extracted_timestamp desc nulls last, enrichment_run_id desc
    ) = 1
)

select
    brand_key_norm                       as brand_key,
    brand,
    legal_name,
    hq_country,
    hq_city,
    website,
    primary_vertical                     as enriched_vertical,   -- CANDIDATE free-text; not for eligibility
    operating_model,
    revenue_band                         as revenue_band_hint,   -- LEAD HINT only
    store_count_hint,                                            -- LEAD HINT only
    fields_grounded,
    fields_withheld,
    coalesce(has_contact_pii, false)     as has_contact_pii,
    pii_lawful_basis,
    fields_json,                                                 -- full per-field provenance
    -- Revenue LEAD HINTS (non-sizing), surfaced from fields_json. USD is Apollo's
    -- annual_revenue; EUR is the ingestion-time conversion at a dated ECB rate, carried
    -- with its source_url + rate date. Never a sizing input.
    try_parse_json(fields_json):revenue_usd:value::float         as revenue_usd_hint,
    try_parse_json(fields_json):revenue_eur:value::float         as revenue_eur_hint,
    try_parse_json(fields_json):revenue_eur:source_url::string   as revenue_eur_source_url,
    try_parse_json(fields_json):revenue_eur:as_of::string        as revenue_eur_as_of,
    enrichment_run_id,
    review_state,
    cast(false as boolean)               as revenue_is_sizing,
    cast(false as boolean)               as qualifies_for_sizing,
    cast('opt_b_gemini_grounded' as varchar) as source_id,
    cast('CANDIDATE_NON_SIZING' as varchar)  as enrichment_status,
    to_varchar(extracted_timestamp::date)    as as_of_period,
    cast('RETRIEVAL_DATE' as varchar)        as as_of_basis
from latest
