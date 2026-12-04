{{ config(alias="V_BUILD_INVARIANTS") }}

-- A re-runnable data-quality gate over the enterprise marts/views. Every row is
-- a named invariant with a violation count; result = PASS when violations = 0.
-- These are structural invariants that must hold at ANY data volume, so they stay
-- valid as more brands are researched and populated. Query the failures any time:
--   SELECT * FROM V_BUILD_INVARIANTS WHERE result = 'FAIL';
-- The CI test tests/assert_build_invariants_pass.sql wraps this same view.

WITH g AS (
    SELECT 'grid_191x21_4011' AS gate,
           IFF((SELECT COUNT(*) FROM {{ ref('brand_country_grid') }}) = 4011
               AND (SELECT COUNT(DISTINCT brand) FROM {{ ref('brand_country_grid') }}) = 191
               AND (SELECT COUNT(DISTINCT country) FROM {{ ref('brand_country_grid') }}) = 21, 0, 1) AS violations
    UNION ALL
    SELECT 'cell_priority_grid_4011',
           (SELECT ABS(COUNT(*) - 4011) FROM {{ ref('v_cell_priority') }})
    UNION ALL
    -- a cell is SIZED iff it carries a composite priority (unsized never out-ranks sized)
    SELECT 'sized_iff_composite',
           (SELECT COUNT(*) FROM {{ ref('v_cell_priority') }}
              WHERE (SIZED AND COMPOSITE_PRIORITY IS NULL) OR (NOT SIZED AND COMPOSITE_PRIORITY IS NOT NULL))
    UNION ALL
    SELECT 'sized_cells_fully_ranked',
           (SELECT COUNT(*) FROM {{ ref('v_cell_priority') }}
              WHERE SIZED AND (RANK_IN_BRAND IS NULL OR RANK_IN_COUNTRY IS NULL OR RANK_OVERALL IS NULL))
    UNION ALL
    -- the roster's published winners equal exactly the published operator set
    SELECT 'r1_winner_parity',
           (SELECT ABS(
              (SELECT COUNT(*) FROM {{ ref('int_operator_candidates') }} WHERE IS_PUBLISHED_WINNER)
              - (SELECT COUNT(*) FROM {{ ref('int_brand_operator') }})))
    UNION ALL
    -- exactly one published winner per operator cell
    SELECT 'r1_one_winner_per_cell',
           (SELECT COUNT(*) FROM (
              SELECT brand, country, SUM(IFF(IS_PUBLISHED_WINNER, 1, 0)) AS w
              FROM {{ ref('int_operator_candidates') }} GROUP BY 1, 2
              HAVING w <> 1))
    UNION ALL
    SELECT 'r1_multi_flag_consistent',
           (SELECT COUNT(*) FROM {{ ref('mart_operator_intel') }}
              WHERE multi_operator_flag <> (n_candidates >= 2))
    UNION ALL
    -- franchised_multi_expected only where the winner is franchised AND we found just one operator
    SELECT 'r1_franchised_alone_logic',
           (SELECT COUNT(*) FROM {{ ref('mart_operator_intel') }}
              WHERE franchised_multi_expected AND NOT (relationship_type IN ('FRANCHISED', 'MASTER_FRANCHISEE', 'SUB_FRANCHISEE', 'LICENSEE') AND n_candidates < 2))
    UNION ALL
    -- every published external operator is evidenced: validation_state + source_url present
    SELECT 'operator_evidenced',
           (SELECT COUNT(*) FROM {{ ref('mart_operator_intel') }}
              WHERE external_operator IS NOT NULL AND (validation_state IS NULL OR source_url IS NULL))
    UNION ALL
    -- VERIFIED_INTERNAL only ever comes from the INTERNAL_PLANET_KNOWLEDGE lane
    SELECT 'r2_verified_internal_lane',
           (SELECT COUNT(*) FROM {{ ref('int_operator_candidates') }}
              WHERE validation_state = 'VERIFIED_INTERNAL' AND source_category <> 'INTERNAL_PLANET_KNOWLEDGE')
    UNION ALL
    -- every brand carries a European-presence label (never silently dropped)
    SELECT 'eu_presence_all_brands',
           (SELECT ABS((SELECT COUNT(*) FROM {{ ref('v_unified_brand') }} WHERE eu_presence_state IS NOT NULL) - 191))
    UNION ALL
    -- gap integrity: gap_sites never negative in the published gap mart
    SELECT 'gap_sites_non_negative',
           (SELECT COUNT(*) FROM {{ ref('mart_gap_cell') }} WHERE gap_sites < 0)
    UNION ALL
    -- single-source (3C) gap integrity: the director-logic gap is never negative either
    SELECT 'gap_sites_singlesource_non_negative',
           (SELECT COUNT(*) FROM {{ ref('mart_gap_cell') }} WHERE gap_sites_singlesource < 0)
)

SELECT gate, violations, IFF(violations = 0, 'PASS', 'FAIL') AS result
FROM g
