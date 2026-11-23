{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- mart_leadgen_market_gap_opt15  —  FOOTPRINT / uncovered-market map from the sister
-- team's AI_WORKSPACE.LEAD_GEN data (Google search + AI ICP), reconciled to our client
-- base. "Where is the uncovered market, by country x vertical, and how addressable is it."
--
-- Grain: country x vertical. Counts split the surveyed universe into uncovered
-- (net-new), existing-client (depth), and flagged-for-review, with the ICP-qualified and
-- reachable (has-contact) uncovered volume, plus the density of commercial signals
-- (tax-free / payments / competitor-provider) the AI rationale carried.
--
-- This is a COUNT-based market-gap view of the surveyed universe, kept SEPARATE from the
-- Option-A PoC footprint (mart_country_whitespace) on purpose — these are mostly
-- mid-market / net-new brands, not our 9 PoC merchants, so they never blend. CANDIDATE /
-- NON-SIZING: counts triage and prioritise; monetary sizing stays Option-A-gated and
-- WITHHELD. Tier 'B' only (opt15).
-- =============================================================================
with s as (
    select * from {{ ref('int_leadgen_signal_opt15') }}
)

select
    coalesce(country, 'UNKNOWN')                                                    as country,
    coalesce(vertical, 'Other/Unknown')                                             as vertical,
    count(distinct place_id)                                                        as surveyed_places,
    count(distinct brand_key)                                                       as surveyed_brands,
    count(distinct case when net_new_status = 'CONFIRMED_NET_NEW' then place_id end) as uncovered_places,
    count(distinct case when net_new_status = 'CONFIRMED_NET_NEW' then brand_key end) as uncovered_brands,
    count(distinct case when net_new_status = 'ALREADY_A_PLANET_CLIENT' then place_id end) as existing_client_places,
    count(distinct case when net_new_status = 'SERPAPI_FLAGGED_CLIENT' then place_id end)  as review_client_places,
    count(distinct case when net_new_status = 'CONFIRMED_NET_NEW' and icp_score >= 69 then place_id end) as icp_qualified_uncovered,
    count(distinct case when net_new_status = 'CONFIRMED_NET_NEW' and has_contact then place_id end)      as reachable_uncovered,
    count(distinct case when taxfree_signal then place_id end)                       as taxfree_signal_places,
    count(distinct case when payments_signal then place_id end)                      as payments_signal_places,
    count(distinct case when tf_competitor_provider is not null then place_id end)   as competitor_provider_places,
    count(distinct case when revenue_hint is not null then place_id end)             as revenue_hint_places,
    round(100.0 * count(distinct case when net_new_status = 'ALREADY_A_PLANET_CLIENT' then place_id end)
          / nullif(count(distinct place_id), 0), 1)                                 as surveyed_penetration_pct,
    cast('Count-based market gap over the AI_WORKSPACE.LEAD_GEN surveyed universe (SerpApi + AI ICP), reconciled to Planet CCL names. Non-sizing; monetary sizing stays Option-A-gated.' as varchar) as market_gap_basis,
    cast('opt_b_serpapi_leadgen' as varchar)                                        as source_id,
    cast('THIRD_PARTY_COMPILATION' as varchar)                                      as source_kind,
    cast('SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN' as varchar)          as source_name,
    cast('B' as varchar)                                                            as source_tier,
    cast('UNREVIEWED' as varchar)                                                   as review_state,
    false                                                                           as qualifies_for_sizing,
    cast('WITHHELD' as varchar)                                                     as qualification_status,
    to_json(object_construct(
        'country', coalesce(country, 'UNKNOWN'),
        'vertical', coalesce(vertical, 'Other/Unknown'),
        'surveyed_places', count(distinct place_id),
        'uncovered_places', count(distinct case when net_new_status = 'CONFIRMED_NET_NEW' then place_id end),
        'icp_qualified_uncovered', count(distinct case when net_new_status = 'CONFIRMED_NET_NEW' and icp_score >= 69 then place_id end),
        'reachable_uncovered', count(distinct case when net_new_status = 'CONFIRMED_NET_NEW' and has_contact then place_id end),
        'existing_client_places', count(distinct case when net_new_status = 'ALREADY_A_PLANET_CLIENT' then place_id end),
        'taxfree_signal_places', count(distinct case when taxfree_signal then place_id end),
        'payments_signal_places', count(distinct case when payments_signal then place_id end),
        'competitor_provider_places', count(distinct case when tf_competitor_provider is not null then place_id end),
        'source', 'SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN',
        'qualifies_for_sizing', false,
        'qualification_status', 'WITHHELD'
    ))                                                                              as explainability
from s
group by 1, 2
order by uncovered_places desc
