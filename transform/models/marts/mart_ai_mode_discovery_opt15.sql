{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- mart_ai_mode_discovery_opt15  —  merchant-seeded Google AI Mode discovery deliverable.
--
-- The "uncovered market for OUR merchants, from Google AI Mode": one row per merchant x
-- country where AI Mode asserted a site count (FOOTPRINT_COUNT), with the Planet-served
-- count subtracted to show the gap, annotated against Option A, and attached to the
-- eligibility-gated cross-sell wedges and a revenue HINT for that country.
--
-- Discipline (unchanged): every figure is CANDIDATE / NON-SIZING. qualification_status
-- is WITHHELD; the AI count is REQUIRES_REVIEW and NEVER overrides Option A (shown in
-- ai_vs_option_a). revenue_basis is AI_THIRD_PARTY_HINT_NON_SIZING. Each row keeps its
-- citation (footprint_source_url) and an explainability object. The per-product cross-
-- sell detail (incl. countries with no count) lives in int_ai_crosssell_signal_opt15.
-- Builds only under tier 'B' (opt15).
-- =============================================================================
with ai_footprint as (
    select
        merchant,
        trim(regexp_replace(upper(merchant), '[^A-Z0-9]+', ' ')) as brand_key,
        country,
        external_units      as ai_units,
        source_url          as footprint_source_url,
        as_of_period        as footprint_as_of
    from {{ ref('ext_google_ai_mode') }}
),

internal as (
    select merchant, country, sum(internal_stores) as internal_stores, sum(former_stores) as former_stores
    from {{ ref('int_internal_footprint') }}
    group by 1, 2
),

-- Best NON-AI (Option A etc.) selected country figure, to show whether AI merely
-- corroborates/extends or is superseded by an admissible Option A number.
option_a as (
    select merchant, country, value_number as option_a_units, source_name as option_a_source
    from {{ ref('int_external_evidence') }}
    where metric = 'COUNTRY_UNITS'
      and source_id <> 'opt_b_google_ai_mode'
      and is_selected
    qualify row_number() over (partition by merchant, country order by as_of_date desc nulls last) = 1
),

revenue_hint as (
    select merchant, country,
        any_value(value_text)  as revenue_hint_text,
        any_value(source_url)  as revenue_source_url
    from {{ ref('stg_ai_mode_signals_opt15') }}
    where signal_type = 'REVENUE_HINT'
    group by 1, 2
),

brand_gaps as (
    select brand_key,
        count(distinct product_family)                                              as eligible_gap_count,
        listagg(distinct product_family, ', ') within group (order by product_family) as eligible_gap_products
    from {{ ref('int_product_eligibility_opt15') }}
    where is_gap
    group by 1
),

country_wedges as (
    select brand_key, country,
        listagg(distinct product_family || ' (' || ai_provider || ')', '; ')
            within group (order by product_family || ' (' || ai_provider || ')')  as competitor_provider_wedges
    from {{ ref('int_ai_crosssell_signal_opt15') }}
    where country is not null
      and crosssell_wedge = 'DISPLACE_COMPETITOR_PROVIDER'
      and ai_provider is not null
    group by 1, 2
)

select
    f.merchant,
    f.brand_key,
    f.country,
    f.ai_units,
    coalesce(i.internal_stores, 0)                                   as internal_payment_points,
    coalesce(i.former_stores, 0)                                     as former_planet_points,
    greatest(f.ai_units - coalesce(i.internal_stores, 0), 0)         as ai_uncovered_gap,
    (coalesce(i.internal_stores, 0) = 0)                             as is_whitespace,
    case
        when coalesce(i.internal_stores, 0) > 0 then 'DEPTH'
        when coalesce(i.former_stores, 0) > 0   then 'WIN_BACK'
        else 'NEW_COUNTRY'
    end                                                             as gap_kind,
    a.option_a_units,
    a.option_a_source,
    case
        when a.option_a_units is not null then 'OPTION_A_PRESENT_AI_SUPERSEDED'
        else 'OPTION_A_SILENT_AI_EXTENDS_COVERAGE'
    end                                                             as ai_vs_option_a,
    f.footprint_source_url,
    f.footprint_as_of,
    rh.revenue_hint_text,
    rh.revenue_source_url,
    cast('AI_THIRD_PARTY_HINT_NON_SIZING' as varchar)               as revenue_basis,
    coalesce(bg.eligible_gap_count, 0)                              as eligible_gap_count,
    bg.eligible_gap_products,
    cw.competitor_provider_wedges,
    cast('opt_b_google_ai_mode' as varchar)                         as source_id,
    cast('AI_SYNTHESIS' as varchar)                                 as source_kind,
    cast('Google AI Mode (SerpApi google_ai_mode engine)' as varchar) as source_name,
    cast('B' as varchar)                                            as source_tier,
    cast('UNREVIEWED' as varchar)                                   as review_state,
    cast('RETRIEVAL_DATE' as varchar)                               as as_of_basis,
    false                                                           as qualifies_for_sizing,
    cast('WITHHELD' as varchar)                                     as qualification_status,
    to_json(object_construct(
        'merchant', f.merchant,
        'country', f.country,
        'ai_units_candidate', f.ai_units,
        'internal_payment_points', coalesce(i.internal_stores, 0),
        'ai_uncovered_gap', greatest(f.ai_units - coalesce(i.internal_stores, 0), 0),
        'option_a_units', a.option_a_units,
        'ai_vs_option_a', iff(a.option_a_units is not null, 'OPTION_A_PRESENT_AI_SUPERSEDED', 'OPTION_A_SILENT_AI_EXTENDS_COVERAGE'),
        'footprint_source_url', f.footprint_source_url,
        'as_of', f.footprint_as_of,
        'eligible_gap_products', bg.eligible_gap_products,
        'competitor_provider_wedges', cw.competitor_provider_wedges,
        'revenue_hint', rh.revenue_hint_text,
        'revenue_basis', 'AI_THIRD_PARTY_HINT_NON_SIZING',
        'source', 'Google AI Mode (SerpApi google_ai_mode engine)',
        'review_state', 'UNREVIEWED',
        'qualifies_for_sizing', false,
        'qualification_status', 'WITHHELD'
    ))                                                              as explainability
from ai_footprint f
left join internal i      on f.merchant = i.merchant and f.country = i.country
left join option_a a      on f.merchant = a.merchant and f.country = a.country
left join revenue_hint rh on f.merchant = rh.merchant and f.country = rh.country
left join brand_gaps bg   on f.brand_key = bg.brand_key
left join country_wedges cw on f.brand_key = cw.brand_key and f.country = cw.country
