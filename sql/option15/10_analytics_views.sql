-- =============================================================================
-- Option 1.5 — dbt-FREE presentation layer for the uncovered-market analytics.
--
-- WHY THIS FILE EXISTS
--   The governed dbt marts (mart_country_whitespace, mart_merchant_prioritization,
--   mart_unserved_locations, mart_ai_mode_discovery, ...) remain the canonical
--   lineage. But the user cannot run dbt in this environment, and the dbt marts go
--   stale the moment new data lands in the n8n landing tables. These VIEWS read the
--   landing + intermediate tables DIRECTLY, so every query is live: they populate
--   automatically as the AI-Mode, Places and Apollo lanes run — no dbt build needed.
--
-- WHAT YOU GET (query these 5 objects)
--   VW_UNCOVERED_BY_BRAND     — the headline: uncovered units per brand + products
--                               they use + revenue/domain/operating-model hints.
--   VW_UNCOVERED_BY_COUNTRY   — brand x country: external vs internal vs uncovered,
--                               whitespace flag, gap kind, providers, citation.
--   VW_STORE_LOCATIONS        — store/location detail WITH addresses (Google Places)
--                               UNION AI-Mode city-level hints (fills when Places runs).
--   VW_BRAND_FIRMOGRAPHICS    — Apollo firmographics + AI-Mode domain/revenue/
--                               operating-model + decision-maker contact (PII-gated).
--   VW_PRODUCTS_BY_BRAND      — product presence / provider per brand (what they use).
--
-- GOVERNANCE (same contract as the dbt layer)
--   * Option A (brand-published / public registers) ALWAYS outranks AI-Mode.
--   * Every row carries source_url + as_of; AI facts are already citation-gated at
--     ingestion (SP_AI_MODE_EXTRACT drops any fact with no resolvable URL).
--   * qualifies_for_sizing = FALSE on every row — these are triage signals, never a
--     sized / forecast number. The "uncovered units" subtraction uses active Planet
--     PAYMENT POINTS (source UIDs) vs brand-published physical units; it is an
--     ILLUSTRATIVE gap, consistent with mart_country_whitespace, NOT a qualified
--     physical-site figure.
--
-- SCOPE: every object below lives in DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.
--        Nothing here reads or writes DEV_CORE_DG.LEAD_GEN.* (other team).
-- Re-runnable: all statements are CREATE OR REPLACE.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Brand canonicaliser. The AI-Mode lane seeds brands by their raw label
-- ('BURGER KING', 'KING FOODS'), while the internal/Option-A layer uses the
-- canonical operator grouping ('BURGER KING / KING FOODS'). This bridges them so
-- the uncovered maths lines up. Identity for every other brand.
-- -----------------------------------------------------------------------------
create or replace function DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(m string)
returns string
language sql
immutable
as
$$
  case upper(trim(m))
    when 'BURGER KING' then 'BURGER KING / KING FOODS'
    when 'KING FOODS'  then 'BURGER KING / KING FOODS'
    else upper(trim(m))
  end
$$;

