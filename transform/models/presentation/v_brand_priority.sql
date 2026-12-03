{{ config(alias="V_BRAND_PRIORITY") }}

-- The director-facing brand priority table + next-best-action explainability, one
-- row per brand. It fuses the brand rollup (SoW + NBA), the playbook (golden
-- relationship + the decomposed six-factor ICP + operator to contact), and the
-- brand's #1 priority MARKET (its top sized cell by composite). play_type_golden
-- is derived from the golden relationship rather than the UNKNOWN-heavy operating
-- model, and penetration is capped at 100 (terminals-vs-sites grain artifact).

WITH top_mkt AS (
    -- #1 market per brand (top sized cell) with the economics the director row reports:
    -- that cell's footprint, the rate used to value a new store (realized where we serve,
    -- else the brand median), and the external-evidence opportunity band.
    SELECT
        cp.brand,
        cp.country                           AS top_market,
        cp.composite_priority                AS top_market_score,
        cp.operator_name                     AS top_market_operator,
        gc.served_stores                     AS tm_served_stores,
        gc.external_sites                    AS tm_external_sites,
        gc.gap_sites                         AS tm_gap_sites,
        gc.penetration_pct                   AS tm_penetration_pct,
        gc.rpe_used                          AS tm_rpe_used,
        ROUND(gc.gap_value_illustrative_eur) AS top_market_gap_eur,
        ROUND(GREATEST(gc.external_sites_low  - COALESCE(gc.served_stores, 0), 0) * gc.rpe_used) AS tm_opp_low_eur,
        ROUND(GREATEST(gc.external_sites_high - COALESCE(gc.served_stores, 0), 0) * gc.rpe_used) AS tm_opp_high_eur,
        IFF(gc.rev_per_store_eur IS NOT NULL, 'REALIZED', 'BRAND_MEDIAN')                         AS tm_rpe_basis
    FROM {{ ref('v_cell_priority') }} cp
    LEFT JOIN {{ ref('mart_gap_cell') }} gc ON gc.brand = cp.brand AND gc.country = cp.country
    WHERE cp.sized = TRUE
    QUALIFY ROW_NUMBER() OVER (PARTITION BY cp.brand
            ORDER BY cp.composite_priority DESC NULLS LAST, gc.gap_value_illustrative_eur DESC NULLS LAST) = 1
)

SELECT
    ub.brand, ub.vertical, ub.enterprise_flag, ub.ae_owner,
    ub.priority_rank,
    tm.top_market,
    ub.rev_ttm_eur,
    tm.tm_served_stores               AS served_stores,
    tm.tm_external_sites              AS external_sites,
    tm.tm_gap_sites                   AS gap_sites,
    LEAST(tm.tm_penetration_pct, 100) AS penetration_pct_capped,
    (tm.tm_penetration_pct > 100)     AS penetration_over_100,
    tm.tm_rpe_used                    AS rev_per_store_eur,
    tm.top_market_gap_eur             AS gap_value_eur,
    ub.served_stores                  AS brand_total_served,
    ub.external_sites                 AS brand_total_external,
    ub.gap_sites                      AS brand_total_gap,
    ub.gap_value_eur                  AS brand_total_gap_value_eur,
    tm.tm_opp_low_eur                 AS top_market_opp_low_eur,
    tm.tm_opp_high_eur                AS top_market_opp_high_eur,
    tm.tm_rpe_basis                   AS top_market_rpe_basis,
    COALESCE(pb.dominant_relationship, 'UNVERIFIED') AS dominant_relationship,
    CASE
        WHEN tm.tm_external_sites IS NULL     THEN 'PENDING_EXTERNAL'
        WHEN COALESCE(tm.tm_gap_sites, 0) > 0 THEN 'ACTIONABLE'
        ELSE 'SATURATED'
    END AS status,
    ub.recommended_action,
    COALESCE(pb.commercial_approach, ub.recommended_action) AS commercial_approach,
    CASE
        WHEN pb.dominant_relationship = 'COMPANY_OWNED'                                                   THEN 'DIRECT_TO_BRAND'
        WHEN pb.dominant_relationship IN ('FRANCHISED', 'MASTER_FRANCHISEE', 'SUB_FRANCHISEE', 'LICENSEE') THEN 'OPERATOR_PLAY'
        WHEN pb.dominant_relationship = 'JOINT_VENTURE'                                                   THEN 'DIRECT_AND_OPERATOR'
        ELSE COALESCE(ub.play_type, 'UNKNOWN')
    END AS play_type_golden,
    ub.evidence_confidence_band, ub.reliability_tier, ub.reliability_score,
    ub.nba_state, ub.sow_state,
    pb.icp_score, pb.icp_band,
    pb.c_vertical_fit, pb.c_gap_value, pb.c_whitespace, pb.c_warm_intro, pb.c_evidence, pb.c_enterprise,
    pb.recommended_operator, pb.outreach_type, pb.operator_rationale,
    pb.warm_operator, pb.warm_countries, pb.direct_operator, pb.direct_validation,
    ub.op_cells_with_external, ub.op_cells_trusted, ub.op_contradictions, ub.op_cells_needs_review,
    tm.top_market_score, tm.top_market_gap_eur, tm.top_market_operator,
    'Priority #' || ub.priority_rank
      || ': start in ' || COALESCE(INITCAP(tm.top_market), 'n/a')
      || ' (' || COALESCE('€' || TO_VARCHAR(ROUND(tm.top_market_gap_eur)::INT), 'gap pending')
      || ' across ' || COALESCE(TO_VARCHAR(ROUND(tm.tm_gap_sites)::INT), '?') || ' unserved sites)'
      || ' · brand-wide €' || COALESCE(TO_VARCHAR(ROUND(ub.gap_value_eur)::INT), '?')
      || ' over ' || COALESCE(TO_VARCHAR(ub.gap_sites), '?') || ' sites'
      || ' · ' || COALESCE(pb.dominant_relationship, 'relationship unverified')
      || ' (' || CASE
            WHEN pb.dominant_relationship = 'COMPANY_OWNED' THEN 'approach brand HQ direct'
            WHEN pb.dominant_relationship IN ('FRANCHISED', 'MASTER_FRANCHISEE', 'SUB_FRANCHISEE', 'LICENSEE') THEN 'operator play'
            WHEN pb.dominant_relationship = 'JOINT_VENTURE' THEN 'engage the JV'
            ELSE 'validate operator first' END || ')'
      || ' · evidence ' || COALESCE(ub.evidence_confidence_band, 'n/a')
      || ' · €/store ' || COALESCE('€' || TO_VARCHAR(ROUND(tm.tm_rpe_used)::INT), 'n/a')
      || ' (' || COALESCE(tm.tm_rpe_basis, 'n/a') || ')'
      || COALESCE(' · warm intro via ' || pb.warm_operator, '') AS priority_reason
FROM {{ ref('v_unified_brand') }} ub
LEFT JOIN {{ ref('v_target_playbook') }} pb ON pb.brand = ub.brand
LEFT JOIN top_mkt tm ON tm.brand = ub.brand
