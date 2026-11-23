{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- mart_leadgen_midmarket_crosssell_opt15  —  MID-MARKET cross-sell from the sister
-- team's AI_WORKSPACE.LEAD_GEN data: "use only part of our products, conditioned on
-- being able to use them", annotated with what the AI found in-market.
--
-- Eligibility is the gate: a brand's vertical (derived in int_leadgen_signal) x
-- product_eligibility gives the ELIGIBLE families; we emit one row per brand x country x
-- eligible family, so we never suggest a product the merchant could not use. Each row is
-- annotated with the AI commercial signal for that family:
--   Tax Free  -> DISPLACE_COMPETITOR_PROVIDER (a competitor was named) / CONFIRM_TAXFREE_
--                POTENTIAL (tax-free mentioned) / ELIGIBLE_NO_SIGNAL
--   DCC/Acq/Gateway -> CONFIRM_PAYMENTS_SIGNAL (international-payments/currency mentioned)
--                      / ELIGIBLE_NO_SIGNAL
-- and routed by relationship: existing client (cross-sell), flagged (review first), or
-- net-new (acquire with product fit). CANDIDATE / NON-SIZING: revenue/size are HINTS,
-- the wedges are AI-rationale candidates (no per-row citation) for triage, never sizing.
-- Tier 'B' only (opt15); kept separate from the Option-A PoC commercial layer.
-- =============================================================================
with brand_country as (
    select
        brand_key,
        coalesce(country, 'UNKNOWN')                                        as country,
        max(vertical)                                                       as vertical,
        any_value(prospect_name)                                            as prospect_name,
        count(distinct place_id)                                            as surveyed_places,
        max(case net_new_status when 'ALREADY_A_PLANET_CLIENT' then 3
                                when 'SERPAPI_FLAGGED_CLIENT' then 2 else 1 end) as rel_rank,
        max(icp_score)                                                      as icp_score,
        max(tf_competitor_provider)                                         as tf_competitor_provider,
        boolor_agg(taxfree_signal)                                          as taxfree_signal,
        boolor_agg(payments_signal)                                         as payments_signal,
        boolor_agg(has_contact)                                             as has_contact,
        any_value(remit_scope)                                              as remit_scope,
        max(revenue_hint)                                                   as revenue_hint,
        any_value(rationale_snippet)                                        as rationale_snippet
    from {{ ref('int_leadgen_signal_opt15') }}
    where vertical is not null
    group by 1, 2
),

rel as (
    select *,
        case rel_rank when 3 then 'ALREADY_A_PLANET_CLIENT'
                      when 2 then 'SERPAPI_FLAGGED_CLIENT'
                      else 'CONFIRMED_NET_NEW' end                          as net_new_status
    from brand_country
),

eligible as (
    select lower(vertical) as vkey, product_family, rationale as eligibility_rationale
    from {{ ref('product_eligibility') }}
    where upper(cast(is_eligible as varchar)) in ('TRUE', '1', 'YES')
)

select
    r.brand_key,
    r.prospect_name,
    r.country,
    r.vertical,
    e.product_family,
    e.eligibility_rationale,
    r.net_new_status,
    case r.net_new_status
        when 'ALREADY_A_PLANET_CLIENT'  then 'EXISTING_CLIENT_CROSS_SELL'
        when 'SERPAPI_FLAGGED_CLIENT'   then 'REVIEW_CLIENT_STATUS_THEN_CROSS_SELL'
        else 'NET_NEW_ACQUIRE_WITH_PRODUCT'
    end                                                                     as motion,
    r.icp_score,
    case when r.icp_score >= 80 then 'HIGH' when r.icp_score >= 69 then 'MEDIUM'
         when r.icp_score is not null then 'LOW' else 'UNSCORED' end        as icp_band,
    case
        when e.product_family = 'Tax Free' and r.tf_competitor_provider is not null then 'DISPLACE_COMPETITOR_PROVIDER'
        when e.product_family = 'Tax Free' and r.taxfree_signal                     then 'CONFIRM_TAXFREE_POTENTIAL'
        when e.product_family in ('DCC', 'Acquiring', 'Gateway') and r.payments_signal then 'CONFIRM_PAYMENTS_SIGNAL'
        else 'ELIGIBLE_NO_SIGNAL'
    end                                                                     as crosssell_wedge,
    iff(e.product_family = 'Tax Free', r.tf_competitor_provider, null)      as competitor_provider,
    r.taxfree_signal,
    r.payments_signal,
    r.remit_scope,
    r.revenue_hint,
    cast('AI_THIRD_PARTY_HINT_NON_SIZING' as varchar)                       as revenue_basis,
    r.has_contact,
    r.surveyed_places,
    r.rationale_snippet,
    cast('opt_b_serpapi_leadgen' as varchar)                                as source_id,
    cast('THIRD_PARTY_COMPILATION' as varchar)                              as source_kind,
    cast('SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN' as varchar)  as source_name,
    cast('B' as varchar)                                                    as source_tier,
    cast('UNREVIEWED' as varchar)                                           as review_state,
    false                                                                   as qualifies_for_sizing,
    to_json(object_construct(
        'brand', r.prospect_name,
        'country', r.country,
        'vertical', r.vertical,
        'product_family', e.product_family,
        'relationship', r.net_new_status,
        'crosssell_wedge', case
            when e.product_family = 'Tax Free' and r.tf_competitor_provider is not null then 'DISPLACE_COMPETITOR_PROVIDER'
            when e.product_family = 'Tax Free' and r.taxfree_signal                     then 'CONFIRM_TAXFREE_POTENTIAL'
            when e.product_family in ('DCC', 'Acquiring', 'Gateway') and r.payments_signal then 'CONFIRM_PAYMENTS_SIGNAL'
            else 'ELIGIBLE_NO_SIGNAL' end,
        'competitor_provider', iff(e.product_family = 'Tax Free', r.tf_competitor_provider, null),
        'icp_score', r.icp_score,
        'revenue_hint', r.revenue_hint,
        'revenue_basis', 'AI_THIRD_PARTY_HINT_NON_SIZING',
        'remit_scope', r.remit_scope,
        'source', 'SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN',
        'qualifies_for_sizing', false
    ))                                                                      as explainability
from rel r
join eligible e on e.vkey = lower(r.vertical)
