-- ===========================================================================
-- Grants for a separate runtime/consumer role (optional).
--
-- Only needed when the role that BUILDS the project differs from the role that
-- READS it (for example, a service role builds and analysts read). If you deploy
-- and consume with a single owning role, skip this file -- `footprint apply`
-- skips it automatically when FOOTPRINT_ROLE is blank.
--
-- Run as a role that can grant (the object owner, SECURITYADMIN, or similar).
-- Future grants cover objects dbt and the research procedures create later.
-- ===========================================================================

GRANT USAGE ON DATABASE ${FOOTPRINT_CORE_DB} TO ROLE ${FOOTPRINT_ROLE};
GRANT USAGE ON DATABASE ${FOOTPRINT_PRES_DB} TO ROLE ${FOOTPRINT_ROLE};
GRANT USAGE ON SCHEMA ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};
GRANT USAGE ON SCHEMA ${FOOTPRINT_PRES_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};

GRANT USAGE ON WAREHOUSE ${FOOTPRINT_WAREHOUSE} TO ROLE ${FOOTPRINT_ROLE};

-- Read access to the gold layer (marts + views the apps and agent consume).
GRANT SELECT ON ALL TABLES IN SCHEMA ${FOOTPRINT_PRES_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};
GRANT SELECT ON FUTURE TABLES IN SCHEMA ${FOOTPRINT_PRES_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};
GRANT SELECT ON ALL VIEWS IN SCHEMA ${FOOTPRINT_PRES_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};
GRANT SELECT ON FUTURE VIEWS IN SCHEMA ${FOOTPRINT_PRES_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};

-- The apps write feedback back into the core schema (AE_FEEDBACK, OPERATOR_REVIEW).
GRANT INSERT ON ALL TABLES IN SCHEMA ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};
GRANT INSERT ON FUTURE TABLES IN SCHEMA ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};
GRANT SELECT ON ALL TABLES IN SCHEMA ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};
GRANT SELECT ON FUTURE TABLES IN SCHEMA ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA} TO ROLE ${FOOTPRINT_ROLE};
