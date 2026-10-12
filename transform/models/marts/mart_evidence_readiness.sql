{{ config(materialized='table', tags=['footprint_v2']) }}

-- =============================================================================
-- mart_evidence_readiness  —  9 merchants x 13 gates (contract footprint-v2.0).
--
-- Each gate records PASS / FAIL / UNKNOWN / NOT_APPLICABLE with the reason, the
-- evidence reference and - for human gates - the reviewer role and decision date.
--   COMPUTED gates are derived deterministically from the data and can NOT be
--   overridden by any approval (e.g. no exposure => BENCHMARK_SUPPORT FAIL).
--   HUMAN_APPROVAL gates read only run-time approvals for the CURRENT policy
--   version (var footprint_policy_approvals); no approval => UNKNOWN.
-- is_mandatory_for_qualification gates must ALL pass before any ledger value can
-- qualify. COUNTRY_LIST_COMPLETENESS gates global coverage only, and
-- WALLET_DENOMINATOR gates true share of wallet only.
-- =============================================================================

{% set human_gates = [
    {'id': 'MERCHANT_SCOPE', 'order': 1, 'name': 'Merchant brand / group / operator boundary', 'owner': 'Account owner',
     'blocks': 'Any footprint or revenue aggregation for this merchant',
     'action': 'Account owner to approve the brand/group/operator boundary'},
    {'id': 'PHYSICAL_SITE_GRAIN', 'order': 6, 'name': 'Physical-site identity and comparable unit', 'owner': 'Data owners',
     'blocks': 'Any physical-unit gap, depth or new-country estimate',
     'action': 'Data owners to supply and approve an effective-dated UID-to-site bridge with installation/decommission dates',
     'default_reason': 'Internal counts are source UIDs (payment points); no approved effective-dated UID-to-site bridge'},
    {'id': 'FINANCE_RECONCILIATION', 'order': 7, 'name': 'Revenue reconciled to Finance controls', 'owner': 'Finance',
     'blocks': 'Reconciled observed revenue label and benchmark qualification',
     'action': 'Finance to confirm currency, net/gross recognised basis, rebates/credits and the latest complete month',
     'default_reason': 'Currency, net/gross basis, rebates and month completeness are not in the source and not reconciled'},
    {'id': 'REVENUE_ATTRIBUTION', 'order': 9, 'name': 'Approved brand attribution of revenue', 'owner': 'Data owners',
     'blocks': 'Merchant-level revenue and benchmark qualification',
     'action': 'Data owners to approve UID-to-brand attribution; shared UIDs stay an explicit residual'},
    {'id': 'COMMERCIAL_ELIGIBILITY', 'order': 10, 'name': 'Country-product eligibility and addressability', 'owner': 'Commercial / product owners',
     'blocks': 'Qualification of any opportunity for this merchant',
     'action': 'Commercial/product owners to evidence country-product availability (licensing, DCC, Tax Free), contracts and addressability',
     'default_reason': 'Country-product eligibility, contracts and addressability are not evidenced'},
    {'id': 'ASSUMPTION_APPROVAL', 'order': 12, 'name': 'Approved capture and rollout assumptions', 'owner': 'Finance / commercial',
     'blocks': 'Qualified annual and first-year scenario values',
     'action': 'Finance/commercial to approve capture fraction and rollout cohorts for this policy version',
     'default_reason': 'No approved capture/rollout assumptions; 10/25/100% capture remain illustrative only'},
] %}

with merchants as (
    select merchant, vertical, scope_level, scope_status, known_boundary_issue, owner_role
    from {{ ref('merchant_scope') }}
),

coverage as (
    select * from {{ ref('int_country_set_coverage') }}
),

revenue as (
    select
        m.merchant,
        max(iff(f.attribution_status = 'UNIQUE_MERCHANT', f.datemonth, null))                     as merchant_data_through,
        count(distinct iff(f.attribution_status = 'UNIQUE_MERCHANT', f.uid, null))                as attributed_uids,
        count(distinct iff(f.attribution_status = 'MULTI_MERCHANT_UNRESOLVED', f.uid, null))      as shared_uids
    from merchants m
    left join {{ ref('int_revenue_uid_product_month') }} f
        on f.merchant = m.merchant
        or (f.attribution_status = 'MULTI_MERCHANT_UNRESOLVED'
            and position(' + ' || m.merchant || ' + ' in ' + ' || f.candidate_merchants || ' + ') > 0)
    group by 1
),

benchmark as (
    select
        merchant,
        count(*)                                                as cohorts,
        count_if(comparable_annual_rate_eur is not null)        as supported_cohorts
    from {{ ref('int_benchmark_v2') }}
    group by 1
),

approvals as (
    {{ footprint_policy_approvals_sql() }}
),

