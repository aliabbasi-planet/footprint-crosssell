{{ config(alias="V_TARGET_PLAYBOOK") }}

-- Per-brand playbook: a transparent ideal-customer-profile score (0-100) built
-- from six exposed 0-1 components, the eligible Planet products for the brand's
-- vertical, a deterministic commercial approach derived from the dominant
-- operator relationship, and the recommended operator to contact (from
-- V_TARGET_OPERATOR). The ICP weights sum to 1.00 and live in one place so the
-- score is fully explainable.

WITH rel AS (
    SELECT
        brand,
        MODE(relationship_type)                                          AS dom_rel,
        SUM(IFF(external_operator IS NOT NULL, 1, 0))                     AS op_with_ext,
        SUM(IFF(validation_state IN ('GOLD', 'CORROBORATED_CLEAN'), 1, 0)) AS op_trusted
    FROM {{ ref('mart_operator_intel') }}
    GROUP BY brand
),

prod AS (
    SELECT
        vertical,
        LISTAGG(product, ' · ') WITHIN GROUP (ORDER BY fit_rank, product)               AS eligible_products,
        LISTAGG(IFF(fit_rank = 1, product, NULL), ' · ') WITHIN GROUP (ORDER BY product) AS primary_products,
        COUNT(*)                                                                        AS product_count
    FROM {{ ref('dim_product_eligibility') }}
    GROUP BY vertical
),

base AS (
    SELECT
        s.brand, s.vertical, s.enterprise_flag, s.ae_owner,
        s.served_stores, s.served_countries, s.rev_ttm_eur,
        s.penetration_pct,
        s.gap_value_illustrative_eur AS gap_eur,
        n.priority_rank, n.recommended_action,
        n.top_cross_brand_operator, n.operator_brand_count,
        n.top_parent_group, n.parent_group_brand_count,
        r.dom_rel, COALESCE(r.op_with_ext, 0) AS op_with_ext, COALESCE(r.op_trusted, 0) AS op_trusted,
        LN(1 + GREATEST(COALESCE(s.gap_value_illustrative_eur, 0), 0)) AS lg
    FROM {{ ref('mart_brand_sow') }} s
    LEFT JOIN {{ ref('mart_next_best_action') }} n ON n.brand = s.brand
    LEFT JOIN rel r ON r.brand = s.brand
),

comp AS (
    SELECT
        base.*,
        CASE vertical WHEN 'Hotels' THEN 1.0 WHEN 'Luxury / Retail' THEN 1.0
                      WHEN 'F&B / QSR' THEN 0.7 WHEN 'Travel / Mobility' THEN 0.6 ELSE 0.5 END AS c_vertical_fit,
        COALESCE((lg - MIN(lg) OVER ()) / NULLIF(MAX(lg) OVER () - MIN(lg) OVER (), 0), 0)     AS c_gap_value,
        GREATEST(0, LEAST(1, 1 - COALESCE(penetration_pct, 0) / 100.0))                        AS c_whitespace,
        LEAST(1.0, GREATEST(COALESCE(operator_brand_count, 0), COALESCE(parent_group_brand_count, 0)) / 3.0) AS c_warm_intro,
        COALESCE(op_trusted / NULLIF(op_with_ext, 0), 0)                                       AS c_evidence,
        CASE enterprise_flag WHEN 'Y' THEN 1.0 WHEN 'N' THEN 0.3 ELSE 0.5 END                  AS c_enterprise
    FROM base
)

