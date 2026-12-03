{{ config(alias="INT_EXTERNAL_FOOTPRINT") }}

-- One reconciled external site count per brand x country, turned from raw,
-- citation-gated evidence into a single published value with an auditable
-- reliability grade. Only COUNTRY-grain TOTAL counts for in-scope brands/
-- countries qualify; global totals and flow numbers (openings/pipeline) are
-- excluded by construction.
--
-- Published value = highest-authority source, then corroboration (prefer the
-- value multiple independent families agree on over a lone outlier), then
-- recency, confidence, lower count, URL (fully deterministic). A plausibility
-- guard quarantines implausible candidates so a mis-parse can never be
-- published. "Independent source" = distinct registrable domain of a non-LOW
-- citation; brand-owned domains collapse to one family.
--
-- external_reliability (strict):
--   LOW_SOURCE_REVIEW  best source is a scraper / social / blog
--   CORROBORATED       >= 2 independent sources agree with the published value
--   CONFLICTED         >= 2 independent sources but fewer than 2 agree (value kept)
--   HIGH_AUTHORITY     official / filing source; no independent agreement needed
--   SINGLE_SOURCE      otherwise
-- confidence_score is heuristic and uncalibrated (see the eval lane); it is
-- never a probability. external-vs-served is deliberately NOT an input.

WITH cfg AS (
    SELECT
        {{ fp_udf('FP_AGREE_TOL') }}()     AS agree_tol,
        {{ fp_udf('FP_AGREE_ABS_TOL') }}() AS agree_abs_tol,
        10000 AS ext_ceiling,   -- max credible sites for ONE brand in ONE Western-European country
        10    AS outlier_ratio  -- reject a lone value > N x the brand's cross-market median (uncorroborated)
),

abst AS (
    SELECT
        run_id, job_id,
        BOOLOR_AGG(CONTAINS(COALESCE(dq_flags, ''), 'ABSTAINED_FOOTPRINT_COUNT')) AS abstained
    FROM {{ source('blackboard', 'landing_serp_raw') }}
    GROUP BY run_id, job_id
),

cand AS (
    SELECT
        e.brand, UPPER(TRIM(e.geo_name)) AS country, e.value_number AS ext,
        e.confidence, e.as_of_year, e.source_url, e.job_id,
        SPLIT_PART(e.job_id, '::', 2) AS seeded_country,
        {{ fp_udf('FP_SOURCE_TIER') }}(e.source_url, e.brand) AS src_tier,
        SPLIT_PART(e.job_id, '::', 4) AS engine,
        REGEXP_SUBSTR(LOWER(e.source_url), '^https?://(www\\.)?([^/:?#]+)', 1, 1, 'e', 2) AS host,
        COALESCE(a.abstained, FALSE) AS abstained
    FROM {{ source('blackboard', 'fact_external_evidence') }} e
    LEFT JOIN abst a ON a.run_id = e.run_id AND a.job_id = e.job_id
    WHERE e.fact_type = 'FOOTPRINT_COUNT' AND e.geo_grain = 'COUNTRY'
      AND e.count_basis = 'TOTAL' AND e.value_number IS NOT NULL
),

inscope AS (
    SELECT
        c.*, cfg.agree_tol, cfg.agree_abs_tol,
        CASE c.src_tier WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END AS tier_rank,
        TRY_TO_NUMBER(c.as_of_year) AS yr,
        COALESCE(REGEXP_SUBSTR(c.host, '[^.]+\\.(co|com|org|net|gov|gob|ac|edu)\\.[a-z]{2}$'),
                 REGEXP_SUBSTR(c.host, '[^.]+\\.[^.]+$'), c.host) AS reg_domain
    FROM cand c
    JOIN {{ ref('dim_country') }} d ON d.country = c.country
    JOIN {{ ref('dim_brand') }}   b ON b.brand   = c.brand
    CROSS JOIN cfg
),

