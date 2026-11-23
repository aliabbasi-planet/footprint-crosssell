-- FIXTURE TEST (hard fail): Option A source gate.
-- Synthetic assertions run through the SAME classifier the models use
-- (footprint_classify_sources) against the tracked registry + publisher policy.
-- Guards: compilations are never relabelled primary, unknown or look-alike
-- publishers require review, a brand domain is primary only for its own
-- merchant, operator sites are operator-scope only, parked / unregistered
-- sources are ineligible, an enabled candidate POI whose publisher is not yet in
-- policy needs review (not auto-admissible), and a primary publisher filed under
-- the quarantined source_id is sent back for review. One row per mismatch.
with assertions as (
    select * from (values
        ('wiki_declared_primary',   'Burger King / King Foods', 'opt_a_filings',         'BRAND_FILING',            'https://en.wikipedia.org/wiki/Example',               'INADMISSIBLE_MISLABELED'),
        ('wiki_compilation',        'Burger King / King Foods', 'opt_a_secondary_leads', 'THIRD_PARTY_COMPILATION', 'https://en.wikipedia.org/wiki/Example',               'QUARANTINED_SECONDARY'),
        ('press_host_ww_prefix',    'Subdued',                  'opt_a_secondary_leads', 'THIRD_PARTY_PRESS',       'https://ww.fashionnetwork.com/news/example,1.html',   'QUARANTINED_SECONDARY'),
        ('counterparty_release',    'Starbucks',                'opt_a_secondary_leads', 'COUNTERPARTY_PRESS',      'https://www.gic.com.sg/newsroom/example/',            'QUARANTINED_SECONDARY'),
        ('unknown_publisher',       'Subdued',                  'opt_a_filings',         'BRAND_PRESS',             'https://www.unknown-publisher.example/ir',            'REQUIRES_REVIEW'),
        ('lookalike_domain',        'Starbucks',                'opt_a_filings',         'BRAND_PRESS',             'https://starbucks.com.lookalike.example/ir',          'REQUIRES_REVIEW'),
        ('brand_domain_other_merchant', 'Marriott',             'opt_a_directories',     'BRAND_DIRECTORY',         'https://www.fourseasons.com/find_a_hotel_or_resort/', 'REQUIRES_REVIEW'),
        ('brand_directory',         'Four Seasons',             'opt_a_directories',     'BRAND_DIRECTORY',         'https://www.fourseasons.com/find_a_hotel_or_resort/', 'ADMISSIBLE_PRIMARY'),
        ('ir_subdomain',            'Starbucks',                'opt_a_filings',         'BRAND_PRESS',             'https://investor.starbucks.com/news/example',         'ADMISSIBLE_PRIMARY'),
        ('register_filing',         'Marriott',                 'opt_a_filings',         'BRAND_FILING',            'https://www.sec.gov/Archives/edgar/data/1/example.htm', 'ADMISSIBLE_REGISTER'),
        ('licensee_site',           'Starbucks',                'opt_a_filings',         'OPERATOR_PUBLISHED',      'https://www.starbucks.com.tr/en/example',             'OPERATOR_SCOPE_ONLY'),
        ('licensee_claims_brand',   'Starbucks',                'opt_a_filings',         'BRAND_PRESS',             'https://www.starbucks.com.tr/en/example',             'REQUIRES_REVIEW'),
        ('multi_issuer_host',       'Burger King / King Foods', 'opt_a_filings',         'BRAND_FILING',            'https://s26.q4cdn.com/1/files/example.pdf',           'REQUIRES_REVIEW'),
        ('parked_licensed_poi',     'Starbucks',                'opt_c_marketplace_poi', 'LICENSED_POI',            'https://app.snowflake.com/marketplace/safegraph/example', 'INELIGIBLE_SOURCE'),
        ('enabled_candidate_poi',   'Starbucks',                'opt_b_google_places',   'LICENSED_POI',            'https://places.googleapis.com/v1/example',            'REQUIRES_REVIEW'),
        ('unregistered_source_id',  'Starbucks',                'not_a_registry_source', 'BRAND_PRESS',             'https://investor.starbucks.com/news/example',         'INELIGIBLE_SOURCE'),
        ('primary_under_leads_id',  'Accor',                    'opt_a_secondary_leads', 'BRAND_PRESS',             'https://press.accor.com/example/',                    'REQUIRES_REVIEW'),
        ('missing_kind',            'Accor',                    'opt_a_filings',         null,                      'https://press.accor.com/example/',                    'REQUIRES_REVIEW')
    ) as t(assertion_id, merchant, source_id, source_kind, source_url, expected_admissibility)
),

classified as (
    {{ footprint_classify_sources('assertions', ref('external_source_registry'), ref('source_publisher_policy')) }}
)

select
    'admissibility_mismatch' as failure,
    assertion_id,
    expected_admissibility,
    source_admissibility,
    admissibility_reason
from classified
where not equal_null(source_admissibility, expected_admissibility)

union all

select
    'classifier_dropped_or_duplicated_rows' as failure,
    null, null, null,
    to_varchar((select count(*) from classified)) || ' classified vs ' || to_varchar((select count(*) from assertions)) || ' fixtures'
where (select count(*) from classified) <> (select count(*) from assertions)
