{{ config(alias="INT_OPERATOR_CANDIDATES") }}

-- The full ranked operator roster per brand x country -- one row per distinct
-- operator cluster found in a cell, ranked by the winner ordering below.
-- operator_rank = 1 is the operator we publish; higher ranks are the other
-- operators we found. A franchised market (say Marriott in Denmark) must surface
-- every franchisee we saw, each with its own confidence badge, rather than
-- hiding all but one and implying a single operator runs the country.
--
-- Evidence comes from two lanes: web research (FACT_OPERATOR_EVIDENCE) and
-- accepted internal reviews (the commercial team's own knowledge), which rank
-- above every external source. Rejected operators are dropped. A franchisor
-- guard demotes a company-owned fact whose operator merely echoes the brand in a
-- franchise vertical, so a real local franchisee wins instead.

WITH rev AS (   -- latest internal review per brand x country x operator identity
    SELECT brand, country, op_norm, operator_name, relationship, parent_group, is_accepted, is_rejected
    FROM {{ ref('v_operator_review_latest') }}
),

ev AS (   -- source pool = web research + accepted INTERNAL_PLANET_KNOWLEDGE reviews
    SELECT
        e.brand, UPPER(TRIM(e.geo_name)) AS country, e.operator_name,
        UPPER(e.relationship_type) AS relationship_type, e.parent_group, e.claimed_sites,
        e.as_of_year, e.source_url, COALESCE(e.confidence, 0.5) AS confidence,
        'WEB_RESEARCH' AS source_category
    FROM {{ source('blackboard', 'fact_operator_evidence') }} e
    UNION ALL
    SELECT
        a.brand, a.country, a.operator_name,
        UPPER(COALESCE(a.relationship, 'UNKNOWN')) AS relationship_type, a.parent_group, NULL AS claimed_sites,
        TO_VARCHAR(YEAR(CURRENT_DATE())) AS as_of_year, 'internal://planet-knowledge' AS source_url,
        0.99 AS confidence, 'INTERNAL_PLANET_KNOWLEDGE' AS source_category
    FROM rev a WHERE a.is_accepted
),

cand AS (
    SELECT
        ev.brand, ev.country, ev.operator_name, ev.relationship_type,
        ev.parent_group, ev.claimed_sites, ev.as_of_year, ev.source_url, ev.confidence, ev.source_category,
        (ev.source_category = 'INTERNAL_PLANET_KNOWLEDGE') AS is_internal,
        bv.vertical,
        IFF(ev.source_category = 'INTERNAL_PLANET_KNOWLEDGE', 'HIGH',
            {{ fp_udf('FP_SOURCE_TIER') }}(ev.source_url, ev.operator_name)) AS src_tier,
        IFF(ev.source_category = 'INTERNAL_PLANET_KNOWLEDGE', 'internal-planet-knowledge',
            REGEXP_SUBSTR(LOWER(ev.source_url), '^https?://(www\\.)?([^/:?#]+)', 1, 1, 'e', 2)) AS host,
        LEFT(UPPER(REGEXP_REPLACE(COALESCE(ev.parent_group, ev.operator_name), '[^A-Za-z0-9]', '')), 12) AS op_key,
        -- display identity: normalized operator name so near-dupes collapse to ONE roster row
        COALESCE(NULLIF({{ fp_udf('FP_OPERATOR_NORM') }}(ev.operator_name), ''),
                 LEFT(UPPER(REGEXP_REPLACE(ev.operator_name, '[^A-Za-z0-9]', '')), 16)) AS op_display,
        -- franchisor/brand-owner guard
        (UPPER(ev.relationship_type) = 'COMPANY_OWNED'
         AND {{ fp_udf('FP_TOKEN_OVERLAP') }}(
               {{ fp_udf('FP_OPERATOR_NORM') }}(ev.operator_name),
               {{ fp_udf('FP_OPERATOR_NORM') }}(ev.brand))
         AND bv.vertical IN ('F&B / QSR', 'Hotels')) AS franchisor_risk
    FROM ev
    JOIN {{ ref('dim_country') }} d ON d.country = ev.country
    JOIN {{ ref('dim_brand') }}   b ON b.brand   = ev.brand
    JOIN (SELECT DISTINCT brand, vertical FROM {{ ref('brand_country_grid') }}) bv ON bv.brand = ev.brand
    LEFT JOIN rev rj ON rj.brand = ev.brand AND rj.country = ev.country AND rj.is_rejected
                    AND rj.op_norm = {{ fp_udf('FP_OPERATOR_NORM') }}(ev.operator_name)
    WHERE ev.operator_name IS NOT NULL AND UPPER(COALESCE(ev.relationship_type, 'UNKNOWN')) <> 'UNKNOWN'
      AND rj.op_norm IS NULL
),

keyed AS (
    SELECT
        c.*,
        CASE src_tier WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END AS tier_rank,
        CASE relationship_type WHEN 'MASTER_FRANCHISEE' THEN 4 WHEN 'COMPANY_OWNED' THEN 3
                               WHEN 'JOINT_VENTURE' THEN 2 WHEN 'FRANCHISED' THEN 1 ELSE 0 END AS rel_rank,
        -- demote franchisor-risk below a real franchisee so the local operator wins
        IFF(franchisor_risk, 0,
            CASE relationship_type WHEN 'MASTER_FRANCHISEE' THEN 4 WHEN 'COMPANY_OWNED' THEN 3
                                   WHEN 'JOINT_VENTURE' THEN 2 WHEN 'FRANCHISED' THEN 1 ELSE 0 END) AS eff_rel_rank,
        COUNT(DISTINCT host) OVER (PARTITION BY brand, country, op_key) AS key_hosts
    FROM cand c
),

cell AS (
    SELECT brand, country,
           COUNT(DISTINCT host) AS n_hosts,
           COUNT(DISTINCT op_key) AS n_operator_clusters
    FROM keyed GROUP BY 1, 2
),

cluster_rep AS (
    -- collapse every evidence fact for one operator cluster into ONE representative row
    SELECT
        k.*, c.n_hosts, c.n_operator_clusters,
        ROW_NUMBER() OVER (PARTITION BY k.brand, k.country, k.op_key
            ORDER BY k.is_internal DESC, k.eff_rel_rank DESC, k.key_hosts DESC, k.tier_rank DESC, k.confidence DESC NULLS LAST,
                     k.claimed_sites DESC NULLS LAST, k.source_url) AS rn_cluster
    FROM keyed k JOIN cell c ON c.brand = k.brand AND c.country = k.country
),

display_dedup AS (
    -- merge op_key fragments that are the SAME operator by normalized identity
    SELECT
        r.*,
        ROW_NUMBER() OVER (PARTITION BY r.brand, r.country, r.op_display
            ORDER BY r.is_internal DESC, r.eff_rel_rank DESC, r.key_hosts DESC, r.tier_rank DESC, r.confidence DESC NULLS LAST,
                     r.claimed_sites DESC NULLS LAST, r.source_url) AS rn_display
    FROM cluster_rep r WHERE r.rn_cluster = 1
),

roster AS (
    -- rank the DISTINCT operators within the cell (1 = the operator we publish)
    SELECT
        d.*,
        COUNT(*)     OVER (PARTITION BY d.brand, d.country) AS n_display,
        ROW_NUMBER() OVER (PARTITION BY d.brand, d.country
            ORDER BY d.is_internal DESC, d.eff_rel_rank DESC, d.key_hosts DESC, d.tier_rank DESC, d.confidence DESC NULLS LAST,
                     d.claimed_sites DESC NULLS LAST, d.source_url) AS operator_rank
    FROM display_dedup d WHERE d.rn_display = 1
),

scored AS (
    SELECT
        w.*,
        CASE WHEN w.is_internal              THEN 'VERIFIED_INTERNAL'
             WHEN w.key_hosts >= 2           THEN 'CORROBORATED'
             WHEN w.src_tier = 'HIGH'        THEN 'HIGH_AUTHORITY'
             WHEN w.n_operator_clusters >= 2 THEN 'CONFLICTED'
             ELSE 'SINGLE_SOURCE' END AS external_reliability,
        IFF(w.is_internal, 1.0,
            ROUND((0.55 * CASE w.src_tier WHEN 'HIGH' THEN 1.0 WHEN 'MEDIUM' THEN 0.6 ELSE 0.2 END
                 + 0.45 * CASE WHEN w.key_hosts >= 2 THEN 1.0 WHEN w.n_operator_clusters >= 2 THEN 0.2 ELSE 0.5 END), 3))::FLOAT AS confidence_score
    FROM roster w
),

final AS (
    SELECT
        s.*,
        CASE WHEN s.is_internal                                                 THEN 'VERIFIED_INTERNAL'
             WHEN s.franchisor_risk AND s.external_reliability <> 'CORROBORATED' THEN 'NEEDS_REVIEW'
             WHEN s.external_reliability IN ('CORROBORATED', 'HIGH_AUTHORITY')   THEN 'CORROBORATED_CLEAN'
             ELSE 'NEEDS_REVIEW' END AS validation_state
    FROM scored s
)

SELECT
    brand, country, operator_rank, (operator_rank = 1) AS is_published_winner,
    CASE WHEN operator_rank = 1 THEN 'PRIMARY' ELSE 'ALTERNATE_LOWER_CONFIDENCE' END AS candidate_role,
    operator_name, relationship_type, parent_group, claimed_sites, as_of_year,
    key_hosts AS n_independent_sources, n_display AS n_candidates,
    external_reliability, src_tier AS source_tier, confidence_score,
    CASE WHEN confidence_score >= 0.75 THEN 'HIGH' WHEN confidence_score >= 0.5 THEN 'MEDIUM' ELSE 'LOW' END AS confidence_band,
    validation_state,
    franchisor_risk,
    source_category,
    (validation_state IN ('CORROBORATED_CLEAN', 'VERIFIED_INTERNAL')) AS high_confidence,
    source_url
FROM final
