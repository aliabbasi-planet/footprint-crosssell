{{ config(enabled=source_tier_enabled('B'), tags=['option15']) }}

-- Non-sizing + anti-fabrication contract for the Google AI Mode lane. Two checks,
-- gated to tier 'B' so it never runs (nor references a disabled model) under Option A:
--   1. Every landed signal is Tier B / AI_SYNTHESIS / UNREVIEWED / non-sizing AND
--      carries a citation (source_url). An uncited or sizing-flagged signal is a defect.
--   2. No AI Mode assertion may classify as admissible or sizing-qualified in the
--      evidence selector — AI synthesis can only ever be REQUIRES_REVIEW, so Option A
--      is never overridden and AI never feeds a qualified/sized figure.
-- Returns offending rows -> empty = pass.
with signal_violations as (
    select
        cast('stg_ai_mode_signals_opt15' as varchar)               as model,
        signal_type || ' | ' || coalesce(source_url, '(null)')     as detail
    from {{ ref('stg_ai_mode_signals_opt15') }}
    where qualifies_for_sizing <> false
       or source_tier <> 'B'
       or source_kind <> 'AI_SYNTHESIS'
       or review_state <> 'UNREVIEWED'
       or source_url is null
       or trim(source_url) = ''
),

evidence_violations as (
    select
        cast('int_external_evidence' as varchar)                   as model,
        merchant || ' | ' || coalesce(country, '~')                as detail
    from {{ ref('int_external_evidence') }}
    where source_id = 'opt_b_google_ai_mode'
      and (
          is_admissible
          or source_admissibility in ('ADMISSIBLE_PRIMARY', 'ADMISSIBLE_REGISTER')
          or coalesce(registry_qualifies_for_sizing, false)
      )
)

select * from signal_violations
union all
select * from evidence_violations
