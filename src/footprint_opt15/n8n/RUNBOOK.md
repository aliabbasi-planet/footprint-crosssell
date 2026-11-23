# Option 1.5 — RUNBOOK: uncovered market + brand detail (end-to-end)

This is the **go-forward plan** that ties the three n8n discovery lanes, the Snowflake
Cortex extract, and the five analytics views into one pipeline that answers the brief:

> *the number of uncovered outlets per brand, and the detail — which stores / locations
> (with addresses), revenue, and the products/providers they use.*

It is the orchestration layer. For node-by-node build detail of each lane, follow the
per-lane guides it links; this file owns the **sequence, the shared gotchas, the
credentials, the cost, and the views you query at the end**. Everything lives in
`DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15`; nothing reads or writes another team's
schema.

---

## 1. What you asked for → where it comes out

Query these five views (defined in `sql/option15/10_analytics_views.sql`, already created).
They read the landing tables **directly**, so they are always live — they fill in as each
lane runs, with **no dbt build required**.

| You want | View | Answered by | Live now? |
|---|---|---|---|
| **Uncovered count per brand** (+ products, revenue, domain) | `VW_UNCOVERED_BY_BRAND` | Option A + AI-Mode + internal | **Yes** (21 brands) |
| Uncovered per **brand × country** (external vs internal vs gap) | `VW_UNCOVERED_BY_COUNTRY` | Option A + AI-Mode + internal | **Yes** (123 rows) |
| **Which stores / locations, with addresses** | `VW_STORE_LOCATIONS` | Google Places (+ AI-Mode city hints) | City hints now; **street addresses after the Places lane runs** |
| **Revenue + firmographics + contact** | `VW_BRAND_FIRMOGRAPHICS` | Apollo (+ AI-Mode revenue/domain/op-model) | AI-derived now; **full after the Apollo lane runs** |
| **Products / providers they use** | `VW_PRODUCTS_BY_BRAND` | AI-Mode | **Yes** |

So two of the five headline deliverables (store **addresses** and Apollo **firmographics**)
need you to run a lane with an API key — everything else is populated today.

---

## 2. Architecture at a glance

```
FOOTPRINT_DISCOVERY_JOBS (brand × country, APPROVED)
        │
        ├── Lane 1  AI MODE  (SerpApi google_ai_mode)  ─▶ LANDING_AI_MODE_RAW / _SIGNAL
        │        └─ node "Cortex extract facts" ───────▶ LANDING_AI_MODE_FACT   (grained, cited)
        │
        └── Lane 2  PLACES   (Google Places New)       ─▶ LANDING_EXT_PLACES     (store addresses)

Brands (resolved domains)
        └── Lane 3  APOLLO   (Apollo + Frankfurter FX) ─▶ LEAD_ENRICHMENT / LANDING_APOLLO_RAW / FX_RATES

   LANDING_* + INT_INTERNAL_FOOTPRINT + INT_EXTERNAL_EVIDENCE
        └── 5 analytics VIEWS  (VW_UNCOVERED_BY_BRAND, …)  ← you query these
```

- **AI runs at ingestion, never in the dbt build.** Lane 1 calls SerpApi, then the Cortex
  `AI_COMPLETE` extract runs over the *stored* answers (no second search). Candidate dbt
  builds forbid `AI_*` side-effects.
- **Option A always outranks AI.** Where a brand-published / register count exists
  (`INT_EXTERNAL_EVIDENCE`), the views use it; AI-Mode only **extends** coverage into
  countries Option A is silent on (`external_basis` tells you which).
- **Nothing sizes.** Every view row is `qualifies_for_sizing = FALSE` and carries a
  `source_url`. "Uncovered" = external units − active Planet payment points; it is an
  ILLUSTRATIVE triage gap, not a forecast.

---

## 3. Current data state (measured)

