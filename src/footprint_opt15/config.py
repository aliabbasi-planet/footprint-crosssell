"""Central configuration for Option 1.5. Pure constants + seed paths, no I/O."""
from __future__ import annotations

from pathlib import Path

# --- Snowflake locations ----------------------------------------------------
DATABASE = "DEV_PRESENTATION_AAB"
SCHEMA_OPT15 = "CROSSSELL_FOOTPRINT_OPT15"   # Option 1.5 isolated schema (this project)
SCHEMA_OPTA = "CROSSSELL_FOOTPRINT_OPTA"     # Option A (read-only reference)
SCHEMA_SHARED = "CROSSSELL_FOOTPRINT"        # shared marts (read-only reference)

LANDING_TABLE = "LANDING_EXT_PLACES"
JOBS_TABLE = "FOOTPRINT_DISCOVERY_JOBS"


def fqn(schema: str, table: str) -> str:
    return f"{DATABASE}.{schema}.{table}"


# --- Google Places API (New) — STANDARD tier only ---------------------------
# Field mask is deliberately limited to Essentials/Pro SKU fields (no Enterprise
# fields such as reviews/atmosphere), matching the medium-tier access we hold.
PLACES_ENDPOINT = "https://places.googleapis.com/v1/places:searchText"
PLACES_FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.addressComponents",
        "places.location",
        "places.primaryType",
        "places.types",
        "places.businessStatus",
        "places.websiteUri",
        "places.googleMapsUri",
        "nextPageToken",
    ]
)
PLACES_PAGE_SIZE = 20            # Places hard max per page
PLACES_MAX_PAGES = 3            # ~60 results max per query (hard ceiling)
PLACES_PAGE_PAUSE_SECONDS = 2.0  # nextPageToken needs a moment to become valid

# --- Thresholds -------------------------------------------------------------
BRAND_MATCH_MIN = 0.85          # below this -> BRAND_MATCH_LOW (quarantine)
RECONCILE_TOLERANCE = 0.25      # Places vs Option-A total: allowed |ratio-1| band

# --- Capture ASSUMPTION bands (NOT a fitted model) --------------------------
# Grounded in the documented envelope: ~3-5% passive cross-sell, ~20% qualified
# (and "20% across the board is optimistic"). Differentiated by relationship
# warmth. Every band is labelled ASSUMPTION_UNFIT until a real win/loss feed
# exists; these are never presented as modelled probabilities.
CAPTURE_LABEL = "ASSUMPTION_UNFIT"
CAPTURE_BASIS = (
    "Documented passive cross-sell 3-5% / qualified ~20%; differentiated by "
    "relationship strength. Assumption only - no fitted win/loss model yet."
)
CAPTURE_BANDS = {
    # relationship_strength: (low, mid, high)
    "PLANET_BRAND_PRODUCT_GAP": (0.12, 0.18, 0.25),  # we already serve the brand; add a product
    "SAME_BRAND": (0.10, 0.15, 0.20),                # same brand, new store/country
    "SAME_OPERATOR": (0.08, 0.12, 0.18),             # same operator runs it elsewhere
    "SAME_PARENT": (0.06, 0.09, 0.14),               # same parent/group, different brand
    "SAME_FRANCHISEE": (0.06, 0.09, 0.14),           # same franchisee, additional site/brand
    "NET_NEW": (0.02, 0.03, 0.05),                   # no relationship -> cold
    "UNKNOWN": (0.02, 0.03, 0.05),                   # default to cold until evidenced
}

# --- Currency note ----------------------------------------------------------
CURRENCY_STATUS = "UNVERIFIED_ASSUMED_EUR"

# --- Mid-market cross-sell fit (OUR OWN, transparent; NOT the lead-gen team's) --
# cross_sell_fit is a glass-box weighted PRIORITY score (0-100), renormalised over
# the components we actually have evidence for. It is a priority tier, NEVER a
# modelled probability. Weights sum to 1.0 across the four components.
MIDMARKET_FIT_WEIGHTS = {
    "product_whitespace": 0.40,   # eligible product families not yet held / eligible total
    "vertical_relevance": 0.20,   # tourist-facing / DCC+Tax-Free relevance of the vertical
    "footprint_scale": 0.20,      # log-scaled site count (more sites = more cross-sell surface)
    "relationship_warmth": 0.20,  # warmth from relationship.py strength
}
MIDMARKET_FIT_LABEL = "CROSS_SELL_PRIORITY"  # a priority tier, not P(win)