famcand AS (   -- resolve each citation to a source family (brand-owned domains collapse to one)
    SELECT
        i.*,
        CASE
            WHEN i.reg_domain IS NULL
                OR REGEXP_LIKE(i.reg_domain, '(google|goo|bing|yahoo|duckduckgo|gstatic|googleusercontent)\\..*') THEN NULL
            WHEN LENGTH(REGEXP_REPLACE(LOWER(i.brand), '[^a-z]', '')) >= 5
                AND CONTAINS(REGEXP_REPLACE(i.reg_domain, '[^a-z]', ''), LEFT(REGEXP_REPLACE(LOWER(i.brand), '[^a-z]', ''), 7))
                THEN 'BRAND_OWNED'
            ELSE i.reg_domain
        END AS source_family
    FROM inscope i
),

guard AS (   -- group/global-leak guard: a cross-country mention is kept only if >= 2 hosts corroborate it
    SELECT
        fc.*,
        BOOLOR_AGG(fc.country = fc.seeded_country) OVER (PARTITION BY fc.brand, fc.country) AS cell_has_same_country,
        COUNT(DISTINCT fc.host)                    OVER (PARTITION BY fc.brand, fc.country) AS cell_hosts
    FROM famcand fc
),

kept AS (
    SELECT * FROM guard WHERE cell_has_same_country OR cell_hosts >= 2
),

agr AS (   -- corroboration weight of each candidate value = # distinct independent families within tolerance
    SELECT
        a.brand, a.country, a.ext,
        COUNT(DISTINCT b.source_family) AS agree_families
    FROM kept a
    JOIN kept b ON b.brand = a.brand AND b.country = a.country
        AND b.source_family IS NOT NULL AND b.src_tier <> 'LOW'
        AND ABS(a.ext - b.ext) <= GREATEST(a.agree_abs_tol, a.agree_tol * GREATEST(a.ext, b.ext))
    GROUP BY a.brand, a.country, a.ext
),

brandmed AS (   -- robust brand baseline: median external across the brand's markets, mega-parses excluded
    SELECT k.brand, MEDIAN(k.ext) AS brand_med_ext
    FROM kept k CROSS JOIN cfg c
    WHERE k.ext <= c.ext_ceiling
    GROUP BY k.brand
),

kept2 AS (   -- plausibility guard: quarantine implausible candidates so a mis-parse can never be published
    SELECT k.*
    FROM kept k
    CROSS JOIN cfg c
    LEFT JOIN agr ag      ON ag.brand = k.brand AND ag.country = k.country AND ag.ext = k.ext
    LEFT JOIN brandmed bm ON bm.brand = k.brand
    WHERE NOT (
        k.ext > c.ext_ceiling
        OR (bm.brand_med_ext IS NOT NULL
            AND k.ext > c.outlier_ratio * bm.brand_med_ext
            AND COALESCE(ag.agree_families, 0) < 2)
    )
),

ranked AS (   -- published winner: authority, corroboration, recency, confidence, lower count, url
    SELECT
        k.*, COALESCE(ag.agree_families, 0) AS agree_families,
        ROW_NUMBER() OVER (PARTITION BY k.brand, k.country
            ORDER BY k.tier_rank DESC, COALESCE(ag.agree_families, 0) DESC,
                     k.yr DESC NULLS LAST, k.confidence DESC NULLS LAST,
                     k.ext, k.source_url) AS rn,
        COUNT(DISTINCT k.source_url) OVER (PARTITION BY k.brand, k.country) AS n_sources,
        MIN(k.ext)    OVER (PARTITION BY k.brand, k.country) AS ext_low,
        MAX(k.ext)    OVER (PARTITION BY k.brand, k.country) AS ext_high,
        MEDIAN(k.ext) OVER (PARTITION BY k.brand, k.country) AS ext_median
    FROM kept2 k
    LEFT JOIN agr ag ON ag.brand = k.brand AND ag.country = k.country AND ag.ext = k.ext
),

fam AS (
    -- one representative (best-ranked fact) per source family, vs the published value
    SELECT
        brand, country, source_family, src_tier, ext, engine, job_id, agree_tol, agree_abs_tol,
        MAX(IFF(rn = 1, ext, NULL)) OVER (PARTITION BY brand, country) AS win_ext,
        ROW_NUMBER() OVER (PARTITION BY brand, country, source_family ORDER BY rn) AS frn
    FROM ranked
),

