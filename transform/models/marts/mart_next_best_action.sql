{{ config(alias="MART_NEXT_BEST_ACTION") }}

-- Per-brand action board. priority_value is the illustrative gap value where we
-- have external evidence, else measured TTM revenue; priority_rank is the raw
-- ranking on that value. A warm intro is a DIFFERENT served operator (or its SF
-- ultimate parent group) that runs two or more of our brands -- never the
-- brand's own home group, sister brands, payment/admin umbrellas, or thin
-- one-to-two-site links, and only when it clears both the 5% group-share and the
-- FP_WARM_INTRO_MIN_SITES() absolute floor. The latest brand-level AE verdict
-- re-ranks priority (feedback_rank) via a simple multiplier; with no feedback the
-- feedback rank equals the raw rank exactly.

WITH wcfg AS (
    SELECT {{ fp_udf('FP_WARM_INTRO_MIN_SITES') }}() AS min_sites
),

wi AS (
    SELECT
        m.brand, m.operator, m.sites, m.terminals,
        COALESCE(r.parent_group, UPPER(TRIM(m.operator))) AS parent_group
    FROM {{ ref('operator_map') }} m
    LEFT JOIN {{ ref('dim_operator_resolution') }} r ON r.operator_raw = m.operator
    WHERE m.sites > 0 AND NOT COALESCE(r.non_operator, FALSE)
),

bgl AS (
    SELECT
        brand, parent_group, SUM(sites) AS sites, SUM(terminals) AS terminals,
        RATIO_TO_REPORT(SUM(sites)) OVER (PARTITION BY parent_group) AS group_share
    FROM wi GROUP BY brand, parent_group
),

home AS (
    SELECT brand, parent_group AS home_group FROM bgl
    QUALIFY ROW_NUMBER() OVER (PARTITION BY brand ORDER BY sites DESC, terminals DESC, parent_group) = 1
),

fam AS (
    SELECT h.brand, h.home_group, REGEXP_REPLACE(LOWER(s.brand), '[^a-z]', '') AS bl
    FROM home h JOIN home s ON s.home_group = h.home_group
),

mat AS (
    SELECT b.*, COUNT(*) OVER (PARTITION BY parent_group) AS group_brands
    FROM bgl b WHERE group_share >= 0.05
),

cand AS (
    SELECT
        x.*, REGEXP_REPLACE(LOWER(x.entity), '[^a-z]', '') AS el,
        REGEXP_REPLACE(LOWER(x.parent_group), '[^a-z]', '') AS gl
    FROM (
        SELECT 'GROUP' AS kind, brand, parent_group, parent_group AS entity, sites, group_brands AS entity_brands
        FROM mat
        UNION ALL
        SELECT 'OPERATOR', w.brand, w.parent_group, w.operator, SUM(w.sites),
               COUNT(*) OVER (PARTITION BY w.operator)
        FROM wi w JOIN mat m ON m.brand = w.brand AND m.parent_group = w.parent_group
        GROUP BY w.brand, w.parent_group, w.operator
    ) x
),

wpick AS (
    SELECT c.kind, c.brand, c.entity, c.entity_brands
    FROM cand c
    CROSS JOIN wcfg
    WHERE c.entity_brands >= 2
      AND c.sites >= wcfg.min_sites
      AND NOT EXISTS (
        SELECT 1 FROM fam f
        WHERE f.brand = c.brand
          AND (c.parent_group = f.home_group
               OR (LENGTH(f.bl) >= 4 AND (CONTAINS(c.el, LEFT(f.bl, 7)) OR CONTAINS(c.gl, LEFT(f.bl, 7))))
               OR (LENGTH(f.bl) >= 3 AND (STARTSWITH(c.el, f.bl) OR STARTSWITH(c.gl, f.bl)))
               OR (LENGTH(c.el) >= 3 AND STARTSWITH(f.bl, c.el))
               OR (LENGTH(c.gl) >= 3 AND STARTSWITH(f.bl, c.gl))))
    QUALIFY ROW_NUMBER() OVER (PARTITION BY c.kind, c.brand
                               ORDER BY c.sites DESC, c.entity_brands DESC, c.entity) = 1
),

topop AS (
    SELECT brand, entity AS top_cross_brand_operator, entity_brands AS operator_brand_count
    FROM wpick WHERE kind = 'OPERATOR'
),

toppg AS (
    SELECT brand, entity AS top_parent_group, entity_brands AS parent_group_brand_count
    FROM wpick WHERE kind = 'GROUP'
),

gp AS (
    SELECT
        brand, SUM(gap_sites) AS gap_sites, SUM(gap_value_illustrative_eur) AS gap_value_eur,
        COUNT_IF(external_sites IS NOT NULL) AS ext_cells,
        COUNT_IF(external_reliability = 'LOW_SOURCE_REVIEW') AS low_source_cells,
        COUNT_IF(external_reliability = 'CONFLICTED') AS conflicted_cells,
        COALESCE(SUM(confidence_score * gap_value_illustrative_eur)
                   / NULLIF(SUM(IFF(confidence_score IS NOT NULL, gap_value_illustrative_eur, NULL)), 0),
                 AVG(confidence_score)) AS evidence_conf,
        COUNT_IF(operating_model <> 'UNKNOWN')   AS om_known,
        COUNT_IF(operating_model = 'OWNED')      AS om_owned,
        COUNT_IF(operating_model = 'FRANCHISED') AS om_franchised,
        COUNT_IF(operating_model = 'MIXED')      AS om_mixed
    FROM {{ ref('mart_gap_cell') }} GROUP BY brand
),

fb AS (
    SELECT UPPER(TRIM(brand)) AS brand, UPPER(TRIM(verdict)) AS verdict, note, created_at
    FROM {{ ref('v_ae_feedback_latest') }}
    WHERE NULLIF(TRIM(country), '') IS NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(brand)) ORDER BY created_at DESC, feedback_id DESC) = 1
),

