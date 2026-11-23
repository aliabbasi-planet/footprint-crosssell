{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_leadgen_signal_opt15  —  the sister team's AI_WORKSPACE.LEAD_GEN data turned
-- into footprint + cross-sell SIGNALS, reconciled against our client base.
--
-- Reads int_net_new_prospects_opt15 (SerpApi prospects already reconciled to real
-- Planet CCL names) and adds two derivations, both from the data the other team's AI
-- already produced:
--   * vertical  — from the campaign (then the place type), so product eligibility can
--                 be asserted ONLY where the vertical is known (else NULL = WITHHELD).
--   * commercial signals — parsed conservatively from score_rationale: a named
--                 COMPETITOR tax-free provider (displacement wedge), a tax-free
--                 potential mention, and an international-payments / cross-border /
--                 currency mention (DCC/acquiring interest). "Planet" is deliberately
--                 NOT read as a provider (it is client-status reasoning in the text);
--                 the Planet relationship comes from net_new_status.
--
-- CANDIDATE / NON-SIZING. revenue_hint / store_count_hint stay LEAD HINTS; the rationale
-- signals have no per-row citation, so they triage and route, never size. Tier 'B' only.
-- =============================================================================
with p as (
    select * from {{ ref('int_net_new_prospects_opt15') }}
)

select
    place_id,
    campaign,
    brand_key,
    prospect_name,
    country,
    city,
    type,
    -- Vertical for eligibility: campaign first, then place type; NULL where unknown so
    -- no eligibility is asserted without a basis (same discipline as the PoC models).
    case
        when campaign ilike '%hotel%' or campaign in ('caribbean_islands', 'dominican_republic') then 'Hospitality'
        when campaign ilike '%fashion%' or campaign ilike '%luxury%' or campaign ilike '%retail%' or campaign ilike '%grocery%' then 'Retail'
        when type ilike '%hotel%' or type ilike '%resort%' or type ilike '%lodging%' or type ilike '%hostel%'
          or type ilike '%bed & breakfast%' or type ilike '%accommodation%' or type ilike '%villa%'
          or type ilike '%guest%' or type ilike '% inn%' then 'Hospitality'
        when type ilike '%store%' or type ilike '%shop%' or type ilike '%clothing%' or type ilike '%jewel%'
          or type ilike '%watch%' or type ilike '%outlet%' or type ilike '%department%' or type ilike '%boutique%'
          or type ilike '%retail%' then 'Retail'
        else null
    end                                                             as vertical,
    net_new_status,
    net_new_basis,
    serpapi_is_client,
    planet_ccl_name_match,
    icp_score,
    case
        when icp_score >= 80       then 'HIGH'
        when icp_score >= 69       then 'MEDIUM'
        when icp_score is not null then 'LOW'
        else 'UNSCORED'
    end                                                             as icp_band,
    -- Named COMPETITOR tax-free provider (displacement wedge). Planet excluded (ambiguous).
    case
        when score_rationale ilike '%global blue%'  then 'Global Blue'
        when score_rationale ilike '%innova tax%'   then 'Innova Tax Free'
        when score_rationale ilike '%premier tax%'  then 'Premier Tax Free'
        when score_rationale ilike '%utu%'          then 'utu'
        when score_rationale ilike '%wevat%'        then 'Wevat'
        when score_rationale ilike '%refundit%'     then 'Refundit'
        else null
    end                                                             as tf_competitor_provider,
    (score_rationale ilike '%tax%free%' or score_rationale ilike '%vat%refund%'
        or score_rationale ilike '%duty%free%')                     as taxfree_signal,
    (score_rationale ilike '%international payment%' or score_rationale ilike '%cross-border%'
        or score_rationale ilike '%cross border%'   or score_rationale ilike '%currency conversion%'
        or score_rationale ilike '%multi-currency%' or score_rationale ilike '%dcc%')  as payments_signal,
    head_office_market_remit                                        as remit_scope,
    head_office_country,
    revenue_hint,
    store_count_hint,
    has_contact,
    left(score_rationale, 300)                                      as rationale_snippet,
    source_id,
    source_kind,
    source_name,
    source_tier,
    review_state,
    as_of_period,
    as_of_basis,
    qualifies_for_sizing
from p
