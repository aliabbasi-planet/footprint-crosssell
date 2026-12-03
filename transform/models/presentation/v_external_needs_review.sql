{{ config(alias="V_EXTERNAL_NEEDS_REVIEW") }}

-- Honest data-quality surface + prioritised re-research worklist, fed to n8n
-- straight from Snowflake so re-runs target the cells that matter first. One row
-- per brand x country, ordered by PRIORITY_RANK (1 = do first). GAP_EUR is the
-- illustrative value at stake (0 = hygiene only -- re-running changes no number).
--
-- Categories, highest priority first:
--   THIN_EVIDENCE_MATERIAL  a figure IS published and drives real gap value but
--                           rests on thin evidence. WHY_THIN sets the sub-order:
--                             A_CONFLICTED     sources disagree    -> break the tie
--                             B_LOW_CONF       low confidence band -> firm up
--                             C_MEDIUM_SINGLE  1 non-authoritative  -> add a source
--                             D_HIGH_SINGLE    1 authoritative      -> add a confirm
--   QUARANTINED_*           raw facts existed but the plausibility guard published
--                           none (likely mis-parse). flagged_value = largest raw.
--   LARGE_UNVERIFIED        external-only figure far above any legit single-country
--                           chain; we serve zero -> verify before trusting.
--   UNDERCOUNT_SUSPECT      we already serve more than the external estimate ->
--                           external likely low; cell saturated, GAP_EUR = 0.

WITH raw AS (
    SELECT
        e.brand, UPPER(TRIM(e.geo_name)) AS country,
        MAX(e.value_number) AS max_raw_value,
        COUNT(*)            AS n_raw_facts
    FROM {{ source('blackboard', 'fact_external_evidence') }} e
    JOIN {{ ref('dim_brand') }}   b ON b.brand   = e.brand
    JOIN {{ ref('dim_country') }} d ON d.country = UPPER(TRIM(e.geo_name))
    WHERE e.fact_type = 'FOOTPRINT_COUNT' AND e.geo_grain = 'COUNTRY'
      AND e.count_basis = 'TOTAL' AND e.value_number IS NOT NULL
    GROUP BY e.brand, UPPER(TRIM(e.geo_name))
),

topsrc AS (
    SELECT brand, country, source_url FROM (
        SELECT
            e.brand, UPPER(TRIM(e.geo_name)) AS country, e.source_url,
            ROW_NUMBER() OVER (PARTITION BY e.brand, UPPER(TRIM(e.geo_name))
                ORDER BY e.value_number DESC NULLS LAST, e.source_url) AS rn
        FROM {{ source('blackboard', 'fact_external_evidence') }} e
        WHERE e.fact_type = 'FOOTPRINT_COUNT' AND e.geo_grain = 'COUNTRY'
          AND e.count_basis = 'TOTAL' AND e.value_number IS NOT NULL
    ) WHERE rn = 1
),

