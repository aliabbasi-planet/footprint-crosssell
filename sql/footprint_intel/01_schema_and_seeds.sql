-- ============================================================================
-- Footprint Intelligence (LIMITED study) — 01: schemas & seeds
-- Branch: footprint_intel_limited
-- Scope: the option1.5 selection — 25 enterprise brands x 21 EU countries.
-- Core/landing layer: DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE
-- Presentation layer: DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE
-- Clean rebuild; opt15/optionA are read-only inspiration (never mutated).
-- All writes land ONLY in the two FOOTPRINT_INTELLIGENCE schemas.
-- ============================================================================

-- DIM_ENTERPRISE — AE owner + enterprise flag + internal book-revenue reference per
-- brand. Our OWN seed (sourced once from the enterprise book / CRM; no runtime
-- dependency on any other schema). Update here as commercial ownership changes.
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_ENTERPRISE
  (brand, enterprise_flag, ae_owner, internal_ccc_revenue) AS
SELECT column1, column2, column3, column4 FROM VALUES
  ('AMERICAN VINTAGE','N','Martin Cockell',0),
  ('APM MONACO','Y','Pamela Palaco',748),
  ('BURGER KING','N','Gustav Fridén',0),
  ('CLERMONT HOTELS','UNKNOWN',NULL,NULL),
  ('DOLCE & GABBANA','N','Paolo Greppi',0),
  ('EUROPCAR','Y','Thomas Lindberg',844574),
  ('FNAC','N','Carmen Martinez de Miguel',0),
  ('GLH HOTELS','Y','Matthew Camille',1094),
  ('IHG HOTELS','Y','Francesca Guido',361029),
  ('ISABEL MARANT','Y','Blandine Pyskir',552),
  ('KRISPY KREME','N',NULL,1906),
  ('LUXOTTICA','Y','Martin Cockell',767),
  ('MANDARIN ORIENTAL','UNKNOWN',NULL,NULL),
  ('MARRIOTT','Y','Reza Ali Khan',718366),
  ('NH HOTEL GROUP','Y','Francisco Martinez',40752),
  ('PRINTEMPS','N','Blandine Pyskir',0),
  ('RADISSON','Y','Francesca Guido',837642),
  ('ROSEWOOD HOTELS','N','Francisco Martinez',0),
  ('SCANDIC HOTELS','Y','Gustav Fridén',5314),
  ('SELFRIDGES & CO','N','Matthew Camille',0),
  ('SOHO HOUSE','Y','Matthew Camille',364126),
  ('SSP','Y','Stephen Isaac',126697),
  ('STARBUCKS','Y','Stephen Isaac',249740),
  ('SUBDUED','Y','Francesca Bertolino',3850),
  ('WHITBREAD','Y','Martin Cockell',167418);

-- DIM_BRAND — the 25 selected enterprise brands + vertical + AE owner.
-- vertical is hardcoded (deterministic, matches the option1.5 grouping); AE owner
-- + enterprise flag are LEFT-joined from our own DIM_ENTERPRISE seed.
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
LEFT JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_ENTERPRISE ep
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
