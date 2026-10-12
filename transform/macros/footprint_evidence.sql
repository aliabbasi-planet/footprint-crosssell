{#
  Evidence, coverage and qualification rules for the Option A v2 contract.

  Every rule lives here once and is called by BOTH the models and their fixture
  tests (tests/v2_fixture_*.sql), the same pattern as rule_match: the logic under
  test can never drift from the logic that ships.

    footprint_source_host            lower-case URL host without 'www.'
    footprint_classify_sources       row-level source admissibility (independent of any confidence)
    footprint_country_set_coverage   set-based country coverage gated on list completeness
    footprint_attribute_revenue      UID -> merchant attribution without duplicating economics
    footprint_gate_from_*            evidence fields -> PASS / FAIL / UNKNOWN
    footprint_qualification_status   QUALIFIED only when every mandatory gate passes
    footprint_withheld_reasons       which gates / inputs withheld a value
#}

{% macro footprint_primary_kinds_sql() -%}
'BRAND_FILING', 'BRAND_PRESS', 'BRAND_DIRECTORY', 'PUBLIC_REGISTER'
{%- endmacro %}

{% macro footprint_source_host(url) -%}
regexp_replace(lower(regexp_substr({{ url }}, '^[A-Za-z][A-Za-z0-9+.-]*://([^/:?#]+)', 1, 1, 'e', 1)), '^www[.]', '')
{%- endmacro %}

{#
  Admissibility is decided ONLY from known metadata: the registry row of the
  declared source_id and the publisher policy matched on the URL host (longest
  domain suffix wins). The declared source_kind must agree with that policy.
    INELIGIBLE_SOURCE        source_id missing from / disabled in the registry
    REQUIRES_REVIEW          unknown publisher, kind not allowed for it, publisher
                             not primary for this merchant, or source_id mismatch
    QUARANTINED_SECONDARY    third-party compilation / press / counterparty: lead only
    INADMISSIBLE_MISLABELED  a secondary publisher declared as a primary kind
    OPERATOR_SCOPE_ONLY      operator's own estate facts, never a brand-wide total
    ADMISSIBLE_PRIMARY / ADMISSIBLE_REGISTER
  assertions must expose assertion_id, merchant, source_id, source_kind, source_url.
#}
{% macro footprint_classify_sources(assertions, registry, policy) -%}
with hosts as (
    select
        a.*,
        {{ footprint_source_host('a.source_url') }} as source_host
    from {{ assertions }} a
),

policy_match as (
    select
        h.assertion_id,
        lower(p.domain)            as policy_domain,
        p.publisher_name,
        p.publisher_kind,
        p.merchant_scope           as policy_merchant_scope,
        p.allowed_declared_kinds   as policy_allowed_kinds,
        p.admissibility_if_matched as policy_admissibility,
        row_number() over (
            partition by h.assertion_id
            order by length(p.domain) desc, p.domain
        )                          as match_rank
    from hosts h
    join {{ policy }} p
        on h.source_host = lower(p.domain)
        or endswith(h.source_host, '.' || lower(p.domain))
),

decided as (
    select
        h.*,
        reg.enabled                                         as registry_enabled,
        reg.qualifies_for_sizing                            as registry_qualifies_for_sizing,
        pm.policy_domain,
        pm.publisher_name,
        pm.publisher_kind,
        pm.policy_merchant_scope,
        pm.policy_allowed_kinds,
        pm.policy_admissibility,
        case
            when coalesce(reg.enabled, false) = false                        then 'REGISTRY'
            when h.source_kind is null                                       then 'NO_KIND'
            when pm.policy_domain is null                                    then 'UNKNOWN_PUBLISHER'
            when pm.policy_admissibility = 'QUARANTINED_SECONDARY'
             and h.source_kind in ({{ footprint_primary_kinds_sql() }})      then 'MISLABELED'
            when pm.policy_admissibility = 'QUARANTINED_SECONDARY'           then 'QUARANTINED'
            when not array_contains(to_variant(h.source_kind), split(coalesce(pm.policy_allowed_kinds, ''), '|'))
                                                                             then 'KIND_NOT_ALLOWED'
            when coalesce(pm.policy_merchant_scope, '') not in ('*', h.merchant)
                                                                             then 'OUT_OF_MERCHANT_SCOPE'
            when pm.policy_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')
             and coalesce(reg.qualifies_for_sizing, false) = false           then 'SOURCE_ID_MISMATCH'
            else 'POLICY'
        end                                                 as admissibility_rule
    from hosts h
    left join {{ registry }} reg
        on reg.source_id = h.source_id
    left join policy_match pm
        on pm.assertion_id = h.assertion_id
       and pm.match_rank = 1
)

select
    d.*,
    case d.admissibility_rule
        when 'REGISTRY'    then 'INELIGIBLE_SOURCE'
        when 'MISLABELED'  then 'INADMISSIBLE_MISLABELED'
        when 'QUARANTINED' then 'QUARANTINED_SECONDARY'
        when 'POLICY'      then d.policy_admissibility
        else 'REQUIRES_REVIEW'
    end                                                     as source_admissibility,
    case d.admissibility_rule
        when 'REGISTRY'              then 'source_id ' || coalesce(d.source_id, '(missing)') || ' is not an enabled external_source_registry row'
        when 'NO_KIND'               then 'source_kind missing'
        when 'UNKNOWN_PUBLISHER'     then 'publisher ' || coalesce(d.source_host, '(no host)') || ' is not in source_publisher_policy; human review required'
        when 'MISLABELED'            then 'declared ' || d.source_kind || ' but ' || d.policy_domain || ' is a ' || d.publisher_kind || ' publisher; secondary sources are never relabelled primary'
        when 'QUARANTINED'           then d.publisher_kind || ' (' || d.policy_domain || ') kept as a quarantined lead, not a qualified input'
        when 'KIND_NOT_ALLOWED'      then 'declared ' || d.source_kind || ' is not an allowed kind for ' || d.policy_domain
        when 'OUT_OF_MERCHANT_SCOPE' then d.policy_domain || ' is a primary publisher only for ' || coalesce(d.policy_merchant_scope, '(unset)')
        when 'SOURCE_ID_MISMATCH'    then 'source_id ' || d.source_id || ' is not a sizing-qualified registry source for a primary publisher; fix source_id'
        else d.publisher_kind || ' via ' || d.policy_domain
    end                                                     as admissibility_reason
from decided d
{%- endmacro %}

{#
  Country coverage = |served INTERSECT complete list| / |list|, never a ratio of
  two independent counts. A list is COMPLETE only when every listed row is
  admissible, it shares one as-of with an admissible, AS_PUBLISHED brand total,
  and both its country count and unit sum reconcile to that total. An independent
  reviewed declaration of list completeness is also required; matching totals
  alone cannot establish completeness. Anything less
  yields observed-list facts (known unserved countries) but NO coverage % and NO
  global whitespace count: unknown is NULL, never 0, and never capped at 100.

  Inputs:
    merchants     merchant
    list_rows     selected country assertions: merchant, country, units,
                  source_admissibility, review_state, as_of_period
    brand_totals  one row per merchant: brand_total_units, brand_units_qualifier,
                  brand_units_admissibility, brand_total_countries,
                  brand_countries_qualifier, brand_countries_admissibility,
                  brand_countries_review_state, brand_as_of_period
    served        merchant x country with at least one active payment point
#}
{% macro footprint_country_set_coverage(merchants, list_rows, brand_totals, served) -%}
with admissible_list as (
    select merchant, country, units, as_of_period, review_state
    from {{ list_rows }}
    where source_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')
      and coalesce(review_state, 'UNREVIEWED') <> 'REJECTED'
),

all_rows as (
    select merchant, count(*) as list_rows_total
    from {{ list_rows }}
    group by 1
),

admissible_stats as (
    select
        merchant,
        count(distinct country)                                         as list_country_count,
        sum(units)                                                      as list_units_sum,
        count(distinct as_of_period)                                    as list_as_of_count,
        max(as_of_period)                                               as list_as_of_period,
        count_if(coalesce(review_state, 'UNREVIEWED') <> 'APPROVED')    as list_rows_unapproved
    from admissible_list
    group by 1
),

served_stats as (
    select
        s.merchant,
        count(distinct s.country)                                       as served_countries,
        count(distinct iff(a.country is not null, s.country, null))     as served_in_list_count,
        count(distinct iff(a.country is null, s.country, null))         as served_outside_list_count
    from {{ served }} s
    left join admissible_list a
        on a.merchant = s.merchant
       and a.country = s.country
    group by 1
),

unserved as (
    select
        a.merchant,
        count(distinct a.country)                                           as listed_unserved_country_count,
        listagg(distinct a.country, ', ') within group (order by a.country) as listed_unserved_countries
    from admissible_list a
    left join {{ served }} s
        on s.merchant = a.merchant
       and s.country = a.country
    where s.country is null
    group by 1
),

-- Observed-list coverage uses EVERY selected country row (admissible OR
-- quarantined), so it is a true subset ratio |served INTERSECT named list| /
-- |named list| that can never exceed 100 and is NULL only when no list exists.
-- It is a statement about the countries the source NAMES, not the brand universe;
-- observed_list_admissibility and observed_list_country_count disclose its basis
-- and size so a sparse secondary list is never mistaken for complete coverage.
observed_list_distinct as (
    select distinct merchant, country
    from {{ list_rows }}
),

observed_list_stats as (
    select
        merchant,
        count(distinct country)                                         as observed_list_country_count,
        max(as_of_period)                                               as observed_list_as_of_period,
        case
            when count_if(source_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')) = count(*)
                                                                        then 'ADMISSIBLE'
            when count_if(source_admissibility = 'QUARANTINED_SECONDARY') = count(*)
                                                                        then 'QUARANTINED_SECONDARY'
            when count_if(source_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')) > 0
                                                                        then 'MIXED_ADMISSIBLE_AND_SECONDARY'
            else 'REQUIRES_REVIEW'
        end                                                             as observed_list_admissibility
    from {{ list_rows }}
    group by 1
),

observed_served_stats as (
    select
        s.merchant,
        count(distinct iff(ol.country is not null, s.country, null))    as served_in_observed_list_raw,
        count(distinct iff(ol.country is null, s.country, null))        as served_outside_observed_list_raw
    from {{ served }} s
    left join observed_list_distinct ol
        on ol.merchant = s.merchant
       and ol.country = s.country
    group by 1
),

observed_unserved_stats as (
    select
        ol.merchant,
        count(distinct ol.country)                                          as listed_unserved_in_observed_list_raw,
        listagg(distinct ol.country, ', ') within group (order by ol.country) as listed_unserved_observed_countries_raw
    from observed_list_distinct ol
    left join {{ served }} s
        on s.merchant = ol.merchant
       and s.country = ol.country
    where s.country is null
    group by 1
),

assessed as (
    select
        m.merchant,
        coalesce(r.list_rows_total, 0)                  as list_rows_total,
        coalesce(st.list_country_count, 0)              as list_country_count,
        st.list_units_sum,
        st.list_as_of_period,
        coalesce(ss.served_countries, 0)                as served_countries,
        coalesce(ss.served_in_list_count, 0)            as served_in_list_count_raw,
        coalesce(ss.served_outside_list_count, 0)       as served_outside_list_count_raw,
        coalesce(u.listed_unserved_country_count, 0)    as listed_unserved_count_raw,
        u.listed_unserved_countries                     as listed_unserved_countries_raw,
        coalesce(ols.observed_list_country_count, 0)    as observed_list_country_count,
        ols.observed_list_as_of_period,
        ols.observed_list_admissibility,
        coalesce(oss.served_in_observed_list_raw, 0)    as served_in_observed_list_raw,
        coalesce(oss.served_outside_observed_list_raw, 0) as served_outside_observed_list_raw,
        coalesce(ous.listed_unserved_in_observed_list_raw, 0) as listed_unserved_in_observed_list_raw,
        ous.listed_unserved_observed_countries_raw,
        b.brand_total_countries,
        coalesce(
            st.list_country_count > 0
            and r.list_rows_total = st.list_country_count
            and st.list_as_of_count = 1
            and b.brand_units_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')
            and b.brand_countries_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')
            and b.brand_units_qualifier = 'AS_PUBLISHED'
            and b.brand_countries_qualifier = 'AS_PUBLISHED'
            and st.list_country_count = b.brand_total_countries
            and st.list_units_sum = b.brand_total_units
            and st.list_as_of_period = b.brand_as_of_period,
            false
        )                                               as list_reconciles_to_total,
        coalesce(
            st.list_rows_unapproved = 0
            and b.brand_countries_review_state = 'APPROVED'
            and b.country_list_completeness_status = 'APPROVED_COMPLETE',
            false
        )                                               as list_reviewed
    from {{ merchants }} m
    left join all_rows r          on r.merchant = m.merchant
    left join admissible_stats st on st.merchant = m.merchant
    left join served_stats ss     on ss.merchant = m.merchant
    left join unserved u          on u.merchant = m.merchant
    left join observed_list_stats ols     on ols.merchant = m.merchant
    left join observed_served_stats oss   on oss.merchant = m.merchant
    left join observed_unserved_stats ous on ous.merchant = m.merchant
    left join {{ brand_totals }} b on b.merchant = m.merchant
),

classified as (
    select
        a.*,
        case
            when a.list_rows_total = 0     then 'NO_COUNTRY_LIST'
            when a.list_country_count = 0  then 'QUARANTINED_LIST'
            when a.list_reconciles_to_total and a.list_reviewed then 'COMPLETE_LIST'
            else 'PARTIAL_LIST'
        end                                             as country_list_status
    from assessed a
),

statused as (
    select
        c.*,
        case
            when c.country_list_status = 'COMPLETE_LIST' and c.served_outside_list_count_raw > 0
                                                         then 'NOT_COMPARABLE_SCOPE'
            when c.country_list_status = 'COMPLETE_LIST' and c.list_reviewed
                                                         then 'SUPPORTED_COMPLETE_LIST_REVIEWED'
            when c.country_list_status = 'PARTIAL_LIST'  then 'NOT_AVAILABLE_PARTIAL_LIST'
            when c.country_list_status = 'QUARANTINED_LIST' then 'NOT_AVAILABLE_QUARANTINED_LIST'
            else 'NOT_AVAILABLE_NO_LIST'
        end                                             as country_coverage_status
    from classified c
)

select
    merchant,
    country_list_status,
    country_coverage_status,
    list_rows_total,
    list_country_count,
    list_units_sum,
    list_as_of_period,
    list_reconciles_to_total,
    iff(country_list_status = 'COMPLETE_LIST', iff(list_reviewed, 'APPROVED', 'PENDING_REVIEW'), null)
                                                                        as country_list_review_state,
    served_countries,
    iff(country_list_status in ('COMPLETE_LIST', 'PARTIAL_LIST'), served_in_list_count_raw, null)
                                                                        as served_in_list_count,
    iff(country_list_status in ('COMPLETE_LIST', 'PARTIAL_LIST'), listed_unserved_count_raw, null)
                                                                        as listed_unserved_country_count,
    iff(country_list_status in ('COMPLETE_LIST', 'PARTIAL_LIST'), listed_unserved_countries_raw, null)
                                                                        as listed_unserved_countries,
    iff(country_list_status = 'COMPLETE_LIST', served_outside_list_count_raw, null)
                                                                        as served_countries_not_in_list,
    iff(brand_total_countries is null, null, served_countries > brand_total_countries)
                                                                        as served_exceeds_published_countries,
    iff(country_coverage_status like 'SUPPORTED%',
        round(100 * served_in_list_count_raw / nullif(list_country_count, 0), 1), null)
                                                                        as country_coverage_pct,
    iff(country_coverage_status like 'SUPPORTED%', listed_unserved_count_raw, null)
                                                                        as country_whitespace_count,
    -- Observed-list coverage: reliable subset ratio over the countries the source
    -- names (admissible OR quarantined), NULL only when no list exists, never >100.
    observed_list_country_count,
    iff(observed_list_country_count > 0, observed_list_admissibility, 'NONE')
                                                                        as observed_list_admissibility,
    iff(observed_list_country_count > 0, observed_list_as_of_period, null)
                                                                        as observed_list_as_of_period,
    iff(observed_list_country_count > 0, served_in_observed_list_raw, null)
                                                                        as served_in_observed_list,
    iff(observed_list_country_count > 0, served_outside_observed_list_raw, null)
                                                                        as served_outside_observed_list,
    iff(observed_list_country_count > 0, listed_unserved_in_observed_list_raw, null)
                                                                        as listed_unserved_in_observed_list,
    iff(observed_list_country_count > 0, listed_unserved_observed_countries_raw, null)
                                                                        as listed_unserved_observed_countries,
    iff(observed_list_country_count > 0,
        round(100.0 * served_in_observed_list_raw / nullif(observed_list_country_count, 0), 1), null)
                                                                        as observed_list_coverage_pct,
    iff(observed_list_country_count > 0, 'OBSERVED_LIST_' || observed_list_admissibility, 'NO_OBSERVED_LIST')
                                                                        as observed_list_coverage_status
from statused
{%- endmacro %}

{#
  Attribute UID-grain revenue to a merchant without ever duplicating economics.
  A SOURCE SYSTEM + UID resolved to exactly one PoC merchant is
  UNIQUE_MERCHANT. A UID resolved to several merchants is
  MULTI_MERCHANT_UNRESOLVED: merchant stays NULL and the amount is a visible
  reconciliation residual - no automatic or equal allocation between brands.
  No cross-system equivalence is inferred from a shared UID. Raw-UID matches with
  no exact system match are retained as UNMATCHED_SOURCE_KEY residuals.
  revenue exposes source_system, uid; resolution exposes data_source, uid, merchant.
#}
{% macro footprint_attribute_revenue(revenue, resolution) -%}
select
    r.*,
    case
        when ru.merchant_count is null then 'UNMATCHED_SOURCE_KEY'
        when ru.merchant_count = 1 then 'UNIQUE_MERCHANT'
        else 'MULTI_MERCHANT_UNRESOLVED'
    end                                                                         as attribution_status,
    iff(ru.merchant_count = 1, ru.first_merchant, null)                        as merchant,
    coalesce(ru.candidate_merchants, raw_scope.candidate_merchants)              as candidate_merchants,
    coalesce(ru.merchant_count, 0)                                               as candidate_merchant_count,
    ru.resolution_data_sources
from {{ revenue }} r
left join (
    select
        uid,
        upper(trim(data_source))                                                     as source_system,
        count(distinct merchant)                                                    as merchant_count,
        min(merchant)                                                               as first_merchant,
        listagg(distinct merchant, ' + ') within group (order by merchant)          as candidate_merchants,
        listagg(distinct data_source, ',') within group (order by data_source)      as resolution_data_sources
    from {{ resolution }}
    group by 1, 2
) ru
    on ru.uid = r.uid
   and ru.source_system = upper(trim(r.source_system))
join (
    select uid, listagg(distinct merchant, ' + ') within group (order by merchant) as candidate_merchants
    from {{ resolution }}
    group by uid
) raw_scope
    on raw_scope.uid = r.uid
{%- endmacro %}

{% macro footprint_gate_from_admissibility(admissibility) -%}
case
    when {{ admissibility }} in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER') then 'PASS'
    when {{ admissibility }} in ('QUARANTINED_SECONDARY', 'INADMISSIBLE_MISLABELED', 'INELIGIBLE_SOURCE') then 'FAIL'
    else 'UNKNOWN'
end
{%- endmacro %}

{% macro footprint_gate_from_review(review_state) -%}
case {{ review_state }} when 'APPROVED' then 'PASS' when 'REJECTED' then 'FAIL' else 'UNKNOWN' end
{%- endmacro %}

{#
  Versioned deterministic inclusion rule: a value qualifies only when EVERY
  mandatory gate is PASS and the value itself is computable. UNKNOWN, FAIL or a
  missing gate can never be overridden here (no LLM, no hidden analyst default).
#}
{% macro footprint_qualification_status(gate_columns, value_column) -%}
case
    when {% for gate in gate_columns %}coalesce({{ gate }}, 'UNKNOWN') = 'PASS' and {% endfor %}{{ value_column }} is not null
        then 'QUALIFIED'
    else 'WITHHELD'
end
{%- endmacro %}

{#
  gate_columns are plain column names (no table prefix); each non-PASS gate is
  reported as GATE_NAME=STATUS, plus VALUE_INPUTS_NOT_COMPUTABLE for a NULL value.
#}
{% macro footprint_withheld_reasons(gate_columns, value_column) -%}
nullif(array_to_string(array_construct_compact(
    {%- for gate in gate_columns %}
    iff(coalesce({{ gate }}, 'UNKNOWN') <> 'PASS', '{{ gate | upper }}=' || coalesce({{ gate }}, 'UNKNOWN'), null),
    {%- endfor %}
    iff({{ value_column }} is null, 'VALUE_INPUTS_NOT_COMPUTABLE', null)
), '|'), '')
{%- endmacro %}
