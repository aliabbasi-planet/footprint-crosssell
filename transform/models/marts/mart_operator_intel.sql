{{ config(alias="MART_OPERATOR_INTEL") }}

-- Brand x country: the operator we serve (internal) against the verified external
-- operator, with a GOLD human-label override, a smart contradiction matcher, and
-- a validation state. Precedence is human first: a VERIFIED_INTERNAL review beats
-- a GOLD label, which beats the reconciled external winner.
--
-- The contradiction matcher collapses naming variants before deciding MATCH vs
-- CONTRADICTION: normalised names (FP_OPERATOR_NORM), curated aliases
-- (DIM_OPERATOR_ALIAS canonical groups), and significant-token overlap, compared
-- across both the operator and its parent on each side. So "SSP" vs "Select
-- Service Partner", or "NH" vs "Minor", read as a MATCH, not a conflict.

WITH internal AS (
    SELECT brand, country, operator AS internal_operator, parent_group AS internal_parent, sites AS internal_sites
    FROM (
        SELECT
            m.brand, m.country, m.operator, m.sites,
            COALESCE(r.parent_group, UPPER(TRIM(m.operator))) AS parent_group,
            ROW_NUMBER() OVER (PARTITION BY m.brand, m.country ORDER BY m.sites DESC, m.operator) AS rn
        FROM {{ ref('operator_map') }} m
        LEFT JOIN {{ ref('dim_operator_resolution') }} r ON r.operator_raw = m.operator
    ) WHERE rn = 1
),

ext AS (SELECT * FROM {{ ref('int_brand_operator') }}),

served AS (
    SELECT brand, country, SUM(served_stores) AS served_stores
    FROM {{ ref('int_internal_footprint') }} GROUP BY 1, 2
),

roster_roll AS (   -- cell-level roster rollup (how many distinct operators did we find?)
    SELECT
        brand, country,
        MAX(n_candidates) AS n_candidates,
        BOOLOR_AGG(is_published_winner
            AND relationship_type IN ('FRANCHISED', 'MASTER_FRANCHISEE', 'SUB_FRANCHISEE', 'LICENSEE')) AS winner_is_franchised
    FROM {{ ref('int_operator_candidates') }}
    GROUP BY 1, 2
),

pub AS (   -- precedence: VERIFIED_INTERNAL (human) > GOLD label > reconciled external
    SELECT
        g.brand, g.vertical, g.country,
        COALESCE(s.served_stores, 0) AS served_stores,
        i.internal_operator, i.internal_parent, i.internal_sites,
        IFF(gl.operator_name IS NOT NULL AND COALESCE(e.validation_state, '') <> 'VERIFIED_INTERNAL',
            gl.operator_name, e.operator_name)         AS external_operator,
        IFF(gl.operator_name IS NOT NULL AND COALESCE(e.validation_state, '') <> 'VERIFIED_INTERNAL',
            gl.relationship_type, e.relationship_type) AS relationship_type,
        IFF(gl.operator_name IS NOT NULL AND COALESCE(e.validation_state, '') <> 'VERIFIED_INTERNAL',
            gl.parent_group, e.parent_group)           AS external_parent,
        e.claimed_sites                                AS external_claimed_sites,
        CASE WHEN COALESCE(e.validation_state, '') = 'VERIFIED_INTERNAL' THEN 'VERIFIED_INTERNAL'
             WHEN gl.operator_name IS NOT NULL                          THEN 'GOLD'
             ELSE e.external_reliability END           AS external_reliability,
        CASE WHEN COALESCE(e.validation_state, '') = 'VERIFIED_INTERNAL' THEN 'HIGH'
             WHEN gl.operator_name IS NOT NULL                          THEN 'HIGH'
             ELSE e.confidence_band END                AS confidence_band,
        CASE WHEN COALESCE(e.validation_state, '') = 'VERIFIED_INTERNAL' THEN 'VERIFIED_INTERNAL'
             WHEN gl.operator_name IS NOT NULL                          THEN 'GOLD'
             WHEN e.operator_name IS NULL                               THEN 'NO_EXTERNAL'
             ELSE e.validation_state END               AS validation_state,
        CASE WHEN COALESCE(e.validation_state, '') = 'VERIFIED_INTERNAL' THEN TRUE
             WHEN gl.operator_name IS NOT NULL                          THEN TRUE
             ELSE COALESCE(e.high_confidence, FALSE) END AS high_confidence,
        CASE WHEN COALESCE(e.validation_state, '') = 'VERIFIED_INTERNAL' THEN e.source_category
             WHEN gl.operator_name IS NOT NULL                          THEN 'GOLD_LABEL'
             ELSE e.source_category END                AS source_category,
        IFF(gl.operator_name IS NOT NULL AND COALESCE(e.validation_state, '') <> 'VERIFIED_INTERNAL',
            gl.source_url, e.source_url)               AS source_url,
        IFF(gl.operator_name IS NOT NULL AND COALESCE(e.validation_state, '') <> 'VERIFIED_INTERNAL',
            TO_VARCHAR(gl.as_of), e.as_of_year)        AS as_of_year,
        COALESCE(rr.n_candidates, 0)                   AS n_candidates,
        COALESCE(rr.winner_is_franchised, FALSE)       AS winner_is_franchised
    FROM {{ ref('brand_country_grid') }} g
    LEFT JOIN internal i ON i.brand = g.brand AND i.country = g.country
    LEFT JOIN ext e      ON e.brand = g.brand AND e.country = g.country
    LEFT JOIN served s   ON s.brand = g.brand AND s.country = g.country
    LEFT JOIN roster_roll rr ON rr.brand = g.brand AND rr.country = g.country
    LEFT JOIN {{ ref('gold_operator_labels') }} gl
        ON gl.brand = g.brand AND UPPER(gl.country) = g.country
),

