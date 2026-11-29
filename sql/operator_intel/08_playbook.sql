-- ============================================================================
-- Operator Intelligence — 08: marketing playbook + network/geo model
-- ----------------------------------------------------------------------------
-- Adds the "scientific" layer the three apps read for advanced marketing viz:
--   DIM_COUNTRY_GEO            21 Western-European market centroids (for pydeck)
--   DIM_OPERATOR_GROUP_CANON   first-token -> clean label (de-fragments groups:
--                              Europcar/Alsea/Minor/SSP variants collapse to one)
--   DIM_PRODUCT_ELIGIBILITY    business type (vertical) -> eligible Planet products
--                              + fit_rank + rationale (real products only)
--   V_OPERATOR_NETWORK_CANON   MART_OPERATOR_NETWORK + canonical group + geo
--   V_WARMINTRO_FLOW           served-country -> gap-country arcs per group
--   V_TARGET_PLAYBOOK          per brand: transparent ICP (0-100) + eligible
--                              products + commercial approach + warm-intro path
--                              + recommended operator to contact (+ dossier)
--   V_TARGET_OPERATOR          per brand: who to reach out to — warm-intro pick
--                              (operator Planet already serves) or direct operator,
--                              with dossier (brands/sites/markets or relationship/
--                              parent/validation/source) + plain-English rationale
-- Native Snowflake only. Read-only on business data; deterministic + non-conflicting.
-- ============================================================================

-- ── 1 · country centroids (keyed on the UPPER country names the marts use) ──────────────
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY_GEO (
  country STRING, lat FLOAT, lon FLOAT
) AS
SELECT column1, column2, column3 FROM VALUES
  ('AUSTRIA',        47.5162, 14.5501),
  ('BELGIUM',        50.5039,  4.4699),
  ('CZECH REPUBLIC', 49.8175, 15.4730),
  ('DENMARK',        56.2639,  9.5018),
  ('FINLAND',        61.9241, 25.7482),
  ('FRANCE',         46.2276,  2.2137),
  ('GERMANY',        51.1657, 10.4515),
  ('GREECE',         39.0742, 21.8243),
  ('ICELAND',        64.9631,-19.0208),
  ('IRELAND',        53.4129, -8.2439),
  ('ITALY',          41.8719, 12.5674),
  ('LUXEMBOURG',     49.8153,  6.1296),
  ('MONACO',         43.7384,  7.4246),
  ('NETHERLANDS',    52.1326,  5.2913),
  ('NORWAY',         60.4720,  8.4689),
  ('POLAND',         51.9194, 19.1451),
  ('PORTUGAL',       39.3999, -8.2245),
  ('SPAIN',          40.4637, -3.7492),
  ('SWEDEN',         60.1282, 18.6435),
  ('SWITZERLAND',    46.8182,  8.2275),
  ('UNITED KINGDOM', 55.3781, -3.4360)
AS t(column1, column2, column3);

-- ── 2 · operator-group canonicalization (first token of FP_OPERATOR_NORM -> label) ──────
-- Only the genuinely fragmented groups are curated; everything else keeps its own
-- label (COALESCE fallback), so no unrelated groups are ever merged by accident.
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_GROUP_CANON (
  variant_norm STRING, canonical_label STRING, note STRING
) AS
SELECT column1, column2, column3 FROM VALUES
  ('europcar', 'Europcar Mobility Group', 'Europcar / Europcar Mobility Group / IB / Denmark -> one group'),
  ('alsea',    'Alsea',                   'Alsea / Alsea SAB -> one group (Starbucks operator)'),
  ('minor',    'Minor Hotels (NH)',       'Minor Hotels / Minor International -> NH Hotel Group parent'),
  ('scandic',  'Scandic Hotels Group',    'Scandic Hotels Group / Holding -> one group'),
  ('ssp',      'SSP Group',               'SSP Group plc / SSP Iceland / SSP Financing -> one group'),
  ('select',   'SSP Group',               'Select Service Partner = SSP Group')
AS t(column1, column2, column3);