| Object | Rows | Meaning |
|---|---:|---|
| `FOOTPRINT_DISCOVERY_JOBS` | 115 | **0 APPROVED** — all prior jobs are DONE; re-approve to re-run a lane |
| `LANDING_AI_MODE_RAW` | 232 | AI-Mode answers (run `ai-20261103-095149`) |
| `LANDING_AI_MODE_FACT` | 694 | grained cited facts (200 country counts, 75 city, 82 revenue, 51 domain, 45 provider, …) |
| `INT_EXTERNAL_EVIDENCE` | — | Option A country units (selected) |
| `INT_INTERNAL_FOOTPRINT` | 313 | Planet active payment points per brand × country |
| `LANDING_EXT_PLACES` | **0** | Places lane has **never run** → no street addresses yet |
| `LEAD_ENRICHMENT` / `LANDING_APOLLO_RAW` / `FX_RATES` | **0 / 0 / 0** | Apollo lane has **never run** |

View rows today: `VW_UNCOVERED_BY_BRAND` 21, `VW_UNCOVERED_BY_COUNTRY` 123,
`VW_STORE_LOCATIONS` 75 (AI city hints), `VW_BRAND_FIRMOGRAPHICS` 22, `VW_PRODUCTS_BY_BRAND` populated.

---

## 4. Go-forward sequence

### Step 0 — Credentials (one-time, in n8n; see §5)
Create the four credentials and re-select them on import (the JSONs ship `REPLACE_ME`).

### Step 1 — (optional) widen AI-Mode coverage
You already have 694 facts, so this is only to add **more countries/brands** or refresh.
If you skip it, go to Step 2.
```sql
-- re-approve jobs for a fresh AI-Mode pass (all lanes share this flag — see the gotcha)
UPDATE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS
SET status = 'APPROVED' WHERE status = 'DONE';
```
Run `fp_ai_mode_discovery` (guide: [`README_AI_MODE.md`](README_AI_MODE.md)). Its last node
calls `SP_AI_MODE_EXTRACT(run_id)` automatically, so new facts land grained + cited.
To re-extract existing answers with a stronger model (better revenue/units, less product
noise — see §10): `CALL …SP_AI_MODE_EXTRACT('ai-20261103-095149','claude-sonnet-4-6',0,TRUE);`

### Step 2 — Places lane → store locations WITH addresses  (REQUIRED for that deliverable)
```sql
UPDATE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS
SET status = 'APPROVED' WHERE status = 'DONE';   -- re-approve before this lane
```
Run `fp_places_discovery` (guide: [`README.md`](README.md), Parts C/H/I for pagination,
tiling and precision). The HTTP node now **paginates natively** (up to 3 pages ≈ 60 stores
per job). For big countries, **tile**: add `search_area` rows (one per city) to the jobs
table — the request builder already appends `", {search_area}"`. Rows land in
`LANDING_EXT_PLACES`; `VW_STORE_LOCATIONS` then shows real addresses/lat-long/website.

### Step 3 — Apollo lane → firmographics, revenue (EUR), contact  (REQUIRED for that deliverable)
Run `fp_lead_enrichment` (guide: [`README_ENRICHMENT.md`](README_ENRICHMENT.md)). It does
**not** use the jobs table — it reads brands via `Get Brands` (resolving each brand's domain
from `LANDING_AI_MODE_FACT` DOMAIN facts first, then `LANDING_EXT_PLACES.website`), so run it
**after** Step 1/2 so domains resolve. It also fetches the ECB USD→EUR rate into `FX_RATES`
(which back-fills `revenue_eur_hint` in the brand/firmographics views). Lands
`LEAD_ENRICHMENT` + `LANDING_APOLLO_RAW`.

### Step 4 — Query the five views (§7). Done.

---

## 5. Credentials (consolidated)

| Credential | Type | Used by | Notes |
|---|---|---|---|
| **Snowflake OPT15 (service)** | Snowflake (key-pair service user) | every Snowflake node in all 3 lanes | write to `DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15`, wh `DATA_SCIENCE`. Interactive SSO can't run headless. |
| **SerpApi key** | Query Auth (`api_key`) | `SerpApi AI Mode` | plan must include the `google_ai_mode` engine |
| **Google Places key** | Header Auth (`X-Goog-Api-Key`) | `Places searchText` | restrict key to *Places API (New)* only |
| **Apollo key** | Header Auth (`x-api-key`) | `Apollo org enrich` / `people search` / `people match` | base `https://api.apollo.io/api/v1` |

Frankfurter FX needs **no key**. Keys live only in credentials, never in the JSON or a node field.

---

## 6. Cost & credits

