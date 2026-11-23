{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['staging', 'option15']) }}

-- =============================================================================
-- stg_planet_customer_names_opt15  —  distinct normalized names of REAL Planet
-- customers, from CCL revenue (brand + legal name). Used ONLY to validate the
-- SerpAPI is_client flag (is a prospect already a Planet client in OUR data?), so
-- the sister team's flag is corroborated, not trusted blindly. Reference /
-- validation only — never a sizing input. Builds only under tier 'B' (opt15).
-- =============================================================================
with ccl as (
    select brand, cust_name from {{ source('curated', 'curated_ccl_revenue') }}
),

keys as (
    select trim(regexp_replace(upper(brand), '[^A-Z0-9]+', ' ')) as brand_key
    from ccl where brand is not null
    union
    select trim(regexp_replace(upper(cust_name), '[^A-Z0-9]+', ' '))
    from ccl where cust_name is not null
)

select distinct brand_key
from keys
where length(brand_key) >= 3
