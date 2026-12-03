{{ config(alias="MART_OPERATOR_OPPORTUNITIES") }}

-- Who to contact, at the operator grain. A cross-brand operator (one we already
-- serve for two or more of our brands) is a warm-intro lever; a single-brand
-- operator is a straightforward expansion conversation.

SELECT
    operator, brands_served, countries_served, total_sites,
    brands, countries, is_cross_brand_operator,
    TRUE AS planet_already_serves,
    IFF(is_cross_brand_operator, 'CROSS_BRAND_WARM_INTRO', 'SINGLE_BRAND') AS opportunity_type
FROM {{ ref('operator_portfolio') }}