flagged AS (
    -- Material: real gap value resting on thin evidence (the worklist that moves the number).
    SELECT
        g.brand, g.vertical, g.country,
        'THIN_EVIDENCE_MATERIAL' AS review_reason,
        CASE WHEN g.external_reliability = 'CONFLICTED'                                     THEN 'A_CONFLICTED'
             WHEN g.confidence_band = 'LOW'                                                 THEN 'B_LOW_CONF'
             WHEN g.confidence_band = 'MEDIUM' AND COALESCE(g.n_independent_sources, 0) <= 1 THEN 'C_MEDIUM_SINGLE'
             WHEN g.confidence_band = 'HIGH'   AND COALESCE(g.n_independent_sources, 0) <= 1 THEN 'D_HIGH_SINGLE'
             ELSE 'E_OTHER' END AS why_thin,
        ROUND(g.gap_value_illustrative_eur) AS gap_eur,
        g.external_sites AS flagged_value,
        g.served_stores,
        g.external_sites,
        g.confidence_band,
        g.external_reliability,
        g.n_independent_sources,
        CAST(NULL AS NUMBER) AS n_raw_facts,
        g.source_url AS top_source_url
    FROM {{ ref('mart_gap_cell') }} g
    WHERE g.gap_value_illustrative_eur > 0
      AND (g.external_reliability = 'CONFLICTED'
           OR COALESCE(g.n_independent_sources, 0) <= 1
           OR g.confidence_band = 'LOW')
    UNION ALL
    SELECT
        g.brand, g.vertical, g.country,
        CASE WHEN r.max_raw_value > 10000 THEN 'QUARANTINED_ABOVE_CEILING'
             ELSE 'QUARANTINED_UNRESOLVED' END AS review_reason,
        CAST(NULL AS TEXT)   AS why_thin,
        0                    AS gap_eur,
        r.max_raw_value      AS flagged_value,
        g.served_stores,
        CAST(NULL AS FLOAT)  AS external_sites,
        CAST(NULL AS TEXT)   AS confidence_band,
        CAST(NULL AS TEXT)   AS external_reliability,
        CAST(NULL AS NUMBER) AS n_independent_sources,
        r.n_raw_facts,
        t.source_url AS top_source_url
    FROM raw r
    JOIN {{ ref('mart_gap_cell') }} g ON g.brand = r.brand AND g.country = r.country
    LEFT JOIN topsrc t ON t.brand = r.brand AND t.country = r.country
    WHERE g.external_sites IS NULL
    UNION ALL
    SELECT
        g.brand, g.vertical, g.country,
        'UNDERCOUNT_SUSPECT' AS review_reason,
        CAST(NULL AS TEXT)   AS why_thin,
        0                    AS gap_eur,
        g.external_sites     AS flagged_value,
        g.served_stores,
        g.external_sites,
        CAST(NULL AS TEXT)   AS confidence_band,
        CAST(NULL AS TEXT)   AS external_reliability,
        CAST(NULL AS NUMBER) AS n_independent_sources,
        CAST(NULL AS NUMBER) AS n_raw_facts,
        g.source_url AS top_source_url
    FROM {{ ref('mart_gap_cell') }} g
    WHERE g.ext_vs_served_flag = 'UNDERCOUNT_SUSPECT'
    UNION ALL
    SELECT
        g.brand, g.vertical, g.country,
        'LARGE_UNVERIFIED'   AS review_reason,
        CAST(NULL AS TEXT)   AS why_thin,
        0                    AS gap_eur,
        g.external_sites     AS flagged_value,
        g.served_stores,
        g.external_sites,
        CAST(NULL AS TEXT)   AS confidence_band,
        CAST(NULL AS TEXT)   AS external_reliability,
        CAST(NULL AS NUMBER) AS n_independent_sources,
        CAST(NULL AS NUMBER) AS n_raw_facts,
        g.source_url AS top_source_url
    FROM {{ ref('mart_gap_cell') }} g
    WHERE g.external_sites >= 2500
      AND COALESCE(g.served_stores, 0) = 0
),

tiered AS (
    SELECT
        f.*,
        CASE f.why_thin
            WHEN 'A_CONFLICTED'    THEN 1
            WHEN 'B_LOW_CONF'      THEN 2
            WHEN 'C_MEDIUM_SINGLE' THEN 3
            WHEN 'D_HIGH_SINGLE'   THEN 4
            ELSE CASE f.review_reason
                    WHEN 'QUARANTINED_ABOVE_CEILING' THEN 5
                    WHEN 'LARGE_UNVERIFIED'          THEN 6
                    WHEN 'QUARANTINED_UNRESOLVED'    THEN 7
                    WHEN 'UNDERCOUNT_SUSPECT'        THEN 8
                    ELSE 9 END
        END AS tier_order
    FROM flagged f
),

deduped AS (   -- one row per cell: keep its highest-priority reason
    SELECT * FROM tiered
    QUALIFY ROW_NUMBER() OVER (PARTITION BY brand, country
                               ORDER BY tier_order, gap_eur DESC NULLS LAST) = 1
)

SELECT
    brand, vertical, country,
    review_reason, why_thin, gap_eur,
    flagged_value, served_stores, external_sites,
    confidence_band, external_reliability, n_independent_sources,
    n_raw_facts, top_source_url,
    ROW_NUMBER() OVER (ORDER BY tier_order, gap_eur DESC NULLS LAST, brand, country) AS priority_rank
FROM deduped