approval as (
    select
        a.gate_id,
        m.merchant,
        a.decision,
        a.reviewer_role,
        a.decided_at,
        a.evidence_ref
    from approvals a
    join merchants m
        on a.merchant = m.merchant
    where a.policy_version = '{{ footprint_policy_version() }}'
      and a.decision in ('APPROVED', 'REJECTED')
      and nullif(trim(a.reviewer_role), '') is not null
      and nullif(trim(a.evidence_ref), '') is not null
      and a.decided_at <= current_date()
    qualify row_number() over (
        partition by a.gate_id, m.merchant
        order by iff(a.merchant = m.merchant, 0, 1), a.decided_at desc nulls last,
                 iff(a.decision = 'REJECTED', 0, 1), a.evidence_ref
    ) = 1
),

facts as (
    select
        m.*,
        c.brand_units_admissibility,
        c.brand_countries_admissibility,
        c.brand_units_review_state,
        c.brand_countries_review_state,
        c.brand_freshness_status,
        c.brand_source_url,
        c.brand_as_of_period,
        c.brand_total_countries,
        c.country_list_status,
        c.country_coverage_status,
        c.list_country_count,
        r.merchant_data_through,
        r.attributed_uids,
        r.shared_uids,
        coalesce(b.cohorts, 0)              as benchmark_cohorts,
        coalesce(b.supported_cohorts, 0)    as supported_cohorts
    from merchants m
    left join coverage c  on c.merchant = m.merchant
    left join revenue r   on r.merchant = m.merchant
    left join benchmark b on b.merchant = m.merchant
),

