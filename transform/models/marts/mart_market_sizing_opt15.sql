{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['marts', 'option15']) }}

-- =============================================================================
-- Option 1.5 — SCIENTIFIC market sizing (TAM / SAM / SOM), country grain.
--
-- Builds ON TOP of the existing footprint_v2 science (it does NOT re-derive a
-- looser parallel): mart_country_whitespace supplies the evidence-selected
-- external units + whitespace gap, int_arpu_band_opt15 supplies a robust ARPU
-- band, and mart_evidence_readiness supplies the qualification verdict. Option
-- 1.5 adds the explicit funnel, ranges, triangulation, directional Places
-- reconciliation and the payment-point<->site grain bridge.
--
-- FUNNEL (per merchant x country):
--   TAM  = admissible brand-published total sites (brand-level context,
--          NON_ADDITIVE across country rows).
--   SAM  = external units in SERVICEABLE-NOW countries only: WAP has proven it
--          operates there (int_internal_footprint) AND the product is eligible
--          for the vertical (product_eligibility). Units in not-yet-served
--          countries are new_country_units (TAM - SAM upside), kept OUT of SAM.
--   SOM  = whitespace gap x capture band (low/base/high). ILLUSTRATIVE until
--          the ASSUMPTION_APPROVAL gate PASSes.
--   VALUE = units x ARPU band (P25/median/P75), currency UNVERIFIED_ASSUMED_EUR.
--
-- DISCIPLINE: qualification_status comes from the readiness gates; while any
-- mandatory gate is unmet (today: PHYSICAL_SITE_GRAIN etc.), value_class =
-- ILLUSTRATIVE and qualifies_for_sizing = false. Penetration is reported RAW
-- with an OVER_UNITY/grain flag (payment points vs sites), never silently
-- clamped. Google Places is a lower bound, reconciled directionally.
-- =============================================================================
with whitespace as (
    select
        merchant, vertical, country, region,
        external_units,
        internal_stores            as internal_points,
        gap_units,
        gap_kind,
        source_name, source_url, as_of_period, source_tier,
        source_admissibility, evidence_status, review_state
    from {{ ref('mart_country_whitespace') }}
),

served_countries as (
    select distinct country
    from {{ ref('int_internal_footprint') }}
    where country is not null
),

eligible_vertical as (
    select vertical
    from {{ ref('product_eligibility') }}
    where upper(cast(is_eligible as varchar)) in ('TRUE', '1', 'YES')
    group by 1
),

arpu_country as (
    select merchant, country, arpu_p25_eur, arpu_median_eur, arpu_p75_eur, revenue_stores
    from {{ ref('int_arpu_band_opt15') }}
),

-- Merchant-level fallback band (mean of country bands) for countries without
-- an observed ARPU; clearly labelled MERCHANT_BLENDED when used.
arpu_merchant as (
    select
        merchant,
        round(avg(arpu_p25_eur), 2)    as m_arpu_low,
        round(avg(arpu_median_eur), 2) as m_arpu_base,
        round(avg(arpu_p75_eur), 2)    as m_arpu_high
    from arpu_country
    group by 1
),

grain_bridge as (
    select merchant, country, places_sites, points_per_site, grain_bridge_flag
    from {{ ref('int_grain_bridge_opt15') }}
),

readiness as (
    select
        merchant,
        count_if(is_mandatory_for_qualification and gate_status <> 'PASS')                     as mandatory_not_passed,
        listagg(distinct iff(is_mandatory_for_qualification and gate_status <> 'PASS', gate_id, null), ', ')
            within group (order by iff(is_mandatory_for_qualification and gate_status <> 'PASS', gate_id, null)) as blocking_gates
    from {{ ref('mart_evidence_readiness') }}
    group by 1
),

brand_total as (
    select merchant, value_number as brand_total_units, registry_qualifies_for_sizing as brand_qualifies_for_sizing
    from {{ ref('int_external_evidence') }}
    where metric = 'BRAND_TOTAL_UNITS' and is_selected
),

brand_countries as (
    select merchant, value_number as brand_total_countries
    from {{ ref('int_external_evidence') }}
    where metric = 'BRAND_TOTAL_COUNTRIES' and is_selected
),

operating as (
    select merchant, any_value(operating_model) as operating_model
    from {{ ref('ext_brand_totals') }}
    group by 1
),

country_sum as (
    select merchant, sum(external_units) as country_units_sum
    from whitespace
    group by 1
),

