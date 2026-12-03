{{ config(materialized="view") }}

-- Served-site base. Every CCL customer row is resolved to one of the enterprise
-- brands (FP_RESOLVE_BRAND is the native banner/operator -> brand UDF) and
-- restricted to the in-scope countries. Brand may come back NULL when a row
-- matches no enterprise brand; the downstream models decide whether to drop it,
-- so the cleaning stays here and the business rules stay there.

SELECT
    {{ fp_udf('FP_RESOLVE_BRAND') }}(brand, customer_name, sf_account_name) AS brand,
    UPPER(TRIM(country))                                                    AS country,
    TRIM(sf_account_name)                                                   AS operator,
    sf_account_id,
    address,
    uid,
    city
FROM {{ source('ccl_datamart', 'dim_ccl_customer') }}
WHERE UPPER(TRIM(country)) IN (SELECT country FROM {{ ref('dim_country') }})