-- -----------------------------------------------------------------------------
-- VW_UNCOVERED_BY_COUNTRY — brand x country uncovered footprint.
--   external_units: Option A COUNTRY_UNITS when available, else AI-Mode COUNTRY
--   footprint count (Option A outranks). uncovered = external - active payment
--   points (floored at 0). is_whitespace when Planet serves 0 points in-country.
-- -----------------------------------------------------------------------------
create or replace view DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_UNCOVERED_BY_COUNTRY as
with opta as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        upper(trim(country))   as country_key,
        country                as country,
        value_number           as units,
        source_name, source_url, as_of_period as as_of, source_tier
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.INT_EXTERNAL_EVIDENCE
    where metric = 'COUNTRY_UNITS' and is_selected and value_number is not null
),
ai_country as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        upper(trim(coalesce(geo_name, country))) as country_key,
        coalesce(geo_name, country)              as country,
        value_number           as units,
        source_name, source_url, as_of_year as as_of, source_tier
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'FOOTPRINT_COUNT' and geo_grain = 'COUNTRY' and value_number is not null
      and count_basis = 'TOTAL'   -- stock only; excludes OPENINGS_PERIOD/PIPELINE/CLOSURES/UNKNOWN (e.g. Accor-FR "50 opened this year")
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant),
                     upper(trim(coalesce(geo_name, country)))
        order by confidence desc nulls last, retrieval_timestamp desc
    ) = 1
),
ext as (
    select
        coalesce(a.brand, b.brand)                 as brand,
        coalesce(a.country, b.country)             as country,
        coalesce(a.country_key, b.country_key)     as country_key,
        coalesce(a.units, b.units)                 as external_units,
        iff(a.units is not null, 'OPTION_A', 'AI_MODE') as external_basis,
        (a.units is not null and b.units is not null)   as corroborated_by_ai,
        b.units                                    as ai_units,
        coalesce(a.source_name, b.source_name)     as source_name,
        coalesce(a.source_url, b.source_url)       as source_url,
        coalesce(a.as_of, b.as_of)                 as as_of,
        coalesce(a.source_tier, b.source_tier)     as source_tier
    from opta a
    full outer join ai_country b
      on a.brand = b.brand and a.country_key = b.country_key
),
intf as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        upper(trim(country)) as country_key,
        sum(internal_stores) as internal_served,
        sum(former_stores)   as former_served
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.INT_INTERNAL_FOOTPRINT
    group by 1, 2
),
prov as (
    -- The extractor often lands the provider/capability label in value_text rather
    -- than the typed provider column, so coalesce across both.
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        upper(trim(coalesce(geo_name, country))) as country_key,
        listagg(distinct coalesce(nullif(trim(provider), ''), value_text), ', ')
            within group (order by coalesce(nullif(trim(provider), ''), value_text)) as providers_in_country
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'PRODUCT_PROVIDER' and coalesce(nullif(trim(provider), ''), value_text) is not null
    group by 1, 2
)
select
    e.brand,
    e.country,
    e.external_units,
    e.external_basis,
    e.corroborated_by_ai,
    e.ai_units,
    coalesce(i.internal_served, 0)                                        as internal_payment_points,
    coalesce(i.former_served, 0)                                          as former_payment_points,
    -- PRESENCE-BASED uncovered. external_units is a physical STORE count; internal is
    -- Planet PAYMENT POINTS (source UIDs) — a different unit — so we never subtract one
    -- from the other. We can only quantify "uncovered" where Planet is ABSENT (0 active
    -- payment points): then the whole external store base is open. Where Planet is
    -- PRESENT we cannot derive store-level uncovered without a UID->site bridge, so
    -- uncovered_units is NULL (not 0) and the row is flagged PRESENT_DEPTH_UNQUANTIFIED.
    iff(coalesce(i.internal_served, 0) = 0, e.external_units, null)        as uncovered_units,
    (coalesce(i.internal_served, 0) = 0)                                  as is_whitespace,
    case
        when coalesce(i.internal_served, 0) > 0 then 'PRESENT_DEPTH_UNQUANTIFIED'
        when coalesce(i.former_served, 0) > 0   then 'WIN_BACK_FULL'
        else 'WHITESPACE_FULL'
    end                                                                   as coverage_state,
    case
        when coalesce(i.internal_served, 0) > 0 then 'DEPTH'
        when coalesce(i.former_served, 0) > 0   then 'WIN_BACK'
        else 'NEW_COUNTRY'
    end                                                                   as gap_kind,
    p.providers_in_country,
    e.source_name,
    e.source_url,
    e.as_of,
    e.source_tier,
    cast(false as boolean)                                                as qualifies_for_sizing,
    'Presence-based: uncovered_units = full external STORE base ONLY where Planet has 0 active payment points (WHITESPACE/WIN_BACK). Where Planet is present, store-level uncovered is NULL — payment-point vs store grain are not comparable (no UID->site bridge). external_units = brand-published (Option A) / AI-Mode TOTAL-only count; internal = active Planet payment points. ILLUSTRATIVE, non-sizing; see source_url.' as evidence_note
from ext e
left join intf i on e.brand = i.brand and e.country_key = i.country_key
left join prov p on e.brand = p.brand and e.country_key = p.country_key;

