{#
    Fully-qualified name of a native Snowflake UDF.

    The scalar UDFs (FP_SOURCE_TIER, FP_OPERATOR_NORM, FP_AGREE_TOL, ...) are not
    dbt objects — they are created by ../snowflake/10_functions before `dbt run`.
    Models call them through this macro instead of hard-coding the database and
    schema, so the whole project still has exactly one place (the env vars) that
    decides where things live.

    Usage:
        {{ fp_udf('FP_SOURCE_TIER') }}(source_url, brand)
#}
{% macro fp_udf(function_name) -%}
    {{ var('core_database') }}.{{ var('core_schema') }}.{{ function_name }}
{%- endmacro %}
