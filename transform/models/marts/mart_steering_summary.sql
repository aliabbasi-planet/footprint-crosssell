{{ config(materialized='table', tags=['footprint_v2']) }}

-- =============================================================================
-- mart_steering_summary  —  exactly one row per PoC merchant (all nine, even
-- when nothing is sourced). Contract footprint-v2.0.
--
-- Four outputs are kept apart and NEVER added together:
--   observed_*      Planet revenue observed in the common reference window at UID
--                   grain (unreconciled until Finance approves; currency unverified)
--   qualified_*     sum of QUALIFIED ledger rows of scenario qualified_v1 only;
--                   NULL + NO_SUPPORTED_TOTAL_YET when nothing qualifies (never 0)
--   illustrative_*  the legacy 10/25/100% scenario, labelled, not a forecast/floor
--   share_of_wallet NOT_AVAILABLE until a compatible wallet denominator exists
-- Coverage is set-based and gated (int_country_set_coverage); payment points are
-- source UIDs, not physical sites. Shared-UID residuals are disclosed per merchant
-- and are NOT additive across merchants.
-- =============================================================================

{% set gate_priority = [
    'MERCHANT_SCOPE', 'SOURCE_ADMISSIBILITY', 'EVIDENCE_REVIEW', 'PHYSICAL_SITE_GRAIN',
    'BENCHMARK_SUPPORT', 'FINANCE_RECONCILIATION', 'COMMERCIAL_ELIGIBILITY',
    'REVENUE_ATTRIBUTION', 'ASSUMPTION_APPROVAL', 'EVIDENCE_FRESHNESS', 'REVENUE_FRESHNESS'
] %}

with merchants as (
    select merchant, vertical, scope_level, scope_status
    from {{ ref('merchant_scope') }}
),

footprint as (
    select
        merchant,
        sum(internal_stores)                                            as active_payment_points,
        count(distinct iff(internal_stores > 0, country, null))         as served_countries,
        count(distinct iff(internal_stores = 0 and former_stores > 0, country, null)) as former_only_countries
    from {{ ref('int_internal_footprint') }}
    group by 1
),

fact as (
    select *
    from {{ ref('int_revenue_uid_product_month') }}
    where in_common_window
),

window_bounds as (
    select max(window_start) as window_start, max(window_end) as window_end
    from {{ ref('int_revenue_uid_product_month') }}
),

observed as (
    select
        merchant,
        sum(revenue_amount_eur)                                         as observed_revenue_ttm_eur,
        sum(transaction_value)                                          as observed_gmv_ttm_eur,
        sum(transaction_count)                                          as observed_transactions_ttm,
        sum(iff(not is_country_attributable, revenue_amount_eur, 0))    as non_country_revenue_eur,
        count(distinct datemonth)                                       as months_observed,
        max(datemonth)                                                  as revenue_data_through
    from fact
    where attribution_status = 'UNIQUE_MERCHANT'
    group by 1
),

-- Lifetime (unwindowed) book: the full history Planet has processed for each
-- merchant, so the headline is not truncated to the common 12-month window.
-- Same UID grain / assumed-EUR caveat; GMV = processed volume, fee = Planet revenue.
lifetime as (
    select
        merchant,
        sum(revenue_amount_eur)                                         as observed_fee_lifetime_eur,
        sum(transaction_value)                                          as observed_gmv_lifetime_eur,
        sum(transaction_count)                                          as observed_transactions_lifetime,
        min(datemonth)                                                  as revenue_first_month,
        max(datemonth)                                                  as revenue_last_month
    from {{ ref('int_revenue_uid_product_month') }}
    where attribution_status = 'UNIQUE_MERCHANT'
    group by 1
),

-- Per-UID window revenue -> merchant-level reporting-UID count and dispersion for
-- the realised per-payment-point rate. UID grain (payment points), assumed EUR.
uid_window as (
    select merchant, uid, sum(revenue_amount_eur) as uid_window_revenue_eur
    from fact
    where attribution_status = 'UNIQUE_MERCHANT'
    group by 1, 2
),

uid_stats as (
    select
        merchant,
        count(*)                                                        as reporting_uids,
        median(uid_window_revenue_eur)                                  as uid_window_p50_eur,
        percentile_cont(0.9) within group (order by uid_window_revenue_eur) as uid_window_p90_eur,
        stddev_samp(uid_window_revenue_eur)                             as uid_window_stddev_eur
    from uid_window
    group by 1
),

shared as (
    select
        m.merchant,
        sum(f.revenue_amount_eur)                                       as shared_uid_revenue_residual_eur
    from fact f
    join merchants m
        on position(' + ' || m.merchant || ' + ' in ' + ' || f.candidate_merchants || ' + ') > 0
    where f.attribution_status = 'MULTI_MERCHANT_UNRESOLVED'
    group by 1
),

coverage as (
    select * from {{ ref('int_country_set_coverage') }}
),

