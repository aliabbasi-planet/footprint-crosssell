{#
  Keep dbt from prefixing the target schema. We always build into a single
  FOOTPRINT schema per environment (schema is set by the profile/dbt_project).

  Candidate targets (var footprint_candidate_targets, default 'opta') ignore the
  custom +schema routing and build ONLY into their own allow-listed schema, so a
  candidate run can never write the shared CROSSSELL_FOOTPRINT marts. dev / uat /
  prod resolution is unchanged (macros/footprint_candidate_guard.sql).
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if footprint_is_candidate_target() -%}
        {{ footprint_candidate_schema() }}
    {%- elif custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