nb AS (
    SELECT
        w.brand, w.vertical, w.enterprise_flag, w.ae_owner, cov.coverage_state,
        w.served_stores, w.served_countries, w.rev_ttm_eur, w.rev_per_store_eur,
        gp.gap_sites, ROUND(gp.gap_value_eur) AS gap_value_illustrative_eur, gp.low_source_cells,
        sc.reliability_score, sc.reliability_tier,
        COALESCE(gp.gap_value_eur, w.rev_ttm_eur) AS priority_value,
        t.top_cross_brand_operator, t.operator_brand_count,
        gp.ext_cells, gp.conflicted_cells, gp.evidence_conf,
        CASE WHEN COALESCE(gp.om_known, 0) = 0 THEN 'UNKNOWN'
             WHEN gp.om_mixed > 0 OR (gp.om_owned > 0 AND gp.om_franchised > 0) THEN 'MIXED'
             WHEN gp.om_franchised > 0 THEN 'FRANCHISED'
             ELSE 'OWNED' END AS operating_model,
        COALESCE(gp.om_known, 0) AS operating_model_known_cells,
        pg.top_parent_group, pg.parent_group_brand_count,
        CASE WHEN pg.top_parent_group IS NOT NULL
                  AND (t.top_cross_brand_operator IS NULL OR pg.parent_group_brand_count > t.operator_brand_count)
               THEN pg.top_parent_group || ' group (spans ' || pg.parent_group_brand_count || ' of our brands)'
             WHEN t.top_cross_brand_operator IS NOT NULL
               THEN t.top_cross_brand_operator || ' (runs ' || t.operator_brand_count || ' of our brands)'
        END AS warm_intro,
        fb.verdict AS feedback_verdict, fb.note AS feedback_note, fb.created_at AS feedback_at,
        CASE fb.verdict WHEN 'BAD' THEN 0.5 WHEN 'LOST' THEN 0.3 WHEN 'GOOD' THEN 1.1
                        WHEN 'PURSUING' THEN 1.2 WHEN 'WON' THEN 1.2 ELSE 1.0 END AS feedback_multiplier
    FROM {{ ref('mart_brand_sow') }} w
    JOIN {{ ref('mart_brand_score') }} sc ON sc.brand = w.brand
    JOIN {{ ref('mart_commercial_coverage') }} cov ON cov.brand = w.brand
    LEFT JOIN topop t  ON t.brand  = w.brand
    LEFT JOIN toppg pg ON pg.brand = w.brand
    LEFT JOIN gp       ON gp.brand = w.brand
    LEFT JOIN fb       ON fb.brand = w.brand
)

SELECT
    brand, vertical, enterprise_flag, ae_owner, coverage_state,
    served_stores, served_countries, rev_ttm_eur, rev_per_store_eur,
    gap_sites, gap_value_illustrative_eur, low_source_cells,
    reliability_score, reliability_tier,
    priority_value,
    RANK() OVER (ORDER BY priority_value DESC NULLS LAST) AS priority_rank,
    top_cross_brand_operator, operator_brand_count,
    CASE
        WHEN ae_owner IS NULL
            THEN 'Assign an AE owner (ownership gap), then pursue the gap'
        WHEN operating_model = 'OWNED' AND gap_sites IS NOT NULL
            THEN 'Direct-to-brand: pursue ~' || gap_sites || ' unserved company-owned sites with brand HQ'
        WHEN gap_sites IS NOT NULL AND warm_intro IS NOT NULL
            THEN CASE operating_model WHEN 'FRANCHISED' THEN 'Operator play: '
                                      WHEN 'MIXED' THEN 'Direct + operator play: ' ELSE '' END
                 || 'Pursue ~' || gap_sites || ' unserved sites; warm intro via ' || warm_intro
        WHEN gap_sites IS NOT NULL
            THEN CASE operating_model WHEN 'FRANCHISED' THEN 'Operator play: '
                                      WHEN 'MIXED' THEN 'Direct + operator play: ' ELSE '' END
                 || 'Pursue ~' || gap_sites || ' unserved sites (external-grounded)'
        WHEN warm_intro IS NOT NULL
            THEN 'Warm intro via ' || warm_intro || '; external gap pending'
        ELSE 'Review for expansion; external gap pending (Phase 2)'
    END AS recommended_action,
    IFF(ext_cells > 0, 'EXTERNAL_GROUNDED', 'PROVISIONAL_PENDING_EXTERNAL') AS nba_state,
    conflicted_cells,
    ROUND(evidence_conf, 3)::FLOAT AS evidence_confidence_score,
    CASE WHEN evidence_conf IS NULL THEN NULL
         WHEN evidence_conf >= 0.75 THEN 'HIGH'
         WHEN evidence_conf >= 0.5  THEN 'MEDIUM'
         ELSE 'LOW' END AS evidence_confidence_band,
    operating_model, operating_model_known_cells,
    CASE operating_model WHEN 'OWNED' THEN 'DIRECT_TO_BRAND' WHEN 'FRANCHISED' THEN 'OPERATOR_PLAY'
                         WHEN 'MIXED' THEN 'DIRECT_AND_OPERATOR' ELSE 'UNKNOWN' END AS play_type,
    top_parent_group, parent_group_brand_count,
    feedback_verdict, feedback_note, feedback_at, feedback_multiplier,
    priority_value * feedback_multiplier AS feedback_adjusted_priority,
    RANK() OVER (ORDER BY priority_value * feedback_multiplier DESC NULLS LAST) AS feedback_rank,
    min_sites AS warm_intro_min_sites
FROM nb CROSS JOIN wcfg
