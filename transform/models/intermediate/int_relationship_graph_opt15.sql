{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_relationship_graph_opt15  —  the 8 relationship scenarios per brand x country.
--
-- Mirrors analytics/relationship.py. Emits scenario_code + relationship_strength +
-- opportunity_type, which drive the capture band and the warm route. Served truth =
-- int_internal_footprint (CCL payment points); operator warmth = ext_operator_map
-- (each row carries source_url + review_state; warmth stays candidate until reviewed).
-- Scenario S7 (product cross-sell on a served site) is applied in the commercial mart
-- where the product gap is known. CANDIDATE / NON-SIZING; builds only under tier 'B'.
-- =============================================================================
with internal as (
    select
        trim(regexp_replace(upper(merchant), '[^A-Z0-9]+', ' ')) as brand_key,
        country,
        sum(internal_stores) as internal_stores
    from {{ ref('int_internal_footprint') }}
    where country is not null
    group by 1, 2
),

served_country as (
    select brand_key, country, (internal_stores > 0) as served_here
    from internal
),

served_any as (
    select brand_key, max(iff(internal_stores > 0, 1, 0)) as served_somewhere
    from internal
    group by 1
),

operator as (
    select
        trim(regexp_replace(upper(merchant), '[^A-Z0-9]+', ' ')) as brand_key,
        {{ normalize_country('country') }} as country,
        any_value(operator_name)  as operator_name,
        any_value(operator_role)  as operator_role,
        max(iff(lower(cast(planet_existing_relationship as varchar)) in ('true', '1', 'yes'), 1, 0)) as operator_is_client,
        any_value(source_url)     as operator_source_url,
        any_value(as_of_period)   as operator_as_of,
        any_value(review_state)   as operator_review_state
    from {{ ref('ext_operator_map') }}
    group by 1, 2
),

universe as (
    select brand_key, country from served_country
    union
    select brand_key, country from operator
),

joined as (
    select
        u.brand_key,
        u.country,
        coalesce(sc.served_here, false)     as served_here,
        coalesce(sa.served_somewhere, 0)    as served_somewhere,
        coalesce(op.operator_is_client, 0)  as operator_is_client,
        op.operator_name,
        op.operator_role,
        op.operator_source_url,
        op.operator_as_of,
        op.operator_review_state
    from universe u
    left join served_country sc on u.brand_key = sc.brand_key and u.country = sc.country
    left join served_any sa     on u.brand_key = sa.brand_key
    left join operator op       on u.brand_key = op.brand_key and u.country = op.country
),

classified as (
    select
        *,
        case
            when served_here then 'S1_SAME_BRAND_NEW_STORE'
            when served_somewhere = 1 then 'S2_SAME_BRAND_NEW_COUNTRY'
            when operator_is_client = 1 and served_somewhere = 1 then 'S3_SAME_OPERATOR_SAME_BRAND'
            when operator_is_client = 1 then 'S4_SAME_OPERATOR_DIFF_BRAND'
            when operator_role ilike '%franchise%' then 'S6_SAME_FRANCHISEE_ADDITIONAL'
            when operator_name is not null then 'S5_SAME_PARENT_DIFF_BRAND'
            else 'S8_NET_NEW'
        end as scenario_code
    from joined
)

select
    brand_key,
    country,
    served_here,
    (served_somewhere = 1)      as served_somewhere,
    (operator_is_client = 1)    as operator_is_client,
    operator_name,
    operator_role,
    operator_source_url,
    operator_as_of,
    operator_review_state,
    scenario_code,
    case scenario_code
        when 'S1_SAME_BRAND_NEW_STORE'      then 'SAME_BRAND'
        when 'S2_SAME_BRAND_NEW_COUNTRY'    then 'SAME_BRAND'
        when 'S3_SAME_OPERATOR_SAME_BRAND'  then 'SAME_OPERATOR'
        when 'S4_SAME_OPERATOR_DIFF_BRAND'  then 'SAME_OPERATOR'
        when 'S5_SAME_PARENT_DIFF_BRAND'    then 'SAME_PARENT'
        when 'S6_SAME_FRANCHISEE_ADDITIONAL' then 'SAME_FRANCHISEE'
        else 'NET_NEW'
    end as relationship_strength,
    case when scenario_code = 'S8_NET_NEW'
         then 'NET_NEW_ACQUISITION' else 'FOOTPRINT_EXPANSION' end as opportunity_type,
    cast('CANDIDATE_NON_SIZING' as varchar) as status
from classified
