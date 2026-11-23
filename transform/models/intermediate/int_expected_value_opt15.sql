{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_expected_value_opt15  —  expected opportunity value per brand x country.
--
-- EV = SAM x capture x price_realisation, as P10/P50/P90. SAM = addressable gap
-- value from mart_country_whitespace (eligible gap units x Planet's OWN observed
-- revenue/store — never an external euro). Capture = relationship-aware ASSUMPTION
-- band (int_capture_assumption_opt15). price_realisation = 1.0 (ASSUMED_LIST_PRICE)
-- until a product rate card exists. All ILLUSTRATIVE / NON-SIZING: qualifies_for_sizing
-- stays false. EV WITHHELD where SAM is missing (never zero). Builds only under tier 'B'.
-- =============================================================================
with sam as (
    select
        trim(regexp_replace(upper(merchant), '[^A-Z0-9]+', ' ')) as brand_key,
        merchant,
        country,
        gap_units,
        value_full_eur            as sam_eur,
        benchmark_per_store_eur,
        benchmark_basis,
        source_url,
        as_of_period,
        currency_status
    from {{ ref('mart_country_whitespace') }}
),

cap as (
    select
        brand_key, country, relationship_strength, scenario_code, opportunity_type,
        capture_low, capture_mid, capture_high, capture_label
    from {{ ref('int_capture_assumption_opt15') }}
)

select
    c.brand_key,
    s.merchant,
    c.country,
    c.relationship_strength,
    c.scenario_code,
    c.opportunity_type,
    s.gap_units,
    s.sam_eur,
    s.benchmark_per_store_eur,
    s.benchmark_basis,
    c.capture_low,
    c.capture_mid,
    c.capture_high,
    c.capture_label,
    cast(1.0 as float)                   as price_realisation,
    cast('ASSUMED_LIST_PRICE' as varchar) as price_realisation_status,
    case when s.sam_eur is not null and c.capture_low is not null
         then round(s.sam_eur * c.capture_low, 2) end  as ev_p10_eur,
    case when s.sam_eur is not null and c.capture_mid is not null
         then round(s.sam_eur * c.capture_mid, 2) end  as ev_p50_eur,
    case when s.sam_eur is not null and c.capture_high is not null
         then round(s.sam_eur * c.capture_high, 2) end as ev_p90_eur,
    case when s.sam_eur is null then 'WITHHELD_NO_SAM' else 'ILLUSTRATIVE_ASSUMPTION' end as ev_status,
    coalesce(s.currency_status, 'UNVERIFIED_ASSUMED_EUR') as currency_status,
    s.source_url,
    s.as_of_period,
    cast(false as boolean) as qualifies_for_sizing
from cap c
left join sam s on c.brand_key = s.brand_key and c.country = s.country