-- -----------------------------------------------------------------------------
-- VW_UNCOVERED_BY_BRAND — the headline rollup: one row per brand.
--   total_uncovered_units is THE "number of uncovered for each brand".
-- -----------------------------------------------------------------------------
create or replace view DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_UNCOVERED_BY_BRAND as
with cty as (
    select * from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_UNCOVERED_BY_COUNTRY
),
agg as (
    select
        brand,
        count(*)                            as n_countries_with_signal,
        count_if(is_whitespace)             as n_whitespace_countries,
        count_if(not is_whitespace)         as n_depth_present_countries,
        count_if(external_basis = 'OPTION_A') as n_countries_option_a,
        count_if(external_basis = 'AI_MODE')  as n_countries_ai_only,
        sum(external_units)                 as total_external_units,
        sum(internal_payment_points)        as total_internal_payment_points,
        sum(uncovered_units)                as total_uncovered_units,
        max_by(source_url, uncovered_units) as top_country_source_url,
        max_by(country, uncovered_units)    as top_uncovered_country
    from cty
    group by 1
),
-- All brands that have ANY Cortex fact (drives the outer join so every brand appears)
brand_shell as (
    select distinct
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
),
-- GLOBAL/CITY-grain TOTAL footprint counts — fallback for brands missing from the country view
global_fp as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        value_number as global_units,
        source_url as global_source_url
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'FOOTPRINT_COUNT'
      and geo_grain in ('GLOBAL', 'CITY')
      and value_number is not null
      and count_basis = 'TOTAL'
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant)
        order by value_number desc, confidence desc nulls last, retrieval_timestamp desc
    ) = 1
),
-- Brand-level internal payment points (for uncovered logic when no country data exists)
intf_brand as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        sum(internal_stores) as total_internal
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.INT_INTERNAL_FOOTPRINT
    group by 1
),
rev as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        value_number as revenue_value, currency as revenue_currency,
        value_unit as revenue_unit,
        as_of_year as revenue_as_of, source_url as revenue_source_url
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'REVENUE' and value_number is not null
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant)
        order by confidence desc nulls last, retrieval_timestamp desc) = 1
),
dom as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        value_text as official_domain, source_url as domain_source_url
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'DOMAIN' and value_text is not null
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant)
        order by confidence desc nulls last, retrieval_timestamp desc) = 1
),
opm as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        value_text as operating_model, source_url as opmodel_source_url
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'OPERATING_MODEL' and value_text is not null
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant)
        order by confidence desc nulls last, retrieval_timestamp desc) = 1
),
prov_b as (
    -- providers / named vendors (value_text fallback, same as the country view)
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        listagg(distinct coalesce(nullif(trim(provider), ''), value_text), ', ')
            within group (order by coalesce(nullif(trim(provider), ''), value_text)) as products_they_use
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'PRODUCT_PROVIDER' and coalesce(nullif(trim(provider), ''), value_text) is not null
    group by 1
),
cap_b as (
    -- payment capabilities present (DCC, acquiring, tokenization, tax-free, ...)
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        listagg(distinct coalesce(nullif(trim(product_family), ''), value_text), ', ')
            within group (order by coalesce(nullif(trim(product_family), ''), value_text)) as capabilities_present
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'PRODUCT_PRESENCE' and coalesce(nullif(trim(product_family), ''), value_text) is not null
    group by 1
),
pop as (
    select upper(trim(brand)) as brand, max(enterprise_flag) as enterprise_flag, max(ae_owner) as ae_owner
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.ENTERPRISE_POPULATION
    group by 1
),
fx as (
    select rate
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FX_RATES
    where base_ccy = 'USD' and quote_ccy = 'EUR'
    qualify row_number() over (order by rate_date desc) = 1
)
select
    bs.brand,
    pop.enterprise_flag,
    pop.ae_owner,
    coalesce(a.n_countries_with_signal, 0)                             as n_countries_with_signal,
    coalesce(a.n_whitespace_countries, 0)                              as n_whitespace_countries,
    coalesce(a.n_depth_present_countries, 0)                           as n_depth_present_countries,
    coalesce(a.n_countries_option_a, 0)                                as n_countries_option_a,
    coalesce(a.n_countries_ai_only, 0)                                 as n_countries_ai_only,
    coalesce(a.total_external_units, gf.global_units)                  as total_external_units,
    coalesce(a.total_internal_payment_points, ib.total_internal, 0)    as total_internal_payment_points,
    case
        when a.total_uncovered_units is not null then a.total_uncovered_units
        when coalesce(ib.total_internal, 0) = 0  then coalesce(gf.global_units, a.total_external_units)
        else null
    end                                                                as total_uncovered_units,
    coalesce(a.top_uncovered_country,
             iff(gf.global_units is not null, 'GLOBAL', null))         as top_uncovered_country,
    prov_b.products_they_use,
    cap_b.capabilities_present,
    dom.official_domain,
    opm.operating_model,
    rev.revenue_value,
    rev.revenue_currency,
    coalesce(rev.revenue_unit, 'MILLIONS')                             as revenue_unit,
    rev.revenue_as_of,
    case when rev.revenue_currency = 'EUR' then rev.revenue_value
         when rev.revenue_currency = 'USD' then round(rev.revenue_value * fx.rate, 1)
    end                                                                as revenue_eur_hint_millions,
    rev.revenue_source_url,
    dom.domain_source_url,
    opm.opmodel_source_url,
    coalesce(a.top_country_source_url, gf.global_source_url)           as top_country_source_url,
    cast(false as boolean)                                             as qualifies_for_sizing,
    'Per-brand rollup of VW_UNCOVERED_BY_COUNTRY + GLOBAL/CITY fallback. total_uncovered_units = sum of per-country uncovered (WHITESPACE/WIN_BACK only); for brands without country data, falls back to GLOBAL/CITY TOTAL count if Planet has 0 payment points. ILLUSTRATIVE, non-sizing.' as evidence_note
