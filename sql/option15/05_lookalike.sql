-- ============================================================================
-- 05_lookalike.sql  —  Option 1.5 ICP-lookalike landing (run as DATA_SCIENTIST)
--
-- Lands the AI ICP-lookalike score for NET-NEW / unknown brands: how closely a
-- candidate resembles the known mid-market ICP (the 9 PoC merchants), scored with
-- Cortex AI_SIMILARITY over firmographic descriptors. The scoring SQL is executed
-- by `python -m footprint_opt15 lookalike` (AI runs in-warehouse at ingestion,
-- never inside the dbt candidate build). CANDIDATE / NON-SIZING: a prioritization
-- signal for the net-new track only, never a sizing input.
-- ============================================================================
USE ROLE DATA_SCIENTIST;
USE WAREHOUSE DATA_SCIENCE;

CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_ICP_LOOKALIKE (
    lookalike_run_id     VARCHAR        COMMENT 'Batch id for this lookalike run',
    brand_key            VARCHAR        COMMENT 'Candidate (net-new) brand key',
    nearest_icp          VARCHAR        COMMENT 'Known ICP merchant the candidate most resembles',
    icp_lookalike_score  FLOAT          COMMENT 'Max AI_SIMILARITY to any ICP descriptor (0..1)',
    vertical             VARCHAR        COMMENT 'Candidate vertical (from enrichment), if known',
    embed_model          VARCHAR        COMMENT 'Cortex model used for similarity',
    basis                VARCHAR        COMMENT 'How the score was produced',
    source_id            VARCHAR        DEFAULT 'opt_b_icp_lookalike',
    source_tier          VARCHAR        DEFAULT 'B',
    source_kind          VARCHAR        DEFAULT 'DERIVED_AI',
    scored_at            TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP(),
    qualifies_for_sizing BOOLEAN        DEFAULT FALSE COMMENT 'ALWAYS false; net-new prioritization signal only',
    CONSTRAINT pk_landing_icp_lookalike PRIMARY KEY (lookalike_run_id, brand_key)
)
COMMENT = 'Option 1.5 AI ICP-lookalike scores (AI_SIMILARITY vs known ICP). Tier B / non-sizing; net-new prioritization signal only.';
