-- ============================================================================
-- Footprint Intelligence (LIMITED) — 10: option15 benchmark snapshot
-- ONE-TIME ingestion of the previous (option15) adjudicated footprint into OUR
-- schema, so the dashboards can show the head-to-head "why this is more reliable"
-- comparison WITHOUT a runtime dependency on the opt15 schema.
--
-- This is the ONLY, deliberately-isolated reference to CROSSSELL_FOOTPRINT_OPT15
-- in the whole branch; the core pipeline (00-09) is fully independent. The apps
-- read BENCHMARK_OPT15 (our table), never the opt15 schema directly. Safe to drop
-- if the comparison is no longer wanted.
-- ============================================================================
CREATE OR REPLACE TABLE DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE.BENCHMARK_OPT15 AS
SELECT * FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_ADJUDICATED;
