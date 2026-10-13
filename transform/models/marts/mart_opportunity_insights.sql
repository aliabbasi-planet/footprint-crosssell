{{ config(materialized='table', tags=['footprint_v2']) }}

-- =============================================================================
-- mart_opportunity_insights  —  one row per PoC merchant (all nine), the
-- data-exploratory view that answers "where are the gaps and how big is the
-- prize?". Contract footprint-v2.0.
--
-- Everything numeric is sourced from mart_steering_summary (observed Planet
-- GMV / fee / take rate) and mart_operator_opportunities (warm operator leads)
-- — this model NEVER invents a figure. GMV and fee stay unreconciled/assumed
-- EUR; the take rate (fee/GMV) is an OBSERVED ratio.
--
-- opportunity_score is deliberately simple and transparent: it ranks by the
-- OBSERVED processed volume (GMV TTM) Planet already runs for the merchant —
-- the biggest existing relationships are the biggest cross-sell prizes — and
-- gap_specificity says whether we can name the unserved countries yet or still
-- need Option-A discovery.
--
-- grounding_facts is the exact fact block fed to the LLM, stored so the reader
-- can see precisely where the narrative's claims come from. ai_narrative adds
-- FRAMING only; every number it may mention is one of the facts shown beside
-- it. If AI_COMPLETE yields nothing, a deterministic templated_narrative is
-- used instead and ai_narrative_status records which was shown.
-- =============================================================================

{% set narrative_model = var('footprint_narrative_model', 'llama3.1-70b') %}

with steering as (
    select * from {{ ref('mart_steering_summary') }}
),

operator_rollup as (
    select
        merchant,
        count(distinct operator_name)                                              as operator_lead_count,
        count(distinct iff(operator_is_planet_client, operator_name, null))         as warm_operator_count,
        count(distinct iff(gap_status = 'OPEN_GAP' and country <> 'GLOBAL', country, null)) as operator_open_gap_countries
    from {{ ref('mart_operator_opportunities') }}
    group by 1
),

base as (
    select
        s.merchant,
        s.vertical,
        -- scale / economics (all observed, assumed-EUR)
        s.observed_gmv_ttm_eur,
        s.observed_revenue_ttm_eur                                      as observed_fee_ttm_eur,
        s.observed_take_rate_pct,
        s.observed_take_rate_status,
        s.observed_fee_lifetime_eur,
        s.observed_gmv_lifetime_eur,
        s.observed_transactions_ttm,
        s.observed_annual_gmv_per_active_point_eur,
        s.observed_annual_rate_per_active_point_eur,
        -- footprint
        s.active_payment_points,
        s.served_countries,
        -- coverage gap (observed-list = countries the source actually names)
        s.observed_list_country_count,
        s.observed_list_admissibility,
        s.observed_list_as_of_period,
        s.served_in_observed_list,
        s.listed_unserved_in_observed_list,
        s.listed_unserved_observed_countries,
        s.country_list_status,
        s.brand_total_countries,
        s.brand_source_url,
        s.brand_as_of_period,
        s.brand_countries_admissibility,
        -- operators
        coalesce(o.operator_lead_count, 0)                              as operator_lead_count,
        coalesce(o.warm_operator_count, 0)                              as warm_operator_count,
        coalesce(o.operator_open_gap_countries, 0)                      as operator_open_gap_countries,
        s.snapshot_id,
        s.policy_version
    from steering s
    left join operator_rollup o on o.merchant = s.merchant
),

scored as (
    select
        *,
        -- Transparent ranking: observed processed volume is the prize signal.
        coalesce(observed_gmv_ttm_eur, 0)                               as opportunity_score,
        row_number() over (
            order by coalesce(observed_gmv_ttm_eur, 0) desc, merchant
        )                                                               as opportunity_rank,
        case
            when coalesce(observed_list_country_count, 0) > 0
                 and coalesce(listed_unserved_in_observed_list, 0) > 0  then 'NAMED_COUNTRY_GAPS'
            when coalesce(observed_list_country_count, 0) > 0
                 and coalesce(listed_unserved_in_observed_list, 0) = 0  then 'LISTED_FOOTPRINT_FULLY_SERVED'
            else 'NO_ADMISSIBLE_COUNTRY_LIST'
        end                                                             as gap_specificity
    from base
),