# relationship strength -> warmth component (0..1)
RELATIONSHIP_WARMTH = {
    "SAME_BRAND": 1.0,
    "PLANET_BRAND_PRODUCT_GAP": 0.9,
    "SAME_OPERATOR": 0.8,
    "SAME_PARENT": 0.6,
    "SAME_FRANCHISEE": 0.6,
    "NET_NEW": 0.1,
    "UNKNOWN": 0.1,
}

# vertical -> relevance component (0..1). None = no signal (component withheld, not 0).
VERTICAL_RELEVANCE = {
    "Hospitality": 1.0,
    "Retail": 0.9,
    "F&B": 0.8,
    "Other": 0.2,
}

# log pivot for footprint_scale: sites at/above this map to ~1.0
FIT_SCALE_PIVOT_SITES = 1000


# --- Confidence (EVIDENCE quality; kept separate from capture/win) ----------
# Decomposable composite, renormalised over the components we actually have.
# Confidence is about evidence quality; capture is about win likelihood.
CONFIDENCE_WEIGHTS = {
    "source_admissibility": 0.30,      # reviewed primary > register > approved POI > unreviewed
    "coverage_completeness": 0.20,     # is the external country list complete?
    "benchmark_support": 0.20,         # enough reporting UIDs behind the per-store benchmark
    "freshness": 0.15,                 # as_of recency of the external evidence
    "relationship_corroboration": 0.15,  # warmth corroborated vs internal, not just a seed flag
}

# --- Prioritisation (glass-box; renormalised over present components) -------
# One transparent priority tier (0-100), NOT a probability. Components absent ->
# simply not counted (lower weight_covered), never invented.
PRIORITY_WEIGHTS = {
    "expected_value": 0.35,       # EV P50 (log-normalised), illustrative
    "relationship_warmth": 0.25,  # from relationship strength
    "product_gap": 0.20,          # eligible-but-unheld families / eligible total
    "footprint_gap": 0.20,        # unserved share of a known brand's footprint
}


# --- Market sizing (TAM / SAM / SOM) — scientific, gate-bounded -------------
# The authoritative sizing engine is the footprint_v2 lineage (evidence
# selection in int_external_evidence + the readiness gate framework in
# mart_evidence_readiness). These constants only parameterise the Option 1.5
# funnel built ON TOP of it; they never invent magnitudes.
#
# Funnel (country grain where evidence exists):
#   TAM = brand-published total physical sites (BRAND_TOTAL_UNITS, admissible +
#         sizing-grade). WITHHELD if no admissible brand total.
#   SAM = units in SERVICEABLE-NOW countries only. Serviceable-now (evidence-
#         based, no invented list) = the product is eligible for the vertical
#         (product_eligibility) AND WAP has proven it can operate in that
#         country (country present in int_internal_footprint for ANY merchant).
#         Units in countries WAP does not serve yet are NEW-COUNTRY upside
#         (TAM - SAM), flagged requires-market-entry and kept OUT of SAM.
#   SOM = whitespace gap (external - internal) in SAM countries x capture band.
#         Capture bands are ASSUMPTION_UNFIT (CAPTURE_BANDS), shown low/base/
#         high; SOM stays ILLUSTRATIVE until the ASSUMPTION_APPROVAL gate PASSes.
# Every figure is a RANGE, not a point estimate, and carries the qualification
# status of the readiness gates (qualified value WITHHELD until all mandatory
# gates PASS — today that is everyone, so only illustrative ranges publish).
SIZING_BASIS = (
    "TAM=admissible brand total sites; SAM=TAM restricted to product-eligible x "
    "WAP-proven-serviceable countries; SOM=whitespace gap x capture band. "
    "Gate-bounded (reuses mart_evidence_readiness); qualified value WITHHELD "
    "until all mandatory gates PASS. Ranges, not point estimates."
)

# operating_model -> reachability class (who controls the payment decision).
# Annotation / confidence dimension only; NEVER a SAM magnitude multiplier
# (multiplying SAM by a reachability weight would fabricate a number).
OPERATING_MODEL_REACHABILITY = {
    "company_operated": "DIRECT",
    "company_operated_and_licensed": "MIXED",
    "managed": "DIRECT",
    "managed_and_franchised": "MIXED",
    "operated_and_franchised": "MIXED",
    "corporate_retail_and_franchise": "MIXED",
    "retail": "DIRECT",
    "retail_and_wholesale": "MIXED",
    "franchised": "INDIRECT",
    "licensed": "INDIRECT",
}

