-- V2 EVIDENCE GATES (hard fail) on the built evidence and readiness models.
--   1. no assertion from a quarantined publisher domain is ever admissible
--   2. exactly one selected assertion per (metric, merchant, country, operator)
--   3. the whitespace / ledger base only uses COUNTRY_UNITS assertions (regional
--      totals never become country values)
--   4. every assertion keeps its citation (source_url + as_of_period)
--   5. readiness has exactly 9 merchants x 13 gates, and computed gates never
--      carry a human reviewer (they cannot be approved away)
with evidence as (
    select * from {{ ref('int_external_evidence') }}
)

select 'quarantined_publisher_admitted' as failure, e.assertion_id as ref_id, e.source_url as detail
from evidence e
join {{ ref('source_publisher_policy') }} p
    on lower(p.domain) = e.policy_domain
where p.admissibility_if_matched = 'QUARANTINED_SECONDARY'
  and e.source_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')

union all

select 'multiple_selected_assertions', metric || '|' || merchant, coalesce(country, '') || '|' || coalesce(operator_name, '')
from evidence
where is_selected
group by metric, merchant, country, operator_name
having count(*) > 1

union all

select 'non_country_assertion_in_whitespace', w.economic_opportunity_id, w.merchant || '|' || w.country
from {{ ref('mart_country_whitespace') }} w
left join evidence e
    on e.metric = 'COUNTRY_UNITS'
   and e.is_selected
   and e.merchant = w.merchant
   and e.country = w.country
where e.assertion_id is null

union all

select 'assertion_missing_citation', assertion_id, metric || '|' || merchant
from evidence
where source_url is null or trim(source_url) = '' or as_of_period is null

union all

select 'readiness_grid_incomplete', to_varchar(count(*)), to_varchar(count(distinct merchant)) || ' merchants'
from {{ ref('mart_evidence_readiness') }}
having count(*) <> 9 * 13 or count(distinct merchant) <> 9 or count(distinct gate_id) <> 13

union all

select 'computed_gate_has_reviewer', merchant, gate_id
from {{ ref('mart_evidence_readiness') }}
where gate_kind = 'COMPUTED'
  and (reviewer_role is not null or reviewed_at is not null)
