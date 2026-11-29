-- ============================================================================
-- Operator Intelligence — 04: SP_OP_RECONCILE (the Adjudicator agent) + marts
-- ----------------------------------------------------------------------------
-- Reconciles FACT_OPERATOR_EVIDENCE into:
--   INT_BRAND_OPERATOR        one published operator per brand x country
--   MART_OPERATOR_INTEL       brand x country: internal (served) operator vs the verified
--                             EXTERNAL operator + CONTRADICTION flag + VALIDATION_STATE
--   MART_OPERATOR_NETWORK     operator / parent group -> brands x countries it runs
--
-- GOLDEN-DATA HARDENING (06 helpers):
--   * franchisor guard  - a COMPANY_OWNED fact whose operator merely echoes the brand, in a
--                         franchise vertical (F&B/QSR, Hotels), is demoted in winner selection
--                         and (unless corroborated) flagged NEEDS_REVIEW, so a real local
--                         franchisee wins and we never ASSERT "the brand runs itself" cheaply.
--   * smart matcher     - contradiction uses FP_OPERATOR_NORM + FP_ALIAS_CANON + FP_TOKEN_OVERLAP
--                         against BOTH internal operator AND parent, collapsing naming variants
--                         (SSP=Select Service Partner, NH=Minor, Starbucks France=Alsea ...).
--   * GOLD override     - a human label in GOLD_OPERATOR_LABELS wins and publishes as GOLD.
--   * VALIDATION_STATE  - GOLD > CORROBORATED_CLEAN > NEEDS_REVIEW > NO_EXTERNAL; high_confidence
--                         is TRUE only for GOLD / CORROBORATED_CLEAN.
-- ============================================================================
CREATE OR REPLACE PROCEDURE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_OP_RECONCILE()
RETURNS VARCHAR
LANGUAGE SQL
EXECUTE AS CALLER
AS
$$
DECLARE
  n_op INTEGER DEFAULT 0;
  n_contra INTEGER DEFAULT 0;
