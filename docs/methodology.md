# Methodology

Why the numbers are trustworthy, and where the judgement calls are. Everything
is glass-box: the rules below are visible in the dbt models and the UDFs, not
hidden in a black box.

## Measured internal footprint

The "served" side is 100% measured from Planet's CCL data — no external input.
Each CCL row is resolved to one of the 191 brands by `FP_RESOLVE_BRAND` (a
name-based banner/parent matcher), restricted to the 21 in-scope countries, and
aggregated to served sites / terminals / cities and TTM revenue per brand x
country (`int_internal_footprint`). Revenue-per-store is the economic basis for
valuing a gap.

## External evidence: verify or abstain

External facts enter only through the research loop and only with a **mandatory
source URL**. The Cortex verifier (`SP_FI_EXTRACT`) extracts facts strictly from
the cited sources, distinguishing a COUNTRY TOTAL from a GLOBAL total and a stock
count from a flow ("opened 50 this year"). An n8n abstain flag halves a fact's
confidence — it never deletes the value. Only COUNTRY-grain TOTAL counts become
external footprint.

## The reconcile (`int_external_footprint`)

Turning many raw facts into one published value per cell:

- **Authority tiering** (`FP_SOURCE_TIER`): HIGH (official/filing/register/.gov),
  LOW (scrapers/social/blogs), else MEDIUM.
- **Corroboration**: independence = a distinct registrable domain of a non-LOW
  citation; brand-owned domains collapse to one family. CORROBORATED needs >= 2
  independent families agreeing within tolerance
  (`|a-b| <= max(FP_AGREE_ABS_TOL, FP_AGREE_TOL * max(a,b))`); CONFLICTED = >= 2
  independent but fewer than 2 agree (the authority winner is still published).
- **Plausibility guard**: a candidate is quarantined if it exceeds the ceiling
  (10,000 sites for one brand in one country) or is more than 10x the brand's
  cross-market median without >= 2 corroborating families. A mis-parse can never
  be published.
- **Group/global-leak guard**: a cross-country figure (geo != the seeded job
  country) is sized only when >= 2 hosts corroborate it.
- **Confidence** (heuristic, uncalibrated, never a probability):
  `0.55*authority + 0.45*agreement`, times an abstain down-weight. Banded
  HIGH/MEDIUM/LOW.

## Gap, penetration, value

Per cell (`mart_gap_cell`): `gap_sites = max(external - served, 0)`;
`penetration = LEAST(100, 100 * served / external)` (capped — terminals-vs-sites
grain can push a raw ratio over 100); `gap_value = gap_sites * rev_per_store`,
using the cell's own rev/store where we serve there, else the brand median.
`ext_vs_served_flag = UNDERCOUNT_SUSPECT` marks the honest case where we already
serve more than the external estimate (never a negative gap).

## Operator reconcile (`int_operator_candidates` -> `mart_operator_intel`)

Who actually operates a brand in a market, which is often not the local CCL
account. Evidence comes from two lanes: web research and accepted internal
reviews (the commercial team's own knowledge), the latter ranking above every
external source (`VERIFIED_INTERNAL`). A franchisor guard demotes a
company-owned fact whose operator merely echoes the brand in a franchise
vertical, so a real local franchisee wins. Precedence in the published mart:
VERIFIED_INTERNAL (human) > GOLD label > reconciled external. A smart matcher
(normalised names + curated aliases + significant-token overlap) collapses naming
variants so "SSP" vs "Select Service Partner" reads as a MATCH, not a conflict.

## Warm intro (next best action)

A warm intro is a DIFFERENT served operator (or its SF ultimate parent group)
that runs two or more of our brands — never the brand's own home group, sister
brands, payment/admin umbrellas, or thin one-to-two-site links. It must clear
both the 5% group-share rule and the `FP_WARM_INTRO_MIN_SITES()` absolute floor.
Priority value is the illustrative gap value where evidence exists, else measured
TTM revenue; the latest brand-level AE verdict re-ranks it via a simple
multiplier (an empty feedback log is an exact no-op).

## The re-research worklist (`V_EXTERNAL_NEEDS_REVIEW`)

A prioritised, Snowflake-fed worklist for the n8n loop, ordered by `priority_rank`:
material cells first (`THIN_EVIDENCE_MATERIAL`, sub-tiered A_CONFLICTED >
B_LOW_CONF > C_MEDIUM_SINGLE > D_HIGH_SINGLE), then hygiene categories
(quarantined above-ceiling / unresolved, large-unverified, undercount-suspect).
`gap_eur` is the value at stake; 0 means re-running changes no published number.

## Glass-box scoring

- **Reliability** (`mart_brand_score`): `0.60 * ln-scaled served stores + 0.40 *
  country coverage`, as a 0-100 index with High/Medium/Low tiers.
- **ICP** (`v_target_playbook`): six exposed 0-1 components (vertical fit, gap
  value, whitespace, warm intro, evidence, enterprise) blended with weights that
  sum to 1.00 — the components are published so the score is explainable.

## Operator resolution and the register adapter (not built)

`dim_operator_resolution` resolves each served operator to a canonical operating
entity and ultimate parent group using Planet's own Salesforce account hierarchy
(`CURATED_SALESFORCE_ACCOUNT`), walking `parent_id` / `ultimate_parent`. This is
the honest substitute for a Dun & Bradstreet match: there is no D&B licence or
DUNS field anywhere upstream, so `duns` is always NULL and reserved for a future
licensed match.

A public-register enrichment path (SEC EDGAR for US-listed parents, UK Companies
House for UK entities) was scoped but is **intentionally not built** — it needs
an external access integration, network rules, and API secrets that are out of
scope here. If added later it would populate its own `register_*` columns and
still leave `duns` NULL (those registers issue CIKs / company numbers, not DUNS).
It is noted here rather than carried as dead SQL.

## Parity with the legacy build

The clean branch reorganizes the legacy SQL; it does not re-derive the numbers.

- **Carried verbatim** (logic byte-for-byte, only `ref()`/`source()`/`${...}`
  substituted): the external reconcile, gap marts, SoW, next-best-action, brand
  score, operator reconcile, all presentation views, the UDF bodies, and the
  Cortex research procedures.
- **Moved engine**: the mart-building CTAS that lived inside `SP_FI_REFRESH` /
  `SP_OP_RECONCILE` are now dbt models (one definition each); "refresh" is
  `dbt build`.
- **Renamed**: `FP_RESOLVE_BRAND25` -> `FP_RESOLVE_BRAND` (the "25" was a stale
  limited-study artifact).
- **Dropped**: `FP_ALIAS_CANON` (defined but never called — the operator reconcile
  uses an alias join); the persistent-table `MERGE`/`ALTER` migration shims
  (folded into clean `CREATE ... IF NOT EXISTS`); `BENCHMARK_OPT15` and the
  `footprint_unified` app (legacy artifacts on a frozen schema).
- **Gold labels**: moved from a runtime `MERGE` into version-controlled dbt seeds,
  so changes to ground truth are reviewed in git.
