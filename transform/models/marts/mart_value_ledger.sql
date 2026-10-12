{{ config(materialized='table', tags=['footprint_v2']) }}

-- =============================================================================
-- mart_value_ledger  —  one row per economic opportunity x scenario
-- (contract footprint-v2.0; never sum across scenario_id, output_class,
-- snapshot_id or policy_version).
--
-- Economic opportunity = merchant x country x FOOTPRINT_EXPANSION x ALL_PRODUCTS
-- (footprint_economic_opportunity_id). Operators only reference it
-- (operator_count); they never add value.
--
-- Scenarios
--   legacy_v0_capture_10 / _25 / _100  LEGACY_ILLUSTRATIVE: the old whitespace
--       method reproduced unchanged (payment points subtracted from published
--       units, valued at revenue per reporting UID). output_class ILLUSTRATIVE,
--       qualification NOT_APPLICABLE. Not a forecast, floor or minimum.
--   qualified_v1  APPROVED_POLICY:
--       annual run-rate = eligible additional site-products x comparable annual
--       net revenue per site-product x approved capture fraction.
--       Qualifies ONLY when every mandatory gate is PASS and every input is
--       computable (footprint_qualification_status); otherwise output_class
--       WITHHELD with NULL value and the exact withheld_reasons - never a zero.
--       first_year_value_eur needs approved rollout cohorts and is not modelled.
-- =============================================================================

{% set gate_columns = [
    'gate_source_admissibility', 'gate_evidence_review', 'gate_evidence_freshness',
    'gate_merchant_scope', 'gate_physical_grain', 'gate_finance_reconciliation',
    'gate_revenue_freshness', 'gate_commercial_eligibility', 'gate_benchmark_support',
    'gate_revenue_attribution', 'gate_assumption_approval'
] %}

with whitespace as (
    select * from {{ ref('mart_country_whitespace') }}
),

country_evidence as (
    select merchant, country, freshness_status, has_conflict
    from {{ ref('int_external_evidence') }}
    where metric = 'COUNTRY_UNITS'
      and is_selected
),

readiness as (
    select
        merchant,
        max(iff(gate_id = 'MERCHANT_SCOPE', gate_status, null))         as gate_merchant_scope,
        max(iff(gate_id = 'PHYSICAL_SITE_GRAIN', gate_status, null))    as gate_physical_grain,
        max(iff(gate_id = 'FINANCE_RECONCILIATION', gate_status, null)) as gate_finance_reconciliation,
        max(iff(gate_id = 'REVENUE_FRESHNESS', gate_status, null))      as gate_revenue_freshness,
        max(iff(gate_id = 'COMMERCIAL_ELIGIBILITY', gate_status, null)) as gate_commercial_eligibility,
        max(iff(gate_id = 'REVENUE_ATTRIBUTION', gate_status, null))    as gate_revenue_attribution,
        max(iff(gate_id = 'ASSUMPTION_APPROVAL', gate_status, null))    as assumption_gate_status
    from {{ ref('mart_evidence_readiness') }}
    group by 1
),

benchmark as (
    -- ALL_PRODUCTS has no approved physical site-product denominator. Do not
    -- sum per-product rates then multiply by a site-product count (double weighting).
    select
        merchant,
        country,
        cast(null as float)                                             as comparable_annual_rate_eur,
        'FAIL'                                                          as gate_benchmark_support
    from {{ ref('int_benchmark_v2') }}
    group by 1, 2
),

approvals as (
    {{ footprint_policy_approvals_sql() }}
),

approved_capture as (
    select
        m.merchant,
        a.parameter_value as capture_fraction
    from approvals a
    join (select distinct merchant from whitespace) m
        on a.merchant = m.merchant
        or a.merchant = '*'
    where a.gate_id = 'ASSUMPTION_APPROVAL'
      and a.decision = 'APPROVED'
      and a.parameter_name = 'capture_fraction'
      and a.parameter_value > 0
      and a.parameter_value <= 1
      and a.policy_version = '{{ footprint_policy_version() }}'
      and nullif(trim(a.reviewer_role), '') is not null
      and nullif(trim(a.evidence_ref), '') is not null
      and a.decided_at <= current_date()
    qualify row_number() over (
        partition by m.merchant
        order by iff(a.merchant = m.merchant, 0, 1), a.decided_at desc nulls last
    ) = 1
),

