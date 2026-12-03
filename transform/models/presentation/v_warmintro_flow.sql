{{ config(alias="V_WARMINTRO_FLOW") }}

-- Warm-intro arcs for the map: for each canonical operator group, a line from a
-- country where Planet already serves it (the anchor, chosen by served stores) to
-- each country where the same group runs a brand we do not yet serve. This is the
-- geographic expression of the cross-brand warm-intro story.

WITH net AS (
    SELECT * FROM {{ ref('v_operator_network_canon') }}
),

grp AS (
    SELECT
        canon_group,
        COUNT(DISTINCT brand)   AS grp_brands,
        COUNT(DISTINCT country) AS grp_countries
    FROM net GROUP BY canon_group
),

anchor AS (
    SELECT
        canon_group, country AS src_country, lat AS src_lat, lon AS src_lon,
        ROW_NUMBER() OVER (PARTITION BY canon_group ORDER BY served_stores DESC NULLS LAST) AS rn
    FROM net WHERE planet_serves = TRUE AND lat IS NOT NULL
),

gaps AS (
    SELECT canon_group, brand, country AS dst_country, lat AS dst_lat, lon AS dst_lon, validation_state
    FROM net WHERE planet_serves = FALSE AND lat IS NOT NULL
)

SELECT
    g.canon_group,
    gr.grp_brands,
    gr.grp_countries,
    (gr.grp_brands >= 2) AS cross_brand,
    a.src_country, a.src_lat, a.src_lon,
    g.brand, g.dst_country, g.dst_lat, g.dst_lon,
    g.validation_state,
    gc.gap_value_illustrative_eur AS gap_value_eur,
    gc.gap_sites
FROM gaps g
JOIN grp gr   ON gr.canon_group = g.canon_group
JOIN anchor a ON a.canon_group = g.canon_group AND a.rn = 1
LEFT JOIN {{ ref('mart_gap_cell') }} gc ON gc.brand = g.brand AND gc.country = g.dst_country
WHERE a.src_country <> g.dst_country
