-- ============================================================================
-- Footprint Intelligence (LIMITED) — 09: reconcile + gap marts
-- Turns citation-gated facts into the gap/share-of-wallet layer. Only COUNTRY-grain
-- TOTAL counts for in-scope brands/countries become external footprint; GLOBAL
-- totals and flow numbers (openings/pipeline) are excluded by construction.
-- The marts LEFT JOIN external, so they degrade gracefully to PENDING_EXTERNAL
-- where no fact exists yet and auto-populate where one does.
--
-- Tier 1/2/3 upgrades:
--  * Strict corroboration: independence = DISTINCT registrable domain (search/redirect
--    hosts never count, brand-owned domains are one family). CORROBORATED needs >=2
--    independent sources agreeing with the published value; CONFLICTED = >=2 that do
--    not. legacy_tier keeps the old lenient rule (2+ URLs) so the director number
--    stays explainable side by side.
--  * confidence_score (0-1) + confidence_band: heuristic, UNCALIBRATED (eval lane, 14).
--  * operating_model from OPERATING_MODEL facts (UNKNOWN where no evidence = most cells).
--  * NBA: play_type, parent-group warm intro (12), AE feedback re-rank (11).
-- All rebuild logic lives in SP_FI_REFRESH() (no args). This file ends with CALL
-- SP_FI_REFRESH(), and TASK_FI_REFRESH (13) calls the same proc: one source of truth.
-- Needs 08 (FACT/LANDING cols), 11 (V_AE_FEEDBACK_LATEST), 12 (DIM_OPERATOR_RESOLUTION).
-- ============================================================================

-- Corroboration tolerance: the named, surfaced config for the strict tier.
-- agree_tol: two independent sources agree when
--   |a - b| <= GREATEST(agree_abs_tol, agree_tol * GREATEST(a, b)).
-- agree_abs_tol: site floor so tiny counts (2 vs 3) are not CONFLICTED by as-of drift.
-- Every reconciled cell carries both values (agree_tol / agree_abs_tol columns).
-- Bodies are cast: a bare '0.15' / '2' is NUMBER(p,s), which a RETURNS FLOAT UDF rejects.
CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_AGREE_TOL()
RETURNS FLOAT
AS '0.15::FLOAT';

CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_AGREE_ABS_TOL()
RETURNS FLOAT
AS '2::FLOAT';

-- Warm-intro site floor (TUNABLE, conservative default 3): a warm-intro operator or parent
-- group must run at least this many of the brand's served sites in total (summed across
-- markets), so 1-2 site links never become the intro. Absolute complement to the relative
-- 5% group-share rule; surfaced per row as MART_NEXT_BEST_ACTION.warm_intro_min_sites.
CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_WARM_INTRO_MIN_SITES()
RETURNS NUMBER
AS '3';

-- Source-authority tier for a citation URL (brand-aware): HIGH / MEDIUM / LOW.
-- HIGH = official brand domain, investor/filing, company register, .gov.
-- LOW  = scrapers / social / blogs / marketing aggregators (flagged for review).
CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_SOURCE_TIER(url STRING, brand STRING)
RETURNS STRING
AS
$$
  CASE
    WHEN url IS NULL OR TRIM(url) = '' THEN 'LOW'
    WHEN REGEXP_LIKE(LOWER(url), '.*(scrapehero|statbase|companyprospect|sad-marketing|instagram|facebook|tiktok|pinterest|twitter|blogspot|wordpress|medium\\.com|/blog|/forum).*') THEN 'LOW'
    WHEN REGEXP_LIKE(LOWER(url), '.*(sec\\.gov|data\\.sec\\.gov|companieshouse|bundesanzeiger|/investor|investor\\.|annualreport|/annual|press-release|news-release|\\.gov/|/register|registo).*') THEN 'HIGH'
    WHEN LENGTH(REGEXP_REPLACE(LOWER(brand), '[^a-z]', '')) >= 5
         AND CONTAINS(LOWER(url), LEFT(REGEXP_REPLACE(LOWER(brand), '[^a-z]', ''), 7)) THEN 'HIGH'
    ELSE 'MEDIUM'
  END
