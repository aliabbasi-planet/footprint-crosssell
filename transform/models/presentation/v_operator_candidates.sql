{{ config(alias="V_OPERATOR_CANDIDATES") }}

-- The full operator roster per brand x country: one row per distinct operator we
-- found, ranked. operator_rank = 1 is the operator we publish (equals
-- MART_OPERATOR_INTEL.external_operator); higher ranks are the other operators
-- found, each with its own confidence band and validation state so the apps can
-- show them as lower-confidence alternates. This is what lets a franchised market
-- surface every franchisee we saw, not just the winner.

SELECT
    c.brand, b.vertical, c.country,
    c.operator_rank,
    c.is_published_winner,
    c.candidate_role,
    c.operator_name, c.relationship_type, c.parent_group,
    c.claimed_sites, c.as_of_year,
    c.n_independent_sources,
    c.n_candidates,
    (c.n_candidates >= 2) AS multi_operator_cell,
    c.external_reliability, c.source_tier,
    c.confidence_score, c.confidence_band,
    c.validation_state, c.franchisor_risk, c.high_confidence,
    c.source_category,
    (c.validation_state = 'VERIFIED_INTERNAL') AS is_verified_internal,
    c.source_url
FROM {{ ref('int_operator_candidates') }} c
LEFT JOIN {{ ref('dim_brand') }} b ON b.brand = c.brand
