-- ===========================================================================
-- Named, surfaced thresholds for the external-footprint reconcile. Keeping them
-- as tiny UDFs (rather than literals buried in a query) means every reconciled
-- cell can carry the exact values it was judged against, and the knobs live in
-- one obvious place.
--
--   FP_AGREE_TOL / FP_AGREE_ABS_TOL
--       Two independent sources "agree" when
--         |a - b| <= GREATEST(agree_abs_tol, agree_tol * GREATEST(a, b)).
--       The absolute floor stops tiny counts (2 vs 3) being flagged CONFLICTED
--       by as-of drift. Bodies are cast because a bare 0.15 / 2 is NUMBER(p,s),
--       which a RETURNS FLOAT function rejects.
--
--   FP_WARM_INTRO_MIN_SITES
--       A warm-intro operator or parent group must run at least this many of a
--       brand's served sites in total before it can become the intro, so a
--       one- or two-site link never qualifies. The absolute complement to the
--       relative 5% group-share rule.
-- ===========================================================================
CREATE OR REPLACE FUNCTION ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FP_AGREE_TOL()
RETURNS FLOAT
AS '0.15::FLOAT';

CREATE OR REPLACE FUNCTION ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FP_AGREE_ABS_TOL()
RETURNS FLOAT
AS '2::FLOAT';

CREATE OR REPLACE FUNCTION ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA}.FP_WARM_INTRO_MIN_SITES()
RETURNS NUMBER
AS '3';
