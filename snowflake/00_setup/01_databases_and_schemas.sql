-- ===========================================================================
-- Databases, schema, warehouse, and the Streamlit stage.
--
-- The ${...} tokens are substituted from your environment by `footprint apply`
-- (see config/environments and .env.example). Everything is IF NOT EXISTS, so
-- this is safe to run repeatedly and never disturbs existing data.
--
-- Medallion layout: the CORE database holds bronze/silver (seeds, landing,
-- reconciled working sets); the PRESENTATION database holds gold (the marts and
-- views the apps and the Cortex agent read). They may be the same database in a
-- small account -- just point both variables at it.
-- ===========================================================================

CREATE DATABASE IF NOT EXISTS ${FOOTPRINT_CORE_DB};
CREATE SCHEMA   IF NOT EXISTS ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA};

CREATE DATABASE IF NOT EXISTS ${FOOTPRINT_PRES_DB};
CREATE SCHEMA   IF NOT EXISTS ${FOOTPRINT_PRES_DB}.${FOOTPRINT_SCHEMA};

-- Build + query warehouse. XS is ample: the grid is ~4k cells, not big data.
CREATE WAREHOUSE IF NOT EXISTS ${FOOTPRINT_WAREHOUSE}
  WAREHOUSE_SIZE = 'XSMALL'
  AUTO_SUSPEND = 60
  AUTO_RESUME = TRUE
  INITIALLY_SUSPENDED = TRUE
  COMMENT = 'Footprint cross-sell: dbt build, research procedures, ad-hoc queries';

-- Internal stage the Streamlit-in-Snowflake apps are uploaded to on deploy.
CREATE STAGE IF NOT EXISTS ${FOOTPRINT_PRES_DB}.${FOOTPRINT_SCHEMA}.${FOOTPRINT_STAGE}
  COMMENT = 'Streamlit-in-Snowflake app artifacts';
