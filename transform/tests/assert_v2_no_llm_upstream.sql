-- LINEAGE GUARD (hard fail): no narrative / LLM-recall model may be upstream of
-- the v2 monetary ledger. Walks the manifest from every model tagged
-- footprint_v2 through all transitive parents and fails if any parent is tagged
-- cortex or legacy (AI_COMPLETE briefings, Cortex free-recall intelligence) or is
-- a narrative / intelligence model.
{%- set offenders = [] -%}
{%- if execute -%}
    {%- for node in graph.nodes.values() -%}
        {%- if node.resource_type == 'model' and 'footprint_v2' in node.tags -%}
            {%- set queue = [] -%}
            {%- for parent in node.depends_on.nodes -%}
                {%- do queue.append(parent) -%}
            {%- endfor -%}
            {%- for i in range(500) -%}
                {%- if i < queue | length and queue[i] in graph.nodes -%}
                    {%- for parent in graph.nodes[queue[i]].depends_on.nodes -%}
                        {%- if parent not in queue -%}
                            {%- do queue.append(parent) -%}
                        {%- endif -%}
                    {%- endfor -%}
                {%- endif -%}
            {%- endfor -%}
            {%- for parent_id in queue -%}
                {%- if parent_id in graph.nodes -%}
                    {%- set parent = graph.nodes[parent_id] -%}
                    {%- if 'cortex' in parent.tags or 'legacy' in parent.tags
                          or 'narrative' in parent.name or 'intelligence' in parent.name -%}
                        {%- do offenders.append(node.name ~ ' <- ' ~ parent.name) -%}
                    {%- endif -%}
                {%- endif -%}
            {%- endfor -%}
        {%- endif -%}
    {%- endfor -%}
{%- endif %}

{% if offenders | length > 0 -%}
{%- for o in offenders %}
select 'llm_or_narrative_model_upstream_of_v2' as failure, '{{ o }}' as lineage
{%- if not loop.last %}
union all
{%- endif %}
{%- endfor %}
{%- else -%}
select cast(null as varchar) as failure, cast(null as varchar) as lineage
where false
{%- endif %}
