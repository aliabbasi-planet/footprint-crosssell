{#
    Return the schema name verbatim.

    The default dbt behaviour concatenates the target schema with any custom
    schema (e.g. "analytics_marts"). We deliberately override that: this project
    uses one real schema name (FOOTPRINT_ENTERPRISE) inside two databases, and
    the object names must match the hand-written SQL and the apps exactly. So a
    custom schema, when set, is used as-is; otherwise we fall back to the
    profile's target schema.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
