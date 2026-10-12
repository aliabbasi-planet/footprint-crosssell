-- FIXTURE TEST (hard fail): set-based country coverage and its regression gates.
-- Synthetic merchants run through the SAME macro the model uses
-- (footprint_country_set_coverage). Encodes:
--   * Synthetic incompatible-count pattern: more served countries than the
--     published total, quarantined list -> no percentage or global gap count.
--     No fixture below reproduces a merchant's private served-country list.
--   * partial admissible list with CHINA unserved -> CHINA kept as a known gap,
--     global whitespace NULL (never inferred from count subtraction).
--   * complete reconciled list -> coverage = |served n list| / |list|, review
--     state disclosed; served countries outside a complete list -> not comparable.
--   * lower-bound totals, mixed as-of dates or mixed admissibility -> partial.
--   * no list -> unknown, not zero.
with merchants as (
    select * from (values ('SyntheticMismatch'), ('PartialChina'), ('CompletePending'), ('CompleteReviewed'),
                          ('LowerBound'), ('ScopeMismatch'), ('MixedAsOf'), ('MixedAdmissibility'), ('NoList'))
        as t(merchant)
),

list_rows as (
    select * from (values
        ('SyntheticMismatch',  'COUNTRY_A', 7, 'QUARANTINED_SECONDARY', 'UNREVIEWED', '2024-12-31'),
        ('SyntheticMismatch',  'COUNTRY_B', 1, 'QUARANTINED_SECONDARY', 'UNREVIEWED', '2024-12-31'),
        ('PartialChina',       'ITALY',  10, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2025-12-31'),
        ('PartialChina',       'CHINA',   5, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2025-12-31'),
        ('CompletePending',    'FRANCE',  2, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('CompletePending',    'ITALY',   1, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('CompletePending',    'SPAIN',   1, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('CompleteReviewed',   'FRANCE',  2, 'ADMISSIBLE_REGISTER',   'APPROVED',   '2026-10-01'),
        ('CompleteReviewed',   'ITALY',   1, 'ADMISSIBLE_REGISTER',   'APPROVED',   '2026-10-01'),
        ('CompleteReviewed',   'SPAIN',   1, 'ADMISSIBLE_REGISTER',   'APPROVED',   '2026-10-01'),
        ('LowerBound',         'FRANCE',  2, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('LowerBound',         'ITALY',   1, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('ScopeMismatch',      'FRANCE',  2, 'ADMISSIBLE_PRIMARY',    'APPROVED', '2026-10-01'),
        ('ScopeMismatch',      'ITALY',   1, 'ADMISSIBLE_PRIMARY',    'APPROVED', '2026-10-01'),
        ('MixedAsOf',          'FRANCE',  2, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('MixedAsOf',          'ITALY',   1, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2025-12-31'),
        ('MixedAdmissibility', 'FRANCE',  2, 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('MixedAdmissibility', 'ITALY',   1, 'QUARANTINED_SECONDARY', 'UNREVIEWED', '2026-10-01')
    ) as t(merchant, country, units, source_admissibility, review_state, as_of_period)
),

brand_totals as (
    select t.*, iff(merchant in ('CompleteReviewed', 'ScopeMismatch'), 'APPROVED_COMPLETE', 'NOT_REVIEWED')
        as country_list_completeness_status
    from (values
        ('SyntheticMismatch',   8, 'AS_PUBLISHED', 'QUARANTINED_SECONDARY',  3, 'AS_PUBLISHED', 'QUARANTINED_SECONDARY', 'UNREVIEWED', '2024-12-31'),
        ('PartialChina',      100, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',    13, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2025-12-31'),
        ('CompletePending',     4, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',     3, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('CompleteReviewed',    4, 'AS_PUBLISHED', 'ADMISSIBLE_REGISTER',    3, 'AS_PUBLISHED', 'ADMISSIBLE_REGISTER',   'APPROVED',   '2026-10-01'),
        ('LowerBound',          3, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',     2, 'LOWER_BOUND',  'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('ScopeMismatch',       3, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',     2, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',    'APPROVED', '2026-10-01'),
        ('MixedAsOf',           3, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',     2, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('MixedAdmissibility',  3, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',     2, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01'),
        ('NoList',             50, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',    10, 'AS_PUBLISHED', 'ADMISSIBLE_PRIMARY',    'UNREVIEWED', '2026-10-01')
    ) as t(merchant, brand_total_units, brand_units_qualifier, brand_units_admissibility,
           brand_total_countries, brand_countries_qualifier, brand_countries_admissibility,
           brand_countries_review_state, brand_as_of_period)
),

served as (
    select 'SyntheticMismatch' as merchant, value::varchar as country
    from table(flatten(input => parse_json('["COUNTRY_A","COUNTRY_C","COUNTRY_D","COUNTRY_E","COUNTRY_F"]')))
    union all
    select * from (values
        ('PartialChina', 'ITALY'),
        ('CompletePending', 'FRANCE'), ('CompletePending', 'ITALY'),
        ('CompleteReviewed', 'FRANCE'), ('CompleteReviewed', 'ITALY'),
        ('LowerBound', 'FRANCE'),
        ('ScopeMismatch', 'FRANCE'), ('ScopeMismatch', 'GERMANY'),
        ('MixedAsOf', 'FRANCE'),
        ('MixedAdmissibility', 'FRANCE'),
        ('NoList', 'FRANCE')
    ) as t(merchant, country)
),

expected as (
    select * from (values
        ('SyntheticMismatch',  'QUARANTINED_LIST', 'NOT_AVAILABLE_QUARANTINED_LIST',         null::number(5,1), null::number, null::number, null::varchar, true,   5, 2, 1, 1, 50.0, 'QUARANTINED_SECONDARY'),
        ('PartialChina',       'PARTIAL_LIST',     'NOT_AVAILABLE_PARTIAL_LIST',             null,              null,         1,            'CHINA',       false,  1, 2, 1, 1, 50.0, 'ADMISSIBLE'),
        ('CompletePending',    'PARTIAL_LIST',     'NOT_AVAILABLE_PARTIAL_LIST',             null,              null,         1,            'SPAIN',       false,  2, 3, 2, 1, 66.7, 'ADMISSIBLE'),
        ('CompleteReviewed',   'COMPLETE_LIST',    'SUPPORTED_COMPLETE_LIST_REVIEWED',       66.7,              1,            1,            'SPAIN',       false,  2, 3, 2, 1, 66.7, 'ADMISSIBLE'),
        ('LowerBound',         'PARTIAL_LIST',     'NOT_AVAILABLE_PARTIAL_LIST',             null,              null,         1,            'ITALY',       false,  1, 2, 1, 1, 50.0, 'ADMISSIBLE'),
        ('ScopeMismatch',      'COMPLETE_LIST',    'NOT_COMPARABLE_SCOPE',                   null,              null,         1,            'ITALY',       false,  2, 2, 1, 1, 50.0, 'ADMISSIBLE'),
        ('MixedAsOf',          'PARTIAL_LIST',     'NOT_AVAILABLE_PARTIAL_LIST',             null,              null,         1,            'ITALY',       false,  1, 2, 1, 1, 50.0, 'ADMISSIBLE'),
        ('MixedAdmissibility', 'PARTIAL_LIST',     'NOT_AVAILABLE_PARTIAL_LIST',             null,              null,         0,            null,          false,  1, 2, 1, 1, 50.0, 'MIXED_ADMISSIBLE_AND_SECONDARY'),
        ('NoList',             'NO_COUNTRY_LIST',  'NOT_AVAILABLE_NO_LIST',                  null,              null,         null,         null,          false,  1, 0, null, null, null, 'NONE')
    ) as t(merchant, country_list_status, country_coverage_status, country_coverage_pct,
           country_whitespace_count, listed_unserved_country_count, listed_unserved_countries,
           served_exceeds_published_countries, served_countries,
           observed_list_country_count, served_in_observed_list, listed_unserved_in_observed_list,
           observed_list_coverage_pct, observed_list_admissibility)
),

actual as (
    {{ footprint_country_set_coverage('merchants', 'list_rows', 'brand_totals', 'served') }}
)

select
    'coverage_mismatch' as failure,
    e.merchant,
    e.country_list_status       as expected_list_status,
    a.country_list_status       as actual_list_status,
    e.country_coverage_status   as expected_coverage_status,
    a.country_coverage_status   as actual_coverage_status,
    e.country_coverage_pct      as expected_pct,
    a.country_coverage_pct      as actual_pct,
    a.country_whitespace_count  as actual_whitespace,
    a.listed_unserved_country_count as actual_listed_unserved,
    a.listed_unserved_countries as actual_listed_unserved_countries,
    a.observed_list_country_count   as actual_observed_list_count,
    a.observed_list_coverage_pct    as actual_observed_list_pct,
    a.observed_list_admissibility   as actual_observed_list_admissibility
from expected e
left join actual a
    on a.merchant = e.merchant
where a.merchant is null
   or not equal_null(a.country_list_status, e.country_list_status)
   or not equal_null(a.country_coverage_status, e.country_coverage_status)
   or not equal_null(a.country_coverage_pct, e.country_coverage_pct)
   or not equal_null(a.country_whitespace_count, e.country_whitespace_count)
   or not equal_null(a.listed_unserved_country_count, e.listed_unserved_country_count)
   or not equal_null(a.listed_unserved_countries, e.listed_unserved_countries)
   or not equal_null(a.served_exceeds_published_countries, e.served_exceeds_published_countries)
   or not equal_null(a.served_countries, e.served_countries)
   or not equal_null(a.observed_list_country_count, e.observed_list_country_count)
   or not equal_null(a.served_in_observed_list, e.served_in_observed_list)
   or not equal_null(a.listed_unserved_in_observed_list, e.listed_unserved_in_observed_list)
   or not equal_null(a.observed_list_coverage_pct, e.observed_list_coverage_pct)
   or not equal_null(a.observed_list_admissibility, e.observed_list_admissibility)
   or a.country_coverage_pct > 100
   or a.observed_list_coverage_pct > 100

union all

select
    'unexpected_merchant_row', a.merchant, null, a.country_list_status, null, a.country_coverage_status,
    null, a.country_coverage_pct, a.country_whitespace_count, a.listed_unserved_country_count, a.listed_unserved_countries,
    a.observed_list_country_count, a.observed_list_coverage_pct, a.observed_list_admissibility
from actual a
left join expected e
    on e.merchant = a.merchant
where e.merchant is null
