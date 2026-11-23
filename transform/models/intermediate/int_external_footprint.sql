-- Unified external footprint, gated by the external_source_registry + the
-- enabled_source_tiers var. Option A (brand filings/directories) is active now.
-- Google Places (B) and Marketplace POI (C) are unioned in automatically once
-- their tier is enabled — no rework, just flip `enabled_source_tiers`.
--
-- The registry join is now a real gate: each row carries the source_id it was
-- recorded under (ext_option_a_filings no longer stamps one id on every row).
-- Enabled-but-quarantined sources (opt_a_secondary_leads) still pass here as
-- research leads; whether a row may feed a QUALIFIED figure is decided per row
-- in int_external_evidence (source admissibility + human review), never here.
{% set contract_columns %}
    merchant, country, country_raw, external_units, value_qualifier, granularity,
    source_id, source_kind, source_name, source_url, as_of_period, as_of_basis,
    source_tier, review_state
{% endset %}

with filings as (
    select {{ contract_columns }}
    from {{ ref('ext_option_a_filings') }}
),

unioned as (
    select * from filings
    {% if source_tier_enabled('B') %}
    union all
    select {{ contract_columns }}
    from {{ ref('ext_google_places') }}
    union all
    select {{ contract_columns }}
    from {{ ref('ext_google_ai_mode') }}
    {% endif %}
    {% if source_tier_enabled('C') %}
    union all
    select {{ contract_columns }}
    from {{ ref('ext_marketplace_poi') }}
    {% endif %}
),

-- Row-level compliance gate: only sources switched on in the registry survive.
registry as (
    select source_id, qualifies_for_sizing
    from {{ ref('external_source_registry') }}
    where enabled = true
)

select
    u.*,
    r.qualifies_for_sizing as registry_qualifies_for_sizing
from unioned u
join registry r on u.source_id = r.source_id
