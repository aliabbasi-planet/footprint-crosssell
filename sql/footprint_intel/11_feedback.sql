-- ============================================================================
-- Footprint Intelligence (LIMITED) — 11: AE feedback store (the Feedback lane)
-- Account executives record a verdict on a recommendation (GOOD / BAD / PURSUING /
-- WON / LOST) from the dashboards; 09 joins the latest verdict into NBA priority.
-- Persistent state: CREATE TABLE IF NOT EXISTS, so a re-build NEVER drops feedback.
-- Must run before 09 (config.SQL_FILES) so the reconcile marts can join it.
-- ============================================================================

-- AE_FEEDBACK — append-only verdict log, one row per AE judgement. A new verdict
-- supersedes the previous one (history is kept for audit/eval, never updated in place).
-- Snowflake has no CHECK constraints: writers must restrict verdict to the list
-- (apps: fixed choices + bound parameters); V_AE_FEEDBACK_LATEST ignores anything else.
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.AE_FEEDBACK (
    feedback_id    VARCHAR    DEFAULT UUID_STRING() COMMENT 'Surrogate key (UUID), default-filled',
    brand          VARCHAR    NOT NULL COMMENT 'DIM_BRAND name (upper-case)',
    country        VARCHAR    COMMENT 'DIM_COUNTRY name (upper-case); NULL = brand-level verdict (the NBA lead board is brand grain)',
    nba_ref        VARCHAR    COMMENT 'Recommendation judged, e.g. a recommended_action snapshot (NBA rows have no stable key)',
    ae_owner       VARCHAR    COMMENT 'AE recording the verdict',
    verdict        VARCHAR    NOT NULL COMMENT 'GOOD | BAD | PURSUING | WON | LOST',
    note           VARCHAR    COMMENT 'Free-text reason',
    created_at     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP() NOT NULL,
    CONSTRAINT pk_ae_feedback PRIMARY KEY (feedback_id)
);

-- V_AE_FEEDBACK_LATEST — the latest VALID verdict per brand x country (one row each).
-- Keys are normalised (upper/trim; '' country -> NULL = brand-level) and unknown
-- verdicts are dropped BEFORE ranking, so a typo can never mask a real verdict.
-- The NBA mart is brand grain: join brand-level verdicts with country IS NULL (or roll
-- up to brand first), otherwise a brand with several country verdicts duplicates.
CREATE OR REPLACE VIEW DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.V_AE_FEEDBACK_LATEST AS
WITH fb AS (
  SELECT feedback_id,
         UPPER(TRIM(brand))               AS brand,
         NULLIF(UPPER(TRIM(country)), '') AS country,
         UPPER(TRIM(verdict))             AS verdict,
         note, ae_owner, nba_ref, created_at
  FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.AE_FEEDBACK
)
SELECT brand, country, verdict, note, ae_owner, nba_ref, created_at, feedback_id
FROM fb
WHERE verdict IN ('GOOD', 'BAD', 'PURSUING', 'WON', 'LOST')
QUALIFY ROW_NUMBER() OVER (PARTITION BY brand, country
                           ORDER BY created_at DESC, feedback_id DESC) = 1;
