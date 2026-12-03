{{ config(alias="BRAND_COUNTRY_GRID") }}

-- The full study grid: every brand paired with every in-scope country
-- (191 x 21 = 4,011 cells). Every downstream footprint/gap model LEFT JOINs onto
-- this grid so a cell exists even where we serve nothing and have found nothing
-- externally -- absence is data, not a missing row.

SELECT
    b.brand,
    b.vertical,
    c.country
FROM {{ ref('dim_brand') }} b
CROSS JOIN {{ ref('dim_country') }} c
