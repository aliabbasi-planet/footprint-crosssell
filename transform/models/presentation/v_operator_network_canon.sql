{{ config(alias="V_OPERATOR_NETWORK_CANON") }}

-- MART_OPERATOR_NETWORK with a canonicalised group label and country centroids
-- for mapping. Only genuinely fragmented groups are curated in
-- DIM_OPERATOR_GROUP_CANON (Europcar / Alsea / Minor / SSP variants); everything
-- else keeps its own label, so unrelated groups are never merged by accident.

WITH n AS (
    SELECT
        net.*,
        SPLIT_PART({{ fp_udf('FP_OPERATOR_NORM') }}(net.operator_group), ' ', 1) AS group_tok1
    FROM {{ ref('mart_operator_network') }} net
)

SELECT
    COALESCE(c.canonical_label, n.operator_group) AS canon_group,
    n.operator_group,
    n.operator_name,
    n.brand,
    n.country,
    n.relationship_type,
    n.validation_state,
    n.high_confidence,
    n.planet_serves,
    n.served_stores,
    n.group_brands,
    n.group_countries,
    n.source_url,
    geo.lat,
    geo.lon
FROM n
LEFT JOIN {{ ref('dim_operator_group_canon') }} c ON c.variant_norm = n.group_tok1
LEFT JOIN {{ ref('dim_country_geo') }} geo ON geo.country = n.country
