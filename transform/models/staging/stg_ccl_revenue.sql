-- Location-level revenue by PRODUCT — Planet's realised economics.
-- Clean passthrough: attribution to a PoC merchant happens downstream in
-- int_value_benchmark (legacy) and int_revenue_uid_product_month (v2), which join
-- on UID to the corrected int_brand_resolution. source_system is kept so the
-- source-native UID is never separated from the system that issued it. No
-- currency or net/gross column exists upstream: amounts are unverified EUR.
select
    source_system,
    uid,
    brand,
    country,
    product,
    datemonth,
    total_revenue,
    value_transactions,
    count_transactions
{% if footprint_is_candidate_target() %}
from {{ source('candidate_baseline', 'baseline_v0_ccl_revenue') }}
{% else %}
from {{ source('curated', 'curated_ccl_revenue') }}
{% endif %}
where uid is not null
