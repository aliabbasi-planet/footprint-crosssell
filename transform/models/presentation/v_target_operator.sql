{{ config(alias="V_TARGET_OPERATOR") }}

-- Who to reach out to per brand, with a dossier and a plain-English rationale.
-- The warm-intro pick defers to the SAME entity the next-best-action already
-- chose, so the "who to contact" block and the NBA line never disagree (and it
-- inherits the NBA's guards: no payment/admin umbrellas, no self/family intros,
-- 2+ brands and 3+ sites). The direct pick is the brand's dominant external
-- operator with a deterministic tie-break; for company-owned estates it shows the
-- controlling parent rather than an arbitrary country subsidiary.

WITH nba AS (
    SELECT
        brand,
        CASE WHEN top_parent_group IS NOT NULL
                  AND (top_cross_brand_operator IS NULL OR parent_group_brand_count > operator_brand_count)
             THEN top_parent_group
             WHEN top_cross_brand_operator IS NOT NULL THEN top_cross_brand_operator END AS warm_entity,
        CASE WHEN top_parent_group IS NOT NULL
                  AND (top_cross_brand_operator IS NULL OR parent_group_brand_count > operator_brand_count)
             THEN 'GROUP'
             WHEN top_cross_brand_operator IS NOT NULL THEN 'OPERATOR' END AS warm_kind,
        CASE WHEN top_parent_group IS NOT NULL
                  AND (top_cross_brand_operator IS NULL OR parent_group_brand_count > operator_brand_count)
             THEN parent_group_brand_count
             WHEN top_cross_brand_operator IS NOT NULL THEN operator_brand_count END AS warm_count
    FROM {{ ref('mart_next_best_action') }}
),

op_dossier AS (
    SELECT
        UPPER(TRIM(operator)) AS k, 'OPERATOR' AS kind,
        ARRAY_TO_STRING(brands, ', ') AS brands_list, total_sites,
        countries_served, ARRAY_TO_STRING(countries, ', ') AS countries_list
    FROM {{ ref('mart_operator_opportunities') }}
),

grp_dossier AS (
    SELECT
        UPPER(COALESCE(r.parent_group, UPPER(TRIM(m.operator)))) AS k, 'GROUP' AS kind,
        LISTAGG(DISTINCT m.brand, ', ') WITHIN GROUP (ORDER BY m.brand) AS brands_list,
        SUM(m.sites) AS total_sites,
        COUNT(DISTINCT m.country) AS countries_served,
        LISTAGG(DISTINCT m.country, ', ') WITHIN GROUP (ORDER BY m.country) AS countries_list
    FROM {{ ref('operator_map') }} m
    LEFT JOIN {{ ref('dim_operator_resolution') }} r ON r.operator_raw = m.operator
    WHERE NOT COALESCE(r.non_operator, FALSE)
    GROUP BY 1
),

dossier AS (SELECT * FROM op_dossier UNION ALL SELECT * FROM grp_dossier),

warm AS (
    SELECT
        n.brand, n.warm_entity AS warm_operator, n.warm_count AS warm_brand_count,
        d.brands_list AS warm_brands, d.total_sites AS warm_sites,
        d.countries_served AS warm_country_count, d.countries_list AS warm_countries
    FROM nba n
    LEFT JOIN dossier d ON d.kind = n.warm_kind AND d.k = UPPER(TRIM(n.warm_entity))
    WHERE n.warm_entity IS NOT NULL
),

direct_base AS (
    SELECT
        brand, external_operator, external_parent, relationship_type,
        external_claimed_sites, validation_state, source_url,
        COUNT(*) OVER (PARTITION BY brand, external_operator) AS op_market_count
    FROM {{ ref('mart_operator_intel') }}
    WHERE external_operator IS NOT NULL
),

direct1 AS (
    SELECT
        brand,
        CASE WHEN UPPER(relationship_type) = 'COMPANY_OWNED' AND external_parent IS NOT NULL
             THEN external_parent ELSE external_operator END AS direct_operator,
        external_parent, relationship_type, external_claimed_sites, validation_state, source_url
    FROM direct_base
    QUALIFY ROW_NUMBER() OVER (PARTITION BY brand ORDER BY
              IFF(validation_state IN ('GOLD', 'CORROBORATED_CLEAN'), 0, 1),
              external_claimed_sites DESC NULLS LAST,
              op_market_count DESC,
              IFF(external_parent IS NOT NULL, 0, 1),
              external_operator) = 1
)

SELECT
    COALESCE(w.brand, d.brand) AS brand,
    w.warm_operator, w.warm_brand_count, w.warm_brands, w.warm_sites,
    w.warm_country_count, w.warm_countries,
    d.direct_operator, d.external_parent AS direct_parent, d.relationship_type AS direct_relationship,
    d.external_claimed_sites AS direct_sites, d.validation_state AS direct_validation,
    d.source_url AS direct_source_url,
    COALESCE(w.warm_operator, d.direct_operator)             AS recommended_operator,
    IFF(w.warm_operator IS NOT NULL, 'WARM_INTRO', 'DIRECT') AS outreach_type,
    CASE WHEN w.warm_operator IS NOT NULL
         THEN 'Planet already serves ' || w.warm_operator || ' (runs ' || w.warm_brand_count
              || ' of our brands'
              || IFF(w.warm_sites IS NOT NULL, '; ' || w.warm_sites || ' sites', '')
              || IFF(w.warm_country_count IS NOT NULL,
                     ' across ' || w.warm_country_count || IFF(w.warm_country_count = 1, ' market', ' markets'), '')
              || ') — they also run this brand, so lead with that relationship for a warm intro.'
         ELSE d.direct_operator
              || IFF(d.external_parent IS NOT NULL AND d.external_parent <> d.direct_operator,
                     ' (part of ' || d.external_parent || ')', '')
              || ' runs this brand as ' || LOWER(REPLACE(COALESCE(d.relationship_type, 'operator'), '_', ' '))
              || IFF(d.external_claimed_sites IS NOT NULL, ' (~' || d.external_claimed_sites || ' sites)', '')
              || '; evidence ' || COALESCE(d.validation_state, 'unverified') || '. Approach directly.'
    END AS operator_rationale
FROM warm w
FULL OUTER JOIN direct1 d ON d.brand = w.brand
