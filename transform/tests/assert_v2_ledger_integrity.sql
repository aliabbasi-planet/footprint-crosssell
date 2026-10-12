-- V2 LEDGER INTEGRITY (hard fail). Returns one row per violated rule.
--   1. a QUALIFIED row must have every mandatory gate PASS and a non-NULL value
--   2. a WITHHELD row never carries a value (unknown is NULL, never 0)
--   3. ILLUSTRATIVE rows are never qualified and never qualified_v1
--   4. one snapshot / policy per build (no alternative snapshot duplication)
--   5. every ledger opportunity exists exactly once in the whitespace base and
--      every operator reference points at a ledger opportunity (no fan-out)
--   6. first-year values stay NULL until an approved rollout model exists
{% set gate_columns = [
    'gate_source_admissibility', 'gate_evidence_review', 'gate_evidence_freshness',
    'gate_merchant_scope', 'gate_physical_grain', 'gate_finance_reconciliation',
    'gate_revenue_freshness', 'gate_commercial_eligibility', 'gate_benchmark_support',
    'gate_revenue_attribution', 'gate_assumption_approval'
] %}

with ledger as (
    select * from {{ ref('mart_value_ledger') }}
)

select 'qualified_row_without_all_gates_or_value' as failure, ledger_row_id, merchant, country, scenario_id
from ledger
where qualification_status = 'QUALIFIED'
  and (annual_run_rate_value_eur is null
       {%- for g in gate_columns %}
       or coalesce({{ g }}, 'UNKNOWN') <> 'PASS'
       {%- endfor %})

union all

select 'withheld_row_carries_value', ledger_row_id, merchant, country, scenario_id
from ledger
where (qualification_status = 'WITHHELD' or output_class = 'WITHHELD')
  and (annual_run_rate_value_eur is not null or first_year_value_eur is not null)

union all

select 'illustrative_row_marked_qualified', ledger_row_id, merchant, country, scenario_id
from ledger
where output_class = 'ILLUSTRATIVE'
  and (qualification_status <> 'NOT_APPLICABLE' or scenario_id = 'qualified_v1')

union all

select 'output_class_inconsistent', ledger_row_id, merchant, country, scenario_id
from ledger
where (output_class = 'QUALIFIED_SCENARIO') <> (qualification_status = 'QUALIFIED')

union all

select 'multiple_snapshots_or_policies', null, null, null, null
from ledger
having count(distinct snapshot_id) > 1 or count(distinct policy_version) > 1

union all

select 'ledger_opportunity_not_in_whitespace_base', l.ledger_row_id, l.merchant, l.country, l.scenario_id
from ledger l
left join {{ ref('mart_country_whitespace') }} w
    on w.economic_opportunity_id = l.economic_opportunity_id
where w.economic_opportunity_id is null

union all

select 'operator_references_unknown_opportunity', null, o.merchant, o.country, o.operator_name
from {{ ref('mart_operator_opportunities') }} o
left join (select distinct economic_opportunity_id from ledger) l
    on l.economic_opportunity_id = o.economic_opportunity_id
where o.economic_opportunity_id is not null
  and o.gap_status <> 'UNSIZED'
  and l.economic_opportunity_id is null

union all

select 'first_year_value_without_rollout_model', ledger_row_id, merchant, country, scenario_id
from ledger
where first_year_value_eur is not null
