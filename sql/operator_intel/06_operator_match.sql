-- ============================================================================
-- Operator Intelligence — 06: operator-name matching helpers (golden-data hardening)
-- ----------------------------------------------------------------------------
-- Collapses false-positive "contradictions" where internal and external actually
-- name the SAME operator written differently. Used by SP_OP_RECONCILE (04):
--   FP_OPERATOR_NORM(name)   strip legal suffixes + corporate/industry/geo noise -> identity tokens
--   FP_TOKEN_OVERLAP(a, b)   TRUE if two normalized names share a significant (len>=3) token
--   DIM_OPERATOR_ALIAS       curated acronym/parent equivalences token overlap cannot catch
--                            (SSP = Select Service Partner; NH Hotel Group = Minor Hotels)
--   FP_ALIAS_CANON(norm)     map a normalized name to its canonical group via DIM_OPERATOR_ALIAS
-- Native Snowflake only; read-only on business data.
-- ============================================================================

-- Normalize an operator / parent name to its identity tokens (lowercase, space-joined).
CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_OPERATOR_NORM(name STRING)
RETURNS STRING
LANGUAGE SQL
AS
$$
  TRIM(REGEXP_REPLACE(
    REGEXP_REPLACE(
      REGEXP_REPLACE(LOWER(COALESCE(name, '')), '[^a-z0-9]+', ' '),
      '\\b(the|and|of|a|und|et|y|gmbh|ag|sa|sas|sarl|sl|slu|spa|srl|bv|nv|plc|ltd|ltda|limited|llc|inc|incorporated|corp|corporation|co|kg|kgaa|oy|oyj|ab|as|asa|aps|sro|zoo|holding|holdings|group|groupe|grupo|gruppe|groep|international|intl|company|companies|enterprise|enterprises|worldwide|global|europe|european|emea|iberia|nordic|nordics|hq|headquarters|hotels|hotel|hoteles|hoteis|resorts|resort|restaurants|restaurant|restauration|coffee|cafe|cafes|retail|stores|store|shop|foods|food|catering|france|francaise|deutschland|germany|espana|spain|italia|italy|portugal|nederland|netherlands|belgium|belgique|belgie|osterreich|austria|suisse|switzerland|schweiz|svizzera|polska|poland|danmark|denmark|norge|norway|sverige|sweden|suomi|finland|ireland|eire|luxembourg|monaco|iceland|island|greece|hellas|ellada|czech|czechia|cesko|uk|britain|gb|americas|america|usa|us)\\b',
      ' '
    ),
    '\\s+', ' '
  ))
$$;

-- TRUE when two normalized names share at least one significant (>=3 char) token.
CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_TOKEN_OVERLAP(a STRING, b STRING)
RETURNS BOOLEAN
LANGUAGE SQL
AS
$$
  ARRAYS_OVERLAP(
    ARRAY_DISTINCT(FILTER(SPLIT(COALESCE(a, ''), ' '), x -> LENGTH(x::string) >= 3)),
    ARRAY_DISTINCT(FILTER(SPLIT(COALESCE(b, ''), ' '), x -> LENGTH(x::string) >= 3))
  )
$$;

-- Curated equivalences for acronym / parent-brand pairs token overlap cannot resolve.
-- variant_norm MUST be the FP_OPERATOR_NORM() output of a surface form.
CREATE OR REPLACE TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_ALIAS (
  variant_norm STRING,
  canonical    STRING,
  note         STRING
) AS
SELECT column1, column2, column3 FROM VALUES
  ('nh',                     'NH_MINOR',   'NH Hotel Group is operated by Minor Hotels'),
  ('minor',                  'NH_MINOR',   'Minor Hotels = NH Hotel Group parent'),
  ('ssp',                    'SSP_SELECT', 'SSP Group = Select Service Partner'),
  ('select service partner', 'SSP_SELECT', 'Select Service Partner = SSP Group')
AS t(column1, column2, column3);

-- Map a normalized name to its canonical group (falls back to the input when no alias).
CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_ALIAS_CANON(norm STRING)
RETURNS STRING
LANGUAGE SQL
AS
$$
  COALESCE(
    (SELECT a.canonical FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_ALIAS a
      WHERE a.variant_norm = norm LIMIT 1),
    norm
  )
$$;
