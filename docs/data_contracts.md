# Data contracts

## Grid

191 enterprise brands x 21 Western-European markets = **4,011 brand-country
cells**. Every footprint model LEFT JOINs the grid, so a cell always exists even
where we serve nothing and have found nothing externally — absence is data.

## Inputs (dbt sources)

| Source                          | Grain                     | Used for |
| ------------------------------- | ------------------------- | -------- |
| `ccl_datamart.DIM_CCL_CUSTOMER` | served site               | internal footprint, operators |
| `ccl_curated.CURATED_CCL_REVENUE` | brand x country x month | TTM revenue / rev-per-store |
| `ccl_curated.CURATED_SALESFORCE_ACCOUNT` | SF account        | operator -> ultimate parent resolution |
| `blackboard.FACT_EXTERNAL_EVIDENCE` | citation-gated fact   | external footprint counts, operating model |
| `blackboard.FACT_OPERATOR_EVIDENCE` | citation-gated fact   | external operator / franchisee |
| `blackboard.LANDING_SERP_RAW`   | research answer           | data-quality abstain flags |
| `feedback.AE_FEEDBACK`          | AE verdict                | next-best-action re-rank |
| `feedback.OPERATOR_REVIEW`      | review action             | internal-knowledge operator lane |

The blackboard and feedback tables are created empty by `snowflake/20_research`;
the pipeline builds and the marts report `PENDING_EXTERNAL` until evidence lands.

## Outputs (gold marts)

| Mart                        | Grain              | Key columns |
| --------------------------- | ------------------ | ----------- |
| `MART_GAP_CELL`             | brand x country    | served/external sites, gap, penetration, coverage_state, gap_value_illustrative_eur |
| `MART_BRAND_SOW`            | brand (unique)     | served, rev_ttm_eur, external_sites, gap, penetration, sow_state |
| `MART_BRAND_SCORE`          | brand (unique)     | reliability_score/tier, priority_score/rank |
| `MART_COMMERCIAL_COVERAGE`  | brand (unique)     | ae_owner, coverage_state |
| `MART_NEXT_BEST_ACTION`     | brand (unique)     | priority_value/rank, recommended_action, play_type, warm intro, feedback rank |
| `MART_OPERATOR_INTEL`       | brand x country    | internal vs external operator, validation_state, operator_contradiction |
| `MART_OPERATOR_NETWORK`     | operator x brand x country | group reach, served highlight |
| `MART_OPERATOR_OPPORTUNITIES` | operator (unique) | brands/countries served, cross-brand flag |

## Headline numbers

- **~EUR 9.2M** illustrative cross-sell gap value (`SUM(MART_BRAND_SOW.gap_value_illustrative_eur)`),
  reconciling across `MART_GAP_CELL` = `MART_BRAND_SOW` = `MART_NEXT_BEST_ACTION`
  (asserted by `tests/assert_gap_value_reconciles.sql`).
- 154/191 brands have external footprint evidence; `operating_model` is UNKNOWN
  for most cells until the research lane fills it.

## Currency / honesty

Revenue and all gap values are **illustrative and unverified**, carried as
`currency_status = 'UNVERIFIED_ASSUMED_EUR'`. They are decision-support figures,
not audited financials. "Gap" is unserved external sites (external estate minus
served), floored at zero; gap value is unserved sites x revenue-per-store.

## Invariants (the governance gate)

`V_BUILD_INVARIANTS` (and `tests/assert_build_invariants_pass.sql`) assert, at any
data volume:

- the grid is exactly 191 x 21 = 4,011;
- `V_CELL_PRIORITY` covers every cell, and a cell is SIZED iff it carries a
  composite priority;
- exactly one published operator winner per cell, equal to the roster rank-1 set;
- every published external operator carries a validation state + source URL;
- VERIFIED_INTERNAL only ever comes from the internal-knowledge lane;
- `gap_sites` is never negative.