SELECT
    comp.brand, comp.vertical, comp.enterprise_flag, comp.ae_owner,
    comp.served_stores, comp.served_countries, comp.rev_ttm_eur, comp.gap_eur AS gap_value_eur,
    comp.penetration_pct, comp.priority_rank, comp.recommended_action,
    comp.dom_rel AS dominant_relationship, comp.op_with_ext, comp.op_trusted,
    comp.top_cross_brand_operator, comp.operator_brand_count,
    comp.top_parent_group, comp.parent_group_brand_count,
    ROUND(comp.c_vertical_fit, 3) AS c_vertical_fit,
    ROUND(comp.c_gap_value, 3)    AS c_gap_value,
    ROUND(comp.c_whitespace, 3)   AS c_whitespace,
    ROUND(comp.c_warm_intro, 3)   AS c_warm_intro,
    ROUND(comp.c_evidence, 3)     AS c_evidence,
    ROUND(comp.c_enterprise, 3)   AS c_enterprise,
    ROUND(100 * (0.25 * comp.c_vertical_fit + 0.25 * comp.c_gap_value + 0.15 * comp.c_whitespace
               + 0.15 * comp.c_warm_intro + 0.10 * comp.c_evidence + 0.10 * comp.c_enterprise), 0) AS icp_score,
    CASE WHEN ROUND(100 * (0.25 * comp.c_vertical_fit + 0.25 * comp.c_gap_value + 0.15 * comp.c_whitespace
                         + 0.15 * comp.c_warm_intro + 0.10 * comp.c_evidence + 0.10 * comp.c_enterprise), 0) >= 70 THEN 'A — Prime'
         WHEN ROUND(100 * (0.25 * comp.c_vertical_fit + 0.25 * comp.c_gap_value + 0.15 * comp.c_whitespace
                         + 0.15 * comp.c_warm_intro + 0.10 * comp.c_evidence + 0.10 * comp.c_enterprise), 0) >= 50 THEN 'B — Strong'
         WHEN ROUND(100 * (0.25 * comp.c_vertical_fit + 0.25 * comp.c_gap_value + 0.15 * comp.c_whitespace
                         + 0.15 * comp.c_warm_intro + 0.10 * comp.c_evidence + 0.10 * comp.c_enterprise), 0) >= 30 THEN 'C — Developing'
         ELSE 'D — Watch' END AS icp_band,
    prod.eligible_products,
    prod.primary_products,
    (CASE WHEN comp.dom_rel IS NOT NULL AND comp.op_with_ext > 0 AND comp.op_trusted = 0
          THEN 'Evidence needs review — confirm the operator before committing. ' ELSE '' END
     ||
     CASE comp.dom_rel
       WHEN 'COMPANY_OWNED'     THEN 'Company-owned estate — approach ' || INITCAP(comp.brand) || ' HQ directly for a group-wide rollout (single enterprise decision-maker).'
       WHEN 'MASTER_FRANCHISEE' THEN 'Master-franchised — engage the master franchisee; one national contract can cover the whole network.'
       WHEN 'FRANCHISED'        THEN 'Franchised network — multi-threaded: target the largest franchise operators in-market.'
       WHEN 'SUB_FRANCHISEE'    THEN 'Sub-franchised — target the sub-franchise operators in-market.'
       WHEN 'LICENSEE'          THEN 'Licensed operation — approach the regional licensee.'
       WHEN 'JOINT_VENTURE'     THEN 'Joint-venture operation — engage the JV entity and align both parent interests.'
       ELSE 'No external operator identified yet — validate the operator (research / CRM) before outreach.'
     END
     ||
     CASE WHEN COALESCE(comp.parent_group_brand_count, 0) >= 2
          THEN ' Warm intro: ' || comp.top_parent_group || ' already runs ' || comp.parent_group_brand_count || ' Planet brands — lead with that relationship.'
          WHEN COALESCE(comp.operator_brand_count, 0) >= 2
          THEN ' Warm intro: ' || comp.top_cross_brand_operator || ' already runs ' || comp.operator_brand_count || ' Planet brands — lead with that relationship.'
          ELSE '' END
    ) AS commercial_approach,
    CASE WHEN COALESCE(comp.parent_group_brand_count, 0) >= 2
         THEN comp.top_parent_group || ' (runs ' || comp.parent_group_brand_count || ' Planet brands)'
         WHEN COALESCE(comp.operator_brand_count, 0) >= 2
         THEN comp.top_cross_brand_operator || ' (runs ' || comp.operator_brand_count || ' Planet brands)'
         ELSE 'No cross-brand operator — direct outreach' END AS warm_intro_path,
    top.recommended_operator,
    top.outreach_type,
    top.operator_rationale,
    top.warm_operator,
    top.warm_brands,
    top.warm_brand_count,
    top.warm_sites,
    top.warm_country_count,
    top.warm_countries,
    top.direct_operator,
    top.direct_parent,
    top.direct_relationship,
    top.direct_sites,
    top.direct_validation,
    top.direct_source_url
FROM comp
LEFT JOIN prod ON prod.vertical = comp.vertical
LEFT JOIN {{ ref('v_target_operator') }} top ON top.brand = comp.brand