ledger as (
    select
        merchant,
        sum(iff(scenario_id = 'qualified_v1' and qualification_status = 'QUALIFIED', annual_run_rate_value_eur, null))
                                                                        as qualified_annual_value_eur,
        sum(iff(scenario_id = 'qualified_v1' and qualification_status = 'QUALIFIED', first_year_value_eur, null))
                                                                        as qualified_first_year_value_eur,
        count_if(scenario_id = 'qualified_v1' and qualification_status = 'QUALIFIED')
                                                                        as qualified_opportunity_count,
        count_if(scenario_id = 'qualified_v1' and qualification_status <> 'QUALIFIED')
                                                                        as withheld_opportunity_count,
        sum(iff(scenario_id = 'legacy_v0_capture_10', annual_run_rate_value_eur, null))  as illustrative_legacy_value_10pct_eur,
        sum(iff(scenario_id = 'legacy_v0_capture_25', annual_run_rate_value_eur, null))  as illustrative_legacy_value_25pct_eur,
        sum(iff(scenario_id = 'legacy_v0_capture_100', annual_run_rate_value_eur, null)) as illustrative_legacy_value_100pct_eur,
        count_if(scenario_id = 'legacy_v0_capture_25')                  as illustrative_opportunity_count
    from {{ ref('mart_value_ledger') }}
    group by 1
),

readiness as (
    select
        merchant,
        count_if(is_mandatory_for_qualification and gate_status = 'PASS')    as gates_passed,
        count_if(is_mandatory_for_qualification and gate_status = 'FAIL')    as gates_failed,
        count_if(is_mandatory_for_qualification and gate_status = 'UNKNOWN') as gates_unknown,
        max(iff(gate_id = 'FINANCE_RECONCILIATION', gate_status, null))      as finance_gate_status
    from {{ ref('mart_evidence_readiness') }}
    group by 1
),

blocker as (
    select merchant, gate_id as top_blocker_gate, next_action
    from {{ ref('mart_evidence_readiness') }}
    where is_mandatory_for_qualification
      and gate_status <> 'PASS'
    qualify row_number() over (
        partition by merchant
        order by case gate_id
            {%- for g in gate_priority %}
            when '{{ g }}' then {{ loop.index }}
            {%- endfor %}
            else 99 end,
            gate_id
    ) = 1
)

