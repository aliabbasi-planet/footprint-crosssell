{{ config(alias="V_UNIFIED_CELL") }}

-- The single brand x country grain the apps read: gap economics joined to the
-- external + internal operator intelligence for the same cell, with a plain
-- reading of how the trusted external operator relates to our internal record.
-- EXTERNAL_SUPERSEDES means the internal (CRM/payment) record is stale and the
-- trusted external operator is the real brand operator -- a feature, not an error.

SELECT
    g.brand, g.vertical, g.country,
    g.served_stores,
    (g.served_stores > 0)        AS planet_serves,
    g.rev_per_store_eur,
    g.external_sites,
    g.external_sites_low,
    g.external_sites_high,
    g.gap_sites,
    g.penetration_pct,
    LEAST(g.penetration_pct, 100) AS penetration_pct_capped,
    (g.penetration_pct > 100)    AS penetration_over_100,
    g.coverage_state,
    g.gap_value_illustrative_eur AS gap_value_eur,
    g.external_reliability       AS gap_reliability,
    g.confidence_band            AS gap_confidence_band,
    g.confidence_score           AS gap_confidence_score,
    g.source_tier                AS gap_source_tier,
    g.source_url                 AS gap_source_url,
    g.operating_model,
    o.external_operator          AS operator_name,
    o.relationship_type          AS operator_relationship,
    o.external_parent            AS operator_parent,
    o.external_claimed_sites     AS operator_claimed_sites,
    o.external_reliability       AS operator_reliability,
    o.confidence_band            AS operator_confidence_band,
    o.high_confidence            AS operator_high_confidence,
    o.validation_state           AS operator_validation_state,
    o.source_category            AS operator_source_category,
    o.operator_contradiction,
    o.n_candidates               AS operator_n_candidates,
    o.multi_operator_flag,
    o.franchised_multi_expected,
    o.source_url                 AS operator_source_url,
    o.as_of_year                 AS operator_as_of,
    o.internal_operator,
    o.internal_parent,
    o.internal_sites,
    CASE
        WHEN o.external_operator IS NULL                             THEN 'NO_EXTERNAL'
        WHEN UPPER(TRIM(o.external_operator)) = UPPER(TRIM(g.brand)) THEN 'DIRECT_TO_BRAND'
        WHEN o.operator_contradiction = 'MATCH'                     THEN 'MATCH'
        WHEN o.operator_contradiction = 'CONTRADICTION'
             AND o.validation_state IN ('GOLD', 'CORROBORATED_CLEAN') THEN 'EXTERNAL_SUPERSEDES'
        WHEN o.operator_contradiction = 'CONTRADICTION'             THEN 'TRUE_CONFLICT'
        WHEN o.internal_operator IS NULL                            THEN 'EXTERNAL_ONLY'
        ELSE 'MATCH'
    END AS operator_vs_internal
FROM {{ ref('mart_gap_cell') }} g
LEFT JOIN {{ ref('mart_operator_intel') }} o
    ON o.brand = g.brand AND o.country = g.country
