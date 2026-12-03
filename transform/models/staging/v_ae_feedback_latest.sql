{{ config(alias="V_AE_FEEDBACK_LATEST") }}

-- Latest valid AE verdict per brand (and optional country), one row each.
-- Keys are normalised (upper/trim; an empty country becomes NULL, i.e. a
-- brand-level verdict) and unrecognised verdicts are dropped BEFORE ranking, so
-- a typo can never shadow a real verdict. The next-best-action mart is brand
-- grain, so it joins only the brand-level rows (country IS NULL).

WITH fb AS (
    SELECT
        feedback_id,
        UPPER(TRIM(brand))               AS brand,
        NULLIF(UPPER(TRIM(country)), '')  AS country,
        UPPER(TRIM(verdict))             AS verdict,
        note,
        ae_owner,
        nba_ref,
        created_at
    FROM {{ source('feedback', 'ae_feedback') }}
)

SELECT brand, country, verdict, note, ae_owner, nba_ref, created_at, feedback_id
FROM fb
WHERE verdict IN ('GOOD', 'BAD', 'PURSUING', 'WON', 'LOST')
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY brand, country
    ORDER BY created_at DESC, feedback_id DESC
) = 1
