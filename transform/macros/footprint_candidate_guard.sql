{#
  Candidate-target isolation for the Option A evidence-qualified (v2) build.

  A candidate target (var footprint_candidate_targets, default ['opta']) may
  write ONLY to an allow-listed DATABASE.SCHEMA (var footprint_candidate_allowlist,
  default DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA). dev / uat / prod keep
  their existing routing: every macro below is a no-op for targets that are not
  listed as candidates.

  Two layers, so a misconfigured profile can never reach the shared marts:
    * parse time - generate_schema_name and the snapshot config call
                   footprint_candidate_schema(), which raises when the candidate
                   target points outside the allow-list;
    * run start  - footprint_candidate_run_guard() (on-run-start) re-checks every
                   enabled model / seed / snapshot in the manifest, catching any
                   node whose location does not come from generate_schema_name.
#}
{% macro footprint_is_candidate_target() -%}
    {{ return(target.name | lower == 'opta' or target.name in var('footprint_candidate_targets', ['opta'])) }}
{%- endmacro %}

{% macro footprint_candidate_location_ok(database, schema) -%}
    {%- if target.name | lower == 'opta' -%}
        {{ return((database | upper, schema | upper) == ('DEV_PRESENTATION_AAB', 'CROSSSELL_FOOTPRINT_OPTA')) }}
    {%- endif -%}
    {%- set allowed = [] -%}
    {%- for location in var('footprint_candidate_allowlist', ['DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA']) -%}
        {%- do allowed.append(location | upper) -%}
    {%- endfor -%}
    {{ return(((database ~ '.' ~ schema) | upper) in allowed) }}
{%- endmacro %}

{% macro footprint_candidate_schema() -%}
    {%- if not footprint_candidate_location_ok(target.database, target.schema) -%}
        {{ exceptions.raise_compiler_error(
            "Candidate target '" ~ target.name ~ "' resolves to " ~ target.database ~ "." ~ target.schema
            ~ ", which is not in var('footprint_candidate_allowlist'). Refusing to build outside the isolated candidate schema."
        ) }}
    {%- endif -%}
    {{ return(target.schema | trim) }}
{%- endmacro %}

{% macro footprint_candidate_run_guard() -%}
    {%- if execute and footprint_is_candidate_target() -%}
        {%- set violations = [] -%}
        {%- for node in graph.nodes.values() -%}
            {%- if node.resource_type in ['model', 'seed', 'snapshot'] -%}
                {%- if not footprint_candidate_location_ok(node.database, node.schema) -%}
                    {%- do violations.append(node.unique_id ~ ' -> ' ~ node.database ~ '.' ~ node.schema) -%}
                {%- endif -%}
            {%- endif -%}
        {%- endfor -%}
        {%- if violations | length > 0 -%}
            {{ exceptions.raise_compiler_error('Candidate isolation guard failed (would write outside the candidate schema): ' ~ violations | join('; ')) }}
        {%- endif -%}
        {{ log('Candidate isolation guard passed: every model/seed/snapshot resolves to ' ~ target.database ~ '.' ~ target.schema, info=true) }}
    {%- endif -%}
{%- endmacro %}
