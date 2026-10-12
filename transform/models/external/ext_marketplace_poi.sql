{{ config(materialized='table', enabled=source_tier_enabled('C'), tags=['external', 'parked', 'option_c']) }}

-- =============================================================================
-- Option C — Snowflake Marketplace POI (e.g. SafeGraph / Precisely).  PARKED.
--
-- Disabled until `enabled_source_tiers` includes 'C'. Activation:
--   1. Procurement + Legal approve a Marketplace POI listing subscription
--   2. ACCOUNTADMIN mounts the shared database into the account
--   3. set vars.enabled_source_tiers: ['A','C'] and registry.enabled=true for
--      opt_c_marketplace_poi
--   4. implement the body: read the mounted share, filter to the 9 brands, and
--      aggregate to merchant x country counts matching the contract below.
--
-- Contract (must match int_external_footprint):
--   merchant, country, country_raw, external_units, value_qualifier, granularity,
--   source_id, source_kind, source_name, source_url, as_of_period, as_of_basis,
--   source_tier, review_state
-- Licensed POI rows are classified LICENSED_POI and still need a publisher
-- policy + human review before they can qualify (macros/footprint_evidence.sql).
-- =============================================================================
select
    cast(null as varchar)         as merchant,
    cast(null as varchar)         as country,
    cast(null as varchar)         as country_raw,
    cast(null as number)          as external_units,
    cast('AS_PUBLISHED' as varchar) as value_qualifier,
    cast('location' as varchar)   as granularity,
    'opt_c_marketplace_poi'       as source_id,
    cast('LICENSED_POI' as varchar) as source_kind,
    cast('Marketplace POI share' as varchar) as source_name,
    cast(null as varchar)         as source_url,
    cast(null as varchar)         as as_of_period,
    cast('RETRIEVAL_DATE' as varchar) as as_of_basis,
    cast('C' as varchar)          as source_tier,
    cast('UNREVIEWED' as varchar) as review_state
where false
