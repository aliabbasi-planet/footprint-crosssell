-- Historical operator leads and non-additive illustrative country references.
-- Relationship flags are uncorroborated and 25% capture is an assumption, not a
-- conservative forecast or evidence of win probability.
--
-- Warmth is assessed at OPERATOR level: if Planet already serves an operator in
-- one country (e.g. AmRest in Germany), that operator's other markets (Poland,
-- Czechia, Hungary, Romania) are warm introductions, not cold new logos.
--
-- gap_status keeps "unknown" distinct from "zero": where the brand's
-- per-country count is not yet sourced, the gap is UNSIZED (a task for the
-- Option A discovery agent), never silently 0.
--
-- Contract footprint-v2.0: an operator row REFERENCES one economic opportunity
-- (economic_opportunity_id, shared with mart_country_whitespace and
-- mart_value_ledger); it is never an additional revenue stream.
-- est_gap_value_25pct_eur repeats the country's legacy illustrative value and is
-- NON-ADDITIVE (value_additivity): totals come from the ledger over distinct
-- economic_opportunity_id. planet_existing_relationship is a hand-entered seed
-- flag, labelled UNCORROBORATED_SEED_FLAG until corroborated (warmth definition
-- footprint-warmth-v1 = operator_is_planet_client; unknown is not cold, and
-- warmth is not a win probability).
with operators as (
    select
        o.merchant,
        o.country,
        o.operator_name,
        o.operator_role,
        o.planet_existing_relationship,
        o.evidence,
        o.source_kind,
        o.source_url,
        o.as_of_period
    from {{ ref('ext_option_a_operators') }} o
    join {{ ref('int_external_evidence') }} e
        on e.metric = 'OPERATOR_OF_RECORD' and e.is_selected
       and e.merchant = o.merchant and equal_null(e.country, o.country)
       and e.operator_name = o.operator_name
       and e.source_url = o.source_url and e.as_of_period = o.as_of_period
),

-- Operators Planet already serves in at least one market.
warm_operators as (
    select
        operator_name,
        listagg(distinct country, ', ') within group (order by country) as served_in
    from operators
    where planet_existing_relationship
    group by 1
),

external_country as (
    select merchant, country, value_number as external_units
    from {{ ref('int_external_evidence') }}
    where metric = 'COUNTRY_UNITS'
      and is_selected
),

internal as (
    select merchant, country, sum(internal_stores) as internal_stores
    from {{ ref('int_internal_footprint') }}
    group by 1, 2
),

country_bench as (
    select merchant, country, revenue_per_store_eur
    from {{ ref('int_value_benchmark') }}
),

merchant_bench as (
    select merchant, div0(sum(ttm_revenue_eur), sum(revenue_stores)) as blended_revenue_per_store_eur
    from {{ ref('int_value_benchmark') }}
    group by 1
),

joined as (
    select
        o.merchant,
        o.country,
        reg.region,
        o.operator_name,
        o.operator_role,
        o.planet_existing_relationship,
        (o.planet_existing_relationship or w.operator_name is not null) as operator_is_planet_client,
        w.served_in                                                      as operator_served_by_planet_in,
        o.evidence,
        o.source_kind,
        o.source_url,
        o.as_of_period,
        ec.external_units,
        coalesce(i.internal_stores, 0)                                   as internal_stores,
        case
            when ec.external_units is null then null
            else greatest(ec.external_units - coalesce(i.internal_stores, 0), 0)
        end                                                              as gap_units,
        coalesce(cb.revenue_per_store_eur, mb.blended_revenue_per_store_eur) as benchmark_per_store_eur
    from operators o
    left join warm_operators w on o.operator_name = w.operator_name
    left join external_country ec on o.merchant = ec.merchant and o.country = ec.country
    left join internal i on o.merchant = i.merchant and o.country = i.country
    left join country_bench cb on o.merchant = cb.merchant and o.country = cb.country
    left join merchant_bench mb on o.merchant = mb.merchant
    left join {{ ref('dim_country_region') }} reg on o.country = reg.country_canonical
),

classified as (
    select
        *,
        round(gap_units * benchmark_per_store_eur * 0.25, 0) as est_gap_value_25pct_eur,
        case
            when country = 'GLOBAL'  then 'PORTFOLIO'
            when gap_units is null   then 'UNSIZED'
            when gap_units = 0       then 'FULLY_COVERED'
            else 'OPEN_GAP'
        end                                                  as gap_status
    from joined
)

select
    merchant,
    country,
    region,
    operator_name,
    operator_role,
    planet_existing_relationship,
    operator_is_planet_client,
    operator_served_by_planet_in,
    external_units,
    internal_stores,
    gap_units,
    gap_status,
    est_gap_value_25pct_eur,
    case
        when country = 'GLOBAL'           then 'PORTFOLIO_RELATIONSHIP'
        when planet_existing_relationship then 'EXPAND_EXISTING_RELATIONSHIP'
        when operator_is_planet_client    then 'WARM_INTRO_EXISTING_OPERATOR'
        when planet_existing_relationship is null then 'RELATIONSHIP_UNKNOWN'
        when internal_stores > 0          then 'KNOWN_COUNTRY_NEW_OPERATOR'
        else 'NEW_OPERATOR_NEW_COUNTRY'
    end                                                         as opportunity_type,
    -- Historical lead ordering, not a calibrated win-probability ranking.
    row_number() over (
        order by
            case gap_status when 'OPEN_GAP' then 0 when 'UNSIZED' then 1 else 2 end,
            iff(operator_is_planet_client, 0, 1),
            coalesce(est_gap_value_25pct_eur, 0) desc,
            merchant, country, operator_name, source_url, as_of_period
    )                                                           as priority_rank,
    evidence,
    source_url,
    as_of_period,
    -- v2 contract columns ---------------------------------------------------
    iff(country = 'GLOBAL', null, {{ footprint_economic_opportunity_id('merchant', 'country') }})
                                                                as economic_opportunity_id,
    'NON_ADDITIVE_REFERENCE'                                    as value_additivity,
    iff(planet_existing_relationship is null, 'NOT_RECORDED', 'UNCORROBORATED_SEED_FLAG')
                                                                as relationship_evidence_status,
    'footprint-warmth-v1'                                       as warmth_definition_version,
    source_kind
from classified
