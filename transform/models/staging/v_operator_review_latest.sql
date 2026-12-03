{{ config(alias="V_OPERATOR_REVIEW_LATEST") }}

-- Latest valid operator-review verdict per brand x country x operator identity.
-- CONFIRM / REPLACE resolve to an accepted operator (REPLACE swaps in the
-- reviewer's correction, CONFIRM keeps the candidate); REJECT marks the operator
-- identity rejected. Identity is the normalised name (FP_OPERATOR_NORM) so
-- "Bellagroup" and "bellagroup a/s" collapse to one. Unknown actions are dropped
-- before ranking so a typo cannot mask a real decision.

WITH r AS (
    SELECT
        review_id,
        UPPER(TRIM(brand))    AS brand,
        UPPER(TRIM(country))  AS country,
        UPPER(TRIM(action))   AS action,
        -- the operator this verdict resolves to: REPLACE -> replacement, else candidate
        TRIM(IFF(UPPER(TRIM(action)) = 'REPLACE', replacement, candidate)) AS operator_name,
        TRIM(candidate)       AS target_candidate,
        UPPER(TRIM(relationship)) AS relationship,
        parent_group,
        reviewer,
        note,
        created_at
    FROM {{ source('feedback', 'operator_review') }}
    WHERE UPPER(TRIM(action)) IN ('CONFIRM', 'REJECT', 'REPLACE')
)

SELECT
    brand,
    country,
    {{ fp_udf('FP_OPERATOR_NORM') }}(operator_name) AS op_norm,
    operator_name,
    target_candidate,
    action,
    relationship,
    parent_group,
    (action IN ('CONFIRM', 'REPLACE')) AS is_accepted,
    (action = 'REJECT')                AS is_rejected,
    reviewer,
    note,
    created_at,
    review_id
FROM r
WHERE operator_name IS NOT NULL AND operator_name <> ''
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY brand, country, {{ fp_udf('FP_OPERATOR_NORM') }}(operator_name)
    ORDER BY created_at DESC, review_id DESC
) = 1
