{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- Option 1.5 — Enterprise brand COVERAGE (triage), brand grain.
--
-- One row per Enterprise population brand (from Enterprise_brands.xlsx). This is
-- a COVERAGE / triage surface: it shows where Planet already transacts, whether
-- sizing-grade external evidence exists, and a coarse INDICATIVE penetration.
-- It deliberately does NOT emit euro SAM / EV: a defensible, gate-bounded market
-- size is produced only by mart_market_sizing_opt15 (country grain, reuses the
-- footprint_v2 evidence + readiness gates). This removes the earlier un-gated,
-- grain-mismatched brand-level SAM/EV.
--
--   penetration_indicative = internal payment points / Option-A SIZING total.
--     Brand-grain, geography-blind and payment-point-vs-site, so it is a TRIAGE
--     bucket only (coverage_bucket), NOT a true share of wallet. Unclamped so
--     over-unity (grain mismatch / understated total) stays visible.
--   WITHHELD (null) when no sizing-grade Option-A total exists — never zero.
--   Google Places = candidate presence (lower bound), reconciled DIRECTIONALLY.
--
-- NON-SIZING deliverable: qualifies_for_sizing = false. Advisory/triage output.
-- =============================================================================
with population as (
    select
        trim(regexp_replace(upper(split_part(brand, '/', 1)), '[^A-Z0-9]+', ' ')) as brand_key,
        any_value(brand)                       as brand,
        max(enterprise_flag)                   as enterprise_flag,
        any_value(ae_owner)                    as ae_owner,
        sum(internal_store_count)              as internal_served_stores,
        sum(internal_ccc_revenue)              as internal_ccc_revenue,
        any_value(coverage_status)             as coverage_status
    from {{ source('enterprise', 'enterprise_population') }}
    group by 1
),

brand_totals as (
    select
        trim(regexp_replace(upper(split_part(t.merchant, '/', 1)), '[^A-Z0-9]+', ' ')) as brand_key,
        max(case when r.qualifies_for_sizing then t.brand_total_units end)      as option_a_sizing_total,
        max(case when not r.qualifies_for_sizing then t.brand_total_units end)  as option_a_lead_total,
        max(case when r.qualifies_for_sizing then t.brand_total_countries end)  as option_a_sizing_countries,
        any_value(t.operating_model)                                           as operating_model,
        any_value(t.source_tier)                                               as option_a_source_tier,
        any_value(t.source_url)                                                as option_a_source_url,
        any_value(t.as_of_period)                                              as option_a_as_of
    from {{ ref('ext_brand_totals') }} t
    left join {{ ref('external_source_registry') }} r on t.source_id = r.source_id
    group by 1
),

places as (
    select
        trim(regexp_replace(upper(split_part(merchant, '/', 1)), '[^A-Z0-9]+', ' ')) as brand_key,
        sum(external_units)       as places_candidate_count,
        count(distinct country)   as places_countries
    from {{ ref('ext_google_places') }}
    group by 1
),

joined as (
    select
        p.brand_key,
        p.brand,
        p.enterprise_flag,
        p.ae_owner,
        p.coverage_status,
        p.internal_served_stores,
        p.internal_ccc_revenue,
        case when p.internal_served_stores > 0
             then p.internal_ccc_revenue / p.internal_served_stores end  as arpu_eur_per_store,
        bt.option_a_sizing_total,
        bt.option_a_lead_total,
        bt.option_a_sizing_countries,
        bt.operating_model,
        bt.option_a_source_tier,
        bt.option_a_source_url,
        bt.option_a_as_of,
        pl.places_candidate_count,
        pl.places_countries
    from population p
    left join brand_totals bt on bt.brand_key = p.brand_key
    left join places pl        on pl.brand_key = p.brand_key
),

measured as (
    select
        *,
        -- INDICATIVE penetration (NOT clamped): payment points vs published sites.
        case when option_a_sizing_total is null or option_a_sizing_total = 0 then null
             else round(internal_served_stores / option_a_sizing_total, 4)
        end                                                                   as penetration_indicative,
        case when option_a_sizing_total is null or option_a_sizing_total = 0 then 'WITHHELD_NO_TOTAL'
             when internal_served_stores / option_a_sizing_total > 1.0 then 'OVER_UNITY_GRAIN_OR_SOURCE'
             else 'OK'
        end                                                                   as penetration_flag,
        -- relationship-warmth capture ASSUMPTION band (annotation; no euros here)
        case when internal_served_stores > 0 then 'SAME_BRAND' else 'NET_NEW' end as capture_band,
        case when internal_served_stores > 0 then 0.10 else 0.02 end          as capture_low,
        case when internal_served_stores > 0 then 0.15 else 0.03 end          as capture_mid,
        case when internal_served_stores > 0 then 0.20 else 0.05 end          as capture_high
    from joined
)

select
    brand_key,
    brand,
    enterprise_flag,
    ae_owner,
    coverage_status,
    internal_served_stores,
    round(internal_ccc_revenue)            as internal_ccc_revenue_ref,
    round(arpu_eur_per_store)              as arpu_eur_per_store_ref,
    option_a_sizing_total,
    option_a_lead_total,
    option_a_sizing_countries,
    operating_model,
    option_a_source_tier,
    option_a_source_url,
    option_a_as_of,
    penetration_indicative,
    penetration_flag,
    -- coarse coverage bucket for triage (NOT a precise share of wallet)
    case
        when penetration_indicative is null then 'WITHHELD_NO_SIZING_TOTAL'
        when penetration_indicative > 1.0 then 'OVER_UNITY_REVIEW'
        when penetration_indicative >= 0.30 then 'HIGH'
        when penetration_indicative >= 0.05 then 'MEDIUM'
        else 'LOW'
    end                                    as coverage_bucket,
    capture_band,
    capture_low,
    capture_mid,
    capture_high,
    'ASSUMPTION_UNFIT'                     as capture_label,
    places_candidate_count,
    places_countries,
    -- directional Places reconciliation (Places = lower bound)
    case when option_a_sizing_total is null or option_a_sizing_total = 0 or places_candidate_count is null then null
         else round(places_candidate_count / option_a_sizing_total, 4)
    end                                    as places_coverage_ratio,
    case
        when option_a_sizing_total is null then 'OPTION_A_MISSING_WITHHELD'
        when places_candidate_count is null then 'NO_PLACES_CANDIDATES'
        when places_candidate_count > option_a_sizing_total * 1.10 then 'PLACES_EXCEEDS_OPTION_A_REVIEW'
        else 'PLACES_LOWER_BOUND_OK'
    end                                    as places_reconcile_status,
    -- sizing status + pointer: euro sizing lives in the gate-bounded mart
    case
        when option_a_sizing_total is null and option_a_lead_total is not null
            then 'WITHHELD_LEAD_ONLY_NON_SIZING'
        when option_a_sizing_total is null then 'WITHHELD_NO_OPTION_A'
        else 'DEFERRED_TO_GATED_SIZING'
    end                                    as sizing_status,
    case when option_a_sizing_total is not null
         then 'SEE mart_market_sizing_opt15 (gate-bounded, country grain)'
         else 'NO_SIZING_EVIDENCE_TRIAGE_ONLY'
    end                                    as sizing_pointer,
    'UNVERIFIED_ASSUMED_EUR'               as currency_status,
    cast(false as boolean)                 as qualifies_for_sizing,
    -- decomposable explainability (one line per figure basis)
    'Brand ' || brand
      || ' | coverage=' || coverage_status
      || ' | internal(ref)=' || internal_served_stores || ' points, EUR ' || round(internal_ccc_revenue) || ' (WORKBOOK_CCC_AGG, not ground truth)'
      || ' | OptionA_sizing_total(sites)=' || coalesce(to_varchar(option_a_sizing_total), 'WITHHELD')
         || case when option_a_source_url is not null then ' [' || option_a_source_tier || ' ' || option_a_as_of || ' ' || option_a_source_url || ']' else '' end
      || ' | penetration(indicative)=' || coalesce(to_varchar(penetration_indicative), 'WITHHELD') || ' [' || penetration_flag || ']'
      || ' | euro SIZING DEFERRED -> mart_market_sizing_opt15 (gate-bounded)'
      || ' | capture=' || capture_band || ' ' || capture_low || '-' || capture_high || ' (ASSUMPTION_UNFIT, no win/loss model)'
      || ' | places_candidates=' || coalesce(to_varchar(places_candidate_count), '0') || ' (lower bound; non-sizing corroboration)'
                                           as explainability
from measured