base as (
    select
        w.*,
        (sc.country is not null)                               as wap_serves_country,
        (ev.vertical is not null)                              as vertical_has_eligible_product,
        gb.places_sites,
        gb.points_per_site,
        gb.grain_bridge_flag,
        coalesce(ac.arpu_p25_eur,    am.m_arpu_low)            as arpu_low_eur,
        coalesce(ac.arpu_median_eur, am.m_arpu_base)           as arpu_base_eur,
        coalesce(ac.arpu_p75_eur,    am.m_arpu_high)           as arpu_high_eur,
        iff(ac.arpu_median_eur is not null, 'COUNTRY_OBSERVED',
            iff(am.m_arpu_base is not null, 'MERCHANT_BLENDED', 'WITHHELD_NO_REVENUE')) as arpu_basis,
        bt.brand_total_units,
        bt.brand_qualifies_for_sizing,
        bc.brand_total_countries,
        op.operating_model,
        cs.country_units_sum,
        coalesce(rd.mandatory_not_passed, 99)                  as mandatory_not_passed,
        rd.blocking_gates
    from whitespace w
    left join served_countries sc on sc.country = w.country
    left join eligible_vertical ev on ev.vertical = w.vertical
    left join grain_bridge gb      on gb.merchant = w.merchant and gb.country = w.country
    left join arpu_country ac      on ac.merchant = w.merchant and ac.country = w.country
    left join arpu_merchant am     on am.merchant = w.merchant
    left join brand_total bt       on bt.merchant = w.merchant
    left join brand_countries bc   on bc.merchant = w.merchant
    left join operating op         on op.merchant = w.merchant
    left join country_sum cs       on cs.merchant = w.merchant
    left join readiness rd         on rd.merchant = w.merchant
),

derived as (
    select
        base.*,
        (wap_serves_country and vertical_has_eligible_product)                 as is_serviceable_now,
        iff(wap_serves_country and vertical_has_eligible_product, external_units, 0) as sam_contribution_units,
        iff(not wap_serves_country, external_units, 0)                         as new_country_units,
        -- penetration RAW (not clamped); flag grain / over-unity explicitly
        case when external_units is null or external_units = 0 then null
             else round(internal_points / external_units, 4) end              as penetration_raw,
        case when external_units is null or external_units = 0 then 'WITHHELD_NO_TOTAL'
             when internal_points / external_units > 1.0 then 'OVER_UNITY_GRAIN_OR_SOURCE'
             else 'OK' end                                                     as penetration_flag,
        -- capture ASSUMPTION band by relationship warmth
        iff(internal_points > 0, 'SAME_BRAND', 'NET_NEW')                      as capture_band,
        iff(internal_points > 0, 0.10, 0.02)                                   as capture_low,
        iff(internal_points > 0, 0.15, 0.03)                                   as capture_mid,
        iff(internal_points > 0, 0.20, 0.05)                                   as capture_high,
        -- qualification verdict from the readiness gates
        iff(mandatory_not_passed = 0, 'QUALIFIED', 'WITHHELD')                 as qualification_status,
        iff(mandatory_not_passed = 0, 'QUALIFIED', 'ILLUSTRATIVE')            as value_class,
        -- directional Places reconciliation (Places = lower bound)
        case when external_units is null or external_units = 0 or places_sites is null then null
             else round(places_sites / external_units, 4) end                 as places_coverage_ratio,
        case when places_sites is null then 'NO_PLACES'
             when external_units is null or external_units = 0 then 'NO_OPTION_A'
             when places_sites / external_units > 1.10 then 'PLACES_EXCEEDS_OPTION_A_REVIEW'
             else 'PLACES_LOWER_BOUND_OK' end                                  as places_reconcile_status,
        -- bottom-up vs top-down triangulation
        case when country_units_sum is null or brand_total_units is null or brand_total_units = 0 then null
             else round(country_units_sum / brand_total_units, 4) end         as triangulation_ratio
    from base
),

priced as (
    select
        derived.*,
        -- SOM units = gap x capture band
        round(gap_units * capture_low, 1)                                     as som_low_units,
        round(gap_units * capture_mid, 1)                                     as som_base_units,
        round(gap_units * capture_high, 1)                                    as som_high_units,
        -- GAP value (100% of whitespace) x ARPU band
        case when gap_units is not null and arpu_low_eur is not null  then round(gap_units * arpu_low_eur)  end as gap_value_low_eur,
        case when gap_units is not null and arpu_base_eur is not null then round(gap_units * arpu_base_eur) end as gap_value_base_eur,
        case when gap_units is not null and arpu_high_eur is not null then round(gap_units * arpu_high_eur) end as gap_value_high_eur
    from derived
)

