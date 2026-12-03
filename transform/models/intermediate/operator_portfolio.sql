{{ config(alias="OPERATOR_PORTFOLIO") }}

-- Operator -> the distinct brands and countries it runs across the study. This
-- is what surfaces cross-brand operators (one relationship, several of our
-- brands) -- the warm-intro leverage the commercial team cares about.

SELECT
    operator,
    COUNT(DISTINCT brand)   AS brands_served,
    COUNT(DISTINCT country) AS countries_served,
    SUM(sites)              AS total_sites,
    ARRAY_AGG(DISTINCT brand)   AS brands,
    ARRAY_AGG(DISTINCT country) AS countries,
    IFF(COUNT(DISTINCT brand) >= 2, TRUE, FALSE) AS is_cross_brand_operator
FROM {{ ref('operator_map') }}
GROUP BY operator