select
    m.merchant,
    m.vertical,
    m.scope_level                                                       as merchant_scope_level,
    m.scope_status                                                      as merchant_scope_status,
    coalesce(fp.active_payment_points, 0)                               as active_payment_points,
    'SOURCE_UID'                                                        as payment_point_grain,
    coalesce(fp.served_countries, 0)                                    as served_countries,
    coalesce(fp.former_only_countries, 0)                               as former_only_countries,
    'NOT_ESTABLISHED'                                                   as physical_site_status,
    cast(null as number(38, 0))                                         as physical_sites,
    ob.observed_revenue_ttm_eur,
    case
        when ob.observed_revenue_ttm_eur is null                        then 'NOT_OBSERVED'
        when ob.months_observed < {{ var('lookback_months', 12) }}      then 'OBSERVED_INCOMPLETE_WINDOW'
        else 'OBSERVED_UNRECONCILED'
    end                                                                 as observed_revenue_status,
    w.window_start                                                      as observed_revenue_window_start,
    w.window_end                                                        as observed_revenue_window_end,
    ob.months_observed                                                  as observed_revenue_months,
    ob.revenue_data_through,
    -- Processed volume (GMV) and Planet fee revenue, the real economics behind the
    -- per-point rate. GMV is the merchant's throughput; fee is Planet's slice; the
    -- take rate (fee/GMV) is an OBSERVED ratio, not assumed. Window = TTM; lifetime
    -- is the full unwindowed book. All EUR figures stay unreconciled/assumed-EUR.
    ob.observed_gmv_ttm_eur,
    ob.observed_transactions_ttm,
    lt.observed_fee_lifetime_eur,
    lt.observed_gmv_lifetime_eur,
    lt.observed_transactions_lifetime,
    lt.revenue_first_month,
    lt.revenue_last_month,
    100.0 * ob.observed_revenue_ttm_eur / nullif(ob.observed_gmv_ttm_eur, 0)
                                                                        as observed_take_rate_pct,
    case
        when ob.observed_gmv_ttm_eur is null or ob.observed_gmv_ttm_eur = 0 then 'NOT_OBSERVED'
        else 'OBSERVED'
    end                                                                 as observed_take_rate_status,
    (ob.observed_gmv_ttm_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0)) / nullif(fp.active_payment_points, 0)
                                                                        as observed_annual_gmv_per_active_point_eur,
    ob.non_country_revenue_eur,
    sh.shared_uid_revenue_residual_eur,
    'UNVERIFIED_ASSUMED_EUR'                                            as currency_status,
    -- Realised unit economics: Planet's own annual revenue per active payment
    -- point / per reporting UID, over the common reference window (assumed EUR,
    -- UID grain, not physical sites). The window is lookback_months long by
    -- construction, so we annualise by that fixed length (NOT months_observed):
    -- a merchant with seasonal gaps is never scaled up as if idle months earned.
    -- dispersion = spread of the EXISTING cohort, not a forecast interval. Size
    -- any expansion in payment points, never stores.
    coalesce(us.reporting_uids, 0)                                      as reporting_uids,
    (ob.observed_revenue_ttm_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0)) / nullif(fp.active_payment_points, 0)
                                                                        as observed_annual_rate_per_active_point_eur,
    (ob.observed_revenue_ttm_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0)) / nullif(us.reporting_uids, 0)
                                                                        as observed_annual_rate_per_reporting_uid_eur,
    us.uid_window_p50_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0)    as observed_annual_uid_p50_eur,
    us.uid_window_p90_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0)    as observed_annual_uid_p90_eur,
    us.uid_window_stddev_eur * 12.0 / nullif({{ var('lookback_months', 12) }}, 0) as observed_annual_uid_stddev_eur,
    'OBSERVED_REVENUE_PER_ACTIVE_PAYMENT_POINT'                         as observed_rate_basis,
    case
        when ob.observed_revenue_ttm_eur is null or coalesce(fp.active_payment_points, 0) = 0 then 'NOT_OBSERVED'
        when coalesce(us.reporting_uids, 0) < {{ var('benchmark_min_reporting_uids', 3) }}    then 'OBSERVED_LOW_SUPPORT'
        else 'OBSERVED'
    end                                                                 as observed_rate_status,
    cv.brand_total_units,
    cv.brand_units_qualifier,
    cv.brand_units_admissibility,
    cv.brand_unit_type,
    cv.brand_total_countries,
    cv.brand_countries_qualifier,
    cv.brand_country_definition,
    cv.brand_countries_admissibility,
    cv.brand_source_url,
    cv.brand_as_of_period,
    cv.country_list_status,
    cv.country_coverage_pct,
    cv.country_coverage_status,
    cv.listed_unserved_country_count,
    cv.served_countries_not_in_list,
    cv.served_exceeds_published_countries,
    -- Observed-list coverage: reliable subset ratio over the countries the source
    -- names (admissible or quarantined), never >100, NULL only when no list exists.
    cv.observed_list_country_count,
    cv.observed_list_admissibility,
    cv.observed_list_as_of_period,
    cv.served_in_observed_list,
    cv.served_outside_observed_list,
    cv.listed_unserved_in_observed_list,
    cv.listed_unserved_observed_countries,
    cv.observed_list_coverage_pct,
    cv.observed_list_coverage_status,
    lg.qualified_annual_value_eur,
    lg.qualified_first_year_value_eur,
    case
        when coalesce(lg.qualified_opportunity_count, 0) = 0             then 'NO_SUPPORTED_TOTAL_YET'
        when coalesce(lg.withheld_opportunity_count, 0) > 0              then 'QUALIFIED_PARTIAL'
        else 'QUALIFIED_ALL_LEDGER_OPPORTUNITIES'
    end                                                                 as qualified_status,
    coalesce(lg.qualified_opportunity_count, 0)                         as qualified_opportunity_count,
    coalesce(lg.withheld_opportunity_count, 0)                          as withheld_opportunity_count,
    lg.illustrative_legacy_value_10pct_eur,
    lg.illustrative_legacy_value_25pct_eur,
    lg.illustrative_legacy_value_100pct_eur,
    coalesce(lg.illustrative_opportunity_count, 0)                      as illustrative_opportunity_count,
    'ILLUSTRATIVE_LEGACY_UNVALIDATED'                                   as illustrative_label,
    cast(null as float)                                                 as share_of_wallet_pct,
    'NOT_AVAILABLE_NO_WALLET_DENOMINATOR'                               as share_of_wallet_status,
    coalesce(rd.gates_passed, 0)                                        as gates_passed,
    coalesce(rd.gates_failed, 0)                                        as gates_failed,
    coalesce(rd.gates_unknown, 0)                                       as gates_unknown,
    bl.top_blocker_gate,
    bl.next_action,
    '{{ footprint_snapshot_id() }}'                                     as snapshot_id,
    '{{ footprint_policy_version() }}'                                  as policy_version
from merchants m
cross join window_bounds w
left join footprint fp on fp.merchant = m.merchant
left join observed ob  on ob.merchant = m.merchant
left join lifetime lt  on lt.merchant = m.merchant
left join uid_stats us on us.merchant = m.merchant
left join shared sh    on sh.merchant = m.merchant
left join coverage cv  on cv.merchant = m.merchant
left join ledger lg    on lg.merchant = m.merchant
left join readiness rd on rd.merchant = m.merchant
left join blocker bl   on bl.merchant = m.merchant
