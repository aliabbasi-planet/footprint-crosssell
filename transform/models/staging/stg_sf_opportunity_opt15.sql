{{ config(materialized='table', enabled=source_tier_enabled('B'), tags=['staging', 'option15']) }}

-- =============================================================================
-- stg_sf_opportunity_opt15  —  Salesforce opportunities with product family + outcome.
--
-- Feeds per-product SALES SUCCESS (won / closed) and pipeline suppression. The
-- product family is resolved from the free-text PRODUCT_C / PRODUCT_LINE_C via the
-- dim_product_family sf_match_pattern (one family per opportunity). CANDIDATE /
-- NON-SIZING; builds only when tier 'B' is enabled (opt15 target).
-- =============================================================================
with opp as (
    select
        account_id,
        opportunity_id,
        stage_name,
        coalesce(is_closed, false)   as is_closed,
        coalesce(is_won, false)      as is_won,
        type                         as opportunity_type_sf,
        product_c,
        product_line_c,
        amount,
        in_year_revenue_c_eur,
        close_date
    from {{ source('curated', 'curated_salesforce_opportunity') }}
    where coalesce(is_deleted, false) = false
),

-- dim_product_family.sf_match_pattern may hold several '|'-separated ILIKE
-- alternatives (e.g. PMS spans multiple SF product-line names such as HotSoft and
-- Hotel Software). Expand to one row per pattern so a single ILIKE matches any
-- alternative; single-pattern families (no '|') split to exactly one row and are
-- unchanged.
family_patterns as (
    select
        d.product_family,
        trim(p.value) as match_pattern
    from {{ ref('dim_product_family') }} d,
         lateral split_to_table(d.sf_match_pattern, '|') p
    where d.sf_match_pattern is not null and d.sf_match_pattern <> ''
),

family as (
    select
        o.*,
        fp.product_family,
        row_number() over (partition by o.opportunity_id order by fp.product_family) as rn
    from opp o
    left join family_patterns fp
        on o.product_line_c ilike fp.match_pattern
        or o.product_c ilike fp.match_pattern
)

select
    account_id,
    opportunity_id,
    stage_name,
    is_closed,
    is_won,
    opportunity_type_sf,
    product_c,
    product_line_c,
    product_family,
    amount,
    in_year_revenue_c_eur,
    close_date
from family
where rn = 1
