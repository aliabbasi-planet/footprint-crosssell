{{ config(materialized='table', tags=['external', 'option_a']) }}

-- Option A (ACTIVE): brand-published / regulatory-filing footprint counts.
-- Source rows are version-controlled in the ext_country_units seed and PR-reviewed.
-- Each row carries its OWN registry source_id and declared source_kind (no
-- hard-coded id), so the registry gate in int_external_footprint is real and
-- third-party compilations stay identifiable as quarantined leads.
-- No scraping, no paid API, no model free-recall.
select
    merchant,
    {{ normalize_country('country') }}  as country,
    country                             as country_raw,
    external_units,
    value_qualifier,
    granularity,
    source_id,
    source_kind,
    source_name,
    source_url,
    as_of_period,
    as_of_basis,
    source_tier,
    review_state
from {{ ref('ext_country_units') }}
where external_units is not null
