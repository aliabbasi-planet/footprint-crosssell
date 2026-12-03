{{ config(alias="INT_BRAND_OPERATOR") }}

-- The single published operator per brand x country: rank-1 of the roster. Kept
-- as its own model so every downstream mart/view reads one clean winner row per
-- cell and never has to re-apply the roster ranking.

SELECT
    brand, country, operator_name, relationship_type, parent_group, claimed_sites, as_of_year,
    n_independent_sources, n_candidates AS n_operator_clusters, external_reliability, source_tier,
    confidence_score, confidence_band, validation_state, franchisor_risk, high_confidence, source_category, source_url
FROM {{ ref('int_operator_candidates') }}
WHERE is_published_winner
