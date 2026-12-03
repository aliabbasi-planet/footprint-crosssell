{{ config(alias="V_CELL_PRIORITY") }}

-- One transparent brand x market priority metric. SIZED means we have an
-- external market size for the cell (external_sites NOT NULL); only sized cells
-- carry component scores and a composite, so an unsized market can never
-- out-rank a real, measured gap.
--
-- Four glass-box 0-1 components blend into COMPOSITE_PRIORITY (0-100):
--   c_gap_value  share of the largest illustrative gap value in the study
--   c_unserved   share of the largest unserved site gap in the study
--   c_operator   operator readiness: GOLD/VERIFIED 1.0, CORROBORATED_CLEAN 0.75,
--                NEEDS_REVIEW 0.35, else 0
--   c_toehold    served > 0 with room to grow (penetration < 60): (100-pen)/100
-- Weights (0.40 / 0.20 / 0.25 / 0.15) are deliberate and changed here, in one
-- place. A sized cell with no gap at all scores 0 so a strong operator alone
-- cannot lift a saturated market above genuine whitespace.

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
    FROM {{ ref('v_unified_cell') }} c
),

norm AS (
    SELECT
        NULLIF(MAX(IFF(sized, gap_value_eur, NULL)), 0) AS max_gap_value,
        NULLIF(MAX(IFF(sized, gap_sites,     NULL)), 0) AS max_unserved
    FROM base
),

scored AS (
    SELECT
        b.*,
        IFF(b.sized, COALESCE(b.gap_value_eur, 0) / n.max_gap_value, NULL) AS c_gap_value,
        IFF(b.sized, COALESCE(b.gap_sites,     0) / n.max_unserved,  NULL) AS c_unserved,
        IFF(b.sized,
            CASE b.operator_validation_state
                WHEN 'VERIFIED_INTERNAL'  THEN 1.00
                WHEN 'GOLD'               THEN 1.00
                WHEN 'CORROBORATED_CLEAN' THEN 0.75
                WHEN 'NEEDS_REVIEW'       THEN 0.35
                ELSE 0.00 END, NULL) AS c_operator,
        IFF(b.sized,
            IFF(b.served_stores > 0 AND COALESCE(b.gap_sites, 0) > 0 AND b.penetration_pct < 60,
                GREATEST(0, LEAST(100, 100 - b.penetration_pct)) / 100.0, 0.0), NULL) AS c_toehold
    FROM base b CROSS JOIN norm n
),

composite AS (
    SELECT
        s.*,
        IFF(s.sized,
            IFF(COALESCE(s.gap_sites, 0) > 0 OR COALESCE(s.gap_value_eur, 0) > 0,
                ROUND(100.0 * (0.40 * s.c_gap_value + 0.20 * s.c_unserved
                             + 0.25 * s.c_operator  + 0.15 * s.c_toehold), 1),
                0.0),
            NULL) AS composite_priority
    FROM scored s
)

SELECT
    c.*,
    -- Deterministic ROW_NUMBER (not RANK) so a top-N is always N distinct cells.
    ROW_NUMBER() OVER (PARTITION BY c.brand ORDER BY c.composite_priority DESC NULLS LAST,
        c.gap_value_eur DESC NULLS LAST, c.gap_sites DESC NULLS LAST, c.external_sites DESC NULLS LAST, c.country) AS rank_in_brand,
    ROW_NUMBER() OVER (ORDER BY c.composite_priority DESC NULLS LAST,
        c.gap_value_eur DESC NULLS LAST, c.gap_sites DESC NULLS LAST, c.external_sites DESC NULLS LAST, c.brand, c.country) AS rank_overall,
    ROW_NUMBER() OVER (PARTITION BY c.country ORDER BY c.composite_priority DESC NULLS LAST,
        c.gap_value_eur DESC NULLS LAST, c.gap_sites DESC NULLS LAST, c.external_sites DESC NULLS LAST, c.brand) AS rank_in_country
FROM composite c