# --- ARPU bands (robust, from observed revenue per payment point) -----------
# A mean revenue-per-store is outlier-sensitive. Use a robust band
# (P25 / median / P75) of observed TTM revenue per served UID from
# CURATED_CCL_REVENUE, carried with its grain (payment point, NOT physical
# site) and currency (UNVERIFIED_ASSUMED_EUR) caveats. None (WITHHELD) where no
# revenue is observed — never an assumed per-store value.
ARPU_PERCENTILES = (0.25, 0.50, 0.75)   # low / base / high
ARPU_BASIS = (
    "Robust band (P25/median/P75) of observed TTM revenue per served payment "
    "point (UID). Grain=payment point (not site); currency "
    "UNVERIFIED_ASSUMED_EUR. WITHHELD if unobserved."
)

# --- Grain bridge (payment points <-> physical sites) -----------------------
# Internal counts are payment points (UIDs); brand/Places counts are physical
# sites — no approved UID->site bridge, so penetration is never an exact share.
# Overlaying deduped Places sites with internal UIDs per merchant x country
# yields an EMPIRICAL points-per-site ratio (candidate, non-qualified) that
# tightens the illustrative range and is the concrete lever toward lifting the
# PHYSICAL_SITE_GRAIN gate. Never auto-qualifies the gate.
GRAIN_BRIDGE_MIN_SITES = 5                   # fewer sites -> ratio unstable -> WITHHELD
GRAIN_BRIDGE_PLAUSIBLE_RANGE = (0.2, 5.0)    # points-per-site outside -> flag for review
GRAIN_BRIDGE_BASIS = (
    "Empirical payment-points-per-site = internal UIDs / deduped Places sites "
    "(same merchant x country). Candidate/non-qualified; informs "
    "PHYSICAL_SITE_GRAIN, never auto-qualifies it."
)


# --- Lead-gen enrichment (AI mode) — Gemini grounded + Apollo ---------------
# Mirrors the other team's per-seed "ask AI -> get data -> extract -> structure"
# loop, but in-here and governed: a TWO-STEP call (grounding and responseSchema
# cannot be combined on Gemini 2.5), every field provenance-wrapped, uncited
# fields WITHHELD, PII only from a verified provider or a cited public source.
# All enrichment output is CANDIDATE / NON-SIZING (feeds mid-market, never
# footprint sizing). Keys come from the secret store via these env vars.
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_MODEL = "gemini-2.5-flash"          # grounding-capable; override per run
GEMINI_API_KEY_ENV = "GEMINI_API_KEY"
APOLLO_ENDPOINT = "https://api.apollo.io/v1"
APOLLO_API_KEY_ENV = "APOLLO_API_KEY"

LEAD_ENRICHMENT_RAW_TABLE = "LANDING_LEAD_ENRICHMENT_RAW"
LEAD_ENRICHMENT_TABLE = "LEAD_ENRICHMENT"
LEAD_ENRICHMENT_RUNS_TABLE = "LEAD_ENRICHMENT_RUNS"
LEAD_ENRICHMENT_LOOKALIKE_TABLE = "LANDING_ICP_LOOKALIKE"

# Firmographic (non-PII) fields we try to obtain per brand.
ENRICHMENT_FIRMOGRAPHIC_FIELDS = [
    "legal_name", "hq_country", "hq_city", "hq_address", "website",
    "parent_company", "ownership_type", "operating_model", "primary_vertical",
    "employee_band", "revenue_band", "store_count_hint",
]
# Contact fields = PERSONAL DATA (PII). Only ever populated from a verified
# provider (Apollo) or a cited public source with a recorded lawful basis.
ENRICHMENT_CONTACT_FIELDS = ["contact_name", "contact_title", "contact_email"]
# Non-sizing numeric hints: usable for triage/mid-market, NEVER for sizing.
ENRICHMENT_HINT_FIELDS = ["revenue_band", "store_count_hint"]
# Flat headline columns surfaced on the LEAD_ENRICHMENT table (rest live in
# fields_json). PII is deliberately NOT surfaced flat — it stays in fields_json.
ENRICHMENT_HEADLINE_FIELDS = [
    "legal_name", "hq_country", "hq_city", "website", "primary_vertical",
    "operating_model", "revenue_band", "store_count_hint",
]


