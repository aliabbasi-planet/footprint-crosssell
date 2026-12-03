# ---------------------------------------------------------------------------
# Footprint Cross-Sell — task runner
#
# Two groups of targets:
#   * Offline (no Snowflake): install, lint, compile, parse, test. These run in
#     CI and on any laptop; they never touch a warehouse.
#   * Connected (needs a Snowflake connection): build, apply, deploy. These are
#     the real deployment steps and are intentionally kept separate so nothing
#     reaches a warehouse by accident.
#
# On Windows use the documented `footprint ...` / `dbt ...` commands directly
# (see README); make is assumed on Linux/macOS and CI.
# ---------------------------------------------------------------------------

# Config environment to resolve destinations from (config/environments/<ENV>.yaml).
ENV ?= dev
DBT_DIR := transform

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help.
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# --- Setup -----------------------------------------------------------------
.PHONY: install
install: ## Install the package with all developer tooling.
	python -m pip install -e ".[dev]"

.PHONY: env
env: ## Print shell exports for ENV (e.g. `eval "$$(make env)"`).
	footprint env export --env $(ENV)

# --- Offline quality gates (CI) --------------------------------------------
.PHONY: lint
lint: ## Ruff (Python) + sqlfluff (dbt models) static checks.
	ruff check src apps
	sqlfluff lint $(DBT_DIR)/models

.PHONY: format
format: ## Auto-format Python with ruff.
	ruff format src apps
	ruff check --fix src apps

.PHONY: compile
compile: ## Byte-compile all Python to catch syntax errors offline.
	python -m compileall -q src apps

.PHONY: dbt-deps
dbt-deps: ## Install dbt packages declared in packages.yml.
	cd $(DBT_DIR) && dbt deps

.PHONY: dbt-parse
dbt-parse: ## Parse the dbt project offline (no warehouse connection).
	cd $(DBT_DIR) && dbt parse

.PHONY: test
test: ## Run the Python unit + offline app-smoke tests.
	pytest

.PHONY: check
check: lint compile dbt-parse test ## Full offline gate — exactly what CI runs.

# --- Connected steps (require a Snowflake connection) ----------------------
.PHONY: dbt-build
dbt-build: ## Build + test all dbt models against ENV.
	cd $(DBT_DIR) && dbt build --target $(ENV)

.PHONY: apply
apply: ## Run the native SQL (functions, research, orchestration) against ENV.
	footprint apply --env $(ENV)

.PHONY: deploy-apps
deploy-apps: ## Deploy both Streamlit apps to Snowflake for ENV.
	footprint deploy apps --env $(ENV)

.PHONY: deploy-agent
deploy-agent: ## Deploy the semantic view + Cortex agent for ENV.
	footprint deploy agent --env $(ENV)

# --- Housekeeping ----------------------------------------------------------
.PHONY: clean
clean: ## Remove caches and dbt build artifacts.
	rm -rf .pytest_cache .ruff_cache **/__pycache__ $(DBT_DIR)/target $(DBT_DIR)/dbt_packages