BEGIN
  -- 1) INT_BRAND_OPERATOR: published, high-confidence external operator per brand x country.
  CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_BRAND_OPERATOR AS
  WITH cand AS (
    SELECT e.brand, UPPER(TRIM(e.geo_name)) AS country, e.operator_name, UPPER(e.relationship_type) AS relationship_type,
           e.parent_group, e.claimed_sites, e.as_of_year, e.source_url, COALESCE(e.confidence, 0.5) AS confidence,
           bv.vertical,
           DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_SOURCE_TIER(e.source_url, e.operator_name) AS src_tier,
           REGEXP_SUBSTR(LOWER(e.source_url), '^https?://(www\\.)?([^/:?#]+)', 1, 1, 'e', 2) AS host,
           LEFT(UPPER(REGEXP_REPLACE(COALESCE(e.parent_group, e.operator_name), '[^A-Za-z0-9]', '')), 12) AS op_key,
           -- franchisor/brand-owner guard: operator name merely echoes the brand, company-owned, in a franchise vertical
           (UPPER(e.relationship_type) = 'COMPANY_OWNED'
            AND DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_TOKEN_OVERLAP(
                  DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_OPERATOR_NORM(e.operator_name),
                  DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_OPERATOR_NORM(e.brand))
            AND bv.vertical IN ('F&B / QSR', 'Hotels')) AS franchisor_risk
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_OPERATOR_EVIDENCE e
    JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY d ON d.country = UPPER(TRIM(e.geo_name))
    JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND   b ON b.brand   = e.brand
    JOIN (SELECT DISTINCT brand, vertical FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.BRAND_COUNTRY_GRID) bv ON bv.brand = e.brand
    WHERE e.operator_name IS NOT NULL AND UPPER(COALESCE(e.relationship_type, 'UNKNOWN')) <> 'UNKNOWN'
  ),
  keyed AS (
    SELECT c.*,
           CASE src_tier WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END AS tier_rank,
           CASE relationship_type WHEN 'MASTER_FRANCHISEE' THEN 4 WHEN 'COMPANY_OWNED' THEN 3
                                  WHEN 'JOINT_VENTURE' THEN 2 WHEN 'FRANCHISED' THEN 1 ELSE 0 END AS rel_rank,
           -- demote franchisor-risk below a real franchisee (FRANCHISED=1) so the local operator wins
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
  winner AS (
    SELECT k.*, c.n_hosts, c.n_operator_clusters
    FROM keyed k JOIN cell c ON c.brand = k.brand AND c.country = k.country
    QUALIFY ROW_NUMBER() OVER (PARTITION BY k.brand, k.country
      ORDER BY k.eff_rel_rank DESC, k.key_hosts DESC, k.tier_rank DESC, k.confidence DESC NULLS LAST,
               k.claimed_sites DESC NULLS LAST, k.source_url) = 1
  ),
  scored AS (
    SELECT w.*,
           CASE WHEN w.key_hosts >= 2        THEN 'CORROBORATED'
                WHEN w.src_tier = 'HIGH'     THEN 'HIGH_AUTHORITY'
                WHEN w.n_operator_clusters >= 2 THEN 'CONFLICTED'
                ELSE 'SINGLE_SOURCE' END AS external_reliability,
           ROUND((0.55 * CASE w.src_tier WHEN 'HIGH' THEN 1.0 WHEN 'MEDIUM' THEN 0.6 ELSE 0.2 END
                + 0.45 * CASE WHEN w.key_hosts >= 2 THEN 1.0 WHEN w.n_operator_clusters >= 2 THEN 0.2 ELSE 0.5 END), 3)::FLOAT AS confidence_score
    FROM winner w
  ),
  final AS (
    SELECT s.*,
           CASE WHEN s.franchisor_risk AND s.external_reliability <> 'CORROBORATED' THEN 'NEEDS_REVIEW'
                WHEN s.external_reliability IN ('CORROBORATED', 'HIGH_AUTHORITY')    THEN 'CORROBORATED_CLEAN'
                ELSE 'NEEDS_REVIEW' END AS validation_state
    FROM scored s
  )
  SELECT brand, country, operator_name, relationship_type, parent_group, claimed_sites, as_of_year,
         key_hosts AS n_independent_sources, n_operator_clusters, external_reliability, src_tier AS source_tier,
         confidence_score,
         CASE WHEN confidence_score >= 0.75 THEN 'HIGH' WHEN confidence_score >= 0.5 THEN 'MEDIUM' ELSE 'LOW' END AS confidence_band,
         validation_state,
         franchisor_risk,
         (validation_state = 'CORROBORATED_CLEAN') AS high_confidence,
         source_url
  FROM final;

  -- 2) MART_OPERATOR_INTEL: internal (served) operator vs published external operator, with GOLD override,
  --    smart contradiction matcher and VALIDATION_STATE.
  CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_INTEL AS
  WITH internal AS (
    SELECT brand, country, operator AS internal_operator, parent_group AS internal_parent, sites AS internal_sites
    FROM (
      SELECT m.brand, m.country, m.operator, m.sites,
             COALESCE(r.parent_group, UPPER(TRIM(m.operator))) AS parent_group,
             ROW_NUMBER() OVER (PARTITION BY m.brand, m.country ORDER BY m.sites DESC, m.operator) AS rn
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_MAP m
      LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_RESOLUTION r ON r.operator_raw = m.operator
    ) WHERE rn = 1
  ),
  ext AS (SELECT * FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_BRAND_OPERATOR),
  served AS (
    SELECT brand, country, SUM(served_stores) AS served_stores
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT GROUP BY 1, 2
  ),
  pub AS (   -- GOLD label overrides the reconciled external operator and publishes as GOLD
    SELECT g.brand, g.vertical, g.country,
           COALESCE(s.served_stores, 0) AS served_stores,
           i.internal_operator, i.internal_parent, i.internal_sites,
           COALESCE(gl.operator_name, e.operator_name)                       AS external_operator,
           COALESCE(gl.relationship_type, e.relationship_type)               AS relationship_type,
           COALESCE(gl.parent_group, e.parent_group)                         AS external_parent,
           e.claimed_sites                                                    AS external_claimed_sites,
           IFF(gl.operator_name IS NOT NULL, 'GOLD', e.external_reliability)  AS external_reliability,
           IFF(gl.operator_name IS NOT NULL, 'HIGH', e.confidence_band)       AS confidence_band,
           CASE WHEN gl.operator_name IS NOT NULL THEN 'GOLD'
                WHEN e.operator_name IS NULL      THEN 'NO_EXTERNAL'
                ELSE e.validation_state END                                  AS validation_state,
           IFF(gl.operator_name IS NOT NULL, TRUE, COALESCE(e.high_confidence, FALSE)) AS high_confidence,
           COALESCE(gl.source_url, e.source_url)                             AS source_url,
           COALESCE(TO_VARCHAR(gl.as_of), e.as_of_year)                      AS as_of_year
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.BRAND_COUNTRY_GRID g
    LEFT JOIN internal i ON i.brand = g.brand AND i.country = g.country
    LEFT JOIN ext e      ON e.brand = g.brand AND e.country = g.country
    LEFT JOIN served s   ON s.brand = g.brand AND s.country = g.country
    LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.GOLD_OPERATOR_LABELS gl
           ON gl.brand = g.brand AND UPPER(gl.country) = g.country
  ),
  pubn AS (   -- normalized identity tokens for each side
    SELECT p.*,
           DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_OPERATOR_NORM(external_operator) AS eon,
           DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_OPERATOR_NORM(external_parent)   AS epn,
           DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_OPERATOR_NORM(internal_operator) AS ion,
           DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_OPERATOR_NORM(internal_parent)   AS ipn
    FROM pub p
  ),
  pubc AS (   -- canonical group via alias table (LEFT JOIN avoids subquery-in-function)
    SELECT p.*,
           COALESCE(ae.canonical, NULLIF(p.eon, '')) AS eo_canon,
           COALESCE(ap.canonical, NULLIF(p.epn, '')) AS ep_canon,
           COALESCE(ai.canonical, NULLIF(p.ion, '')) AS io_canon,
           COALESCE(aj.canonical, NULLIF(p.ipn, '')) AS ip_canon
    FROM pubn p
    LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_ALIAS ae ON ae.variant_norm = p.eon
    LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_ALIAS ap ON ap.variant_norm = p.epn
    LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_ALIAS ai ON ai.variant_norm = p.ion
    LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_ALIAS aj ON aj.variant_norm = p.ipn
  )
  SELECT brand, vertical, country, served_stores,
         (served_stores > 0) AS planet_serves,
         internal_operator, internal_parent, internal_sites,
         external_operator, relationship_type, external_parent, external_claimed_sites,
         external_reliability, confidence_band, high_confidence, validation_state, source_url, as_of_year,
         CASE
           WHEN external_operator IS NULL  THEN 'NO_EXTERNAL'
           WHEN internal_operator IS NULL  THEN 'NOT_SERVED'
           WHEN (eo_canon IS NOT NULL AND eo_canon IN (io_canon, ip_canon))
             OR (ep_canon IS NOT NULL AND ep_canon IN (io_canon, ip_canon))
             OR DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_TOKEN_OVERLAP(eon, ion)
             OR DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_TOKEN_OVERLAP(eon, ipn)
             OR DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_TOKEN_OVERLAP(epn, ion)
             OR DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_TOKEN_OVERLAP(epn, ipn)
             THEN 'MATCH'
           ELSE 'CONTRADICTION'
         END AS operator_contradiction
  FROM pubc;

  -- 3) MART_OPERATOR_NETWORK: operator / parent group -> brands x countries it runs (external), served highlight.
  CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_NETWORK AS
  SELECT COALESCE(e.parent_group, e.operator_name) AS operator_group,
         e.operator_name, e.brand, e.country, e.relationship_type, e.confidence_band, e.high_confidence,
         e.validation_state,
         (COALESCE(s.served_stores, 0) > 0) AS planet_serves, COALESCE(s.served_stores, 0) AS served_stores,
         e.source_url,
         COUNT(DISTINCT e.brand)   OVER (PARTITION BY COALESCE(e.parent_group, e.operator_name)) AS group_brands,
         COUNT(DISTINCT e.country) OVER (PARTITION BY COALESCE(e.parent_group, e.operator_name)) AS group_countries
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_BRAND_OPERATOR e
  LEFT JOIN (SELECT brand, country, SUM(served_stores) AS served_stores
             FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT GROUP BY 1, 2) s
    ON s.brand = e.brand AND s.country = e.country;

  SELECT COUNT(*) INTO :n_op FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_BRAND_OPERATOR;
  SELECT COUNT(*) INTO :n_contra FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_INTEL
    WHERE operator_contradiction = 'CONTRADICTION';
  RETURN 'OK int_brand_operator=' || n_op || ' contradictions=' || n_contra;
END;
$$;