# --- Google AI Mode discovery (SerpApi google_ai_mode) — merchant-seeded -----
# The faithful "ask Google AI Mode a question" path (search.google/.../ai-mode/),
# obtained programmatically via SerpApi's google_ai_mode engine — the same route the
# sister team used for AI_WORKSPACE.LEAD_GEN. Seeded per merchant x country from
# FOOTPRINT_DISCOVERY_JOBS (our brands, Option-A-evidenced countries). Each answer
# carries text_blocks + a references[] citation array (-> mandatory source_url) and
# search_metadata.created_at (-> as_of). Every landed value is Tier B / AI_SYNTHESIS /
# UNREVIEWED / qualifies_for_sizing = FALSE: footprint counts corroborate and EXTEND
# coverage into Option-A-silent countries but are REQUIRES_REVIEW and NEVER a sizing
# input; product/provider answers feed the eligibility-gated cross-sell only. The AI
# call runs HERE at ingestion (landed as data), never inside the candidate dbt build.
# Key comes from the secret store via SERPAPI_API_KEY_ENV; never hard-coded.
SERPAPI_ENDPOINT = "https://serpapi.com/search.json"
SERPAPI_API_KEY_ENV = "SERPAPI_API_KEY"
SERPAPI_AI_MODE_ENGINE = "google_ai_mode"
AI_MODE_EST_COST_PER_CALL = 0.02        # rough run-log estimate only (not billing-grade)
AI_MODE_SOURCE_ID = "opt_b_google_ai_mode"
AI_MODE_SOURCE_KIND = "AI_SYNTHESIS"
AI_MODE_SOURCE_NAME = "Google AI Mode (SerpApi google_ai_mode engine)"

AI_MODE_RAW_TABLE = "LANDING_AI_MODE_RAW"
AI_MODE_SIGNAL_TABLE = "LANDING_AI_MODE_SIGNAL"
AI_MODE_RUNS_TABLE = "AI_MODE_RUNS"

# Families probed for cross-sell presence/provider in a country (eligibility gates
# which of these actually becomes a cross-sell row downstream, in dbt).
AI_MODE_PRODUCT_FAMILIES = ["Tax Free", "DCC", "Acquiring", "Gateway", "PMS", "Token", "Fraud"]

# Keyword probes per family for the conservative, citation-gated extractor. A family
# signal is emitted ONLY when a keyword co-occurs with an affirmative verb AND the
# answer carried at least one citation; otherwise the value is WITHHELD (no row).
AI_MODE_FAMILY_KEYWORDS = {
    "Tax Free": ["tax free", "tax-free", "vat refund", "tax refund", "duty free"],
    "DCC": ["dynamic currency conversion", "dcc"],
    "Acquiring": ["acquiring", "card acceptance", "merchant acquir", "card present"],
    "Gateway": ["payment gateway", "online payment", "gateway", "e-commerce payment"],
    "PMS": ["property management system", "pms", "hotsoft", "opera pms", "hotel software"],
    "Token": ["network token", "tokeniz", "tokenisation", "tokenization"],
    "Fraud": ["fraud prevention", "fraud screening", "chargeback", "3d secure", "3ds"],
}
# Payment/tax-free providers we can name-detect for a PRODUCT_PROVIDER wedge signal.
AI_MODE_KNOWN_PROVIDERS = [
    "Planet", "Global Blue", "Innova Tax Free", "Premier Tax Free", "Adyen", "Stripe",
    "Fiserv", "Worldpay", "Worldline", "Nexi", "Elavon", "Ingenico", "Shift4", "utu",
]
# Question kinds per merchant x country job. FOOTPRINT_COUNT -> uncovered market;
# COMMERCIAL -> product presence / provider (cross-sell) + a revenue/scale HINT.
AI_MODE_QUESTION_KINDS = ["FOOTPRINT_COUNT", "COMMERCIAL"]


# --- Seed paths (repo-relative) ---------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]
SEEDS_DIR = REPO_ROOT / "transform" / "seeds"
POC_TARGET_MERCHANTS = SEEDS_DIR / "poc_target_merchants.csv"
MERCHANT_SCOPE = SEEDS_DIR / "merchant_scope.csv"
EXT_OPERATOR_MAP = SEEDS_DIR / "ext_operator_map.csv"
PRODUCT_ELIGIBILITY = SEEDS_DIR / "product_eligibility.csv"
EXT_COUNTRY_UNITS = SEEDS_DIR / "ext_country_units.csv"
EXT_BRAND_TOTALS = SEEDS_DIR / "ext_brand_totals.csv"
EXT_BRAND_HQ = SEEDS_DIR / "ext_brand_hq.csv"
DIM_COUNTRY_REGION = SEEDS_DIR / "dim_country_region.csv"
