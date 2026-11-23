{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_net_new_prospects_opt15  —  reconcile SerpAPI prospects against the REAL
-- Planet client base (CCL names, our data) so the sister team's is_client flag is
-- VALIDATED, not trusted blindly.
--
--   ALREADY_A_PLANET_CLIENT  prospect name matches a Planet CCL customer (our data)
--   SERPAPI_FLAGGED_CLIENT   their flag says client, but no match in our CCL names
--                            -> review (name drift or out-of-CCL product)
--   CONFIRMED_NET_NEW        neither -> genuine net-new candidate ("unknown")
--
-- Match is exact-on-normalized-name (conservative: may under-match, so the SerpAPI
-- flag is kept as a second signal). CANDIDATE / NON-SIZING. Tier 'B' only.
-- =============================================================================
with p as (
    select * from {{ ref('stg_serpapi_prospects_opt15') }}
),

c as (
    select brand_key from {{ ref('stg_planet_customer_names_opt15') }}
)

select
    p.*,
    (c.brand_key is not null)                                   as planet_ccl_name_match,
    case
        when c.brand_key is not null then 'ALREADY_A_PLANET_CLIENT'
        when p.serpapi_is_client     then 'SERPAPI_FLAGGED_CLIENT'
        else 'CONFIRMED_NET_NEW'
    end                                                          as net_new_status,
    case
        when c.brand_key is not null then 'Prospect name matches a Planet CCL customer in our data'
        when p.serpapi_is_client     then 'SerpAPI flagged as an existing client but no match in our CCL names (needs review)'
        else 'Not in our CCL client names and not SerpAPI-flagged: genuine net-new candidate'
    end                                                          as net_new_basis
from p
left join c
    on c.brand_key = p.brand_key and length(p.brand_key) >= 3