operators as (
    select economic_opportunity_id, count(*) as operator_count
    from {{ ref('mart_operator_opportunities') }}
    where economic_opportunity_id is not null
    group by 1
),

opportunities as (
    select
        w.economic_opportunity_id,
        w.merchant,
        w.country,
        w.region,
        'FOOTPRINT_EXPANSION'                                           as initiative,
        w.gap_kind                                                      as opportunity_type,
        'ALL_PRODUCTS'                                                  as product_scope,
        w.gap_units                                                     as legacy_gap_units,
        w.benchmark_per_store_eur                                       as legacy_benchmark_per_store_eur,
        w.benchmark_basis                                               as legacy_benchmark_basis,
        w.value_10pct_eur,
        w.value_25pct_eur,
        w.value_full_eur,
        w.source_url,
        w.as_of_period                                                  as source_as_of_period,
        w.source_admissibility,
        iff(e.has_conflict, 'FAIL', {{ footprint_gate_from_admissibility('w.source_admissibility') }})
                                                                        as gate_source_admissibility,
        {{ footprint_gate_from_review('w.review_state') }}              as gate_evidence_review,
        case e.freshness_status when 'FRESH' then 'PASS' when 'STALE' then 'FAIL' else 'UNKNOWN' end
                                                                        as gate_evidence_freshness,
        coalesce(r.gate_merchant_scope, 'UNKNOWN')                      as gate_merchant_scope,
        coalesce(r.gate_physical_grain, 'UNKNOWN')                      as gate_physical_grain,
        coalesce(r.gate_finance_reconciliation, 'UNKNOWN')              as gate_finance_reconciliation,
        coalesce(r.gate_revenue_freshness, 'UNKNOWN')                   as gate_revenue_freshness,
        coalesce(r.gate_commercial_eligibility, 'UNKNOWN')              as gate_commercial_eligibility,
        coalesce(b.gate_benchmark_support, 'FAIL')                      as gate_benchmark_support,
        coalesce(r.gate_revenue_attribution, 'UNKNOWN')                 as gate_revenue_attribution,
        case
            when r.assumption_gate_status = 'PASS' and ac.capture_fraction is not null then 'PASS'
            when r.assumption_gate_status = 'FAIL' then 'FAIL'
            else 'UNKNOWN'
        end                                                             as gate_assumption_approval,
        b.comparable_annual_rate_eur,
        ac.capture_fraction                                             as approved_capture_fraction,
        coalesce(o.operator_count, 0)                                   as operator_count
    from whitespace w
    left join country_evidence e on e.merchant = w.merchant and e.country = w.country
    left join readiness r        on r.merchant = w.merchant
    left join benchmark b        on b.merchant = w.merchant and b.country = w.country
    left join approved_capture ac on ac.merchant = w.merchant
    left join operators o        on o.economic_opportunity_id = w.economic_opportunity_id
),

illustrative as (
    select
        o.*,
        s.scenario_id,
        'LEGACY_ILLUSTRATIVE'                                           as scenario_kind,
        'ILLUSTRATIVE'                                                  as output_class,
        case s.scenario_id
            when 'legacy_v0_capture_10'  then o.value_10pct_eur
            when 'legacy_v0_capture_25'  then o.value_25pct_eur
            else o.value_full_eur
        end                                                             as annual_value,
        s.capture_fraction,
        'ILLUSTRATIVE_FIXED_SENSITIVITY'                                as capture_basis,
        o.legacy_gap_units                                              as additional_units,
        'EXTERNAL_UNITS_MINUS_PAYMENT_POINTS'                           as units_basis,
        o.legacy_benchmark_per_store_eur                                as benchmark_per_unit_eur,
        'LEGACY_' || o.legacy_benchmark_basis || '_REVENUE_PER_REPORTING_UID' as benchmark_basis,
        'NOT_APPLICABLE'                                                as qualification_status,
        cast(null as varchar)                                           as withheld_reasons
    from opportunities o
    cross join (
        select 'legacy_v0_capture_10' as scenario_id, 0.10 as capture_fraction
        union all select 'legacy_v0_capture_25', 0.25
        union all select 'legacy_v0_capture_100', 1.00
    ) s
),

