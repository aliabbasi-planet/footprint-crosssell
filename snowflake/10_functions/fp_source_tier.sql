-- ===========================================================================
-- FP_SOURCE_TIER -- source-authority tier for a citation URL (brand-aware).
--
--   HIGH   official brand domain, investor/filing, company register, .gov
--   LOW    scrapers / social / blogs / marketing aggregators (flag for review)
--   MEDIUM everything else
--
-- The brand match (a HIGH tier) requires the brand name, de-punctuated, to be at
-- least 5 chars and to appear in the URL -- so a short or generic brand token
-- cannot accidentally promote an unrelated domain.
-- ===========================================================================
CREATE OR REPLACE FUNCTION ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FP_SOURCE_TIER(url STRING, brand STRING)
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
