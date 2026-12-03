{{ config(alias="V_UNIFIED_BRAND") }}

-- Brand-grain rollup for the apps: share-of-wallet economics + the brand's
-- next-best-action + an operator-coverage summary across its 21 markets. The
-- EU-presence state drives the "no European presence" labelling: SERVED where we
-- serve at least one store, EXTERNAL_ONLY where the brand exists externally but
-- we serve none, NO_FOOTPRINT_FOUND where neither has been found yet.

WITH op_rollup AS (
    SELECT
        brand,
        COUNT(*)                                                         AS op_cells_total,
        SUM(IFF(external_operator IS NOT NULL, 1, 0))                    AS op_cells_with_external,
        SUM(IFF(validation_state IN ('GOLD', 'CORROBORATED_CLEAN'), 1, 0)) AS op_cells_trusted,
        SUM(IFF(operator_contradiction = 'CONTRADICTION', 1, 0))         AS op_contradictions,
        SUM(IFF(operator_contradiction = 'CONTRADICTION' AND high_confidence, 1, 0)) AS op_contradictions_highconf,
        SUM(IFF(operator_contradiction = 'MATCH', 1, 0))                AS op_matches,
        SUM(IFF(validation_state = 'NEEDS_REVIEW', 1, 0))               AS op_cells_needs_review
    FROM {{ ref('mart_operator_intel') }}
    GROUP BY brand
)

SELECT
    s.brand, s.vertical, s.enterprise_flag, s.ae_owner,
    s.served_stores, s.served_countries, s.rev_ttm_eur, s.rev_per_store_eur,
    s.external_sites, s.gap_sites, s.penetration_pct, s.gap_value_illustrative_eur AS gap_value_eur, s.sow_state,
    CASE WHEN s.served_stores > 0               THEN 'SERVED'
         WHEN COALESCE(s.external_sites, 0) > 0 THEN 'EXTERNAL_ONLY'
         ELSE 'NO_FOOTPRINT_FOUND' END AS eu_presence_state,
    n.priority_rank, n.priority_value, n.reliability_score, n.reliability_tier,
    n.recommended_action, n.nba_state,
    n.top_cross_brand_operator, n.top_parent_group, n.parent_group_brand_count,
    n.play_type, n.operating_model, n.evidence_confidence_band,
    n.feedback_verdict, n.feedback_adjusted_priority, n.feedback_rank,
    COALESCE(r.op_cells_with_external, 0)     AS op_cells_with_external,
    COALESCE(r.op_cells_trusted, 0)           AS op_cells_trusted,
    COALESCE(r.op_matches, 0)                 AS op_matches,
    COALESCE(r.op_contradictions, 0)          AS op_contradictions,
    COALESCE(r.op_contradictions_highconf, 0) AS op_contradictions_highconf,
    COALESCE(r.op_cells_needs_review, 0)      AS op_cells_needs_review
FROM {{ ref('mart_brand_sow') }} s
LEFT JOIN {{ ref('mart_next_best_action') }} n ON n.brand = s.brand
LEFT JOIN op_rollup r ON r.brand = s.brand
