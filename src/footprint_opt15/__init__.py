"""footprint_opt15 — Option 1.5 footprint-intelligence toolkit.

Separate from the Option A code (agent/option_a_discovery). Option 1.5 adds a
governed Google Places (standard API) discovery + consumption layer on top of the
Option A directory sizing. Everything Places-derived is CANDIDATE / NON-SIZING
until the premium tier is licensed and a human reviews each row.

Sub-packages:
  config       — constants (schemas, tables, thresholds, capture bands)
  resolution   — brand/entity name matching (normalize + fuzzy + operator map)
  validation   — the data-quality checks + cross-source reconciliation
  analytics    — penetration / gap / SAM / capture-band / expected value + explainability
  discovery    — enterprise-seeded job builder + Places client + local run (mirrors n8n)
  io           — Snowflake load/read helpers
"""

__version__ = "0.1.0"