| Lane | Billable calls | Rough cost | Control |
|---|---|---|---|
| AI Mode | ≤ 2 SerpApi searches/job | per SerpApi plan (run log stamps `≈$0.02`/search, not billing-grade) | `batchSize=1`; `LIMIT` on Get Approved Jobs for a smoke test |
| Cortex extract | ~1 `AI_COMPLETE`/answer | Snowflake AI credits (small; `llama3.3-70b` default) | idempotent — skips already-extracted run×job×question |
| Places | 1–3 requests/job (pagination) | Google Places New, standard tier (field mask limited to Essentials/Pro) | cap 3 pages; tile only where coverage is low |
| Apollo | org enrich 1 credit; people **search 0**; people **match 1 credit/email** | per Apollo plan | we never reveal phones (needs webhook); contacts gated by lawful basis |

---

## 7. The five analytics views

All in `DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15`. Every row: `qualifies_for_sizing=FALSE`
+ a `source_url`/citation. Built on a brand canonicaliser UDF `FP_CANON_BRAND` that bridges
`BURGER KING` / `KING FOODS` → the internal `BURGER KING / KING FOODS` grouping.

**`VW_UNCOVERED_BY_BRAND`** — the headline. One row per brand:
`total_uncovered_units`, `n_whitespace_countries`, `total_external_units`,
`total_internal_served_points`, `products_they_use`, `capabilities_present`,
`official_domain`, `operating_model`, `revenue_value`/`revenue_currency`/`revenue_eur_hint`,
`n_countries_option_a` vs `n_countries_ai_only` (provenance split).
```sql
SELECT brand, total_uncovered_units, n_whitespace_countries, products_they_use, revenue_value
FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.VW_UNCOVERED_BY_BRAND
ORDER BY total_uncovered_units DESC;
```

**`VW_UNCOVERED_BY_COUNTRY`** — brand × country: `external_units`, `external_basis`
(`OPTION_A`|`AI_MODE`), `corroborated_by_ai`, `internal_served_points`, `uncovered_units`,
`is_whitespace`, `gap_kind` (DEPTH/WIN_BACK/NEW_COUNTRY), `providers_in_country`, `source_url`.

**`VW_STORE_LOCATIONS`** — one row per store: `brand, country, city, location_name, address,
latitude, longitude, location_kind, website, source_url, basis`. `basis='GOOGLE_PLACES'` =
real address (after Step 2); `basis='AI_MODE_CITY_HINT'` = city-level count hint
(`location_count_hint`) available now.

**`VW_BRAND_FIRMOGRAPHICS`** — `legal_name, hq_country/city, website_or_domain,
primary_vertical, operating_model, employees, revenue_usd, revenue_eur_hint, revenue_band,
has_contact_pii, pii_lawful_basis, primary_source`. AI-derived now; Apollo fills the rest.

**`VW_PRODUCTS_BY_BRAND`** — brand × item: `item_kind` (`CAPABILITY` e.g. DCC / tokenization /
tax-free, or `PROVIDER` e.g. Adyen / Oracle OPERA / Worldline), `geo_scope`, `sample_source_url`.

---