from brand_shell bs
left join agg a        on bs.brand = a.brand
left join global_fp gf on bs.brand = gf.brand
left join intf_brand ib on bs.brand = ib.brand
left join rev          on bs.brand = rev.brand
left join dom          on bs.brand = dom.brand
left join opm          on bs.brand = opm.brand
left join prov_b       on bs.brand = prov_b.brand
left join cap_b        on bs.brand = cap_b.brand
left join pop          on bs.brand = pop.brand
left join fx           on true
order by total_uncovered_units desc nulls last;

-- -----------------------------------------------------------------------------
-- VW_STORE_LOCATIONS — store / location detail.
--   Part 1: real street addresses from Google Places (populates when Places runs).
--   Part 2: AI-Mode CITY-level hints (populated now; location_count_hint = count).
-- -----------------------------------------------------------------------------
create or replace view DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_STORE_LOCATIONS as
select
    DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(requested_merchant) as brand,
    resolved_country          as country,
    resolved_city             as city,
    matched_name              as location_name,
    formatted_address         as address,
    latitude,
    longitude,
    location_kind,
    website,
    cast(null as float)       as location_count_hint,
    source_url,
    'GOOGLE_PLACES'           as basis,
    retrieval_timestamp       as as_of,
    qualifies_for_sizing
from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_EXT_PLACES
where merchant_id is not null
  and (dq_flags is null or (
        dq_flags not like '%COUNTRY_MISMATCH%'
    and dq_flags not like '%NO_GEO%'
    and dq_flags not like '%MATCH_UNRESOLVED%'
    and dq_flags not like '%NOT_OPERATIONAL%'))
union all
select
    DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
    coalesce(country, 'GLOBAL') as country,
    geo_name                  as city,
    cast(null as varchar)     as location_name,
    cast(null as varchar)     as address,
    cast(null as float)       as latitude,
    cast(null as float)       as longitude,
    'CITY_LEVEL_HINT'         as location_kind,
    cast(null as varchar)     as website,
    value_number              as location_count_hint,
    source_url,
    'AI_MODE_CITY_HINT'       as basis,
    retrieval_timestamp       as as_of,
    qualifies_for_sizing
from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
where fact_type = 'FOOTPRINT_COUNT' and geo_grain = 'CITY' and geo_name is not null
  and count_basis = 'TOTAL';   -- city stock only; drop "opened N in <city>" flow hints

