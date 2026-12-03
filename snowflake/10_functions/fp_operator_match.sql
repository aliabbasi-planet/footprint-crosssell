-- ===========================================================================
-- Operator-name matching helpers. These collapse false-positive "contradictions"
-- where the internal and external records name the SAME operator written
-- differently, so the operator-reconcile marts don't cry conflict over spelling.
--
--   FP_OPERATOR_NORM(name)  strip legal suffixes + corporate/industry/geo noise,
--                           leaving lowercase, space-joined identity tokens
--                           (so "Radisson Hotels ApS Danmark" -> "radisson").
--   FP_TOKEN_OVERLAP(a, b)  TRUE when two normalized names share at least one
--                           significant (>= 3 char) token.
-- ===========================================================================
CREATE OR REPLACE FUNCTION ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FP_OPERATOR_NORM(name STRING)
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

CREATE OR REPLACE FUNCTION ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FP_TOKEN_OVERLAP(a STRING, b STRING)
RETURNS BOOLEAN
LANGUAGE SQL
AS
$$
  ARRAYS_OVERLAP(
    ARRAY_DISTINCT(FILTER(SPLIT(COALESCE(a, ''), ' '), x -> LENGTH(x::string) >= 3)),
    ARRAY_DISTINCT(FILTER(SPLIT(COALESCE(b, ''), ' '), x -> LENGTH(x::string) >= 3))
  )
$$;
