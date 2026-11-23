-- ============================================================================
-- 08_fx_rates.sql  —  Option 1.5 dated FX rates (USD->EUR etc.), opt15 only
--
-- Run as SCH_FULL_DEV_AAB. Lives ONLY in DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.
--
-- Apollo org-enrich returns annual_revenue in USD. The footprint/mid-market marts want
-- EUR. This table carries DATED reference rates with provenance so any USD->EUR figure is
-- reproducible and auditable (never a guessed or undated conversion). Populated by the
-- enrichment n8n workflow's "Fetch FX" node from Frankfurter (ECB reference rates, no key)
-- once per run; the Build-record node converts using the same dated rate and stamps the
-- source_url + rate_date on the converted value. Non-sizing: revenue stays a LEAD HINT.
-- ============================================================================
USE ROLE SCH_FULL_DEV_AAB;
USE WAREHOUSE DATA_SCIENCE;

CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FX_RATES (
    base_ccy       VARCHAR        COMMENT 'ISO base currency (the FROM currency, e.g. USD)',
    quote_ccy      VARCHAR        COMMENT 'ISO quote currency (the TO currency, e.g. EUR)',
    rate           FLOAT          COMMENT '1 base_ccy = <rate> quote_ccy on rate_date',
    rate_date      DATE           COMMENT 'The reference date the rate applies to (ECB publication date)',
    source_url     VARCHAR        COMMENT 'Resolvable endpoint the rate was retrieved from (provenance)',
    source_name    VARCHAR        DEFAULT 'Frankfurter (ECB euro reference rates)',
    provider       VARCHAR        DEFAULT 'frankfurter.app',
    as_of_basis    VARCHAR        DEFAULT 'RATE_DATE',
    retrieved_at   TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    CONSTRAINT pk_fx_rates PRIMARY KEY (base_ccy, quote_ccy, rate_date)
)
COMMENT = 'Option 1.5 dated FX reference rates (ECB via Frankfurter) for auditable USD->EUR conversion of lead-hint revenue. Non-sizing.';