pubn AS (   -- normalized identity tokens for each side
    SELECT
        p.*,
        {{ fp_udf('FP_OPERATOR_NORM') }}(external_operator) AS eon,
        {{ fp_udf('FP_OPERATOR_NORM') }}(external_parent)   AS epn,
        {{ fp_udf('FP_OPERATOR_NORM') }}(internal_operator) AS ion,
        {{ fp_udf('FP_OPERATOR_NORM') }}(internal_parent)   AS ipn
    FROM pub p
),

pubc AS (   -- canonical group via alias table (LEFT JOIN avoids subquery-in-function)
    SELECT
        p.*,
        COALESCE(ae.canonical, NULLIF(p.eon, '')) AS eo_canon,
        COALESCE(ap.canonical, NULLIF(p.epn, '')) AS ep_canon,
        COALESCE(ai.canonical, NULLIF(p.ion, '')) AS io_canon,
        COALESCE(aj.canonical, NULLIF(p.ipn, '')) AS ip_canon
    FROM pubn p
    LEFT JOIN {{ ref('dim_operator_alias') }} ae ON ae.variant_norm = p.eon
    LEFT JOIN {{ ref('dim_operator_alias') }} ap ON ap.variant_norm = p.epn
    LEFT JOIN {{ ref('dim_operator_alias') }} ai ON ai.variant_norm = p.ion
    LEFT JOIN {{ ref('dim_operator_alias') }} aj ON aj.variant_norm = p.ipn
)

SELECT
    brand, vertical, country, served_stores,
    (served_stores > 0) AS planet_serves,
    internal_operator, internal_parent, internal_sites,
    external_operator, relationship_type, external_parent, external_claimed_sites,
    external_reliability, confidence_band, high_confidence, validation_state, source_category, source_url, as_of_year,
    n_candidates,
    (n_candidates >= 2) AS multi_operator_flag,
    (winner_is_franchised AND n_candidates < 2) AS franchised_multi_expected,
    CASE
        WHEN external_operator IS NULL THEN 'NO_EXTERNAL'
        WHEN internal_operator IS NULL THEN 'NOT_SERVED'
        WHEN (eo_canon IS NOT NULL AND eo_canon IN (io_canon, ip_canon))
          OR (ep_canon IS NOT NULL AND ep_canon IN (io_canon, ip_canon))
          OR {{ fp_udf('FP_TOKEN_OVERLAP') }}(eon, ion)
          OR {{ fp_udf('FP_TOKEN_OVERLAP') }}(eon, ipn)
          OR {{ fp_udf('FP_TOKEN_OVERLAP') }}(epn, ion)
          OR {{ fp_udf('FP_TOKEN_OVERLAP') }}(epn, ipn)
          THEN 'MATCH'
        ELSE 'CONTRADICTION'
    END AS operator_contradiction
FROM pubc
