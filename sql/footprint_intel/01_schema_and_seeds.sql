-- ============================================================================
-- Footprint Intelligence (LIMITED study) — 01: schemas & seeds
-- Branch: footprint_intel_limited
-- Scope: the option1.5 selection — 25 enterprise brands x 21 EU countries.
-- Core/landing layer: DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE
-- Presentation layer: DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE
-- Clean rebuild; opt15/optionA are read-only inspiration (never mutated).
-- All writes land ONLY in the two FOOTPRINT_INTELLIGENCE schemas.
-- ============================================================================

-- DIM_BRAND — the 25 selected enterprise brands + vertical + AE owner.
-- vertical is hardcoded (deterministic, matches the option1.5 grouping); AE owner
-- + enterprise flag are LEFT-joined from the enterprise book (ENTERPRISE_POPULATION).
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND AS
WITH seed(brand, vertical) AS (
  SELECT column1, column2 FROM VALUES
    ('MARRIOTT','Hotels'),('IHG HOTELS','Hotels'),('RADISSON','Hotels'),
    ('SCANDIC HOTELS','Hotels'),('NH HOTEL GROUP','Hotels'),('MANDARIN ORIENTAL','Hotels'),
    ('ROSEWOOD HOTELS','Hotels'),('SOHO HOUSE','Hotels'),('WHITBREAD','Hotels'),
    ('CLERMONT HOTELS','Hotels'),('GLH HOTELS','Hotels'),
    ('STARBUCKS','F&B / QSR'),('BURGER KING','F&B / QSR'),('SSP','F&B / QSR'),
    ('KRISPY KREME','F&B / QSR'),
    ('DOLCE & GABBANA','Luxury / Retail'),('LUXOTTICA','Luxury / Retail'),
    ('SUBDUED','Luxury / Retail'),('FNAC','Luxury / Retail'),('PRINTEMPS','Luxury / Retail'),
    ('SELFRIDGES & CO','Luxury / Retail'),('AMERICAN VINTAGE','Luxury / Retail'),
    ('ISABEL MARANT','Luxury / Retail'),('APM MONACO','Luxury / Retail'),
    ('EUROPCAR','Travel / Mobility')
)
SELECT s.brand,
       s.vertical,
       COALESCE(ep.enterprise_flag,'UNKNOWN')        AS enterprise_flag,
       ep.ae_owner,
       ep.internal_ccc_revenue                       AS book_ccc_revenue_ref
FROM seed s
LEFT JOIN DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.ENTERPRISE_POPULATION ep
       ON UPPER(TRIM(ep.brand)) = s.brand;

-- DIM_COUNTRY — the 21 in-scope Western-European markets (option1.5 EU21).
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY AS
SELECT column1 AS country FROM VALUES
  ('AUSTRIA'),('BELGIUM'),('CZECH REPUBLIC'),('DENMARK'),('FINLAND'),('FRANCE'),
  ('GERMANY'),('GREECE'),('ICELAND'),('IRELAND'),('ITALY'),('LUXEMBOURG'),('MONACO'),
  ('NETHERLANDS'),('NORWAY'),('POLAND'),('PORTUGAL'),('SPAIN'),('SWEDEN'),
  ('SWITZERLAND'),('UNITED KINGDOM');

-- BRAND_COUNTRY_GRID — the full 25 x 21 = 525-cell study grid (every cell in scope).
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.BRAND_COUNTRY_GRID AS
SELECT b.brand, b.vertical, c.country
FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_BRAND b
CROSS JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY c;
