-- FIXTURE TEST (hard fail): versioned inclusion policy.
-- Synthetic gate combinations run through the SAME macros the ledger uses
-- (footprint_qualification_status / footprint_withheld_reasons). A value
-- qualifies only when every mandatory gate is PASS and the value is computable;
-- UNKNOWN, FAIL or a missing (NULL) gate always withholds, a NULL value can never
-- become a qualified zero, and the withheld reasons name exactly what blocked it.
{% set gates = ['gate_a', 'gate_b', 'gate_c'] %}

with cases as (
    select * from (values
        ('all_pass_with_value',      'PASS', 'PASS',    'PASS',  1000.0::float, 'QUALIFIED', null::varchar),
        ('all_pass_zero_value',      'PASS', 'PASS',    'PASS',  0.0,           'QUALIFIED', null),
        ('all_pass_value_missing',   'PASS', 'PASS',    'PASS',  null,          'WITHHELD',  'VALUE_INPUTS_NOT_COMPUTABLE'),
        ('one_unknown',              'PASS', 'UNKNOWN', 'PASS',  1000.0,        'WITHHELD',  'GATE_B=UNKNOWN'),
        ('one_fail',                 'FAIL', 'PASS',    'PASS',  1000.0,        'WITHHELD',  'GATE_A=FAIL'),
        ('gate_missing',             'PASS', 'PASS',    null,    1000.0,        'WITHHELD',  'GATE_C=UNKNOWN'),
        ('unexpected_status_text',   'PASS', 'pass',    'PASS',  1000.0,        'WITHHELD',  'GATE_B=pass'),
        ('everything_blocked',       'FAIL', 'UNKNOWN', null,    null,          'WITHHELD',  'GATE_A=FAIL|GATE_B=UNKNOWN|GATE_C=UNKNOWN|VALUE_INPUTS_NOT_COMPUTABLE')
    ) as t(case_id, gate_a, gate_b, gate_c, candidate_value, expected_status, expected_reasons)
),

evaluated as (
    select
        c.*,
        {{ footprint_qualification_status(gates, 'c.candidate_value') }} as actual_status,
        {{ footprint_withheld_reasons(gates, 'c.candidate_value') }}     as actual_reasons
    from cases c
)

select
    'qualification_policy_mismatch' as failure,
    case_id,
    expected_status,
    actual_status,
    expected_reasons,
    actual_reasons
from evaluated
where not equal_null(actual_status, expected_status)
   or not equal_null(actual_reasons, expected_reasons)
