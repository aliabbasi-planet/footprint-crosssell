{{ config(enabled=source_tier_enabled('B'), tags=['option15']) }}

-- Non-sizing contract for the commercial dataset: every row must be candidate /
-- non-sizing, carry the ASSUMPTION_UNFIT capture label, and a valid action status.
-- Gated to tier 'B' so it never runs (and never references a disabled model) under
-- Option A. Returns offending rows -> must be empty to pass.
select
    economic_opportunity_id,
    qualifies_for_sizing,
    capture_label_contract,
    commercial_action_status
from {{ ref('mart_commercial_actions_opt15') }}
where qualifies_for_sizing <> false
   or capture_label_contract <> 'ASSUMPTION_UNFIT'
   or commercial_action_status not in ('NEW', 'QUALIFIED', 'WITHHELD', 'IN_CRM')
