{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_ai_footprint_signal_opt15  —  AI enrichment hints RECONCILED against Option A.
--
-- The AI enrichment (int_lead_enrichment_opt15) produces candidate HQ / store-count
-- hints. OPTION A IS THE DIRECTING TRUTH: here we reconcile the AI hint against the
-- sourced Option-A evidence (ext_brand_hq, int_external_evidence BRAND_TOTAL) and emit
-- an explicit status. AI never overrides Option A; an AI-only hint is flagged
-- "confirm via Option A". CANDIDATE / NON-SIZING. Builds only under tier 'B' (opt15).
-- =============================================================================
with ai as (
    select brand_key, hq_country as ai_hq_country, store_count_hint as ai_store_hint,
           enriched_vertical, fields_grounded
    from {{ ref('int_lead_enrichment_opt15') }}
),

opt_a_hq as (
    select
        trim(regexp_replace(upper(brand), '[^A-Z0-9]+', ' ')) as brand_key,
        any_value(hq_country) as option_a_hq_country
    from {{ ref('ext_brand_hq') }}
    group by 1
),

opt_a_total as (
    select
        trim(regexp_replace(upper(merchant), '[^A-Z0-9]+', ' ')) as brand_key,
        max(case when metric = 'BRAND_TOTAL_UNITS' and is_selected then value_number end) as option_a_brand_total,
        any_value(source_url) as option_a_total_source_url
    from {{ ref('int_external_evidence') }}
    group by 1
)

select
    coalesce(ai.brand_key, h.brand_key, t.brand_key) as brand_key,
    ai.ai_hq_country,
    h.option_a_hq_country,
    ai.ai_store_hint,
    t.option_a_brand_total,
    t.option_a_total_source_url,
    case
        when ai.ai_hq_country is null and h.option_a_hq_country is null then 'NEITHER'
        when ai.ai_hq_country is not null and h.option_a_hq_country is null then 'AI_ONLY_CONFIRM_VIA_OPTION_A'
        when ai.ai_hq_country is null and h.option_a_hq_country is not null then 'OPTION_A_ONLY'
        when upper(ai.ai_hq_country) = upper(h.option_a_hq_country) then 'AGREE'
        else 'CONFLICT_OPTION_A_WINS'
    end as hq_reconcile_status,
    case
        when t.option_a_brand_total is not null and ai.ai_store_hint is not null then 'BOTH_PRESENT'
        when t.option_a_brand_total is not null then 'OPTION_A_ONLY'
        when ai.ai_store_hint is not null then 'AI_HINT_ONLY_CONFIRM_VIA_OPTION_A'
        else 'NEITHER'
    end as footprint_reconcile_status,
    cast('Option A is the directing truth; AI hints are candidate until Option-A-confirmed.' as varchar) as basis,
    cast('CANDIDATE_NON_SIZING' as varchar) as status,
    cast(false as boolean) as qualifies_for_sizing
from ai
full outer join opt_a_hq h on ai.brand_key = h.brand_key
full outer join opt_a_total t on coalesce(ai.brand_key, h.brand_key) = t.brand_key