-- ── 3 · product eligibility by business type (real Planet products only) ────────────────
-- fit_rank: 1 = primary fit, 2 = strong fit, 3 = situational.
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_PRODUCT_ELIGIBILITY (
  vertical STRING, product STRING, fit_rank INT, rationale STRING
) AS
SELECT column1, column2, column3, column4 FROM VALUES
  -- Hotels
  ('Hotels', 'Dynamic Currency Conversion (DCC)', 1, 'International guests pay in their home currency; hotel earns FX margin.'),
  ('Hotels', 'Hospitality Software (PMS payments)', 1, 'PMS-integrated payments for check-in/out, folio and pre-authorisation.'),
  ('Hotels', 'Acquiring & Processing', 2, 'Card acquiring across front desk, F&B and spa outlets.'),
  ('Hotels', 'Payment Terminals', 2, 'Front-desk and in-outlet payment devices.'),
  ('Hotels', 'Tax Free Shopping', 3, 'For luxury hotels with international shoppers / on-site boutiques.'),
  -- Luxury / Retail
  ('Luxury / Retail', 'Tax Free Shopping', 1, 'VAT refund for international luxury shoppers — Planet flagship retail product.'),
  ('Luxury / Retail', 'Dynamic Currency Conversion (DCC)', 1, 'International cardholders pay in their home currency at the till.'),
  ('Luxury / Retail', 'Acquiring & Processing', 2, 'Omnichannel card acquiring in-store and online.'),
  ('Luxury / Retail', 'Integrated POS Payments', 2, 'Till-integrated payments for boutiques and flagship stores.'),
  ('Luxury / Retail', 'Payment Terminals', 3, 'Countertop and mobile payment devices.'),
  -- F&B / QSR
  ('F&B / QSR', 'Integrated POS Payments', 1, 'Till / kiosk-integrated payments for high-throughput service.'),
  ('F&B / QSR', 'Acquiring & Processing', 2, 'Card acquiring across outlets.'),
  ('F&B / QSR', 'Payment Terminals', 2, 'Counter and handheld payment devices.'),
  ('F&B / QSR', 'Dynamic Currency Conversion (DCC)', 3, 'Tourist-area outlets serving international customers.'),
  -- Travel / Mobility
  ('Travel / Mobility', 'Dynamic Currency Conversion (DCC)', 1, 'International travellers pay in their home currency at rental desks.'),
  ('Travel / Mobility', 'Unattended / Self-Service Payments', 1, 'Kiosks and self-service terminals at mobility points.'),
  ('Travel / Mobility', 'Acquiring & Processing', 2, 'Card acquiring across desks and locations.'),
  ('Travel / Mobility', 'Payment Terminals', 3, 'Desk and kiosk payment devices.')
AS t(column1, column2, column3, column4);

-- ── 4 · canonical operator network (+ geo) ──────────────────────────────────────────────
CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_OPERATOR_NETWORK_CANON AS
WITH n AS (
  SELECT net.*,
         SPLIT_PART(DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_OPERATOR_NORM(net.operator_group), ' ', 1) AS group_tok1
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_NETWORK net
)
SELECT
  COALESCE(c.canonical_label, n.operator_group) AS canon_group,
  n.operator_group,
  n.operator_name,
  n.brand,
  n.country,
  n.relationship_type,
  n.validation_state,
  n.high_confidence,
  n.planet_serves,
  n.served_stores,
  n.group_brands,
  n.group_countries,
  n.source_url,
  geo.lat,
  geo.lon
FROM n
LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_GROUP_CANON c
       ON c.variant_norm = n.group_tok1
LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY_GEO geo
       ON geo.country = n.country;

