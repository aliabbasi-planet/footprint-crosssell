-- Governance gate: the whole build-invariants self-check must pass.
--
-- V_BUILD_INVARIANTS computes one row per structural invariant with a violation
-- count. This singular test returns any gate that failed, so `dbt test` (and
-- therefore CI) goes red the moment an invariant breaks -- no separate harness to
-- run and no logic duplicated here.

SELECT gate, violations
FROM {{ ref('v_build_invariants') }}
WHERE result = 'FAIL'