gates as (
    {% for g in human_gates %}
    select
        f.merchant,
        '{{ g.id }}'                                                    as gate_id,
        {{ g.order }}                                                   as gate_order,
        '{{ g.name }}'                                                  as gate_name,
        'HUMAN_APPROVAL'                                                as gate_kind,
        true                                                            as is_mandatory_for_qualification,
        {% if g.id in ['PHYSICAL_SITE_GRAIN', 'FINANCE_RECONCILIATION', 'COMMERCIAL_ELIGIBILITY'] %}
        'UNKNOWN'
        {% else %}
        case ap.decision when 'APPROVED' then 'PASS' when 'REJECTED' then 'FAIL' else 'UNKNOWN' end
        {% endif %}
                                                                         as gate_status,
        case
        {% if g.id in ['PHYSICAL_SITE_GRAIN', 'FINANCE_RECONCILIATION', 'COMMERCIAL_ELIGIBILITY'] %}
            when true then '{{ g.default_reason }}; approval metadata alone cannot supply missing operational inputs'
        {% endif %}
            when ap.decision is not null
                then ap.decision || ' by ' || coalesce(ap.reviewer_role, '(role missing)')
                     || ' on ' || coalesce(to_varchar(ap.decided_at), '(date missing)')
        {%- if g.id == 'MERCHANT_SCOPE' %}
            else f.scope_level || ' scope, ' || f.scope_status || ': ' || f.known_boundary_issue
        {%- elif g.id == 'REVENUE_ATTRIBUTION' %}
            else coalesce(f.shared_uids, 0) || ' UIDs shared with another PoC merchant are held as an unattributed residual; brand attribution not approved'
        {%- else %}
            else '{{ g.default_reason }}'
        {%- endif %}
        end                                                             as status_reason,
        ap.evidence_ref                                                 as evidence_ref,
        ap.reviewer_role                                                as reviewer_role,
        ap.decided_at                                                   as reviewed_at,
        {%- if g.id == 'MERCHANT_SCOPE' %}
        f.owner_role                                                    as owner_role,
        {%- else %}
        '{{ g.owner }}'                                                 as owner_role,
        {%- endif %}
        '{{ g.blocks }}'                                                as blocks,
        '{{ g.action }}'                                                as next_action
    from facts f
    left join approval ap
        on ap.merchant = f.merchant
       and ap.gate_id = '{{ g.id }}'
    union all
    {% endfor %}

    select
        merchant,
        'SOURCE_ADMISSIBILITY', 2, 'Option A source admissibility of brand totals', 'COMPUTED', true,
        case
            when brand_units_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')
             and brand_countries_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER') then 'PASS'
            when brand_units_admissibility in ('QUARANTINED_SECONDARY', 'INADMISSIBLE_MISLABELED', 'INELIGIBLE_SOURCE')
              or brand_countries_admissibility in ('QUARANTINED_SECONDARY', 'INADMISSIBLE_MISLABELED', 'INELIGIBLE_SOURCE') then 'FAIL'
            else 'UNKNOWN'
        end,
        'brand units: ' || coalesce(brand_units_admissibility, 'NOT_SOURCED')
            || '; brand countries: ' || coalesce(brand_countries_admissibility, 'NOT_SOURCED')
            || '; country list: ' || country_list_status,
        brand_source_url, null, null, 'Evidence owner',
        'Qualified footprint figures for this merchant',
        'Replace quarantined or unreviewed evidence with a brand-published or public-register assertion (Option A workflow)'
    from facts

    union all

    select
        merchant,
        'EVIDENCE_REVIEW', 3, 'Human provenance review of the selected brand evidence', 'HUMAN_APPROVAL', true,
        case
            when brand_units_review_state = 'APPROVED' and brand_countries_review_state = 'APPROVED' then 'PASS'
            when brand_units_review_state = 'REJECTED' or brand_countries_review_state = 'REJECTED' then 'FAIL'
            else 'UNKNOWN'
        end,
        'brand units review: ' || coalesce(brand_units_review_state, 'NOT_SOURCED')
            || '; brand countries review: ' || coalesce(brand_countries_review_state, 'NOT_SOURCED'),
        brand_source_url, null, null, 'Evidence reviewer',
        'Promotion of any external figure into a qualified result',
        'Evidence reviewer to verify each source_url and record review_state in the seed via a reviewed change'
    from facts

    union all

    select
        merchant,
        'EVIDENCE_FRESHNESS', 4, 'Freshness of the selected brand evidence', 'COMPUTED', true,
        case brand_freshness_status when 'FRESH' then 'PASS' when 'STALE' then 'FAIL' else 'UNKNOWN' end,
        'as of ' || coalesce(brand_as_of_period, 'n/a') || ': ' || coalesce(brand_freshness_status, 'NOT_SOURCED'),
        brand_source_url, null, null, 'Evidence owner',
        'Qualified footprint figures for this merchant',
        'Evidence owner to approve a maximum evidence age (var evidence_max_age_months) and refresh stale assertions'
    from facts

    union all

    select
        merchant,
        'COUNTRY_LIST_COMPLETENESS', 5, 'Complete dated brand country list', 'COMPUTED', false,
        case country_list_status
            when 'COMPLETE_LIST'    then 'PASS'
            when 'PARTIAL_LIST'     then 'FAIL'
            when 'QUARANTINED_LIST' then 'FAIL'
            else 'UNKNOWN'
        end,
        country_coverage_status || ': ' || coalesce(list_country_count, 0) || ' admissible listed countries vs published total '
            || coalesce(to_varchar(brand_total_countries), 'n/a'),
        brand_source_url, null, null, 'Evidence owner',
        'Global country coverage % and global whitespace counts (local opportunities disclose incomplete scope instead)',
        'Source a complete dated country list from a brand-published or register source that reconciles to the published total'
    from facts

    union all

    select
        merchant,
        'REVENUE_FRESHNESS', 8, 'Revenue data-through within approved staleness', 'COMPUTED', true,
        case
            when merchant_data_through is null then 'UNKNOWN'
            {%- if var('revenue_max_staleness_months', none) is none %}
            else 'UNKNOWN'
            {%- else %}
            when datediff('month', merchant_data_through, current_date()) <= {{ var('revenue_max_staleness_months') }} then 'PASS'
            else 'FAIL'
            {%- endif %}
        end,
        iff(merchant_data_through is null,
            'no attributed revenue rows (missing feed or unmatched UIDs, not zero revenue)',
            'attributed revenue data through ' || to_varchar(merchant_data_through, 'YYYY-MM')
            {%- if var('revenue_max_staleness_months', none) is none %}
            || '; no approved maximum staleness'
            {%- else %}
            || '; approved maximum staleness {{ var('revenue_max_staleness_months') }} months'
            {%- endif %}),
        null, null, null, 'Finance',
        'Observed revenue and benchmark qualification',
        'Finance/data owners to approve a maximum staleness (var revenue_max_staleness_months) and refresh revenue feeds'
    from facts

    union all

    select
        merchant,
        'BENCHMARK_SUPPORT', 11, 'Comparable benchmark with independent exposure', 'COMPUTED', true,
        iff(supported_cohorts > 0 and supported_cohorts = benchmark_cohorts, 'PASS', 'FAIL'),
        'comparable rate available for ' || supported_cohorts || ' of ' || benchmark_cohorts
            || ' merchant x country x product cohorts; no independent eligible site-month exposure exists',
        null, null, null, 'Data owners',
        'Any qualified annual or first-year value',
        'Supply independently verified eligible site-month exposure and validate cohort support before any rate is used'
    from facts

    union all

    select
        merchant,
        'WALLET_DENOMINATOR', 13, 'Compatible customer total eligible TPV (share of wallet)', 'COMPUTED', false,
        'FAIL',
        'NOT_AVAILABLE: no customer total eligible TPV across providers for the same entity/product/country/period/currency',
        null, null, null, 'Account owner / Finance',
        'True share-of-wallet result only (footprint and revenue work are not blocked)',
        'Obtain a compatible wallet denominator; until then share of wallet stays NOT_AVAILABLE'
    from facts
)

select
    merchant,
    gate_id,
    gate_order,
    gate_name,
    gate_kind,
    is_mandatory_for_qualification,
    gate_status,
    status_reason,
    evidence_ref,
    reviewer_role,
    reviewed_at,
    owner_role,
    blocks,
    next_action,
    '{{ footprint_snapshot_id() }}'     as snapshot_id,
    '{{ footprint_policy_version() }}'  as policy_version
from gates