qualified_inputs as (
    select
        o.*,
        -- No approved UID-to-site bridge exists, so the eligible additional
        -- physical site-product count is not computable (NULL, not 0).
        cast(null as number(38, 0))                                     as eligible_additional_site_products,
        cast(null as number(38, 0)) * o.comparable_annual_rate_eur * o.approved_capture_fraction
                                                                        as candidate_value
    from opportunities o
),

qualified as (
    select
        q.*,
        {{ footprint_qualification_status(gate_columns, 'q.candidate_value') }} as qualification_status_computed,
        {{ footprint_withheld_reasons(gate_columns, 'q.candidate_value') }}     as withheld_reasons_computed
    from qualified_inputs q
),

ledger as (
    select
        economic_opportunity_id, merchant, country, region, initiative, opportunity_type, product_scope,
        scenario_id, scenario_kind, output_class,
        annual_value                                                    as annual_run_rate_value_eur,
        iff(annual_value is null, 'NOT_COMPUTABLE_NO_LEGACY_BENCHMARK', 'ILLUSTRATIVE_LEGACY_UNVALIDATED')
                                                                        as value_status,
        capture_fraction, capture_basis, additional_units, units_basis, benchmark_per_unit_eur, benchmark_basis,
        {{ gate_columns | join(', ') }},
        qualification_status, withheld_reasons,
        source_url, source_as_of_period, source_admissibility, operator_count
    from illustrative

    union all

    select
        economic_opportunity_id, merchant, country, region, initiative, opportunity_type, product_scope,
        'qualified_v1'                                                  as scenario_id,
        'APPROVED_POLICY'                                               as scenario_kind,
        iff(qualification_status_computed = 'QUALIFIED', 'QUALIFIED_SCENARIO', 'WITHHELD')
                                                                        as output_class,
        iff(qualification_status_computed = 'QUALIFIED', candidate_value, null)
                                                                        as annual_run_rate_value_eur,
        iff(qualification_status_computed = 'QUALIFIED', 'QUALIFIED_ANNUAL_RUN_RATE', 'WITHHELD_UNTIL_ALL_GATES_PASS')
                                                                        as value_status,
        approved_capture_fraction                                       as capture_fraction,
        iff(approved_capture_fraction is null, 'NOT_APPROVED', 'APPROVED_ASSUMPTION')
                                                                        as capture_basis,
        eligible_additional_site_products                               as additional_units,
        'PHYSICAL_SITE_BRIDGE_NOT_APPROVED'                             as units_basis,
        comparable_annual_rate_eur                                      as benchmark_per_unit_eur,
        iff(comparable_annual_rate_eur is null, 'WITHHELD_NO_INDEPENDENT_EXPOSURE', 'COMPARABLE_EXPOSURE_RATE')
                                                                        as benchmark_basis,
        {{ gate_columns | join(', ') }},
        qualification_status_computed                                   as qualification_status,
        withheld_reasons_computed                                       as withheld_reasons,
        source_url, source_as_of_period, source_admissibility, operator_count
    from qualified
)

select
    {{ dbt_utils.generate_surrogate_key(['economic_opportunity_id', 'scenario_id', "'" ~ footprint_policy_version() ~ "'", "'" ~ footprint_snapshot_id() ~ "'"]) }}
                                                                        as ledger_row_id,
    economic_opportunity_id,
    merchant,
    country,
    region,
    initiative,
    opportunity_type,
    product_scope,
    scenario_id,
    scenario_kind,
    output_class,
    annual_run_rate_value_eur,
    cast(null as float)                                                 as first_year_value_eur,
    'NOT_MODELLED_NO_APPROVED_ROLLOUT'                                  as first_year_status,
    value_status,
    capture_fraction,
    capture_basis,
    additional_units,
    units_basis,
    benchmark_per_unit_eur,
    benchmark_basis,
    'UNVERIFIED_ASSUMED_EUR'                                            as currency_status,
    {{ gate_columns | join(', ') }},
    qualification_status,
    withheld_reasons,
    source_url,
    source_as_of_period,
    source_admissibility,
    operator_count,
    '{{ footprint_snapshot_id() }}'                                     as snapshot_id,
    '{{ footprint_policy_version() }}'                                  as policy_version
from ledger
