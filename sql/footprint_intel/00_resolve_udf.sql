-- ============================================================================
-- Footprint Intelligence (LIMITED) — 00: brand-resolution UDF (our own copy)
-- FP_RESOLVE_BRAND25 resolves a CCL row (brand + customer_name + account text) to
-- one of the 25 canonical brands, including operator/banner mapping
-- (Holdur->Europcar, GrandOptical/SunglassHut->Luxottica, Sheraton/Westin->Marriott,
-- Premier Inn->Whitbread, ...). NULL = not one of the 25. Timpson excluded.
-- This is footprint_intel's OWN resolution logic — no dependency on any other
-- schema. Evolve the mappings here as resolution improves.
-- ============================================================================
CREATE OR REPLACE FUNCTION DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_RESOLVE_BRAND25(BRAND VARCHAR, CUST VARCHAR, ACCT VARCHAR)
RETURNS VARCHAR
LANGUAGE SQL
COMMENT='Resolves a CCL row to one of the 25 Group-A canonical brands incl. operator/banner mapping. NULL = not one of the 25. footprint_intel owned copy.'
AS $$
  (SELECT CASE
    WHEN tt LIKE '%timpson%' THEN NULL
    WHEN tt LIKE '%marriott%' OR tt LIKE '%ritz-carlton%' OR tt LIKE '%ritz carlton%' OR tt LIKE '%sheraton%' OR tt LIKE '%westin%' OR tt LIKE '%st. regis%' OR tt LIKE '%st regis%' OR tt LIKE '%le meridien%' OR tt LIKE '%le méridien%' OR tt LIKE '%renaissance hotel%' OR tt LIKE '%courtyard%' OR tt LIKE '%residence inn%' OR tt LIKE '%four points%' OR tt LIKE '%autograph%' OR tt LIKE '%moxy%' OR tt LIKE '%ac hotel%' OR tt LIKE '%aloft%' OR tt LIKE '%w hotel%' OR tt LIKE '%bulgari hotel%' OR tt LIKE '%edition hotel%' OR tt LIKE '%delta hotels%' THEN 'MARRIOTT'
    WHEN tt LIKE '%intercontinental%' OR tt LIKE '%holiday inn%' OR tt LIKE '%hiex%' OR tt LIKE '%crowne plaza%' OR tt LIKE '%kimpton%' OR tt LIKE '%hotel indigo%' OR tt LIKE '%staybridge%' OR tt LIKE '%candlewood%' OR tt LIKE '% voco%' OR tt LIKE '%regent hotel%' OR tt LIKE '%even hotel%' OR tt LIKE '%hualuxe%' OR tt LIKE '%ihg%' THEN 'IHG HOTELS'
    WHEN tt LIKE '%radisson%' OR tt LIKE '%park inn%' OR tt LIKE '%country inn%' OR tt LIKE '%art''otel%' OR tt LIKE '%prizeotel%' THEN 'RADISSON'
    WHEN tt LIKE '%scandic%' THEN 'SCANDIC HOTELS'
    WHEN tt LIKE '%nh collection%' OR tt LIKE '%nhow%' OR tt LIKE '%nh hotel%' THEN 'NH HOTEL GROUP'
    WHEN tt LIKE '%mandarin oriental%' THEN 'MANDARIN ORIENTAL'
    WHEN tt LIKE '%rosewood%' THEN 'ROSEWOOD HOTELS'
    WHEN tt LIKE '%soho house%' OR tt LIKE '%soho works%' OR tt LIKE '%mollie''s%' THEN 'SOHO HOUSE'
    WHEN tt LIKE '%premier inn%' OR tt LIKE '%whitbread%' OR tt LIKE '%beefeater%' OR tt LIKE '%brewers fayre%' OR tt LIKE '%table table%' OR tt LIKE '%cookhouse%' THEN 'WHITBREAD'
    WHEN tt LIKE '%clermont%' OR tt LIKE '%amba hotel%' THEN 'CLERMONT HOTELS'
    WHEN tt LIKE '%glh%' OR tt LIKE '%guoman%' OR tt LIKE '%thistle%' OR tt LIKE '%every hotel%' OR tt LIKE '%the tower hotel%' THEN 'GLH HOTELS'
    WHEN tt LIKE '%starbucks%' THEN 'STARBUCKS'
    WHEN tt LIKE '%burger king%' OR tt LIKE '%king food%' OR tt LIKE '%burgerking%' THEN 'BURGER KING'
    WHEN tt LIKE '%krispy kreme%' THEN 'KRISPY KREME'
    WHEN tt LIKE '%ssp %' OR tt LIKE '%ssp|%' OR tt LIKE '%select service partner%' THEN 'SSP'
    WHEN tt LIKE '%dolce & gabbana%' OR tt LIKE '%dolce gabbana%' OR tt LIKE '%dolce e gabbana%' OR tt LIKE '%dolce and gabbana%' OR tt LIKE '%d&g%' THEN 'DOLCE & GABBANA'
    WHEN tt LIKE '%sunglass hut%' OR tt LIKE '%luxottica%' OR tt LIKE '%lenscrafters%' OR tt LIKE '%grandoptical%' OR tt LIKE '%grand optical%' OR tt LIKE '%david clulow%' OR tt LIKE '%salmoiraghi%' OR tt LIKE '%pearle%' OR tt LIKE '%lexum%' OR tt LIKE '%vision express%' THEN 'LUXOTTICA'
    WHEN tt LIKE '%subdued%' THEN 'SUBDUED'
    WHEN tt LIKE '%fnac%' OR tt LIKE '%darty%' THEN 'FNAC'
    WHEN tt LIKE '%europcar%' OR tt LIKE '%holdur%' OR tt LIKE '%höldur%' OR tt LIKE '%bilaleiga%' OR tt LIKE '%goldcar%' OR tt LIKE '%interrent%' OR tt LIKE '%ubeeqo%' THEN 'EUROPCAR'
    WHEN tt LIKE '%printemps%' THEN 'PRINTEMPS'
    WHEN tt LIKE '%selfridges%' THEN 'SELFRIDGES & CO'
    WHEN tt LIKE '%american vintage%' THEN 'AMERICAN VINTAGE'
    WHEN tt LIKE '%isabel marant%' THEN 'ISABEL MARANT'
    WHEN tt LIKE '%apm monaco%' THEN 'APM MONACO'
    ELSE NULL END
  FROM (SELECT LOWER(COALESCE(brand,'')||' | '||COALESCE(cust,'')||' | '||COALESCE(acct,'')) AS tt))
$$;
