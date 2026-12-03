{{ config(alias="MART_OPERATOR_NETWORK") }}

-- Operator / parent group -> the brands x countries it runs externally, with a
-- served highlight and group-wide brand/country reach. This is the network view
-- behind the warm-intro story: see everywhere a group already appears, and where
-- Planet already has a foot in the door.

SELECT
    COALESCE(e.parent_group, e.operator_name) AS operator_group,
    e.operator_name, e.brand, e.country, e.relationship_type, e.confidence_band, e.high_confidence,
    e.validation_state,
    (COALESCE(s.served_stores, 0) > 0) AS planet_serves, COALESCE(s.served_stores, 0) AS served_stores,
    e.source_url,
    COUNT(DISTINCT e.brand)   OVER (PARTITION BY COALESCE(e.parent_group, e.operator_name)) AS group_brands,
    COUNT(DISTINCT e.country) OVER (PARTITION BY COALESCE(e.parent_group, e.operator_name)) AS group_countries
FROM {{ ref('int_brand_operator') }} e
LEFT JOIN (
    SELECT brand, country, SUM(served_stores) AS served_stores
    FROM {{ ref('int_internal_footprint') }} GROUP BY 1, 2
) s ON s.brand = e.brand AND s.country = e.country
