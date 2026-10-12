-- Read-only diagnostic bridge between frozen v0 and the isolated candidate.
-- Both money columns are ILLUSTRATIVE UNVALIDATED scenarios, not approved revenue.
-- Unknown differences remain NULL. Missing source keys / missing feeds are not zero.
-- Keep results in private storage; do not commit result rows.
with baseline as (
    select merchant, country, gap_units, internal_stores, benchmark_per_store_eur,
           value_25pct_eur as baseline_illustrative_25pct_eur
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.BASELINE_V0_COUNTRY_WHITESPACE
), candidate as (
    select merchant, country, additional_units as gap_units,
           benchmark_per_unit_eur as benchmark_per_store_eur,
           annual_run_rate_value_eur as candidate_illustrative_25pct_eur,
           snapshot_id, policy_version
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.MART_VALUE_LEDGER
    where scenario_id = 'legacy_v0_capture_25'
), current_points as (
    select merchant, country, internal_stores
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.MART_COUNTRY_WHITESPACE
)
select coalesce(old.merchant, new.merchant) as merchant,
       coalesce(old.country, new.country) as country,
       old.baseline_illustrative_25pct_eur,
       new.candidate_illustrative_25pct_eur,
       new.candidate_illustrative_25pct_eur - old.baseline_illustrative_25pct_eur
           as illustrative_delta_eur,
       old.internal_stores as old_payment_uid_count,
       points.internal_stores as candidate_source_uid_count,
       old.gap_units as old_incompatible_unit_gap,
       new.gap_units as candidate_incompatible_unit_gap,
       case when old.merchant is null then 'NEW_ASSERTION_SCOPE'
            when new.merchant is null then 'NO_CURRENT_ASSERTION'
            when not equal_null(old.internal_stores, points.internal_stores) then 'SOURCE_NATIVE_UID_COUNT_CHANGE'
            when not equal_null(old.benchmark_per_store_eur, new.benchmark_per_store_eur) then 'LEGACY_BENCHMARK_CHANGE'
            else 'UNCHANGED_OR_ROUNDING' end as diagnostic_change_reason,
       'WITHHELD_NOT_ZERO' as qualified_value_state,
       new.snapshot_id, new.policy_version
from baseline old
full outer join candidate new on old.merchant = new.merchant and old.country = new.country
left join current_points points
    on points.merchant = new.merchant and points.country = new.country;
