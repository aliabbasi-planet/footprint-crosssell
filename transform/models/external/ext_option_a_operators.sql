{{ config(materialized='table', tags=['external', 'option_a']) }}

-- Option A (ACTIVE): operator / franchisee mapping from public registers and
-- brand disclosures — "who runs this brand in this country, and does Planet
-- already have that relationship?". This is the commercial unlock: it turns a
-- footprint gap into a named counterparty and a warm/cold flag.
-- Each row carries its own registry source_id and declared source_kind.
-- planet_existing_relationship is a hand-entered seed flag that has never been
-- corroborated against internal data: downstream it is labelled
-- UNCORROBORATED_SEED_FLAG, never evidence of a relationship.
select
    merchant,
    {{ normalize_country('country') }}      as country,
    operator_name,
    operator_role,
    planet_existing_relationship,
    evidence,
    source_id,
    source_kind,
    source_name,
    source_url,
    as_of_period,
    as_of_basis,
    review_state
from {{ ref('ext_operator_map') }}
