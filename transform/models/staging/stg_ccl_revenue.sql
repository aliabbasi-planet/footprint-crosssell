{{ config(materialized="view") }}

-- Revenue base for the trailing-twelve-month window. Same brand resolution and
-- country filter as the served base, applied to the curated CCL revenue feed.
-- The revenue feed carries the customer name in one column, so it is passed as
-- both operator/account arguments to the resolver.

SELECT
    {{ fp_udf('FP_RESOLVE_BRAND') }}(brand, cust_name, cust_name) AS brand,
    UPPER(TRIM(country))                                          AS country,
    total_revenue,
    value_transactions,
    count_transactions
FROM {{ source('ccl_curated', 'curated_ccl_revenue') }}
WHERE datemonth >= '{{ var("revenue_window_start") }}'
  AND UPPER(TRIM(country)) IN (SELECT country FROM {{ ref('dim_country') }})
