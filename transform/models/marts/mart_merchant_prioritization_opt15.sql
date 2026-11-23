{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- mart_merchant_prioritization_opt15  —  per-brand rollup + glass-box priority tier.
--
-- Aggregates mart_commercial_actions_opt15 to one row per brand and ranks brands with
-- a TRANSPARENT priority score (0-100, NOT a probability), renormalised over the
-- components we actually have (PRIORITY_WEIGHTS): illustrative EV, relationship warmth,
-- product-gap ratio, footprint-gap signal. primary_track separates ENTERPRISE_FOOTPRINT
-- / MID_MARKET / NET_NEW_ACQUISITION. Euro totals are ILLUSTRATIVE / NON-SIZING. Mirrors
-- analytics/commercial.priority_score. Builds only under tier 'B' (opt15).
-- =============================================================================
with actions as (
    select *
    from {{ ref('mart_commercial_actions_opt15') }}
),

elig as (
    select brand_key, count_if(is_gap) as gap_count, count(*) as eligible_count
    from {{ ref('int_product_eligibility_opt15') }}
    group by 1
),

per_brand as (
    select
        a.brand_key,
        any_value(a.brand)                                      as brand,
        any_value(a.enterprise_flag)                            as enterprise_flag,
        any_value(a.ae_owner)                                   as ae_owner,
        count(*)                                                as n_opportunities,
        count_if(a.motion = 'FOOTPRINT_EXPANSION')              as n_footprint,
        count_if(a.motion = 'PRODUCT_CROSS_SELL')               as n_cross_sell,
        count_if(a.motion = 'NET_NEW_ACQUISITION')              as n_net_new,
        round(sum(a.ev_p50_eur), 2)                             as total_ev_p50_eur_illustrative,
        sum(a.gap_units)                                        as total_footprint_gap_units,
        max(a.icp_lookalike_score)                              as icp_lookalike_score,
        max(a.confidence_score)                                 as best_confidence_score,
        any_value(a.current_products)                           as current_products,
        max(case a.relationship_strength
                when 'SAME_BRAND' then 1.0 when 'PLANET_BRAND_PRODUCT_GAP' then 0.9
                when 'SAME_OPERATOR' then 0.8 when 'SAME_PARENT' then 0.6
                when 'SAME_FRANCHISEE' then 0.6 else 0.1 end)   as relationship_warmth,
        max_by(a.recommended_action, coalesce(a.ev_p50_eur, 0)) as top_recommended_action,
        max_by(a.route, coalesce(a.ev_p50_eur, 0))              as top_route
    from actions a
    group by 1
),

components as (
    select
        pb.*,
        e.gap_count,
        e.eligible_count,
        -- EV signal: log-normalised to a ~EUR 10M pivot (illustrative)
        case when pb.total_ev_p50_eur_illustrative > 0
             then least(log(10, 1 + pb.total_ev_p50_eur_illustrative) / log(10, 1 + 10000000), 1.0) end as ev_signal,
        -- product gap ratio
        case when e.eligible_count > 0 then e.gap_count / e.eligible_count end as product_gap,
        -- footprint gap signal: log-normalised unserved units to a ~1000-unit pivot
        case when pb.total_footprint_gap_units > 0
             then least(log(10, 1 + pb.total_footprint_gap_units) / log(10, 1 + 1000), 1.0) end as footprint_gap
    from per_brand pb
    left join elig e on pb.brand_key = e.brand_key
)

select
    brand_key,
    coalesce(brand, brand_key)  as brand,
    enterprise_flag,
    ae_owner,
    case
        when upper(coalesce(enterprise_flag, 'N')) = 'Y' and n_footprint > 0 then 'ENTERPRISE_FOOTPRINT'
        when n_footprint > 0 or n_cross_sell > 0 then 'MID_MARKET'
        else 'NET_NEW_ACQUISITION'
    end as primary_track,
    n_opportunities, n_footprint, n_cross_sell, n_net_new,
    total_ev_p50_eur_illustrative,
    total_footprint_gap_units,
    current_products,
    gap_count, eligible_count,
    relationship_warmth,
    icp_lookalike_score,
    ev_signal, product_gap, footprint_gap,
    -- glass-box priority score (0-100), renormalised over present components
    round(100 * div0(
        0.35 * coalesce(ev_signal, 0) + 0.25 * coalesce(relationship_warmth, 0)
        + 0.20 * coalesce(product_gap, 0) + 0.20 * coalesce(footprint_gap, 0),
        0.35 * iff(ev_signal is not null, 1, 0) + 0.25 * iff(relationship_warmth is not null, 1, 0)
        + 0.20 * iff(product_gap is not null, 1, 0) + 0.20 * iff(footprint_gap is not null, 1, 0)
    ), 1) as priority_score,
    top_recommended_action,
    top_route,
    round(best_confidence_score, 4)            as confidence_score,
    cast('CROSS_SELL_PRIORITY' as varchar)     as priority_label,
    cast('UNVERIFIED_ASSUMED_EUR' as varchar)  as currency_status,
    cast(false as boolean)                     as qualifies_for_sizing
from components
