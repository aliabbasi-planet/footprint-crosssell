-- V2 OPPORTUNITY INSIGHTS INTEGRITY (hard fail). Returns one row per violated rule.
--   1. exactly the nine scoped merchants, one row each
--   2. opportunity_rank is a clean 1..9 permutation (transparent ranking)
--   3. the narrative is always present and grounded: non-empty, with a status flag,
--      and the deterministic fallback names its merchant (LLM text is not asserted
--      verbatim because it is non-deterministic, only that it exists)
--   4. gap_specificity, score basis and currency carry their contract labels
--   5. the opportunity score is the observed GMV TTM (non-negative), never invented
with insights as (
    select * from {{ ref('mart_opportunity_insights') }}
)

select 'merchant_set_mismatch' as failure, coalesce(i.merchant, m.merchant) as merchant
from insights i
full outer join {{ ref('merchant_scope') }} m on m.merchant = i.merchant
where i.merchant is null or m.merchant is null

union all

select 'not_exactly_nine_rows', to_varchar(count(*))
from insights
having count(*) <> 9

union all

select 'rank_not_1_to_9', to_varchar(count(*))
from (select distinct opportunity_rank from insights)
having count(*) <> 9 or min(opportunity_rank) <> 1 or max(opportunity_rank) <> 9

union all

select 'narrative_missing_or_too_short', merchant
from insights
where opportunity_narrative is null or length(trim(opportunity_narrative)) < 20
   or grounding_facts is null or length(trim(grounding_facts)) < 20

union all

select 'narrative_status_invalid', merchant
from insights
where ai_narrative_status not in ('AI_GENERATED', 'TEMPLATED_FALLBACK')

union all

-- The deterministic fallback must name its merchant (grounding we can assert).
select 'templated_narrative_not_grounded', merchant
from insights
where position(merchant in templated_narrative) = 0

union all

select 'gap_specificity_invalid', merchant
from insights
where gap_specificity not in
    ('NAMED_COUNTRY_GAPS', 'LISTED_FOOTPRINT_FULLY_SERVED', 'NO_ADMISSIBLE_COUNTRY_LIST')

union all

select 'score_not_observed_gmv', merchant
from insights
where opportunity_score_basis <> 'OBSERVED_GMV_TTM_EUR'
   or opportunity_score < 0
   or not equal_null(opportunity_score, coalesce(observed_gmv_ttm_eur, 0))

union all

select 'currency_or_context_label_missing', merchant
from insights
where currency_status <> 'UNVERIFIED_ASSUMED_EUR'
   or snapshot_id is null
   or policy_version is null