-- -----------------------------------------------------------------------------
-- VW_BRAND_FIRMOGRAPHICS — firmographics + revenue + decision-maker contact.
--   Apollo (LEAD_ENRICHMENT + LANDING_APOLLO_RAW) when that lane has run, enriched
--   with cited AI-Mode domain / revenue / operating-model facts available now.
-- -----------------------------------------------------------------------------
create or replace view DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_BRAND_FIRMOGRAPHICS as
with brands as (
    select distinct DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    union
    select distinct DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant)
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.INT_INTERNAL_FOOTPRINT
),
lead_e as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(brand) as brand,
        legal_name, hq_country, hq_city, website, primary_vertical, operating_model,
        revenue_band, store_count_hint, has_contact_pii, pii_lawful_basis,
        source_name as lead_source, extracted_timestamp
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LEAD_ENRICHMENT
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(brand)
        order by extracted_timestamp desc) = 1
),
apollo as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(brand) as brand,
        domain, annual_revenue_usd, employees, founded_year, technologies, domain_source_url, retrieval_timestamp
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_APOLLO_RAW
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(brand)
        order by retrieval_timestamp desc) = 1
),
dom as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        value_text as ai_domain, source_url as ai_domain_source_url
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'DOMAIN' and value_text is not null
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant)
        order by confidence desc nulls last, retrieval_timestamp desc) = 1
),
rev as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        value_number as ai_revenue_value, currency as ai_revenue_currency, value_unit as ai_revenue_unit,
        as_of_year as ai_revenue_as_of, source_url as ai_revenue_source_url
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'REVENUE' and value_number is not null
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant)
        order by confidence desc nulls last, retrieval_timestamp desc) = 1
),
opm as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        value_text as ai_operating_model, source_url as ai_opmodel_source_url
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type = 'OPERATING_MODEL' and value_text is not null
    qualify row_number() over (
        partition by DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant)
        order by confidence desc nulls last, retrieval_timestamp desc) = 1
),
fx as (
    select rate
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FX_RATES
    where base_ccy = 'USD' and quote_ccy = 'EUR'
    qualify row_number() over (order by rate_date desc) = 1
)
select
    b.brand,
    l.legal_name,
    l.hq_country,
    l.hq_city,
    coalesce(l.website, ap.domain, d.ai_domain)                 as website_or_domain,
    l.primary_vertical,
    coalesce(l.operating_model, opm.ai_operating_model)         as operating_model,
    ap.employees,
    ap.founded_year,
    ap.technologies,
    ap.annual_revenue_usd                                       as apollo_revenue_usd,
    rev.ai_revenue_value,
    rev.ai_revenue_currency,
    coalesce(rev.ai_revenue_unit, 'MILLIONS')                   as ai_revenue_unit,
    rev.ai_revenue_as_of,
    -- EUR hint in MILLIONS (Apollo raw USD/1e6 x FX, or AI value already in millions):
    round(coalesce(ap.annual_revenue_usd / 1000000.0 * fx.rate,
                   iff(rev.ai_revenue_currency = 'USD', rev.ai_revenue_value * fx.rate,
                       iff(rev.ai_revenue_currency = 'EUR', rev.ai_revenue_value, null))), 1) as revenue_eur_hint_millions,
    l.revenue_band,
    l.store_count_hint,
    coalesce(l.has_contact_pii, false)                          as has_contact_pii,
    l.pii_lawful_basis,
    d.ai_domain,
    rev.ai_revenue_source_url,
    opm.ai_opmodel_source_url,
    d.ai_domain_source_url,
    coalesce(l.lead_source, ap.domain_source_url, d.ai_domain_source_url) as primary_source,
    cast(false as boolean)                                      as qualifies_for_sizing,
    'Firmographics: Apollo (when run) incl. technologies (competitor-displacement) + founded_year, plus cited AI-Mode facts (domain / revenue in MILLIONS / operating-model). PII under stated lawful basis. Non-sizing.' as evidence_note
from brands b
left join lead_e l on b.brand = l.brand
left join apollo ap on b.brand = ap.brand
left join dom d on b.brand = d.brand
left join rev   on b.brand = rev.brand
left join opm   on b.brand = opm.brand
left join fx    on true;

-- -----------------------------------------------------------------------------
-- VW_PRODUCTS_BY_BRAND — payment capabilities + named providers per brand.
--   One row per brand x item, where item_kind = CAPABILITY (DCC, acquiring,
--   tokenization, tax-free, ...) or PROVIDER (Adyen, Elavon, Oracle OPERA, ...).
--   The extractor lands the label in product_family / provider / value_text in
--   that preference order, so coalesce across all three.
-- -----------------------------------------------------------------------------
create or replace view DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_PRODUCTS_BY_BRAND as
with items as (
    select
        DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FP_CANON_BRAND(merchant) as brand,
        case when fact_type = 'PRODUCT_PROVIDER' then 'PROVIDER' else 'CAPABILITY' end as item_kind,
        coalesce(nullif(trim(product_family), ''), nullif(trim(provider), ''), value_text) as item,
        geo_name, source_url, as_of_year
    from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_AI_MODE_FACT
    where fact_type in ('PRODUCT_PRESENCE', 'PRODUCT_PROVIDER')
      and coalesce(nullif(trim(product_family), ''), nullif(trim(provider), ''), value_text) is not null
)
select
    brand,
    item_kind,
    item,
    listagg(distinct geo_name, ', ') within group (order by geo_name) as geo_scope,
    min(source_url)         as sample_source_url,
    max(as_of_year)         as as_of,
    count(*)                as supporting_facts,
    cast(false as boolean)  as qualifies_for_sizing
from items
group by 1, 2, 3;
