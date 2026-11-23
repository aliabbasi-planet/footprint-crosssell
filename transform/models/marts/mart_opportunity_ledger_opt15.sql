{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- Option 1.5 — opportunity TRIAGE ledger (Enterprise Footprint + Mid-Market).
--
-- WIDE prioritisation across the whole Enterprise population (brand grain from
-- Enterprise_brands.xlsx). This is a TRIAGE / COVERAGE surface, NOT a sizing
-- one: euro market sizing is produced ONLY by the gate-bounded, country-grain
-- mart_market_sizing_opt15 (which reuses the footprint_v2 evidence + readiness
-- gates). Here, footprint euro value is deliberately WITHHELD and deferred to
-- that mart, so we never publish an un-gated, grain-mismatched SAM/EV at brand
-- grain. One row per brand x MOTION; the two metric systems never blend:
--
--   FOOTPRINT_EXPANSION  — brand has a sizing-grade Option-A total. We show an
--       INDICATIVE brand-grain penetration (payment points vs published sites,
--       unclamped + flagged) for triage; euro value = DEFERRED_TO_GATED_SIZING.
--   PRODUCT_CROSS_SELL   — we already serve the brand AND its vertical is known.
--       Lists eligible families; euro value WITHHELD (needs product holdings).
--   MID_MARKET           — NOT footprint-sizeable. Ranked by transparent
--       cross_sell_fit (0-100, a PRIORITY tier, NOT a probability). footprint
--       scale is credited ONLY when the vertical is known (else provisional),
--       so size never masquerades as fit. NO penetration here.
--
-- Google Places is a LOWER BOUND, reconciled DIRECTIONALLY (places<=total is
-- expected incompleteness; only places>total challenges Option A). All NON-
-- sizing, provenance-stamped, WITHHELD-not-guessed. Tier 'B' (opt15) only.
-- =============================================================================
with population as (
    select
        brand_key,
        any_value(brand)              as brand,
        max(enterprise_flag)          as enterprise_flag,
        any_value(ae_owner)           as ae_owner,
        sum(internal_store_count)     as internal_served_stores,
        sum(internal_ccc_revenue)     as internal_ccc_revenue
    from {{ source('enterprise', 'enterprise_population') }}
    group by brand_key
),

brand_totals as (
    select
        trim(regexp_replace(upper(split_part(t.merchant, '/', 1)), '[^A-Z0-9]+', ' ')) as brand_key,
        max(case when r.qualifies_for_sizing then t.brand_total_units end)      as option_a_sizing_total,
        max(case when r.qualifies_for_sizing then t.brand_total_countries end)  as option_a_countries,
        max(case when r.qualifies_for_sizing then t.source_tier end)            as option_a_source_tier,
        max(case when r.qualifies_for_sizing then t.source_url end)             as option_a_source_url,
        max(case when r.qualifies_for_sizing then t.as_of_period end)           as option_a_as_of
    from {{ ref('ext_brand_totals') }} t
    left join {{ ref('external_source_registry') }} r on t.source_id = r.source_id
    group by 1
),

brand_vertical as (
    select brand_key, vertical, vertical_basis from {{ ref('int_brand_vertical_opt15') }}
),

eligible as (
    select vertical, count(*) as eligible_families_count
    from {{ ref('product_eligibility') }}
    where upper(cast(is_eligible as varchar)) in ('TRUE', '1', 'YES')
    group by 1
),

places as (
    select
        trim(regexp_replace(upper(split_part(merchant, '/', 1)), '[^A-Z0-9]+', ' ')) as brand_key,
        sum(external_units) as places_candidate_count
    from {{ ref('ext_google_places') }}
    group by 1
),

base as (
    select
        p.brand_key,
        p.brand,
        p.enterprise_flag,
        p.internal_served_stores,
        case when p.internal_served_stores > 0
             then round(p.internal_ccc_revenue / p.internal_served_stores) end  as arpu_eur_ref,
        (p.internal_served_stores > 0)                                          as served_flag,
        bt.option_a_sizing_total,
        bt.option_a_countries,
        bt.option_a_source_tier,
        bt.option_a_source_url,
        bt.option_a_as_of,
        v.vertical,
        coalesce(v.vertical_basis, 'WITHHELD_UNKNOWN')                          as vertical_basis,
        e.eligible_families_count,
        pl.places_candidate_count,
        case when upper(coalesce(p.enterprise_flag, 'N')) = 'Y'
                  and (bt.option_a_sizing_total > 0 or bt.option_a_countries >= 2)
             then 'ENTERPRISE_FOOTPRINT' else 'MID_MARKET' end                  as primary_track,
        -- fit components (0..1 or NULL = no evidence). footprint_scale (c_fs) is
        -- credited ONLY when the vertical is known, so a big unclassified brand
        -- never ranks on size alone.
        case v.vertical when 'Hospitality' then 1.0 when 'Retail' then 0.9
             when 'F&B' then 0.8 when 'Other' then 0.2 else null end            as c_vr,
        case when v.vertical is not null
             then least(log(10, p.internal_served_stores + 1) / log(10, 1001), 1.0) end as c_fs,
        iff(p.internal_served_stores > 0, 1.0, 0.1)                             as c_rw
    from population p
    left join brand_totals  bt on bt.brand_key = p.brand_key
    left join brand_vertical v  on v.brand_key = p.brand_key
    left join eligible      e   on e.vertical = v.vertical
    left join places        pl  on pl.brand_key = p.brand_key
),

derived as (
    select
        base.*,
        -- INDICATIVE brand-grain penetration (payment points vs published sites);
        -- NOT clamped, so over-unity (grain mismatch / understated total) is visible.
        case when option_a_sizing_total is null or option_a_sizing_total = 0 then null
             else round(internal_served_stores / option_a_sizing_total, 4)
        end                                                                     as penetration_indicative,
        case when option_a_sizing_total is null or option_a_sizing_total = 0 then 'WITHHELD_NO_TOTAL'
             when internal_served_stores / option_a_sizing_total > 1.0 then 'OVER_UNITY_GRAIN_OR_SOURCE'
             else 'OK'
        end                                                                     as penetration_flag,
        case when option_a_sizing_total is null then null
             else greatest(option_a_sizing_total - internal_served_stores, 0)
        end                                                                     as footprint_gap_units,
        iff(served_flag, 'SAME_BRAND', 'NET_NEW')                               as fp_cap_band,
        iff(served_flag, 0.10, 0.02)                                            as fp_low,
        iff(served_flag, 0.15, 0.03)                                            as fp_mid,
        iff(served_flag, 0.20, 0.05)                                            as fp_high,
        -- transparent cross_sell_fit (renormalised over present components; pw withheld)
        round(100 * (coalesce(0.20 * c_vr, 0) + coalesce(0.20 * c_fs, 0) + coalesce(0.20 * c_rw, 0))
              / nullif((iff(c_vr is not null, 0.20, 0) + iff(c_fs is not null, 0.20, 0)
                        + iff(c_rw is not null, 0.20, 0)), 0), 1)               as cross_sell_fit,
        iff(c_vr is not null, 'MED', 'LOW')                                     as fit_conf,
        (c_vr is null)                                                          as fit_provisional,
        -- directional Places reconciliation (Places = lower bound)
        case when option_a_sizing_total is null or option_a_sizing_total = 0 or places_candidate_count is null then null
             else round(places_candidate_count / option_a_sizing_total, 4)
        end                                                                     as places_coverage_ratio,
        case when places_candidate_count is null then 'NO_PLACES'
             when option_a_sizing_total is null or option_a_sizing_total = 0 then 'NO_OPTION_A'
             when places_candidate_count / option_a_sizing_total > 1.10 then 'PLACES_EXCEEDS_OPTION_A_REVIEW'
             else 'PLACES_LOWER_BOUND_OK'
        end                                                                     as places_reconcile_status
    from base
),

footprint_rows as (
    select
        brand_key, brand, enterprise_flag, primary_track,
        'FOOTPRINT_EXPANSION'                       as motion,
        'FOOTPRINT_TRIAGE'                          as method,
        vertical, vertical_basis, internal_served_stores, arpu_eur_ref,
        option_a_sizing_total, option_a_source_tier, option_a_source_url, option_a_as_of,
        penetration_indicative, penetration_flag, footprint_gap_units,
        cast(null as number)                        as eligible_product_families,
        cast(null as float)                         as cross_sell_fit,
        cast(null as boolean)                       as fit_provisional,
        -- euro value DEFERRED to the gate-bounded mart_market_sizing_opt15
        cast(null as number)                        as addressable_value_eur,
        fp_cap_band                                 as capture_band,
        fp_low as capture_low, fp_mid as capture_mid, fp_high as capture_high,
        cast(null as number) as ev_low_eur, cast(null as number) as ev_mid_eur, cast(null as number) as ev_high_eur,
        places_candidate_count, places_coverage_ratio, places_reconcile_status,
        'DEFERRED_TO_GATED_SIZING'                  as sizing_status,
        'MED'                                       as confidence_tier,
        'FOOTPRINT_EXPANSION | ' || brand || ' | track=' || primary_track
            || ' | internal served(points)=' || internal_served_stores
            || ' | OptionA total(sites)=' || to_varchar(option_a_sizing_total)
            || ' [' || coalesce(option_a_source_tier, '?') || ' ' || coalesce(option_a_as_of, '?')
            || ' ' || coalesce(option_a_source_url, '') || ']'
            || ' | penetration(indicative)=' || coalesce(to_varchar(penetration_indicative), 'WITHHELD') || ' [' || penetration_flag || ']'
            || ' | gap(indicative)=' || coalesce(to_varchar(footprint_gap_units), 'WITHHELD')
            || ' | euro SIZING DEFERRED -> mart_market_sizing_opt15 (gate-bounded, country grain)'
            || ' | capture ' || fp_cap_band || ' ' || fp_low || '-' || fp_high || ' (ASSUMPTION_UNFIT)'
            || ' | places(lower bound)=' || coalesce(to_varchar(places_candidate_count), '0') || ' ' || places_reconcile_status as explainability
    from derived
    where option_a_sizing_total is not null and option_a_sizing_total > 0
),

product_rows as (
    select
        brand_key, brand, enterprise_flag, primary_track,
        'PRODUCT_CROSS_SELL'                        as motion,
        'PRODUCT_CROSS_SELL'                        as method,
        vertical, vertical_basis, internal_served_stores, arpu_eur_ref,
        option_a_sizing_total, option_a_source_tier, option_a_source_url, option_a_as_of,
        cast(null as float)                         as penetration_indicative,
        cast(null as varchar)                       as penetration_flag,
        cast(null as number)                        as footprint_gap_units,
        eligible_families_count                     as eligible_product_families,
        cast(null as float)                         as cross_sell_fit,
        cast(null as boolean)                       as fit_provisional,
        cast(null as number)                        as addressable_value_eur,
        'PLANET_BRAND_PRODUCT_GAP'                  as capture_band,
        0.12 as capture_low, 0.18 as capture_mid, 0.25 as capture_high,
        cast(null as number) as ev_low_eur, cast(null as number) as ev_mid_eur, cast(null as number) as ev_high_eur,
        places_candidate_count, places_coverage_ratio, places_reconcile_status,
        'WITHHELD_NEEDS_PRODUCT_HOLDINGS'           as sizing_status,
        'LOW'                                       as confidence_tier,
        'PRODUCT_CROSS_SELL | ' || brand || ' | we serve ' || internal_served_stores || ' points'
            || ' | vertical=' || coalesce(vertical, '?')
            || ' | eligible families=' || coalesce(to_varchar(eligible_families_count), '?')
            || ' | value WITHHELD (needs product holdings + per-product revenue)'
            || ' | capture PLANET_BRAND_PRODUCT_GAP 0.12-0.25 (ASSUMPTION_UNFIT)' as explainability
    from derived
    where served_flag and vertical is not null
),

midmarket_rows as (
    select
        brand_key, brand, enterprise_flag, primary_track,
        'MID_MARKET'                                as motion,
        'MIDMARKET_PROPENSITY'                      as method,
        vertical, vertical_basis, internal_served_stores, arpu_eur_ref,
        option_a_sizing_total, option_a_source_tier, option_a_source_url, option_a_as_of,
        cast(null as float)                         as penetration_indicative,
        cast(null as varchar)                       as penetration_flag,
        cast(null as number)                        as footprint_gap_units,
        eligible_families_count                     as eligible_product_families,
        cross_sell_fit,
        fit_provisional,
        cast(null as number)                        as addressable_value_eur,
        iff(served_flag, 'SAME_BRAND', 'NET_NEW')   as capture_band,
        iff(served_flag, 0.10, 0.02) as capture_low, iff(served_flag, 0.15, 0.03) as capture_mid,
        iff(served_flag, 0.20, 0.05) as capture_high,
        cast(null as number) as ev_low_eur, cast(null as number) as ev_mid_eur, cast(null as number) as ev_high_eur,
        places_candidate_count, places_coverage_ratio, places_reconcile_status,
        'FIT_RANKED_EV_WITHHELD'                    as sizing_status,
        fit_conf                                    as confidence_tier,
        'MID_MARKET | ' || brand || ' | cross_sell_fit=' || coalesce(to_varchar(cross_sell_fit), 'WITHHELD') || '/100'
            || ' (' || fit_conf || ' conf' || iff(fit_provisional, ', PROVISIONAL', '') || '; vertical=' || coalesce(vertical, 'UNKNOWN')
            || ', points=' || internal_served_stores || ', ' || iff(served_flag, 'served', 'not-served') || ')'
            || ' | CROSS_SELL_PRIORITY not a probability'
            || ' | EV WITHHELD (needs product-level revenue)'
            || ' | no footprint penetration (not footprint-sizeable)' as explainability
    from derived
    where option_a_sizing_total is null
),

ledger as (
    select * from footprint_rows
    union all select * from product_rows
    union all select * from midmarket_rows
)

select
    *,
    'ASSUMPTION_UNFIT'       as capture_label,
    'UNVERIFIED_ASSUMED_EUR' as currency_status,
    cast(false as boolean)   as qualifies_for_sizing
from ledger