-- ── 5 · warm-intro flows: served country -> gap country for the same group ──────────────
CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_WARMINTRO_FLOW AS
WITH net AS (
  SELECT * FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_OPERATOR_NETWORK_CANON
),
grp AS (
  SELECT canon_group,
         COUNT(DISTINCT brand)   AS grp_brands,
         COUNT(DISTINCT country) AS grp_countries
  FROM net GROUP BY canon_group
),
anchor AS (
  SELECT canon_group, country AS src_country, lat AS src_lat, lon AS src_lon,
         ROW_NUMBER() OVER (PARTITION BY canon_group ORDER BY served_stores DESC NULLS LAST) AS rn
  FROM net WHERE planet_serves = TRUE AND lat IS NOT NULL
),
gaps AS (
  SELECT canon_group, brand, country AS dst_country, lat AS dst_lat, lon AS dst_lon, validation_state
  FROM net WHERE planet_serves = FALSE AND lat IS NOT NULL
)
SELECT
  g.canon_group,
  gr.grp_brands,
  gr.grp_countries,
  (gr.grp_brands >= 2) AS cross_brand,
  a.src_country, a.src_lat, a.src_lon,
  g.brand, g.dst_country, g.dst_lat, g.dst_lon,
  g.validation_state,
  gc.gap_value_illustrative_eur AS gap_value_eur,
  gc.gap_sites
FROM gaps g
JOIN grp gr    ON gr.canon_group = g.canon_group
JOIN anchor a  ON a.canon_group = g.canon_group AND a.rn = 1
LEFT JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL gc
       ON gc.brand = g.brand AND gc.country = g.dst_country
WHERE a.src_country <> g.dst_country;

-- ── 6 · recommended operator to contact (+ dossier) per brand ───────────────────────────
-- Warm-intro pick = the SAME entity the NBA (MART_NEXT_BEST_ACTION) already chose, so the
-- "Who to contact" block and the "Next best action" line always agree. That pick already
-- applies the golden guards: NON_OPERATOR accounts (card acquirers / frame agreements) are
-- excluded, the brand's own operator / family is excluded (no self-referential intros), and
-- a candidate needs >=2 Planet brands and >=3 sites. Direct pick = the brand's dominant
-- external operator with a DETERMINISTIC tie-break (trusted evidence -> claimed sites ->
-- markets -> name); for COMPANY_OWNED estates it shows the controlling parent, not an
-- arbitrary country subsidiary. recommended = warm if present else direct. Read-only.
CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_TARGET_OPERATOR AS
WITH nba AS (  -- defer to the NBA's chosen warm entity (inherits its non_operator + self/family exclusions)
  SELECT brand,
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
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_NEXT_BEST_ACTION
),
op_dossier AS (  -- operator-keyed dossier (cross-brand operators Planet serves)
  SELECT UPPER(TRIM(operator)) AS k, 'OPERATOR' AS kind,
         ARRAY_TO_STRING(brands, ', ') AS brands_list, total_sites,
         countries_served, ARRAY_TO_STRING(countries, ', ') AS countries_list
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_OPPORTUNITIES
),
grp_dossier AS (  -- parent-group rollup (same NON_OPERATOR exclusion the NBA applies)
  SELECT UPPER(COALESCE(r.parent_group, UPPER(TRIM(m.operator)))) AS k, 'GROUP' AS kind,
         LISTAGG(DISTINCT m.brand, ', ') WITHIN GROUP (ORDER BY m.brand) AS brands_list,
         SUM(m.sites) AS total_sites,
         COUNT(DISTINCT m.country) AS countries_served,
         LISTAGG(DISTINCT m.country, ', ') WITHIN GROUP (ORDER BY m.country) AS countries_list
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_MAP m
  LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_RESOLUTION r ON r.operator_raw = m.operator
  WHERE NOT COALESCE(r.non_operator, FALSE)
  GROUP BY 1
),
dossier AS (SELECT * FROM op_dossier UNION ALL SELECT * FROM grp_dossier),
warm AS (
  SELECT n.brand, n.warm_entity AS warm_operator, n.warm_count AS warm_brand_count,
         d.brands_list AS warm_brands, d.total_sites AS warm_sites,
         d.countries_served AS warm_country_count, d.countries_list AS warm_countries
  FROM nba n
  LEFT JOIN dossier d ON d.kind = n.warm_kind AND d.k = UPPER(TRIM(n.warm_entity))
  WHERE n.warm_entity IS NOT NULL
),
direct_base AS (
  SELECT brand, external_operator, external_parent, relationship_type,
         external_claimed_sites, validation_state, source_url,
         COUNT(*) OVER (PARTITION BY brand, external_operator) AS op_market_count
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_INTEL
  WHERE external_operator IS NOT NULL
),
direct1 AS (
  SELECT brand,
         CASE WHEN UPPER(relationship_type) = 'COMPANY_OWNED' AND external_parent IS NOT NULL
              THEN external_parent ELSE external_operator END AS direct_operator,
         external_parent, relationship_type, external_claimed_sites, validation_state, source_url
  FROM direct_base
  QUALIFY ROW_NUMBER() OVER (PARTITION BY brand ORDER BY
            IFF(validation_state IN ('GOLD','CORROBORATED_CLEAN'), 0, 1),
            external_claimed_sites DESC NULLS LAST,
            op_market_count DESC,
            IFF(external_parent IS NOT NULL, 0, 1),
            external_operator) = 1
)
SELECT
  COALESCE(w.brand, d.brand)                                   AS brand,
  w.warm_operator, w.warm_brand_count, w.warm_brands, w.warm_sites,
  w.warm_country_count, w.warm_countries,
  d.direct_operator, d.external_parent AS direct_parent, d.relationship_type AS direct_relationship,
  d.external_claimed_sites AS direct_sites, d.validation_state AS direct_validation,
  d.source_url AS direct_source_url,
  COALESCE(w.warm_operator, d.direct_operator)                 AS recommended_operator,
  IFF(w.warm_operator IS NOT NULL, 'WARM_INTRO', 'DIRECT')     AS outreach_type,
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
  END                                                          AS operator_rationale
