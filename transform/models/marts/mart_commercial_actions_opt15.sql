{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- mart_commercial_actions_opt15  —  the unified, prioritised commercial dataset.
--
-- One row per economic opportunity (brand x country x motion), CRM-ready, with the
-- recommended next action, route, evidence and confidence. The three motions never
-- blend (design doc §2/§3):
--   FOOTPRINT_EXPANSION  — relationship graph S1-S6, brand x country, EV illustrative.
--   NET_NEW_ACQUISITION  — relationship graph S8; ICP-lookalike ranks the stranger.
--   PRODUCT_CROSS_SELL   — S7: served brand missing an eligible product family.
-- Every euro is ILLUSTRATIVE / NON-SIZING (qualifies_for_sizing = false); capture is a
-- LABELLED ASSUMPTION; every row carries a decomposable explainability block. Mirrors
-- analytics/commercial.py + confidence.py. Builds only under tier 'B' (opt15).
-- =============================================================================
with pop as (
    select
        trim(regexp_replace(upper(brand_key), '[^A-Z0-9]+', ' ')) as brand_key,
        any_value(brand)           as brand,
        any_value(enterprise_flag) as enterprise_flag,
        any_value(ae_owner)        as ae_owner
    from {{ source('enterprise', 'enterprise_population') }}
    group by 1
),

presence_agg as (
    select brand_key, listagg(distinct product_family, ', ') within group (order by product_family) as current_products
    from {{ ref('int_product_presence_opt15') }}
    group by 1
),

elig_agg as (
    select
        brand_key,
        count_if(is_gap)                                                                  as gap_count,
        count(*)                                                                          as eligible_count,
        listagg(distinct case when is_gap then product_family end, ', ')
            within group (order by case when is_gap then product_family end)              as gap_products,
        max_by(case when is_gap then product_family end,
               case when is_gap then (case product_family when 'DCC' then 7 when 'Tax Free' then 6
                                      when 'Acquiring' then 5 when 'Gateway' then 4
                                      when 'Fraud' then 3 when 'Token' then 2 when 'PMS' then 1
                                      else 0 end) end) as top_gap_product
    from {{ ref('int_product_eligibility_opt15') }}
    group by 1
),

open_opp as (
    select
        trim(regexp_replace(upper(merchant), '[^A-Z0-9]+', ' ')) as brand_key,
        (sum(coalesce(stores_in_open_opportunity, 0)) > 0)       as has_open_opp
    from {{ ref('int_internal_footprint') }}
    group by 1
),

lookalike as (
    select brand_key, icp_lookalike_score, nearest_icp
    from {{ ref('int_icp_lookalike_opt15') }}
),

-- motion 1 & 2: footprint expansion / net-new, one per brand x country
ev as (
    select
        e.brand_key, e.merchant, e.country, e.relationship_strength, e.scenario_code,
        e.opportunity_type, e.gap_units, e.sam_eur, e.benchmark_per_store_eur,
        e.capture_low, e.capture_mid, e.capture_high, e.capture_label,
        e.ev_p10_eur, e.ev_p50_eur, e.ev_p90_eur, e.ev_status,
        e.source_url, e.as_of_period, g.operator_name, g.operator_review_state
    from {{ ref('int_expected_value_opt15') }} e
    left join {{ ref('int_relationship_graph_opt15') }} g
        on e.brand_key = g.brand_key and e.country = g.country
),

footprint_rows as (
    select
        ev.brand_key,
        ev.country,
        ev.opportunity_type                                   as motion,
        ev.scenario_code,
        ev.relationship_strength,
        ev.operator_name,
        ev.gap_units,
        ev.sam_eur,
        ev.capture_low, ev.capture_mid, ev.capture_high, ev.capture_label,
        ev.ev_p10_eur, ev.ev_p50_eur, ev.ev_p90_eur, ev.ev_status,
        cast(null as varchar)                                 as cross_sell_product,
        ev.source_url, ev.as_of_period, ev.operator_review_state,
        la.icp_lookalike_score
    from ev
    left join lookalike la on ev.brand_key = la.brand_key
),

-- motion 3: product cross-sell, one per served brand with an eligible gap
cross_sell_rows as (
    select
        ea.brand_key,
        cast(null as varchar)                     as country,
        cast('PRODUCT_CROSS_SELL' as varchar)     as motion,
        cast('S7_PLANET_BRAND_PRODUCT_GAP' as varchar) as scenario_code,
        cast('PLANET_BRAND_PRODUCT_GAP' as varchar)    as relationship_strength,
        cast(null as varchar)                     as operator_name,
        cast(null as number)                      as gap_units,
        cast(null as float)                       as sam_eur,
        cast(null as float) as capture_low, cast(null as float) as capture_mid,
        cast(null as float) as capture_high, cast('ASSUMPTION_UNFIT' as varchar) as capture_label,
        cast(null as float) as ev_p10_eur, cast(null as float) as ev_p50_eur,
        cast(null as float) as ev_p90_eur, cast('WITHHELD_NEEDS_PRODUCT_VALUE' as varchar) as ev_status,
        ea.top_gap_product                        as cross_sell_product,
        cast(null as varchar) as source_url, cast(null as varchar) as as_of_period,
        cast(null as varchar) as operator_review_state,
        cast(null as float)   as icp_lookalike_score
    from elig_agg ea
    where ea.gap_count > 0
      and ea.brand_key in (select brand_key from presence_agg)   -- served brand
),

unioned as (
    select * from footprint_rows
    union all
    select * from cross_sell_rows
),

assembled as (
    select
        u.*,
        p.brand,
        p.enterprise_flag,
        p.ae_owner,
        pa.current_products,
        ea.gap_products,
        ea.gap_count,
        ea.eligible_count,
        coalesce(oo.has_open_opp, false)                           as has_open_opp,
        -- confidence (EVIDENCE quality) — coarse mart proxy over 4 components summing to 1.0.
        -- The full 5-component version lives in analytics/confidence.py (tested mirror).
        round(
            0.35 * iff(u.source_url is not null or u.operator_review_state is not null, 1, 0)
          + 0.30 * iff(u.sam_eur is not null, 1, 0)
          + 0.20 * iff(u.as_of_period is not null, 1, 0)
          + 0.15 * iff(u.relationship_strength in ('SAME_BRAND', 'SAME_OPERATOR', 'PLANET_BRAND_PRODUCT_GAP'), 1, 0)
        , 4)                                                       as confidence_score
    from unioned u
    left join pop p           on u.brand_key = p.brand_key
    left join presence_agg pa on u.brand_key = pa.brand_key
    left join elig_agg ea     on u.brand_key = ea.brand_key
    left join open_opp oo     on u.brand_key = oo.brand_key
)

select
    md5(coalesce(brand_key, '') || '|' || coalesce(country, '') || '|' || motion) as economic_opportunity_id,
    brand_key,
    coalesce(brand, brand_key)        as brand,
    enterprise_flag,
    ae_owner,
    country,
    motion,
    scenario_code,
    relationship_strength,
    operator_name,
    current_products,
    gap_products,
    cross_sell_product,
    gap_units,
    sam_eur,
    capture_low, capture_mid, capture_high, capture_label,
    ev_p10_eur, ev_p50_eur, ev_p90_eur, ev_status,
    icp_lookalike_score,
    -- recommended action + route (mirrors analytics/commercial.py)
    case
        when motion = 'PRODUCT_CROSS_SELL' then 'Attach ' || coalesce(cross_sell_product, 'an eligible product') || ' to the existing ' || coalesce(brand, brand_key) || ' relationship'
        when motion = 'NET_NEW_ACQUISITION' then 'New-logo outreach to ' || coalesce(brand, brand_key) || coalesce(' (ICP lookalike ' || to_varchar(round(icp_lookalike_score, 3)) || ')', '')
        when scenario_code = 'S1_SAME_BRAND_NEW_STORE' then 'Add stores to the existing ' || coalesce(brand, brand_key) || ' estate' || coalesce(' in ' || country, '')
        when scenario_code = 'S2_SAME_BRAND_NEW_COUNTRY' then 'Open ' || coalesce(country, 'a new country') || ' for ' || coalesce(brand, brand_key) || ' (new-country expansion)'
        when scenario_code in ('S3_SAME_OPERATOR_SAME_BRAND','S4_SAME_OPERATOR_DIFF_BRAND') then 'Warm intro via operator ' || coalesce(operator_name, '(known operator)') || ' for ' || coalesce(brand, brand_key) || coalesce(' in ' || country, '')
        when scenario_code = 'S5_SAME_PARENT_DIFF_BRAND' then 'Group/portfolio play into ' || coalesce(brand, brand_key) || ' via the parent relationship'
        when scenario_code = 'S6_SAME_FRANCHISEE_ADDITIONAL' then 'Franchisee-led expansion for ' || coalesce(brand, brand_key) || coalesce(' in ' || country, '')
        else 'Expand the ' || coalesce(brand, brand_key) || ' relationship' || coalesce(' in ' || country, '')
    end as recommended_action,
    case relationship_strength
        when 'SAME_BRAND' then 'DIRECT_INCUMBENT_AE'
        when 'PLANET_BRAND_PRODUCT_GAP' then 'DIRECT_PRODUCT_ATTACH'
        when 'SAME_OPERATOR' then 'OPERATOR_LED_WARM'
        when 'SAME_PARENT' then 'GROUP_PORTFOLIO'
        when 'SAME_FRANCHISEE' then 'FRANCHISEE_LED_WARM'
        else 'NEW_LOGO_COLD'
    end as route,
    -- commercial_action_status (NEW / QUALIFIED / WITHHELD / IN_CRM)
    case
        when has_open_opp then 'IN_CRM'
        when ev_status like 'WITHHELD%' then 'WITHHELD'
        else 'NEW'
    end as commercial_action_status,
    round(confidence_score, 4) as confidence_score,
    case
        when confidence_score >= 0.7 then 'HIGH'
        when confidence_score >= 0.4 then 'MEDIUM'
        else 'LOW'
    end as confidence_tier,
    to_json(object_construct(
        'subject', object_construct('brand', coalesce(brand, brand_key), 'country', country, 'motion', motion),
        'classification', object_construct('scenario_code', scenario_code, 'relationship_strength', relationship_strength),
        'current_products', current_products,
        'gap_products', gap_products,
        'funnel', object_construct('gap_units', gap_units, 'sam_eur', sam_eur, 'withheld', (sam_eur is null)),
        'capture_assumption', object_construct('low', capture_low, 'mid', capture_mid, 'high', capture_high, 'label', capture_label),
        'expected_value', object_construct('p10', ev_p10_eur, 'p50', ev_p50_eur, 'p90', ev_p90_eur, 'status', ev_status),
        'evidence', object_construct('source_url', source_url, 'as_of', as_of_period, 'operator_review_state', operator_review_state),
        'lookalike', icp_lookalike_score
    )) as explainability,
    source_url,
    as_of_period,
    cast('ASSUMPTION_UNFIT' as varchar)        as capture_label_contract,
    cast('UNVERIFIED_ASSUMED_EUR' as varchar)  as currency_status,
    cast(false as boolean)                     as qualifies_for_sizing
from assembled
