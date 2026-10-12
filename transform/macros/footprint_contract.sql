{#
  Versioned contract identifiers shared by every v2 model, so the ledger, the
  steering summary, the readiness gates and the run context always carry the
  same snapshot / policy / contract stamp within one dbt invocation.

    footprint_snapshot_id    var footprint_snapshot_id, else 'UNPINNED-<invocation_id>'
    footprint_policy_version var footprint_policy_version (metric/inclusion policy)
    footprint_contract_version  output contract published to the app/agent workers
#}
{% macro footprint_snapshot_id() -%}
    {%- set pinned = var('footprint_snapshot_id', none) -%}
    {{ return(pinned if pinned else 'UNPINNED-' ~ invocation_id) }}
{%- endmacro %}

{% macro footprint_policy_version() -%}
    {{ return(var('footprint_policy_version', 'opta-policy-v1-draft')) }}
{%- endmacro %}

{% macro footprint_contract_version() -%}
    {{ return(var('footprint_contract_version', 'footprint-v2.0')) }}
{%- endmacro %}

{#
  One deduplicated economic opportunity per merchant x country for the footprint
  expansion initiative. Whitespace, operator and ledger rows all derive the id
  from this macro, so operators can only REFERENCE an opportunity, never add it.
#}
{% macro footprint_economic_opportunity_id(merchant, country) -%}
    {{ dbt_utils.generate_surrogate_key([merchant, country, "'FOOTPRINT_EXPANSION'", "'ALL_PRODUCTS'"]) }}
{%- endmacro %}

{% macro footprint_sql_literal(value) -%}
    {%- if value is none -%}
        null
    {%- else -%}
        '{{ (value | string) | replace("'", "''") }}'
    {%- endif -%}
{%- endmacro %}

{#
  Human approvals for HUMAN_APPROVAL gates, supplied at run time (never derived
  from data and never tracked alongside the facts):

    dbt build --target opta --vars '{footprint_policy_approvals: [{gate_id: FINANCE_RECONCILIATION,
        merchant: Four Seasons, decision: APPROVED, reviewer_role: Finance, decided_at: 2026-11-01,
        evidence_ref: <ticket>, policy_version: opta-policy-v1-draft}]}'

  Decisions are merchant-specific; wildcard approvals do not establish readiness.
  Physical, Finance and eligibility gates need operational inputs as well as approval
  metadata and remain UNKNOWN while those inputs are absent. ASSUMPTION_APPROVAL may carry
  parameter_name = capture_fraction and a numeric parameter_value. Rows for a
  different policy_version are ignored downstream. No approvals = empty relation.
#}
{% macro footprint_policy_approvals_sql() -%}
    {%- set approvals = var('footprint_policy_approvals', []) -%}
    {%- if approvals | length == 0 -%}
    select
        cast(null as varchar) as gate_id,
        cast(null as varchar) as merchant,
        cast(null as varchar) as decision,
        cast(null as varchar) as reviewer_role,
        cast(null as date)    as decided_at,
        cast(null as varchar) as evidence_ref,
        cast(null as varchar) as policy_version,
        cast(null as varchar) as parameter_name,
        cast(null as float)   as parameter_value
    where false
    {%- else -%}
    {%- for a in approvals %}
    select
        cast({{ footprint_sql_literal(a.get('gate_id')) }} as varchar)          as gate_id,
        cast({{ footprint_sql_literal(a.get('merchant')) }} as varchar)         as merchant,
        cast({{ footprint_sql_literal(a.get('decision')) }} as varchar)         as decision,
        cast({{ footprint_sql_literal(a.get('reviewer_role')) }} as varchar)    as reviewer_role,
        try_to_date({{ footprint_sql_literal(a.get('decided_at')) }})           as decided_at,
        cast({{ footprint_sql_literal(a.get('evidence_ref')) }} as varchar)     as evidence_ref,
        cast({{ footprint_sql_literal(a.get('policy_version')) }} as varchar)   as policy_version,
        cast({{ footprint_sql_literal(a.get('parameter_name')) }} as varchar)   as parameter_name,
        try_to_double({{ footprint_sql_literal(a.get('parameter_value')) }})    as parameter_value
    {%- if not loop.last %}
    union all
    {%- endif -%}
    {%- endfor -%}
    {%- endif -%}
{%- endmacro %}
