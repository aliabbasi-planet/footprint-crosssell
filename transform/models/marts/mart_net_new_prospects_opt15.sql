{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- mart_net_new_prospects_opt15  —  the "market gaps for the unknown ones": ICP-scored
-- net-new / mid-market prospects Planet does not yet serve, from the sister team's
-- SerpAPI lead-gen engine, reconciled against our real client base.
--
-- Each row carries an ICP fit band, a next-best-action + route, a prospect confidence
-- (evidence quality, NOT a probability), revenue/size HINTS, and an explainability
-- object. Everything is CANDIDATE / NON-SIZING / qualifies_for_sizing = FALSE: the
-- revenue + store figures are AI / third-party HINTS (no per-field source_url), so
-- they triage and prioritise outreach but NEVER size a market. ICP qualify threshold
-- 69 mirrors the lead-gen campaigns. Tier 'B' only (opt15).
-- =============================================================================
with r as (
    select * from {{ ref('int_net_new_prospects_opt15') }}
)

select
    md5(coalesce(place_id, '') || '|' || coalesce(campaign, ''))  as prospect_id,
    place_id,
    brand_key,
    prospect_name,
    place_name,
    country,
    city,
    type,
    campaign,
    net_new_status,
    net_new_basis,
    planet_ccl_name_match,
    serpapi_is_client,
    icp_score,
    icp_classification,
    case
        when icp_score >= 80           then 'HIGH'
        when icp_score >= 69           then 'MEDIUM'
        when icp_score is not null     then 'LOW'
        else 'UNSCORED'
    end                                                           as icp_band,
    revenue_hint,
    store_count_hint,
    cast('AI_THIRD_PARTY_HINT_NON_SIZING' as varchar)             as revenue_basis,
    has_contact,
    case
        when net_new_status = 'ALREADY_A_PLANET_CLIENT'
            then 'Route to the existing account owner — already a Planet client; confirm before any new-logo outreach'
        when icp_score >= 69
            then 'New-logo outreach: strong ICP fit (' || to_varchar(icp_score) || ')'
        when icp_score is not null
            then 'Nurture / qualify: below the ICP threshold (' || to_varchar(icp_score) || ')'
        else 'Enrich and score before outreach'
    end                                                           as recommended_action,
    case
        when net_new_status = 'ALREADY_A_PLANET_CLIENT' then 'EXISTING_ACCOUNT_OWNER'
        else 'NEW_LOGO_COLD'
    end                                                           as route,
    round(
        0.5 * iff(icp_score is not null, 1, 0)
      + 0.2 * iff(revenue_hint is not null or store_count_hint is not null, 1, 0)
      + 0.2 * iff(has_contact, 1, 0)
      + 0.1 * iff(country is not null, 1, 0)
    , 2)                                                          as prospect_confidence,
    score_rationale,
    source_id,
    source_kind,
    source_name,
    source_tier,
    review_state,
    as_of_period,
    as_of_basis,
    qualifies_for_sizing,
    to_json(object_construct(
        'prospect', prospect_name,
        'country', country,
        'campaign', campaign,
        'icp_score', icp_score,
        'icp_classification', icp_classification,
        'net_new_status', net_new_status,
        'net_new_basis', net_new_basis,
        'revenue_hint', revenue_hint,
        'store_count_hint', store_count_hint,
        'revenue_basis', 'AI_THIRD_PARTY_HINT_NON_SIZING',
        'source', source_name,
        'review_state', review_state,
        'qualifies_for_sizing', qualifies_for_sizing
    ))                                                            as explainability
from r
