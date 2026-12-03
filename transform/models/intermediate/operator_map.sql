{{ config(alias="OPERATOR_MAP") }}

-- The operating entities (Salesforce account names) we already serve, per
-- brand x country. Generic/placeholder accounts are stripped so only real
-- operators remain. This is "who we serve" at the operator grain, and is the
-- basis for both the warm-intro logic and the operator-resolution dimension.

SELECT
    brand,
    country,
    operator,
    COUNT(DISTINCT address) AS sites,
    COUNT(DISTINCT uid)     AS terminals,
    TRUE                    AS planet_already_serves
FROM {{ ref('stg_ccl_customer') }}
WHERE brand IS NOT NULL
  AND operator IS NOT NULL
  AND operator <> ''
  AND NOT (
        UPPER(operator) LIKE '%GENERIC ACCOUNT%'
     OR UPPER(operator) LIKE '%DO NOT DELETE%'
     OR UPPER(operator) LIKE 'INDIRECT (%'
     OR UPPER(operator) LIKE 'GENERIC%'
  )
GROUP BY brand, country, operator
