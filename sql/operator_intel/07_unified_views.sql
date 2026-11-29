-- ============================================================================
-- Operator Intelligence — 07: unified presentation views (gap + operator)
-- ----------------------------------------------------------------------------
-- The single grain the unified app reads from. Views (not tables) so they always
-- reflect the latest SP_FI_REFRESH (gap) and SP_OP_RECONCILE (operator) outputs
-- with no extra rebuild step.
--   V_UNIFIED_CELL   brand x country (525): gap economics + external operator intel
--                    + internal operator + contradiction + validation state
--   V_UNIFIED_BRAND  brand (25): SoW + next-best-action + operator coverage rollup
--   V_CELL_PRIORITY  brand x country: ONE transparent priority metric. Four glass-box
--                    0-1 components (gap value / unserved sites / operator readiness /
--                    toehold) blend into COMPOSITE_PRIORITY, and each is exposed so the
--                    apps can rank by the composite OR any single basis. HARD INVARIANT:
--                    a cell with no external market size (NO_EXTERNAL) is SIZED=FALSE and
--                    carries COMPOSITE_PRIORITY = NULL, so an unsized market (e.g. Burger
--                    King Greece) can never out-rank a sized gap (e.g. Burger King Spain).
-- ============================================================================

CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_UNIFIED_CELL AS
SELECT
    g.brand, g.vertical, g.country,
    -- footprint / gap economics
    g.served_stores,
    (g.served_stores > 0)                     AS planet_serves,
    g.rev_per_store_eur,
    g.external_sites,
    g.external_sites_low,
    g.external_sites_high,
    g.gap_sites,
    g.penetration_pct,
    LEAST(g.penetration_pct, 100)             AS penetration_pct_capped,
    (g.penetration_pct > 100)                 AS penetration_over_100,
    g.coverage_state,
    g.gap_value_illustrative_eur              AS gap_value_eur,
    g.external_reliability                    AS gap_reliability,
    g.confidence_band                         AS gap_confidence_band,
    g.confidence_score                        AS gap_confidence_score,
    g.source_tier                             AS gap_source_tier,
    g.source_url                              AS gap_source_url,
    g.operating_model,
    -- external operator intelligence (golden)
    o.external_operator                       AS operator_name,
    o.relationship_type                       AS operator_relationship,
    o.external_parent                         AS operator_parent,
    o.external_claimed_sites                  AS operator_claimed_sites,
    o.external_reliability                    AS operator_reliability,
    o.confidence_band                         AS operator_confidence_band,
    o.high_confidence                         AS operator_high_confidence,
    o.validation_state                        AS operator_validation_state,
    o.operator_contradiction,
    o.source_url                              AS operator_source_url,
    o.as_of_year                              AS operator_as_of,
    -- internal (served) operator as recorded in Planet systems
    o.internal_operator,
    o.internal_parent,
    o.internal_sites,
    -- how the golden external operator relates to our internal (CRM / payment) record.
    -- EXTERNAL_SUPERSEDES = internal is a stale / acquirer / concessionaire record and the
    -- trusted external operator is the real brand operator (a feature, not an error).
    CASE
        WHEN o.external_operator IS NULL                             THEN 'NO_EXTERNAL'
        WHEN UPPER(TRIM(o.external_operator)) = UPPER(TRIM(g.brand)) THEN 'DIRECT_TO_BRAND'
        WHEN o.operator_contradiction = 'MATCH'                     THEN 'MATCH'
        WHEN o.operator_contradiction = 'CONTRADICTION'
             AND o.validation_state IN ('GOLD','CORROBORATED_CLEAN') THEN 'EXTERNAL_SUPERSEDES'
        WHEN o.operator_contradiction = 'CONTRADICTION'             THEN 'TRUE_CONFLICT'
        WHEN o.internal_operator IS NULL                            THEN 'EXTERNAL_ONLY'
        ELSE 'MATCH'
    END                                        AS operator_vs_internal
FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL g
LEFT JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_INTEL o
       ON o.brand = g.brand AND o.country = g.country;

CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_UNIFIED_BRAND AS
WITH op_rollup AS (
    SELECT brand,
           COUNT(*)                                                        AS op_cells_total,
           SUM(IFF(external_operator IS NOT NULL, 1, 0))                   AS op_cells_with_external,
           SUM(IFF(validation_state IN ('GOLD','CORROBORATED_CLEAN'), 1, 0)) AS op_cells_trusted,
           SUM(IFF(operator_contradiction = 'CONTRADICTION', 1, 0))        AS op_contradictions,
           SUM(IFF(operator_contradiction = 'CONTRADICTION' AND high_confidence, 1, 0)) AS op_contradictions_highconf,
           SUM(IFF(operator_contradiction = 'MATCH', 1, 0))               AS op_matches,
           SUM(IFF(validation_state = 'NEEDS_REVIEW', 1, 0))              AS op_cells_needs_review
    FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_INTEL
    GROUP BY brand
)
SELECT
    s.brand, s.vertical, s.enterprise_flag, s.ae_owner,
    s.served_stores, s.served_countries, s.rev_ttm_eur, s.rev_per_store_eur,
    s.external_sites, s.gap_sites, s.penetration_pct, s.gap_value_illustrative_eur AS gap_value_eur, s.sow_state,
    n.priority_rank, n.priority_value, n.reliability_score, n.reliability_tier,
    n.recommended_action, n.nba_state,
    n.top_cross_brand_operator, n.top_parent_group, n.parent_group_brand_count,
    n.play_type, n.operating_model, n.evidence_confidence_band,
    n.feedback_verdict, n.feedback_adjusted_priority, n.feedback_rank,
    COALESCE(r.op_cells_with_external, 0) AS op_cells_with_external,
    COALESCE(r.op_cells_trusted, 0)       AS op_cells_trusted,
    COALESCE(r.op_matches, 0)             AS op_matches,
    COALESCE(r.op_contradictions, 0)      AS op_contradictions,
    COALESCE(r.op_contradictions_highconf, 0) AS op_contradictions_highconf,
    COALESCE(r.op_cells_needs_review, 0)  AS op_cells_needs_review
FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW s
LEFT JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_NEXT_BEST_ACTION n ON n.brand = s.brand
LEFT JOIN op_rollup r ON r.brand = s.brand;

-- ----------------------------------------------------------------------------
-- V_CELL_PRIORITY: one transparent brand x market priority metric.
-- SIZED = we have an external market size for the cell (external_sites NOT NULL).
-- Component scores are 0-1 and ONLY populated for SIZED cells (NULL otherwise):
--   C_GAP_VALUE  share of the largest illustrative gap value in the study (0-1)
--   C_UNSERVED   share of the largest unserved site gap in the study (0-1)
--   C_OPERATOR   operator readiness from validation_state: GOLD 1.0 /
--                CORROBORATED_CLEAN 0.75 / NEEDS_REVIEW 0.35 / else 0
--   C_TOEHOLD    we already serve and have room to grow: served>0 & gap>0 &
--                penetration<60  ->  (100 - penetration)/100, else 0
-- COMPOSITE_PRIORITY (0-100) = 100 * (0.40*gap_value + 0.20*unserved
--                     + 0.25*operator + 0.15*toehold); NULL for unsized cells.
-- Default weights are deliberate and explainable; change them here, one place.
-- The app may re-rank by the composite OR any single C_* component (user choice).
CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_CELL_PRIORITY AS
WITH base AS (
    SELECT
        c.brand, c.vertical, c.country,
        c.served_stores, c.planet_serves, c.rev_per_store_eur,
        c.external_sites, c.gap_sites, c.penetration_pct, c.coverage_state,
        c.gap_value_eur, c.gap_reliability, c.gap_confidence_band,
        c.gap_source_tier, c.gap_source_url,
        c.operator_name, c.operator_relationship, c.operator_parent,
        c.operator_validation_state, c.operator_reliability, c.operator_source_url,
        (c.external_sites IS NOT NULL) AS sized
    FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_UNIFIED_CELL c
),
norm AS (
    SELECT
        NULLIF(MAX(IFF(sized, gap_value_eur, NULL)), 0) AS max_gap_value,
        NULLIF(MAX(IFF(sized, gap_sites,     NULL)), 0) AS max_unserved
    FROM base
),
scored AS (
    SELECT b.*,
        IFF(b.sized, COALESCE(b.gap_value_eur, 0) / n.max_gap_value, NULL) AS c_gap_value,
        IFF(b.sized, COALESCE(b.gap_sites,     0) / n.max_unserved,  NULL) AS c_unserved,
        IFF(b.sized,
            CASE b.operator_validation_state
                WHEN 'GOLD'               THEN 1.00
                WHEN 'CORROBORATED_CLEAN' THEN 0.75
                WHEN 'NEEDS_REVIEW'       THEN 0.35
                ELSE 0.00 END, NULL)                                       AS c_operator,
        IFF(b.sized,
            IFF(b.served_stores > 0 AND COALESCE(b.gap_sites, 0) > 0 AND b.penetration_pct < 60,
                GREATEST(0, LEAST(100, 100 - b.penetration_pct)) / 100.0, 0.0), NULL) AS c_toehold
    FROM base b CROSS JOIN norm n
),
composite AS (
    SELECT s.*,
        IFF(s.sized,
            ROUND(100.0 * (0.40 * s.c_gap_value + 0.20 * s.c_unserved
                         + 0.25 * s.c_operator  + 0.15 * s.c_toehold), 1),
            NULL) AS composite_priority
    FROM scored s
)
SELECT c.*,
    RANK() OVER (PARTITION BY c.brand ORDER BY c.composite_priority DESC NULLS LAST) AS rank_in_brand,
    RANK() OVER (                     ORDER BY c.composite_priority DESC NULLS LAST) AS rank_overall
FROM composite c;
