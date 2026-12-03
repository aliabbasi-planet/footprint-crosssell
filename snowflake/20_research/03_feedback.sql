-- ===========================================================================
-- Feedback + review tables (the human-in-the-loop lane).
--
-- Both are append-only logs the Streamlit apps write to; a new row supersedes the
-- previous verdict for the same key (history is kept for audit, never updated in
-- place). The "latest valid verdict" views that the marts read are dbt models
-- (V_AE_FEEDBACK_LATEST, V_OPERATOR_REVIEW_LATEST) layered on top of these.
--
-- Snowflake has no CHECK constraints, so the allowed-value lists below are
-- enforced by the apps (fixed choices + bound parameters) and re-checked by the
-- staging views, which drop anything outside the set before ranking.
-- ===========================================================================

-- AE verdict on a recommended action. country NULL = a brand-level verdict (the
-- next-best-action board is brand grain and joins only those).
CREATE TABLE IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.AE_FEEDBACK (
    feedback_id    VARCHAR    DEFAULT UUID_STRING() COMMENT 'Surrogate key (UUID), default-filled',
    brand          VARCHAR    NOT NULL COMMENT 'Brand name (upper-case)',
    country        VARCHAR    COMMENT 'Country name (upper-case); NULL = brand-level verdict',
    nba_ref        VARCHAR    COMMENT 'Recommendation judged, e.g. a recommended_action snapshot',
    ae_owner       VARCHAR    COMMENT 'AE recording the verdict',
    verdict        VARCHAR    NOT NULL COMMENT 'GOOD | BAD | PURSUING | WON | LOST',
    note           VARCHAR    COMMENT 'Free-text reason',
    created_at     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP() NOT NULL,
    CONSTRAINT pk_ae_feedback PRIMARY KEY (feedback_id)
);

-- Human accept/reject/replace of a resolved operator per brand x country. Feeds
-- the INTERNAL_PLANET_KNOWLEDGE lane, which outranks every external source in the
-- operator reconcile.
CREATE TABLE IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.OPERATOR_REVIEW (
    review_id       VARCHAR       DEFAULT UUID_STRING() COMMENT 'Surrogate key (UUID), default-filled',
    brand           VARCHAR       NOT NULL COMMENT 'Brand name (upper-case)',
    country         VARCHAR       NOT NULL COMMENT 'Country name (upper-case)',
    candidate       VARCHAR       COMMENT 'Operator the reviewer is acting on (the roster candidate / published operator)',
    action          VARCHAR       NOT NULL COMMENT 'CONFIRM | REJECT | REPLACE',
    replacement     VARCHAR       COMMENT 'REPLACE: the correct operator name supplied by the reviewer',
    relationship    VARCHAR       COMMENT 'COMPANY_OWNED | FRANCHISED | MASTER_FRANCHISEE | SUB_FRANCHISEE | JOINT_VENTURE | LICENSEE',
    parent_group    VARCHAR       COMMENT 'Optional parent group for the confirmed/replacement operator',
    reviewer        VARCHAR       COMMENT 'Commercial-team reviewer id/name',
    note            VARCHAR       COMMENT 'Free-text justification / evidence pointer',
    source_category VARCHAR       DEFAULT 'INTERNAL_PLANET_KNOWLEDGE' COMMENT 'Always the internal-knowledge lane',
    created_at      TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP() NOT NULL,
    CONSTRAINT pk_operator_review PRIMARY KEY (review_id)
);
