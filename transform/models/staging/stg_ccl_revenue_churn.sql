{{ config(materialized="view") }}

-- Single-source "served" lane: the commercial team's headline count, reproduced
-- exactly. Distinct 3C UIDs from the CCL revenue-churn fact at the latest COMPLETED
-- month (ignores the current partial month and any forward projections). Brand and
-- country are matched literally (normalized case/trim) -- no banner resolution --
-- so the number mirrors a direct `WHERE brand = '...'` query, and it is scoped to
-- the in-scope markets so it aligns to the grid. This is deliberately a DIFFERENT
-- definition from the multisource served backbone (stg_ccl_customer): all sources,
-- distinct address. The two sit side by side; neither overwrites the other.

WITH latest_month AS (
    -- The last completed month present, so this tracks the commercial headline
    -- (e.g. 2026-11-01 while the current month is still in progress). Named
    -- latest_month, not asof -- ASOF is a reserved word (ASOF JOIN) in Snowflake.
    SELECT MAX(calendar_date) AS d
    FROM {{ source('ccl_curated', 'curated_ccl_revenue_churn') }}
    WHERE calendar_date < DATE_TRUNC('month', CURRENT_DATE())
)

SELECT
    UPPER(TRIM(c.brand))   AS brand,
    UPPER(TRIM(c.country)) AS country,
    c.uid
FROM {{ source('ccl_curated', 'curated_ccl_revenue_churn') }} c
CROSS JOIN latest_month
WHERE c.data_source = '3C'
  AND c.calendar_date = latest_month.d
  AND UPPER(TRIM(c.country)) IN (SELECT country FROM {{ ref('dim_country') }})