select
    merchant,
    country,
    region,
    vertical,
    'MERCHANT_COUNTRY'                                                         as grain,
    -- presence / counts
    internal_points,
    external_units,
    penetration_raw,
    penetration_flag,
    gap_units,
    gap_kind,
    -- TAM / SAM / SOM funnel ------------------------------------------------
    is_serviceable_now,
    sam_contribution_units,
    new_country_units,
    som_low_units,
    som_base_units,
    som_high_units,
    -- ARPU band + monetised whitespace (ILLUSTRATIVE unless QUALIFIED) -------
    arpu_low_eur,
    arpu_base_eur,
    arpu_high_eur,
    arpu_basis,
    gap_value_low_eur,
    gap_value_base_eur,
    gap_value_high_eur,
    case when gap_value_low_eur  is not null then round(gap_value_low_eur  * capture_low)  end as som_value_low_eur,
    case when gap_value_base_eur is not null then round(gap_value_base_eur * capture_mid)  end as som_value_base_eur,
    case when gap_value_high_eur is not null then round(gap_value_high_eur * capture_high) end as som_value_high_eur,
    -- capture assumption
    capture_band,
    capture_low,
    capture_mid,
    capture_high,
    'ASSUMPTION_UNFIT'                                                        as capture_label,
    -- brand-level context (NON_ADDITIVE across country rows) ----------------
    brand_total_units                                                        as tam_brand_total_units,
    brand_qualifies_for_sizing,
    brand_total_countries                                                    as tam_brand_total_countries,
    country_units_sum,
    triangulation_ratio,
    case when triangulation_ratio is null then 'NO_BASIS'
         when triangulation_ratio > 1.05 then 'BOTTOM_UP_EXCEEDS_TOTAL_REVIEW'
         when triangulation_ratio >= 0.80 then 'RECONCILED'
         when triangulation_ratio >= 0.40 then 'PARTIAL_COUNTRY_COVERAGE'
         else 'SPARSE_COUNTRY_COVERAGE' end                                  as triangulation_status,
    -- Places corroboration (lower bound) + grain bridge ---------------------
    places_sites,
    places_coverage_ratio,
    places_reconcile_status,
    points_per_site,
    grain_bridge_flag,
    -- operating model reachability (annotation only, never a SAM multiplier)
    operating_model,
    case
        when operating_model is null then 'UNKNOWN'
        when operating_model in ('company_operated', 'managed', 'retail') then 'DIRECT'
        when operating_model in ('franchised', 'licensed') then 'INDIRECT'
        else 'MIXED'
    end                                                                      as reachability_class,
    -- qualification / status ------------------------------------------------
    qualification_status,
    value_class,
    mandatory_not_passed,
    blocking_gates,
    'UNVERIFIED_ASSUMED_EUR'                                                  as currency_status,
    cast(false as boolean)                                                   as qualifies_for_sizing,
    -- provenance
    source_name,
    source_url,
    as_of_period,
    source_tier,
    source_admissibility,
    evidence_status,
    review_state,
    -- decomposable explainability (one line per figure basis)
    'SIZING | ' || merchant || ' / ' || country
      || ' | internal(points)=' || internal_points
      || ' vs external(sites)=' || coalesce(to_varchar(external_units), 'WITHHELD')
      || ' | penetration=' || coalesce(to_varchar(penetration_raw), 'WITHHELD') || ' [' || penetration_flag || ']'
      || ' | TAM(brand sites)=' || coalesce(to_varchar(brand_total_units), 'WITHHELD')
      || ' | serviceable_now=' || is_serviceable_now
      || ' | SAM_units=' || sam_contribution_units || ' | new_country_units=' || new_country_units
      || ' | gap=' || coalesce(to_varchar(gap_units), 'WITHHELD')
      || ' | ARPU band(' || arpu_basis || ')='
         || coalesce('EUR ' || arpu_low_eur || '/' || arpu_base_eur || '/' || arpu_high_eur, 'WITHHELD')
      || ' | SOM_value(base)=' || coalesce('EUR ' || to_varchar(round(gap_value_base_eur * capture_mid)), 'WITHHELD')
      || ' (' || value_class || '; capture ' || capture_band || ' ' || capture_low || '-' || capture_high || ' ASSUMPTION_UNFIT)'
      || ' | qualified=' || qualification_status
         || coalesce(' blocked_by[' || nullif(blocking_gates, '') || ']', '')
      || ' | triangulation=' || coalesce(to_varchar(triangulation_ratio), 'n/a')
      || ' | places(lower bound)=' || coalesce(to_varchar(places_sites), '0') || ' ' || places_reconcile_status
      || ' | currency UNVERIFIED_ASSUMED_EUR | NON-SIZING (advisory)'         as explainability
from priced
