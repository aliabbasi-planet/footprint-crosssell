{#
    Return the database name verbatim.

    Same reasoning as generate_schema_name: we want the exact database a model
    is configured with (CORE for staging/intermediate, PRESENTATION for marts),
    not dbt's default of always using the target database. When no per-model
    database is set we fall back to the profile's target database.
#}
{% macro generate_database_name(custom_database_name, node) -%}
    {%- if custom_database_name is none -%}
        {{ target.database }}
    {%- else -%}
        {{ custom_database_name | trim }}
    {%- endif -%}
{%- endmacro %}
