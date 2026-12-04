{{ config(alias="MART_GAP_CELL") }}

-- Brand x country whitespace and depth: served vs reconciled external sites, the
-- resulting gap, penetration, coverage state, and an illustrative opportunity
-- value. Every grid cell is present; gap/penetration populate only where an
-- external fact exists and stay NULL (NO_EXTERNAL) otherwise, so the mart
-- degrades gracefully rather than inventing numbers.
--
-- gap_value is illustrative: unserved sites x revenue-per-store, using the
-- cell's own rev/store when we serve there, else the brand's median rev/store.
-- operating_model is taken from OPERATING_MODEL evidence where present (most
-- cells are UNKNOWN until the research lane fills them). ext_vs_served_flag
-- marks the honest case where we already serve more than the external count --
-- an undercount to review, never a negative gap.

WITH brpe AS (
    SELECT brand, MEDIAN(rev_per_store_eur) AS brand_rpe
    FROM {{ ref('int_internal_footprint') }}
    WHERE served_stores > 0 AND rev_per_store_eur > 0
    GROUP BY brand
),

opm AS (
    SELECT brand, country, operating_model, source_url AS operating_model_source_url
    FROM (
        SELECT
            o.brand, UPPER(TRIM(o.geo_name)) AS country, o.source_url,
            CASE
                WHEN o.value_text ILIKE '%mixed%' THEN 'MIXED'
                WHEN o.value_text ILIKE '%franchis%'
                    AND o.value_text ILIKE ANY ('%company%', '%corporate%', '%wholly%', '%directly%', '%self-operated%') THEN 'MIXED'
                WHEN o.value_text ILIKE ANY ('%franchis%', '%licens%') THEN 'FRANCHISED'
                WHEN o.value_text ILIKE ANY ('%company%', '%corporate%', '%wholly%', '%directly%', '%self-operated%', '%owned%') THEN 'OWNED'
                ELSE 'UNKNOWN'
            END AS operating_model,
            ROW_NUMBER() OVER (PARTITION BY o.brand, UPPER(TRIM(o.geo_name))
                ORDER BY (CASE {{ fp_udf('FP_SOURCE_TIER') }}(o.source_url, o.brand)
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END) DESC,
                         TRY_TO_NUMBER(o.as_of_year) DESC NULLS LAST, o.confidence DESC NULLS LAST,
                         o.source_url) AS rn
        FROM {{ source('blackboard', 'fact_external_evidence') }} o
        WHERE o.fact_type = 'OPERATING_MODEL' AND o.geo_grain = 'COUNTRY'
          AND NULLIF(TRIM(o.value_text), '') IS NOT NULL
    )
    WHERE rn = 1
)

SELECT
    g.brand, g.vertical, g.country,
    COALESCE(f.served_stores, 0)                AS served_stores,
    COALESCE(f.served_singlesource, 0)          AS served_singlesource,
    f.rev_per_store_eur,
    COALESCE(f.rev_per_store_eur, br.brand_rpe) AS rpe_used,
    e.external_sites, e.external_sites_low, e.external_sites_high,
    e.n_sources, e.source_url, e.as_of_year, e.external_reliability, e.source_tier,
    CASE WHEN e.external_sites IS NULL THEN NULL
         ELSE GREATEST(e.external_sites - COALESCE(f.served_stores, 0), 0) END AS gap_sites,
    CASE WHEN e.external_sites IS NULL OR e.external_sites = 0 THEN NULL
         ELSE LEAST(ROUND(100.0 * COALESCE(f.served_stores, 0) / e.external_sites, 1), 100.0) END AS penetration_pct,
    CASE WHEN e.external_sites IS NULL                                  THEN 'NO_EXTERNAL'
         WHEN e.external_sites = 0 AND COALESCE(f.served_stores, 0) = 0 THEN 'NO_EXTERNAL'
         WHEN e.external_sites = 0                                      THEN 'SATURATED'
         WHEN COALESCE(f.served_stores, 0) = 0                          THEN 'WHITESPACE'
         WHEN f.served_stores < e.external_sites                        THEN 'PARTIAL'
         ELSE 'SATURATED' END AS coverage_state,
    CASE WHEN e.external_sites IS NULL
            OR COALESCE(NULLIF(GREATEST(f.rev_per_store_eur, 0), 0), br.brand_rpe) IS NULL THEN NULL
         ELSE ROUND(GREATEST(e.external_sites - COALESCE(f.served_stores, 0), 0)
                    * COALESCE(NULLIF(GREATEST(f.rev_per_store_eur, 0), 0), br.brand_rpe)) END AS gap_value_illustrative_eur,
    CASE WHEN e.external_sites IS NOT NULL AND e.external_sites > 0
              AND COALESCE(f.served_stores, 0) > e.external_sites THEN 'UNDERCOUNT_SUSPECT'
         ELSE 'OK' END AS ext_vs_served_flag,
    -- Single-source (3C) gap recomputation: identical formulas, fed by served_singlesource
    -- (the commercial headline count) instead of served_stores. Provided side by side; note
    -- the grain mix (external SITES vs 3C UIDs) is inherited from that definition.
    CASE WHEN e.external_sites IS NULL THEN NULL
         ELSE GREATEST(e.external_sites - COALESCE(f.served_singlesource, 0), 0) END AS gap_sites_singlesource,
    CASE WHEN e.external_sites IS NULL OR e.external_sites = 0 THEN NULL
         ELSE LEAST(ROUND(100.0 * COALESCE(f.served_singlesource, 0) / e.external_sites, 1), 100.0) END AS penetration_pct_singlesource,
    CASE WHEN e.external_sites IS NULL                                        THEN 'NO_EXTERNAL'
         WHEN e.external_sites = 0 AND COALESCE(f.served_singlesource, 0) = 0 THEN 'NO_EXTERNAL'
         WHEN e.external_sites = 0                                            THEN 'SATURATED'
         WHEN COALESCE(f.served_singlesource, 0) = 0                          THEN 'WHITESPACE'
         WHEN f.served_singlesource < e.external_sites                        THEN 'PARTIAL'
         ELSE 'SATURATED' END AS coverage_state_singlesource,
    CASE WHEN e.external_sites IS NULL
            OR COALESCE(NULLIF(GREATEST(f.rev_per_store_eur, 0), 0), br.brand_rpe) IS NULL THEN NULL
         ELSE ROUND(GREATEST(e.external_sites - COALESCE(f.served_singlesource, 0), 0)
                    * COALESCE(NULLIF(GREATEST(f.rev_per_store_eur, 0), 0), br.brand_rpe)) END AS gap_value_illustrative_eur_singlesource,
    e.legacy_tier, e.n_independent_sources, e.n_agreeing_sources, e.corroboration_scope,
    e.abstain_flag, e.confidence_score, e.confidence_band, e.confidence_basis,
    e.agree_tol, e.agree_abs_tol,
    COALESCE(om.operating_model, 'UNKNOWN') AS operating_model,
    om.operating_model_source_url
FROM {{ ref('brand_country_grid') }} g
LEFT JOIN {{ ref('int_internal_footprint') }} f ON f.brand = g.brand AND f.country = g.country
LEFT JOIN {{ ref('int_external_footprint') }} e ON e.brand = g.brand AND e.country = g.country
LEFT JOIN brpe br ON br.brand = g.brand
LEFT JOIN opm om ON om.brand = g.brand AND om.country = g.country