$$;

-- SP_FI_REFRESH: the reconcile unit. No args, so the CLI refresh (this file) and
-- TASK_FI_REFRESH (13) run the identical body. EXECUTE AS CALLER like SP_FI_PLAN/EXTRACT.
CREATE OR REPLACE PROCEDURE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_REFRESH()
RETURNS VARCHAR
LANGUAGE SQL
EXECUTE AS CALLER
AS
$$
DECLARE
  n_ext INTEGER DEFAULT 0;
  n_gap INTEGER DEFAULT 0;
  n_nba INTEGER DEFAULT 0;
BEGIN
  -- INT_EXTERNAL_FOOTPRINT: one reconciled external site count per brand x country.
  -- Published value = highest-authority source, then CORROBORATION (prefer the value that
  -- multiple independent families agree on over a lone outlier), then recency, confidence,
  -- lower count, url (fully deterministic). A cross-country figure (geo_name <> the seeded job
  -- country) is sized only when >=2 hosts corroborate it (group/global-leak guard).
  -- external_reliability (strict):
  --   LOW_SOURCE_REVIEW  best source is a scraper / social / blog
  --   CORROBORATED       >=2 independent sources agree with the published value
  --   CONFLICTED         >=2 independent sources but fewer than 2 agree (value kept)
  --   HIGH_AUTHORITY     no independent agreement needed: official / filing source
  --   SINGLE_SOURCE      otherwise
  -- Independent source = distinct registrable domain of a non-LOW citation. Lane =
  -- engine segment of job_id (legacy facts carry no source_lane); corroboration_scope
  -- says whether agreement spans engines, searches, or only one AI answer.
  -- confidence_score (heuristic, uncalibrated) = (0.55*authority + 0.45*agreement) * abstain
  --   authority HIGH 1.0 / MEDIUM 0.6 / LOW 0.2; agreement CORROBORATED 1.0 (0.85 within
  --   one answer) / uncorroborated 0.5 / CONFLICTED 0.2; n8n abstain flag x0.75 (a
  --   down-weight, never a veto). Band HIGH >= 0.75 > MEDIUM >= 0.5 > LOW.
  --   external-vs-served is deliberately NOT an input (internal grain artifact).
  CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_EXTERNAL_FOOTPRINT AS
  WITH cfg AS (
    SELECT DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_AGREE_TOL()     AS agree_tol,
           DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_AGREE_ABS_TOL() AS agree_abs_tol
  ),
  abst AS (
    SELECT run_id, job_id,
           BOOLOR_AGG(CONTAINS(COALESCE(dq_flags, ''), 'ABSTAINED_FOOTPRINT_COUNT')) AS abstained
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.LANDING_SERP_RAW
    GROUP BY run_id, job_id
  ),
  cand AS (
    SELECT e.brand, UPPER(TRIM(e.geo_name)) AS country, e.value_number AS ext,
           e.confidence, e.as_of_year, e.source_url, e.job_id,
           SPLIT_PART(e.job_id, '::', 2) AS seeded_country,
           DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_SOURCE_TIER(e.source_url, e.brand) AS src_tier,
           SPLIT_PART(e.job_id, '::', 4) AS engine,
           REGEXP_SUBSTR(LOWER(e.source_url), '^https?://(www\\.)?([^/:?#]+)', 1, 1, 'e', 2) AS host,
           COALESCE(a.abstained, FALSE) AS abstained
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE e
    LEFT JOIN abst a ON a.run_id = e.run_id AND a.job_id = e.job_id
    WHERE e.fact_type = 'FOOTPRINT_COUNT' AND e.geo_grain = 'COUNTRY'
      AND e.count_basis = 'TOTAL' AND e.value_number IS NOT NULL
  ),
  inscope AS (
    SELECT c.*, cfg.agree_tol, cfg.agree_abs_tol,
           CASE c.src_tier WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END AS tier_rank,
           TRY_TO_NUMBER(c.as_of_year) AS yr,
           COALESCE(REGEXP_SUBSTR(c.host, '[^.]+\\.(co|com|org|net|gov|gob|ac|edu)\\.[a-z]{2}$'),
                    REGEXP_SUBSTR(c.host, '[^.]+\\.[^.]+$'), c.host) AS reg_domain
    FROM cand c
    JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY d ON d.country = c.country
    JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND   b ON b.brand   = c.brand
    CROSS JOIN cfg
  ),
  famcand AS (   -- resolve each citation to a source family (brand-owned domains collapse to one)
    SELECT i.*,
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
  guard AS (   -- group/global-leak guard: size a country from a fact whose geo_name is NOT the seeded
               -- job country ONLY when >=2 distinct hosts corroborate it; a lone cross-country mention
               -- (e.g. "Italy 511" inside a group market study seeded for France) is dropped.
    SELECT fc.*,
           BOOLOR_AGG(fc.country = fc.seeded_country) OVER (PARTITION BY fc.brand, fc.country) AS cell_has_same_country,
           COUNT(DISTINCT fc.host)                    OVER (PARTITION BY fc.brand, fc.country) AS cell_hosts
    FROM famcand fc
  ),
  kept AS (
    SELECT * FROM guard WHERE cell_has_same_country OR cell_hosts >= 2
  ),
  agr AS (   -- corroboration weight of each candidate value = # distinct independent families within tol
    SELECT a.brand, a.country, a.ext,
           COUNT(DISTINCT b.source_family) AS agree_families
    FROM kept a
    JOIN kept b ON b.brand = a.brand AND b.country = a.country
       AND b.source_family IS NOT NULL AND b.src_tier <> 'LOW'
       AND ABS(a.ext - b.ext) <= GREATEST(a.agree_abs_tol, a.agree_tol * GREATEST(a.ext, b.ext))
    GROUP BY a.brand, a.country, a.ext
  ),
  ranked AS (   -- published winner: authority, then CORROBORATION (prefer the agreed cluster over a
                -- lone outlier), then recency, confidence, lower count, url (fully deterministic).
    SELECT k.*, COALESCE(ag.agree_families, 0) AS agree_families,
           ROW_NUMBER() OVER (PARTITION BY k.brand, k.country
             ORDER BY k.tier_rank DESC, COALESCE(ag.agree_families, 0) DESC,
                      k.yr DESC NULLS LAST, k.confidence DESC NULLS LAST,
                      k.ext, k.source_url) AS rn,
           COUNT(DISTINCT k.source_url) OVER (PARTITION BY k.brand, k.country) AS n_sources,
           MIN(k.ext)    OVER (PARTITION BY k.brand, k.country) AS ext_low,
           MAX(k.ext)    OVER (PARTITION BY k.brand, k.country) AS ext_high,
           MEDIAN(k.ext) OVER (PARTITION BY k.brand, k.country) AS ext_median
    FROM kept k
    LEFT JOIN agr ag ON ag.brand = k.brand AND ag.country = k.country AND ag.ext = k.ext
  ),
  fam AS (
    -- one representative (best-ranked fact) per source family, vs the published value
    SELECT brand, country, source_family, src_tier, ext, engine, job_id, agree_tol, agree_abs_tol,
           MAX(IFF(rn = 1, ext, NULL)) OVER (PARTITION BY brand, country) AS win_ext,
           ROW_NUMBER() OVER (PARTITION BY brand, country, source_family ORDER BY rn) AS frn
    FROM ranked
  ),
  corrob AS (
    SELECT brand, country,
           COUNT(*)                                  AS n_independent_sources,
           COUNT_IF(agrees)                          AS n_agreeing_sources,
           COUNT(DISTINCT IFF(agrees, engine, NULL)) AS agree_engines,
           COUNT(DISTINCT IFF(agrees, job_id, NULL)) AS agree_searches
    FROM (
      SELECT f.*,
             ABS(f.ext - f.win_ext) <= GREATEST(f.agree_abs_tol, f.agree_tol * GREATEST(f.ext, f.win_ext)) AS agrees
      FROM fam f
      WHERE f.frn = 1 AND f.source_family IS NOT NULL AND f.src_tier <> 'LOW'
    )
    GROUP BY brand, country
  ),
  tiered AS (
    SELECT r.*,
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
    SELECT t.*,
           ROUND((0.55 * CASE t.src_tier WHEN 'HIGH' THEN 1.0 WHEN 'MEDIUM' THEN 0.6 ELSE 0.2 END
                + 0.45 * CASE t.strict_tier
                           WHEN 'CORROBORATED' THEN IFF(t.corroboration_scope = 'SINGLE_ANSWER', 0.85, 1.0)
                           WHEN 'CONFLICTED'   THEN 0.2
                           ELSE 0.5 END)
                 * IFF(t.abstained, 0.75, 1.0), 3)::FLOAT AS conf
    FROM tiered t
  )
  SELECT brand, country,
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
  FROM scored;

  -- MART_GAP_CELL: brand x country whitespace/depth with illustrative opportunity value,
  -- plus strict/legacy tier, confidence and operating_model per cell. OPERATING_MODEL
  -- facts are no longer discarded: normalised to OWNED / FRANCHISED / MIXED, UNKNOWN =
  -- no evidence (most cells today; the research lane fills it over time).
  CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL AS
  WITH brpe AS (
    SELECT brand, MEDIAN(rev_per_store_eur) AS brand_rpe
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT
    WHERE served_stores > 0 GROUP BY brand
  ),
  opm AS (
    SELECT brand, country, operating_model, source_url AS operating_model_source_url
    FROM (
      SELECT o.brand, UPPER(TRIM(o.geo_name)) AS country, o.source_url,
             CASE
               WHEN o.value_text ILIKE '%mixed%' THEN 'MIXED'
               WHEN o.value_text ILIKE '%franchis%'
                AND o.value_text ILIKE ANY ('%company%', '%corporate%', '%wholly%', '%directly%', '%self-operated%') THEN 'MIXED'
               WHEN o.value_text ILIKE ANY ('%franchis%', '%licens%') THEN 'FRANCHISED'
               WHEN o.value_text ILIKE ANY ('%company%', '%corporate%', '%wholly%', '%directly%', '%self-operated%', '%owned%') THEN 'OWNED'
               ELSE 'UNKNOWN'
             END AS operating_model,
             ROW_NUMBER() OVER (PARTITION BY o.brand, UPPER(TRIM(o.geo_name))
               ORDER BY (CASE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_SOURCE_TIER(o.source_url, o.brand)
                           WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 ELSE 1 END) DESC,
                        TRY_TO_NUMBER(o.as_of_year) DESC NULLS LAST, o.confidence DESC NULLS LAST,
                        o.source_url) AS rn
      FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FACT_EXTERNAL_EVIDENCE o
      WHERE o.fact_type = 'OPERATING_MODEL' AND o.geo_grain = 'COUNTRY'
        AND NULLIF(TRIM(o.value_text), '') IS NOT NULL
    )
    WHERE rn = 1
  )
  SELECT g.brand, g.vertical, g.country,
         COALESCE(f.served_stores, 0)                         AS served_stores,
         f.rev_per_store_eur,
         COALESCE(f.rev_per_store_eur, br.brand_rpe)          AS rpe_used,
         e.external_sites, e.external_sites_low, e.external_sites_high,
         e.n_sources, e.source_url, e.as_of_year, e.external_reliability, e.source_tier,
         CASE WHEN e.external_sites IS NULL THEN NULL
              ELSE GREATEST(e.external_sites - COALESCE(f.served_stores, 0), 0) END AS gap_sites,
         CASE WHEN e.external_sites IS NULL OR e.external_sites = 0 THEN NULL
              ELSE ROUND(100.0 * COALESCE(f.served_stores, 0) / e.external_sites, 1) END AS penetration_pct,
         CASE WHEN e.external_sites IS NULL           THEN 'NO_EXTERNAL'
              WHEN COALESCE(f.served_stores,0) = 0    THEN 'WHITESPACE'
              WHEN f.served_stores < e.external_sites THEN 'PARTIAL'
              ELSE 'SATURATED' END                              AS coverage_state,
         CASE WHEN e.external_sites IS NULL OR COALESCE(f.rev_per_store_eur, br.brand_rpe) IS NULL THEN NULL
              ELSE ROUND(GREATEST(e.external_sites - COALESCE(f.served_stores,0), 0)
                         * COALESCE(f.rev_per_store_eur, br.brand_rpe)) END AS gap_value_illustrative_eur,
         e.legacy_tier, e.n_independent_sources, e.n_agreeing_sources, e.corroboration_scope,
         e.abstain_flag, e.confidence_score, e.confidence_band, e.confidence_basis,
         e.agree_tol, e.agree_abs_tol,
         COALESCE(om.operating_model, 'UNKNOWN') AS operating_model,
         om.operating_model_source_url
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.BRAND_COUNTRY_GRID g
  LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT f ON f.brand = g.brand AND f.country = g.country
  LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_EXTERNAL_FOOTPRINT e ON e.brand = g.brand AND e.country = g.country
  LEFT JOIN brpe br ON br.brand = g.brand
  LEFT JOIN opm om ON om.brand = g.brand AND om.country = g.country;

  -- MART_BRAND_SOW: external-aware (gap/penetration populate where facts exist).
  CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW AS
  WITH fin AS (
    SELECT brand, vertical, SUM(served_stores) AS served_stores, SUM(served_terminals) AS served_terminals,
           SUM(rev_ttm_eur) AS rev_ttm_eur, SUM(volume_ttm_eur) AS volume_ttm_eur,
           COUNT(DISTINCT IFF(served_stores > 0, country, NULL)) AS served_countries
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_INTERNAL_FOOTPRINT GROUP BY brand, vertical
  ),
  ext AS (
    SELECT brand, SUM(external_sites) AS external_sites, COUNT(*) AS ext_countries
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_EXTERNAL_FOOTPRINT GROUP BY brand
  ),
  gp AS (
    SELECT brand, SUM(gap_sites) AS gap_sites, SUM(gap_value_illustrative_eur) AS gap_value_eur
    FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL GROUP BY brand
  )
  SELECT fin.brand, fin.vertical, b.enterprise_flag, b.ae_owner,
         fin.served_stores, fin.served_terminals, fin.served_countries,
         ROUND(fin.rev_ttm_eur) AS rev_ttm_eur, ROUND(fin.volume_ttm_eur) AS volume_ttm_eur,
         IFF(fin.served_stores > 0, ROUND(fin.rev_ttm_eur / fin.served_stores), NULL) AS rev_per_store_eur,
         ext.external_sites,
         gp.gap_sites,
         IFF(ext.external_sites > 0, ROUND(100.0 * fin.served_stores / ext.external_sites, 1), NULL) AS penetration_pct,
         ROUND(gp.gap_value_eur) AS gap_value_illustrative_eur,
         IFF(ext.external_sites IS NULL, 'PENDING_EXTERNAL', 'EXTERNAL_PRESENT') AS sow_state,
         'UNVERIFIED_ASSUMED_EUR' AS currency_status
  FROM fin
  JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND b ON b.brand = fin.brand
  LEFT JOIN ext ON ext.brand = fin.brand
  LEFT JOIN gp  ON gp.brand  = fin.brand;

  -- MART_NEXT_BEST_ACTION: gap-aware priority + external-grounded actions (BRAND grain).
  -- play_type from the brand operating model: DIRECT_TO_BRAND (owned) / OPERATOR_PLAY
  -- (franchised) / DIRECT_AND_OPERATOR (mixed) / UNKNOWN. Warm intro = a DIFFERENT served
  -- operator that runs 2+ of our brands: raw operator, or its SF ultimate-parent group (12),
  -- the group named only when it spans more of our brands than the top raw operator.
  -- Never a candidate: payment/admin umbrellas (12 non_operator: UNICRE, REDE POS),
  -- zero-site rows, the brand's own family (home group = the parent holding most of its
  -- served sites, e.g. NH -> MINOR GROUP; entities named after it; sister brands sharing
  -- that home group), stray links (a brand counts for a group only with >= 5% of
  -- the group's served sites — drops 1-2 mis-tagged sites), and thin picks: the operator
  -- or group must run >= FP_WARM_INTRO_MIN_SITES() (tunable, default 3) of the brand's
  -- served sites in total (drops single-site picks such as WHITBREAD -> Sport Glanzer).
  -- Feedback: latest BRAND-level AE verdict (country IS NULL), so the 25-row grain never
  -- fans out. priority_value / priority_rank stay raw; feedback_rank re-ranks
  -- priority_value * multiplier (BAD 0.5, LOST 0.3, GOOD 1.1, PURSUING 1.2, WON 1.2);
  -- an empty AE_FEEDBACK is an exact no-op (feedback_rank = priority_rank).
  CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_NEXT_BEST_ACTION AS
  WITH wcfg AS (
    SELECT DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_WARM_INTRO_MIN_SITES() AS min_sites
  ),
  wi AS (
    SELECT m.brand, m.operator, m.sites, m.terminals,
           COALESCE(r.parent_group, UPPER(TRIM(m.operator))) AS parent_group
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_MAP m
    LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_RESOLUTION r ON r.operator_raw = m.operator
    WHERE m.sites > 0 AND NOT COALESCE(r.non_operator, FALSE)
  ),
  bgl AS (
    SELECT brand, parent_group, SUM(sites) AS sites, SUM(terminals) AS terminals,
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
    SELECT x.*, REGEXP_REPLACE(LOWER(x.entity), '[^a-z]', '') AS el,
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
    SELECT brand, SUM(gap_sites) AS gap_sites, SUM(gap_value_illustrative_eur) AS gap_value_eur,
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
    FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL GROUP BY brand
  ),
  fb AS (
    SELECT UPPER(TRIM(brand)) AS brand, UPPER(TRIM(verdict)) AS verdict, note, created_at
    FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.V_AE_FEEDBACK_LATEST
    WHERE NULLIF(TRIM(country), '') IS NULL
    QUALIFY ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(brand)) ORDER BY created_at DESC, feedback_id DESC) = 1
  ),
  nb AS (
    SELECT w.brand, w.vertical, w.enterprise_flag, w.ae_owner, cov.coverage_state,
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
    FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW w
    JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SCORE sc ON sc.brand = w.brand
    JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_COMMERCIAL_COVERAGE cov ON cov.brand = w.brand
    LEFT JOIN topop t  ON t.brand  = w.brand
    LEFT JOIN toppg pg ON pg.brand = w.brand
    LEFT JOIN gp       ON gp.brand = w.brand
    LEFT JOIN fb       ON fb.brand = w.brand
  )
  SELECT brand, vertical, enterprise_flag, ae_owner, coverage_state,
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
  FROM nb CROSS JOIN wcfg;

  SELECT COUNT(*) INTO :n_ext FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.INT_EXTERNAL_FOOTPRINT;
  SELECT COUNT(*) INTO :n_gap FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL;
  SELECT COUNT(*) INTO :n_nba FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_NEXT_BEST_ACTION;
  RETURN 'OK int_external_footprint=' || n_ext || ' mart_gap_cell=' || n_gap
         || ' mart_next_best_action=' || n_nba;
END;
$$;

-- CLI refresh (build.refresh reruns this file) and TASK_FI_REFRESH both land here.
CALL DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SP_FI_REFRESH();