corrob AS (
    SELECT
        brand, country,
        COUNT(*)                                  AS n_independent_sources,
        COUNT_IF(agrees)                          AS n_agreeing_sources,
        COUNT(DISTINCT IFF(agrees, engine, NULL)) AS agree_engines,
        COUNT(DISTINCT IFF(agrees, job_id, NULL)) AS agree_searches
    FROM (
        SELECT
            f.*,
            ABS(f.ext - f.win_ext) <= GREATEST(f.agree_abs_tol, f.agree_tol * GREATEST(f.ext, f.win_ext)) AS agrees
        FROM fam f
        WHERE f.frn = 1 AND f.source_family IS NOT NULL AND f.src_tier <> 'LOW'
    )
    GROUP BY brand, country
),

tiered AS (
    SELECT
        r.*,
        COALESCE(c.n_independent_sources, 0) AS n_indep,
        COALESCE(c.n_agreeing_sources, 0)    AS n_agree,
        CASE
            WHEN r.src_tier = 'LOW'                        THEN 'LOW_SOURCE_REVIEW'
            WHEN COALESCE(c.n_agreeing_sources, 0) >= 2    THEN 'CORROBORATED'
            WHEN COALESCE(c.n_independent_sources, 0) >= 2 THEN 'CONFLICTED'
            WHEN r.src_tier = 'HIGH'                       THEN 'HIGH_AUTHORITY'
            ELSE 'SINGLE_SOURCE'
        END AS strict_tier,
        CASE
            WHEN COALESCE(c.n_agreeing_sources, 0) < 2 THEN NULL
            WHEN c.agree_engines  >= 2 THEN 'CROSS_ENGINE'
            WHEN c.agree_searches >= 2 THEN 'MULTI_SEARCH'
            ELSE 'SINGLE_ANSWER'
        END AS corroboration_scope
    FROM ranked r
    LEFT JOIN corrob c ON c.brand = r.brand AND c.country = r.country
    WHERE r.rn = 1
),

scored AS (
    SELECT
        t.*,
        ROUND((0.55 * CASE t.src_tier WHEN 'HIGH' THEN 1.0 WHEN 'MEDIUM' THEN 0.6 ELSE 0.2 END
             + 0.45 * CASE t.strict_tier
                        WHEN 'CORROBORATED' THEN IFF(t.corroboration_scope = 'SINGLE_ANSWER', 0.85, 1.0)
                        WHEN 'CONFLICTED'   THEN 0.2
                        ELSE 0.5 END)
              * IFF(t.abstained, 0.75, 1.0), 3)::FLOAT AS conf
    FROM tiered t
)

SELECT
    brand, country,
    ext        AS external_sites,
    ext_low    AS external_sites_low,
    ext_high   AS external_sites_high,
    ext_median AS external_sites_median,
    n_sources, source_url, as_of_year,
    src_tier    AS source_tier,
    strict_tier AS external_reliability,
    CASE
        WHEN src_tier = 'LOW'  THEN 'LOW_SOURCE_REVIEW'
        WHEN n_sources >= 2    THEN 'CORROBORATED'
        WHEN src_tier = 'HIGH' THEN 'HIGH_AUTHORITY'
        ELSE 'SINGLE_SOURCE'
    END AS legacy_tier,
    n_indep AS n_independent_sources,
    n_agree AS n_agreeing_sources,
    corroboration_scope,
    abstained AS abstain_flag,
    conf      AS confidence_score,
    CASE WHEN conf >= 0.75 THEN 'HIGH' WHEN conf >= 0.5 THEN 'MEDIUM' ELSE 'LOW' END AS confidence_band,
    'heuristic, uncalibrated: authority ' || src_tier || ' | evidence ' || strict_tier
        || IFF(abstained, ' | n8n abstain flag', '') AS confidence_basis,
    agree_tol, agree_abs_tol
FROM scored