## 8. Governance invariants (unchanged across the lanes)
- `source_url` + `as_of` on every fact; **uncited → withheld** (the Cortex extractor drops any
  fact whose `source_ref` doesn't resolve to a real `references[]` URL).
- `qualifies_for_sizing = FALSE` on every landing + view row; Tier B tagged.
- Option A outranks AI everywhere; AI only extends coverage.
- Keys in credentials; writes only to the OPT15 schema; all MERGEs idempotent per run_id.

**Shared-flag gotcha:** the AI-Mode and Places lanes both consume
`FOOTPRINT_DISCOVERY_JOBS WHERE status='APPROVED'` and both end by setting those rows to
`DONE`. Re-approve (`UPDATE … SET status='APPROVED'`) **before each** job-driven lane, or the
second lane will find nothing. (Backlog item §10: give each lane its own status column.)

---

## 9. AWS Bedrock AI Agent in n8n — optional, not recommended here

You asked whether to use a Bedrock model / AI-Agent node in n8n. You *can* slot an **AI Agent
(AWS Bedrock Chat Model)** node in place of — or alongside — the `Parse + gate signals` step
to turn AI-Mode prose into structured rows inside n8n. We **recommend keeping extraction in
Snowflake Cortex** instead, for the reasons already documented in
[`README.md`](README.md) Part I:
- the raw answer already lands in `LANDING_AI_MODE_RAW`, so re-processing is **SQL over stored
  data with no second API call** (cheaper, idempotent, re-runnable);
- governance, provenance and the citation-gating live in Snowflake; a Bedrock detour ships data
  to a second vendor and a second key to manage;
- `SP_AI_MODE_EXTRACT` already does grain-correct, citation-gated extraction and accepts a
  stronger model as an argument.

If you still want Bedrock: add the **AI Agent** node after `SerpApi AI Mode`, feed it the
answer text + `references[]`, and make it emit the **same JSON schema** the Cortex proc uses
(`facts[]` with `fact_type, geo_grain, geo_name, value_number, source_ref, …`), then MERGE into
`LANDING_AI_MODE_FACT` with the identical citation-resolution SQL — so provenance is preserved.
Keep the Snowflake path as the default; treat Bedrock as a drop-in only if a required model is
unavailable in Cortex.

---

## 10. Accuracy upgrades (Tier 1 + Tier 2 — applied) & remaining backlog
**Applied (Tier 1):**
- **Localized AI-Mode search.** The `SerpApi AI Mode` node now sends `gl` (country ISO-2 from the job's `region_code`), `hl` (local language, mapped per country) and `location` (the city when a `search_area` tile is seeded). Localizing to the target country sharply improves in-country counts and surfaces local-language sources. Takes effect on the **next** AI-Mode run.
- **Stronger + stricter extract.** `SP_AI_MODE_EXTRACT` now defaults to `claude-sonnet-4-6` with an enum-constrained schema: `product_family` ∈ {DCC, ACQUIRING, TOKENIZATION, TAX_FREE, GATEWAY, PMS, FRAUD, OTHER}, ISO `currency`, and **revenue normalized to MILLIONS of the currency + year**. The existing 232 answers were re-extracted (678 facts; revenue now e.g. `26200 USD MILLIONS 2025`, products clean enums). `revenue_unit`/`revenue_eur_hint_millions` surfaced in the views.
- **Richer Apollo.** `LANDING_APOLLO_RAW` gained `technologies` (payment/commerce tech in use — competitor-displacement signal) and `founded_year`; contact titles sharpened to payments/finance/retail-ops decision-makers. Surfaced in `VW_BRAND_FIRMOGRAPHICS`. Fills when the Apollo lane runs.

**Remaining backlog:**
- **Revenue value accuracy.** Units are now consistent (MILLIONS + currency + year), but the *amount* is still only as good as the cited source (a model may cite a segment/region figure). Treat as a cited hint for review, not sizing.
- **Per-lane job status** (see §8 gotcha).
- **Dashboard.** Point the Streamlit app at these views (add them to `CANDIDATE_TABLES` in
  `apps/streamlit/lib/data.py`) to surface the uncovered/stores/firmographics tabs.

**Applied (Tier 2 — data-correctness, after a colleague cross-check of 20 priority markets):**
- **P1 — presence-based uncovered (not a unit-mismatched subtraction).** `VW_UNCOVERED_BY_COUNTRY` no longer computes `external_stores − Planet_payment_points` (which wrongly floored present markets to 0 "covered", mixing store grain with payment-point grain). It now: `uncovered_units = full external store base` ONLY where Planet has 0 active payment points (`WHITESPACE_FULL` / `WIN_BACK_FULL`); where Planet is present, `uncovered_units = NULL` + `coverage_state = PRESENT_DEPTH_UNQUANTIFIED` (store-level depth is not derivable without a UID→site bridge). The internal column is renamed `internal_payment_points` to stop it reading as a store count. `VW_UNCOVERED_BY_BRAND` sums uncovered on that presence basis and adds `n_depth_present_countries`.
- **P2 — stock-vs-flow `count_basis`.** `LANDING_AI_MODE_FACT` gained `count_basis` (TOTAL | OPENINGS_PERIOD | PIPELINE | CLOSURES | NET_CHANGE | UNKNOWN). `SP_AI_MODE_EXTRACT` now emits it for every FOOTPRINT_COUNT; the existing 678-fact run was back-classified surgically by new proc `SP_AI_MODE_COUNT_BASIS` (AI_COMPLETE over stored snippets, no SerpApi re-call, 202 country TOTALs). The country/city footprint views now require `count_basis = 'TOTAL'`, so flow numbers are excluded — this is what killed the Accor-FR bug (its only France fact, "50 hôtels inaugurés cette année", is now `OPENINGS_PERIOD` and dropped).
- **P3 — coverage re-run prep (12 priority-market gaps).** The AI-Mode FOOTPRINT_COUNT question was sharpened to demand the *current total operating* count (explicitly excluding openings / pipeline / global); a `Cortex count_basis` node was added to the lane so a re-run self-classifies. 12 `APPROVED` jobs (Accor-FR, Marriott-UK, Radisson-DE, Hilton-FR, Soho House-UK, Rosewood-UK, Scandic-SE, Pret-UK, Caffè Nero-UK, SSP-UK, Gucci-IT, Avolta-ES) were queued via `sql/option15/11_coverage_jobs.sql`. Run the AI-Mode lane in cloud n8n to fill them (prepare-here / you-run-in-cloud; needs the SerpApi key). Honest expectation: most fill; Accor-FR, Avolta-ES, SSP-UK may stay WITHHELD if no clean country TOTAL is published.

**Applied (Tier 3 — full enterprise sweep, all 191 enterprise brands):**
- **Why.** Coverage was far too narrow: the original seeder (`discovery/seeds.py`) only emits a job for a brand with Option-A evidence or an HQ seed (~28 brands), so only ~28 of the 191 `enterprise_flag='Y'` brands were ever queried and the views were starved. The AI-Mode lane does not need Option-A — it only needs a job per brand.
- **FOOTPRINT_COUNT is now brand-level DISCOVERY.** The question asks AI Mode *in which countries the brand operates and the current operating TOTAL in each* (country-by-country breakdown + a separately-labelled global total), and the commercial question is brand-level (providers, domain, operating model, revenue). The Cortex extractor already returns a `facts[]` array and FLATTENs it, so one answer fans into one `COUNTRY`-grain fact per country (`geo_name`) — which is what `VW_UNCOVERED_BY_COUNTRY` needs. `country` on the job is now only a locale hint (HQ where known via `EXT_BRAND_HQ`, else `GLOBAL`); `gl`/`hl` are omitted cleanly when unknown.
- **Seed.** `sql/option15/12_enterprise_sweep_jobs.sql` queues one `ENTERPRISE_SWEEP` `APPROVED` job per enterprise brand that had no APPROVED job (182 inserted → **all 191 enterprise brands now have an APPROVED job**; idempotent, re-runnable for a full refresh). Only 8 carry an HQ locale (the rest query `GLOBAL`/English — fine for store-count + revenue + products discovery; richer locale needs `EXT_BRAND_HQ` expansion).
- **Extractor headroom.** `SP_AI_MODE_EXTRACT` bumped to `max_tokens=8192` and answer cap `20000` so a wide country breakdown isn't truncated. `count_basis='TOTAL'` gating unchanged, so the per-country uncovered math only uses current-operating stock.
- **Cost / you-run-in-cloud.** ~191 jobs × 2 questions ≈ **382 SerpApi `google_ai_mode` calls** per run. Run `fp_ai_mode_discovery` in cloud n8n (needs the SerpApi key); it auto-calls `SP_AI_MODE_EXTRACT` + `SP_AI_MODE_COUNT_BASIS`, then `VW_UNCOVERED_BY_COUNTRY` / `VW_UNCOVERED_BY_BRAND` populate for all 191. Honest expectation: AI Mode returns a brand's main markets, not always every country; figures stay candidate / non-sizing / citation-gated, and Option-A counts still outrank AI.

---

## 11. Why views instead of dbt
dbt can't run headless in the SSO session here, and the governed marts go stale the moment new
data lands. The five views read the landing + intermediate tables directly, so they are always
current and need no dbt run. When dbt *is* runnable, the governed marts
(`mart_country_whitespace`, `mart_merchant_prioritization_opt15`, …) remain the canonical,
tested lineage; the views are the live, dbt-free presentation layer on top of the same tables
(`cd transform && dbt build --target opt15 --vars '{enabled_source_tiers: [A, B]}'`).
