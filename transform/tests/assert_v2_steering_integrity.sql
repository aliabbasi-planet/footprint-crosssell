-- V2 STEERING SUMMARY INTEGRITY (hard fail). Returns one row per violated rule.
--   1. exactly the nine scoped merchants, one row each
--   2. qualified value = sum of QUALIFIED qualified_v1 ledger rows; no qualified
--      opportunity => NULL value + NO_SUPPORTED_TOTAL_YET (never a false zero)
--   3. illustrative totals equal the ledger per scenario (no operator fan-out,
--      no double counting across marts)
--   4. share of wallet stays NULL while its denominator is NOT_AVAILABLE
--   5. coverage % only with a SUPPORTED status, never above 100; whitespace
--      counts only with a SUPPORTED status (unknown is NULL, not 0)
--   6. observed revenue NULL <=> NOT_OBSERVED
with summary as (
    select * from {{ ref('mart_steering_summary') }}
),

ledger as (
    select
        merchant,
        sum(iff(scenario_id = 'qualified_v1' and qualification_status = 'QUALIFIED', annual_run_rate_value_eur, null)) as qualified_value,
        count_if(scenario_id = 'qualified_v1' and qualification_status = 'QUALIFIED')                                  as qualified_rows,
        sum(iff(scenario_id = 'legacy_v0_capture_10', annual_run_rate_value_eur, null))  as illustrative_10,
        sum(iff(scenario_id = 'legacy_v0_capture_25', annual_run_rate_value_eur, null))  as illustrative_25,
        sum(iff(scenario_id = 'legacy_v0_capture_100', annual_run_rate_value_eur, null)) as illustrative_100
    from {{ ref('mart_value_ledger') }}
    group by 1
)

select 'merchant_set_mismatch' as failure, coalesce(s.merchant, m.merchant) as merchant
from summary s
full outer join {{ ref('merchant_scope') }} m
    on m.merchant = s.merchant
where s.merchant is null or m.merchant is null

union all

select 'not_exactly_nine_rows', to_varchar(count(*))
from summary
having count(*) <> 9

union all

select 'qualified_value_does_not_reconcile', s.merchant
from summary s
left join ledger l on l.merchant = s.merchant
where not equal_null(s.qualified_annual_value_eur, l.qualified_value)
   or s.qualified_opportunity_count <> coalesce(l.qualified_rows, 0)

union all

select 'false_qualified_zero_or_status_mismatch', merchant
from summary
where (qualified_status = 'NO_SUPPORTED_TOTAL_YET') <> (qualified_annual_value_eur is null)

union all

select 'illustrative_total_does_not_reconcile', s.merchant
from summary s
left join ledger l on l.merchant = s.merchant
where not equal_null(s.illustrative_legacy_value_10pct_eur, l.illustrative_10)
   or not equal_null(s.illustrative_legacy_value_25pct_eur, l.illustrative_25)
   or not equal_null(s.illustrative_legacy_value_100pct_eur, l.illustrative_100)

union all

select 'share_of_wallet_without_denominator', merchant
from summary
where share_of_wallet_pct is not null
  and share_of_wallet_status like 'NOT_AVAILABLE%'

union all

select 'unsupported_coverage_or_whitespace', merchant
from summary
where (country_coverage_pct is not null and country_coverage_status not like 'SUPPORTED%')
   or country_coverage_pct > 100
   or (served_exceeds_published_countries and country_coverage_pct is not null and country_list_status <> 'COMPLETE_LIST')

union all

select 'observed_revenue_status_mismatch', merchant
from summary
where (observed_revenue_ttm_eur is null) <> (observed_revenue_status = 'NOT_OBSERVED')

union all

-- Observed-list coverage is a subset ratio: never above 100, and present only
-- when the source actually names countries (count > 0).
select 'observed_list_coverage_out_of_range', merchant
from summary
where observed_list_coverage_pct > 100
   or (observed_list_coverage_pct is not null and coalesce(observed_list_country_count, 0) = 0)
   or (observed_list_country_count > 0 and observed_list_coverage_status = 'NO_OBSERVED_LIST')

union all

-- The realised per-point rate is present exactly when the rate is observed, and
-- withheld (NULL) when NOT_OBSERVED, so a missing rate is never shown as zero.
select 'observed_rate_status_mismatch', merchant
from summary
where (observed_rate_status = 'NOT_OBSERVED') <> (observed_annual_rate_per_active_point_eur is null)

union all

-- The observed take rate (fee/GMV) is present exactly when GMV is observed, is a
-- real ratio in [0,100], and GMV (volume) is never below the fee it earns.
select 'take_rate_status_mismatch', merchant
from summary
where (observed_take_rate_status = 'NOT_OBSERVED') <> (observed_take_rate_pct is null)

union all

select 'take_rate_out_of_range', merchant
from summary
where observed_take_rate_pct < 0 or observed_take_rate_pct > 100

union all

select 'gmv_below_fee', merchant
from summary
where observed_take_rate_status = 'OBSERVED'
  and observed_gmv_ttm_eur < observed_revenue_ttm_eur

union all

select 'unsupported_whitespace_in_coverage_mart', merchant
from {{ ref('mart_footprint_coverage') }}
where (country_whitespace_count is not null and country_coverage_status not like 'SUPPORTED%')
   or store_coverage_pct is not null
   or observed_list_coverage_pct > 100