-- The exact, auditable fact block. Only observed figures; nothing fabricated.
grounded as (
    select
        *,
        'Merchant: ' || merchant || ' (' || coalesce(vertical, 'n/a') || ').'
        || chr(10) || 'Planet processed volume (GMV, trailing 12 months): EUR '
            || coalesce(to_varchar(round(observed_gmv_ttm_eur), '999,999,999,999'), 'not observed') || '.'
        || chr(10) || 'Planet fee revenue (trailing 12 months): EUR '
            || coalesce(to_varchar(round(observed_fee_ttm_eur), '999,999,999,999'), 'not observed')
            || iff(observed_take_rate_status = 'OBSERVED',
                   ' (observed take rate ' || to_varchar(observed_take_rate_pct, '990.000') || '%).', '.')
        || chr(10) || 'Planet fee revenue (lifetime): EUR '
            || coalesce(to_varchar(round(observed_fee_lifetime_eur), '999,999,999,999'), 'not observed') || '.'
        || chr(10) || 'Active payment points live with Planet: '
            || to_varchar(active_payment_points) || ' across ' || to_varchar(served_countries) || ' served countries.'
        || chr(10) || case
            when gap_specificity = 'NAMED_COUNTRY_GAPS'
                then 'Footprint evidence: a ' || lower(observed_list_admissibility)
                     || ' external source (as of ' || coalesce(observed_list_as_of_period, 'n/a') || ') names '
                     || to_varchar(observed_list_country_count) || ' countries for this brand; Planet serves '
                     || to_varchar(served_in_observed_list) || ' of them, leaving '
                     || to_varchar(listed_unserved_in_observed_list) || ' named unserved: '
                     || coalesce(listed_unserved_observed_countries, 'n/a') || '.'
            when gap_specificity = 'LISTED_FOOTPRINT_FULLY_SERVED'
                then 'Footprint evidence: Planet already serves every one of the '
                     || to_varchar(observed_list_country_count) || ' countries the external source names for this brand (as of '
                     || coalesce(observed_list_as_of_period, 'n/a') || ').'
            else 'Footprint evidence: no admissible per-country list exists for this brand yet'
                 || iff(brand_total_countries is not null,
                        '. The brand reports presence in about ' || to_varchar(brand_total_countries)
                        || ' countries (unverified published count, possibly a different country definition) while '
                        || 'Planet serves ' || to_varchar(served_countries) || '; the two counts are not a reliable '
                        || 'gap, so the specific unserved countries still need Option-A discovery to name.',
                        ', so specific unserved countries cannot be named yet - an Option-A discovery task, not zero whitespace.')
          end
        || chr(10) || 'Operator leads on file: ' || to_varchar(operator_lead_count)
            || ' (' || to_varchar(warm_operator_count) || ' already a Planet client = warm introductions).'
                                                                        as grounding_facts,
        -- deterministic fallback so a reader always gets a grounded explanation
        'Planet processed EUR ' || coalesce(to_varchar(round(observed_gmv_ttm_eur), '999,999,999,999'), 'an unobserved amount of')
            || ' in volume for ' || merchant || ' over the last 12 months, earning EUR '
            || coalesce(to_varchar(round(observed_fee_ttm_eur), '999,999,999,999'), 'an unobserved amount')
            || ' in fees across ' || to_varchar(active_payment_points) || ' active payment points in '
            || to_varchar(served_countries) || ' countries. '
            || case
                when gap_specificity = 'NAMED_COUNTRY_GAPS'
                    then 'An ' || lower(observed_list_admissibility) || ' external source names '
                         || to_varchar(listed_unserved_in_observed_list) || ' countries Planet does not yet serve ('
                         || coalesce(listed_unserved_observed_countries, 'n/a') || '), the concrete expansion targets.'
                when gap_specificity = 'LISTED_FOOTPRINT_FULLY_SERVED'
                    then 'Planet already serves every country the external source names for this brand, so growth here is depth, not new countries.'
                else 'No admissible per-country list exists for this brand yet'
                     || iff(brand_total_countries is not null,
                            '; the brand reports about ' || to_varchar(brand_total_countries)
                            || ' countries versus Planet''s ' || to_varchar(served_countries)
                            || ' served (not a reliable gap), so the specific targets still require Option-A discovery.',
                            ', so the specific gaps still require Option-A discovery.')
              end                                                       as templated_narrative
    from scored
),

narrated as (
    select
        *,
        AI_COMPLETE(
            '{{ narrative_model }}',
            'You are a commercial analyst for Planet, a global payments provider. '
            || 'Using ONLY the facts below, write 2 to 3 plain sentences for a sales lead that explain '
            || 'why this merchant is a footprint cross-sell opportunity and exactly where the evidence comes from. '
            || 'Rules: do not invent, estimate, or alter any number; refer only to the figures given; '
            || 'if a specific country list is not available, say so plainly. '
            || 'Output ONLY the sentences with no preamble, heading, bullet points, or restating these instructions.'
            || chr(10) || chr(10) || 'FACTS:' || chr(10) || grounding_facts
        )                                                               as ai_narrative_raw
    from grounded
)

select
    merchant,
    vertical,
    opportunity_rank,
    opportunity_score,
    gap_specificity,
    observed_gmv_ttm_eur,
    observed_fee_ttm_eur,
    observed_take_rate_pct,
    observed_take_rate_status,
    observed_fee_lifetime_eur,
    observed_gmv_lifetime_eur,
    observed_transactions_ttm,
    observed_annual_gmv_per_active_point_eur,
    observed_annual_rate_per_active_point_eur,
    active_payment_points,
    served_countries,
    observed_list_country_count,
    observed_list_admissibility,
    observed_list_as_of_period,
    served_in_observed_list,
    listed_unserved_in_observed_list,
    listed_unserved_observed_countries,
    country_list_status,
    brand_total_countries,
    brand_countries_admissibility,
    brand_source_url,
    brand_as_of_period,
    operator_lead_count,
    warm_operator_count,
    operator_open_gap_countries,
    templated_narrative,
    ai_narrative_raw,
    case
        when ai_narrative_raw is not null and length(trim(ai_narrative_raw)) > 0 then 'AI_GENERATED'
        else 'TEMPLATED_FALLBACK'
    end                                                                 as ai_narrative_status,
    coalesce(nullif(trim(ai_narrative_raw), ''), templated_narrative)   as opportunity_narrative,
    grounding_facts,
    'OBSERVED_GMV_TTM_EUR'                                              as opportunity_score_basis,
    'UNVERIFIED_ASSUMED_EUR'                                            as currency_status,
    snapshot_id,
    policy_version
from narrated
