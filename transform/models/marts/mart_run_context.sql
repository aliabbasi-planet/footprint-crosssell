{{ config(materialized='table', tags=['footprint_v2']) }}

-- =============================================================================
-- mart_run_context  —  one row describing the v2 build that produced the marts.
-- The app probes this table to decide v2 vs legacy mode (missing table = legacy).
-- Every v2 mart carries the same snapshot_id / policy_version, so a consumer can
-- pin one snapshot and refuse to mix rows from different builds or policies.
-- data-through (latest observed month) is reported separately from built_at
-- (publication); month completeness is not verified upstream.
-- =============================================================================

with window_bounds as (
    select
        max(window_start)       as revenue_window_start,
        max(window_end)         as revenue_window_end,
        max(data_through_max)   as revenue_data_through_max
    from {{ ref('int_revenue_uid_product_month') }}
),

placeholders as (
    select count(*) as revenue_placeholder_rows_excluded
    from {{ ref('stg_ccl_revenue') }}
    where (product is null or datemonth is null)
      and uid in (select uid from {{ ref('int_brand_resolution') }})
),

evidence as (
    select
        max(as_of_period)                                    as evidence_latest_as_of,
        count(*)                                             as evidence_assertions,
        count_if(is_admissible)                              as admissible_assertions,
        count_if(source_admissibility = 'QUARANTINED_SECONDARY') as quarantined_assertions,
        count_if(source_admissibility = 'REQUIRES_REVIEW')   as review_required_assertions
    from {{ ref('int_external_evidence') }}
),

ledger as (
    select
        count(*)                                             as ledger_rows,
        count_if(qualification_status = 'QUALIFIED')         as qualified_ledger_rows
    from {{ ref('mart_value_ledger') }}
),

attribution_residual as (
    select
        count_if(attribution_status = 'UNMATCHED_SOURCE_KEY') as unmatched_source_key_rows,
        sum(iff(attribution_status = 'UNMATCHED_SOURCE_KEY', revenue_amount_eur, null))
            as unmatched_source_key_revenue_eur
    from {{ ref('int_revenue_uid_product_month') }}
    where in_common_window
)

select
    '{{ footprint_contract_version() }}'                     as contract_version,
    '{{ footprint_snapshot_id() }}'                          as snapshot_id,
    '{{ footprint_policy_version() }}'                       as policy_version,
    '{{ invocation_id }}'                                    as invocation_id,
    to_timestamp_ntz('{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}') as run_started_at,
    '{{ target.name }}'                                      as target_name,
    '{{ target.database }}'                                  as target_database,
    '{{ target.schema }}'                                    as target_schema,
    {{ 'true' if footprint_is_candidate_target() else 'false' }} as is_candidate_target,
    '{{ dbt_version }}'                                      as dbt_version,
    '{{ var("enabled_source_tiers", ["A"]) | join(",") }}'   as enabled_source_tiers,
    {{ var('footprint_policy_approvals', []) | length }}     as policy_approvals_supplied,
    w.revenue_window_start,
    w.revenue_window_end,
    w.revenue_data_through_max,
    'UNVERIFIED'                                             as revenue_month_completeness_status,
    p.revenue_placeholder_rows_excluded,
    e.evidence_latest_as_of,
    e.evidence_assertions,
    e.admissible_assertions,
    e.quarantined_assertions,
    e.review_required_assertions,
    l.ledger_rows,
    l.qualified_ledger_rows,
    ar.unmatched_source_key_rows,
    ar.unmatched_source_key_revenue_eur,
    current_timestamp()                                      as built_at
from window_bounds w
cross join placeholders p
cross join evidence e
cross join ledger l
cross join attribution_residual ar
