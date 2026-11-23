{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_ai_crosssell_signal_opt15  —  eligibility-gated cross-sell, AI-Mode annotated.
--
-- Answers "mid-market cross-sell where they use only PART of our products, conditioned
-- on being able to use them": starts from the ELIGIBLE-BUT-UNUSED gaps
-- (int_product_eligibility_opt15.is_gap — eligible for the brand's vertical AND not
-- currently held) and annotates each with what Google AI Mode found in-country:
--   * PRODUCT_PRESENCE  — the brand appears to use this product class somewhere
--   * PRODUCT_PROVIDER  — the named provider (a competitor = displacement wedge;
--                         Planet = we already serve it elsewhere, an expansion wedge)
--
-- Grain: brand x product_family x country-with-a-signal (gaps with no AI signal appear
-- once with a null country). Eligibility is the gate: only eligible families are here,
-- so we never suggest a product the merchant could not use. CANDIDATE / NON-SIZING;
-- every annotation carries its citation. Builds only under tier 'B' (opt15).
-- =============================================================================
with gaps as (
    select brand_key, vertical, product_family, eligibility_rationale
    from {{ ref('int_product_eligibility_opt15') }}
    where is_gap
),

ai_pivot as (
    select
        brand_key,
        product_family,
        country,
        max(case when signal_type = 'PRODUCT_PRESENCE' then value_text end) as ai_presence_signal,
        max(case when signal_type = 'PRODUCT_PROVIDER' then value_text end) as ai_provider,
        max(case when signal_type = 'PRODUCT_PRESENCE' then snippet end)    as ai_presence_snippet,
        any_value(source_url)                                              as ai_signal_source_url,
        any_value(citation_title)                                         as ai_citation_title,
        max(as_of_period)                                                 as ai_as_of_period
    from {{ ref('stg_ai_mode_signals_opt15') }}
    where signal_type in ('PRODUCT_PRESENCE', 'PRODUCT_PROVIDER')
      and product_family is not null
    group by 1, 2, 3
)

select
    g.brand_key,
    g.vertical,
    g.product_family,
    g.eligibility_rationale,
    cast(true as boolean)                                   as is_eligible_gap,
    a.country,
    a.ai_presence_signal,
    a.ai_provider,
    a.ai_presence_snippet,
    a.ai_signal_source_url,
    a.ai_citation_title,
    a.ai_as_of_period,
    case
        when a.ai_provider is not null and a.ai_provider ilike '%planet%' then 'ALREADY_PLANET_ELSEWHERE'
        when a.ai_provider is not null                                    then 'DISPLACE_COMPETITOR_PROVIDER'
        when a.ai_presence_signal is not null                            then 'CONFIRM_PRODUCT_USAGE'
        else 'NO_AI_SIGNAL_ELIGIBLE_GAP'
    end                                                     as crosssell_wedge,
    cast('Eligible-but-unused product (int_product_eligibility_opt15.is_gap) annotated with '
      || 'Google AI Mode presence/provider signal; eligibility-gated, candidate, non-sizing.'
      as varchar)                                           as basis,
    cast('opt_b_google_ai_mode' as varchar)                 as source_id,
    cast('AI_SYNTHESIS' as varchar)                         as source_kind,
    cast('B' as varchar)                                    as source_tier,
    cast('UNREVIEWED' as varchar)                           as review_state,
    false                                                   as qualifies_for_sizing
from gaps g
left join ai_pivot a
    on g.brand_key = a.brand_key
   and g.product_family = a.product_family
