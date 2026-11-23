{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['intermediate', 'option15']) }}

-- =============================================================================
-- int_sales_success_opt15  —  per-product SALES SUCCESS (won / closed opportunities).
--
-- Observed sales conversion for each product family, from closed Salesforce
-- opportunities with a resolved product family (stg_sf_opportunity_opt15). This is
-- the data-supported "success rate" the request asks for (acquiring, gateway, DCC,
-- tax free, PMS). WITHHELD when too few closed opps to be meaningful. (A card-auth
-- approval rate is NOT in the source; DCC offer->take attach from the fact tables is
-- a documented future refinement.) Builds only under tier 'B'.
-- =============================================================================
with closed as (
    select product_family, is_won
    from {{ ref('stg_sf_opportunity_opt15') }}
    where product_family is not null and is_closed
)

select
    product_family,
    count(*)                                  as closed_opps,
    sum(iff(is_won, 1, 0))                     as won_opps,
    case when count(*) >= {{ var('sales_success_min_opps', 5) }}
         then round(sum(iff(is_won, 1, 0)) / nullif(count(*), 0), 4) end as sales_win_rate,
    case when count(*) >= {{ var('sales_success_min_opps', 5) }}
         then 'OBSERVED' else 'WITHHELD_TOO_FEW_OPPS' end as sales_success_status,
    cast('Won / closed Salesforce opportunities with a resolved product family.' as varchar) as basis
from closed
group by 1
