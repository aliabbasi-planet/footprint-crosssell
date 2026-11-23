{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['staging', 'option15']) }}

-- =============================================================================
-- stg_serpapi_prospects_opt15  —  net-new / mid-market prospects from the sister
-- team's SerpAPI lead-gen engine (AI_WORKSPACE.LEAD_GEN), via the frozen
-- LANDING_SERPAPI snapshot. Google-search + AI-ICP + Apollo sourced.
--
-- CANDIDATE / NON-SIZING. revenue_hint and store_count_hint are AI / third-party
-- values with NO per-field source_url or as_of, so every row is Tier B / UNREVIEWED /
-- qualifies_for_sizing = FALSE: they triage and prioritise, they NEVER size. One row
-- per (place_id, campaign). Builds only when tier 'B' is enabled (opt15 target).
-- =============================================================================
with raw as (
    select * from {{ source('serpapi_landing', 'landing_serpapi') }}
)

select
    place_id,
    trim(regexp_replace(upper(coalesce(brand_name_hq, brand_name, hotel_name)), '[^A-Z0-9]+', ' ')) as brand_key,
    coalesce(brand_name_hq, brand_name, hotel_name)        as prospect_name,
    hotel_name                                             as place_name,
    brand_name_hq,
    nullif(trim(country), '')                              as country,
    nullif(trim(city), '')                                 as city,
    type,
    latitude,
    longitude,
    website,
    rating,
    reviews_count,
    price_usd,
    searched_by_campaign                                   as campaign,
    icp_score,
    icp_classification,
    score_rationale,
    classification_rationale,
    -- HINTS ONLY — AI / third-party, never a sizing input
    revenue_hint,
    store_count_hint,
    head_office_country,
    head_office_market_remit,
    has_contact,
    coalesce(serpapi_is_client, false)                     as serpapi_is_client,
    scraped_at,
    cast('opt_b_serpapi_leadgen' as varchar)               as source_id,
    cast('THIRD_PARTY_COMPILATION' as varchar)             as source_kind,
    cast('SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN' as varchar) as source_name,
    cast('B' as varchar)                                   as source_tier,
    cast('UNREVIEWED' as varchar)                          as review_state,
    cast('RETRIEVAL_DATE' as varchar)                      as as_of_basis,
    to_varchar(scraped_at::date)                           as as_of_period,
    false                                                  as qualifies_for_sizing
from raw
qualify row_number() over (partition by place_id, searched_by_campaign order by scraped_at desc nulls last) = 1