FROM warm w
FULL OUTER JOIN direct1 d ON d.brand = w.brand;

-- ── 7 · target playbook: ICP (0-100) + eligible products + approach + warm intro ────────
CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_TARGET_PLAYBOOK AS
WITH rel AS (  -- dominant relationship + trusted operator share per brand
  SELECT brand,
         MODE(relationship_type)                                           AS dom_rel,
         SUM(IFF(external_operator IS NOT NULL, 1, 0))                      AS op_with_ext,
         SUM(IFF(validation_state IN ('GOLD','CORROBORATED_CLEAN'), 1, 0))  AS op_trusted
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_OPERATOR_INTEL
  GROUP BY brand
),
prod AS (  -- eligible products per business type
  SELECT vertical,
         LISTAGG(product, ' · ') WITHIN GROUP (ORDER BY fit_rank, product)                AS eligible_products,
         LISTAGG(IFF(fit_rank = 1, product, NULL), ' · ') WITHIN GROUP (ORDER BY product)  AS primary_products,
         COUNT(*)                                                                         AS product_count
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_PRODUCT_ELIGIBILITY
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
  FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_BRAND_SOW s
  LEFT JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_NEXT_BEST_ACTION n ON n.brand = s.brand
  LEFT JOIN rel r ON r.brand = s.brand
),
comp AS (
  SELECT base.*,
    -- transparent ICP components, each in [0,1]
    CASE vertical WHEN 'Hotels' THEN 1.0 WHEN 'Luxury / Retail' THEN 1.0
                  WHEN 'F&B / QSR' THEN 0.7 WHEN 'Travel / Mobility' THEN 0.6 ELSE 0.5 END AS c_vertical_fit,
    COALESCE((lg - MIN(lg) OVER ()) / NULLIF(MAX(lg) OVER () - MIN(lg) OVER (), 0), 0)       AS c_gap_value,
    GREATEST(0, LEAST(1, 1 - COALESCE(penetration_pct, 0) / 100.0))                          AS c_whitespace,
    LEAST(1.0, GREATEST(COALESCE(operator_brand_count, 0), COALESCE(parent_group_brand_count, 0)) / 3.0) AS c_warm_intro,
    COALESCE(op_trusted / NULLIF(op_with_ext, 0), 0)                                         AS c_evidence,
    CASE enterprise_flag WHEN 'Y' THEN 1.0 WHEN 'N' THEN 0.3 ELSE 0.5 END                    AS c_enterprise
  FROM base
)
SELECT
  comp.brand, comp.vertical, comp.enterprise_flag, comp.ae_owner,
  comp.served_stores, comp.served_countries, comp.rev_ttm_eur, comp.gap_eur AS gap_value_eur,
  comp.penetration_pct, comp.priority_rank, comp.recommended_action,
  comp.dom_rel AS dominant_relationship, comp.op_with_ext, comp.op_trusted,
  comp.top_cross_brand_operator, comp.operator_brand_count,
  comp.top_parent_group, comp.parent_group_brand_count,
  -- components (exposed for the ICP radar / explainability)
  ROUND(comp.c_vertical_fit, 3) AS c_vertical_fit,
  ROUND(comp.c_gap_value, 3)    AS c_gap_value,
  ROUND(comp.c_whitespace, 3)   AS c_whitespace,
  ROUND(comp.c_warm_intro, 3)   AS c_warm_intro,
  ROUND(comp.c_evidence, 3)     AS c_evidence,
  ROUND(comp.c_enterprise, 3)   AS c_enterprise,
  -- composite ICP (weights sum to 1.00)
  ROUND(100 * (0.25*comp.c_vertical_fit + 0.25*comp.c_gap_value + 0.15*comp.c_whitespace
             + 0.15*comp.c_warm_intro + 0.10*comp.c_evidence + 0.10*comp.c_enterprise), 0) AS icp_score,
  CASE WHEN ROUND(100 * (0.25*comp.c_vertical_fit + 0.25*comp.c_gap_value + 0.15*comp.c_whitespace
                       + 0.15*comp.c_warm_intro + 0.10*comp.c_evidence + 0.10*comp.c_enterprise), 0) >= 70 THEN 'A — Prime'
       WHEN ROUND(100 * (0.25*comp.c_vertical_fit + 0.25*comp.c_gap_value + 0.15*comp.c_whitespace
                       + 0.15*comp.c_warm_intro + 0.10*comp.c_evidence + 0.10*comp.c_enterprise), 0) >= 50 THEN 'B — Strong'
       WHEN ROUND(100 * (0.25*comp.c_vertical_fit + 0.25*comp.c_gap_value + 0.15*comp.c_whitespace
                       + 0.15*comp.c_warm_intro + 0.10*comp.c_evidence + 0.10*comp.c_enterprise), 0) >= 30 THEN 'C — Developing'
       ELSE 'D — Watch' END AS icp_band,
  prod.eligible_products,
  prod.primary_products,
  -- commercial approach: deterministic from relationship + warm intro + evidence (non-conflicting)
  (CASE WHEN comp.dom_rel IS NOT NULL AND comp.op_with_ext > 0 AND comp.op_trusted = 0
        THEN 'Evidence needs review — confirm the operator before committing. ' ELSE '' END
   ||
   CASE comp.dom_rel
     WHEN 'COMPANY_OWNED'    THEN 'Company-owned estate — approach ' || INITCAP(comp.brand) || ' HQ directly for a group-wide rollout (single enterprise decision-maker).'
     WHEN 'MASTER_FRANCHISEE' THEN 'Master-franchised — engage the master franchisee; one national contract can cover the whole network.'
     WHEN 'FRANCHISED'       THEN 'Franchised network — multi-threaded: target the largest franchise operators in-market.'
     WHEN 'SUB_FRANCHISEE'   THEN 'Sub-franchised — target the sub-franchise operators in-market.'
     WHEN 'LICENSEE'         THEN 'Licensed operation — approach the regional licensee.'
     WHEN 'JOINT_VENTURE'    THEN 'Joint-venture operation — engage the JV entity and align both parent interests.'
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
  -- ── recommended operator to contact (+ dossier) — from V_TARGET_OPERATOR ──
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
LEFT JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_TARGET_OPERATOR top ON top.brand = comp.brand;

-- ----------------------------------------------------------------------------
-- V_BRAND_PRIORITY: the director-facing brand priority table + Next-Best-Action
-- explainability, one row per brand. Fuses:
--   V_UNIFIED_BRAND   SoW economics + NBA (priority_rank, recommended_action, confidence)
--   V_TARGET_PLAYBOOK golden dominant_relationship + the 6-factor decomposed ICP score
--                     (vertical fit / gap value / whitespace / warm intro / evidence / enterprise)
--                     + the operator to contact + commercial approach
--   V_CELL_PRIORITY   the brand's #1 priority MARKET (top sized cell by composite)
-- play_type_golden is derived from the GOLDEN relationship (not the UNKNOWN-heavy
-- operating_model), and penetration is capped at 100 (grain: terminals vs sites).
CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_BRAND_PRIORITY AS
WITH top_mkt AS (
    -- #1 market per brand (highest cell composite among SIZED cells) + that cell's footprint, the
    -- rate used to value a NEW store there (realized where we already serve it, else the brand
    -- median), and the external-evidence opportunity band. This is the grain the director row reports.
    SELECT cp.brand,
           cp.country                           AS top_market,
           cp.composite_priority                AS top_market_score,
           cp.operator_name                     AS top_market_operator,
           gc.served_stores                     AS tm_served_stores,
           gc.external_sites                    AS tm_external_sites,
           gc.gap_sites                         AS tm_gap_sites,
           gc.penetration_pct                   AS tm_penetration_pct,
           gc.rpe_used                          AS tm_rpe_used,
           ROUND(gc.gap_value_illustrative_eur) AS top_market_gap_eur,
           ROUND(GREATEST(gc.external_sites_low  - COALESCE(gc.served_stores, 0), 0) * gc.rpe_used) AS tm_opp_low_eur,
           ROUND(GREATEST(gc.external_sites_high - COALESCE(gc.served_stores, 0), 0) * gc.rpe_used) AS tm_opp_high_eur,
           IFF(gc.rev_per_store_eur IS NOT NULL, 'REALIZED', 'BRAND_MEDIAN')                         AS tm_rpe_basis
    FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_CELL_PRIORITY cp
    LEFT JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.MART_GAP_CELL gc
           ON gc.brand = cp.brand AND gc.country = cp.country
    WHERE cp.sized = TRUE
    QUALIFY ROW_NUMBER() OVER (PARTITION BY cp.brand
            ORDER BY cp.composite_priority DESC NULLS LAST, gc.gap_value_illustrative_eur DESC NULLS LAST) = 1
)
SELECT
    ub.brand, ub.vertical, ub.enterprise_flag, ub.ae_owner,
    -- ── the exact brand-priority table columns ──
    ub.priority_rank,                                              -- Priority
    tm.top_market,                                                 -- Market (top, by composite)
    ub.rev_ttm_eur,                                                -- Rev TTM
    tm.tm_served_stores                     AS served_stores,      -- Serv* (top market)
    tm.tm_external_sites                    AS external_sites,     -- Ext*  (top market)
    tm.tm_gap_sites                         AS gap_sites,          -- Gap*  (top market)
    LEAST(tm.tm_penetration_pct, 100)       AS penetration_pct_capped,  -- Pen* (top market, capped)
    (tm.tm_penetration_pct > 100)           AS penetration_over_100,
    tm.tm_rpe_used                          AS rev_per_store_eur,  -- €/store = rate used to value a new store
    tm.top_market_gap_eur                   AS gap_value_eur,      -- Opp.* (top-market illustrative gap €)
    -- brand-wide context (all 21 markets): the ranking basis + the Why panel, never the headline row
    ub.served_stores                        AS brand_total_served,
    ub.external_sites                       AS brand_total_external,
    ub.gap_sites                            AS brand_total_gap,
    ub.gap_value_eur                        AS brand_total_gap_value_eur,
    -- honest sizing band (external evidence range × the valuation rate) + which basis the rate is
    tm.tm_opp_low_eur                       AS top_market_opp_low_eur,
    tm.tm_opp_high_eur                      AS top_market_opp_high_eur,
    tm.tm_rpe_basis                         AS top_market_rpe_basis,
    COALESCE(pb.dominant_relationship, 'UNVERIFIED') AS dominant_relationship,  -- Rel. (golden)
    CASE
        WHEN tm.tm_external_sites IS NULL       THEN 'PENDING_EXTERNAL'
        WHEN COALESCE(tm.tm_gap_sites, 0) > 0   THEN 'ACTIONABLE'
        ELSE 'SATURATED'
    END                                      AS status,            -- Status (top market)
    ub.recommended_action,                                         -- Recommended commercial action
    COALESCE(pb.commercial_approach, ub.recommended_action) AS commercial_approach,
    -- ── Next-Best-Action explainability (decomposed + documented) ──
    CASE
        WHEN pb.dominant_relationship = 'COMPANY_OWNED'                         THEN 'DIRECT_TO_BRAND'
        WHEN pb.dominant_relationship IN ('FRANCHISED','MASTER_FRANCHISEE','SUB_FRANCHISEE','LICENSEE') THEN 'OPERATOR_PLAY'
        WHEN pb.dominant_relationship = 'JOINT_VENTURE'                         THEN 'DIRECT_AND_OPERATOR'
        ELSE COALESCE(ub.play_type, 'UNKNOWN')
    END                                      AS play_type_golden,  -- fixes UNKNOWN operating_model play_type
    ub.evidence_confidence_band, ub.reliability_tier, ub.reliability_score,
    ub.nba_state, ub.sow_state,
    -- the 6-factor decomposed commercial-fit score (already weighted + documented)
    pb.icp_score, pb.icp_band,
    pb.c_vertical_fit, pb.c_gap_value, pb.c_whitespace, pb.c_warm_intro, pb.c_evidence, pb.c_enterprise,
    -- operator route to act on
    pb.recommended_operator, pb.outreach_type, pb.operator_rationale,
    pb.warm_operator, pb.warm_countries, pb.direct_operator, pb.direct_validation,
    ub.op_cells_with_external, ub.op_cells_trusted, ub.op_contradictions, ub.op_cells_needs_review,
    tm.top_market_score, tm.top_market_gap_eur, tm.top_market_operator,
    -- concise human explanation of the priority / NBA
    'Priority #' || ub.priority_rank
      || ': start in ' || COALESCE(INITCAP(tm.top_market), 'n/a')
      || ' (' || COALESCE('€' || TO_VARCHAR(ROUND(tm.top_market_gap_eur)::INT), 'gap pending')
      || ' across ' || COALESCE(TO_VARCHAR(ROUND(tm.tm_gap_sites)::INT), '?') || ' unserved sites)'
      || ' · brand-wide €' || COALESCE(TO_VARCHAR(ROUND(ub.gap_value_eur)::INT), '?')
      || ' over ' || COALESCE(TO_VARCHAR(ub.gap_sites), '?') || ' sites'
      || ' · ' || COALESCE(pb.dominant_relationship, 'relationship unverified')
      || ' (' || CASE
            WHEN pb.dominant_relationship = 'COMPANY_OWNED' THEN 'approach brand HQ direct'
            WHEN pb.dominant_relationship IN ('FRANCHISED','MASTER_FRANCHISEE','SUB_FRANCHISEE','LICENSEE') THEN 'operator play'
            WHEN pb.dominant_relationship = 'JOINT_VENTURE' THEN 'engage the JV'
            ELSE 'validate operator first' END || ')'
      || ' · evidence ' || COALESCE(ub.evidence_confidence_band, 'n/a')
      || ' · €/store ' || COALESCE('€' || TO_VARCHAR(ROUND(tm.tm_rpe_used)::INT), 'n/a')
      || ' (' || COALESCE(tm.tm_rpe_basis, 'n/a') || ')'
      || COALESCE(' · warm intro via ' || pb.warm_operator, '')  AS priority_reason
FROM DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_UNIFIED_BRAND ub
LEFT JOIN DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.V_TARGET_PLAYBOOK pb ON pb.brand = ub.brand
LEFT JOIN top_mkt tm ON tm.brand = ub.brand;
