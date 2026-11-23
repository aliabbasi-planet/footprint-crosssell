"""Google AI Mode discovery lane (SerpApi google_ai_mode), merchant-seeded.

Mirrors the governed enrichment lane: a stdlib-only client, a runner of pure
helpers + thin network wrappers, and IO that MERGEs landed data into OPT15. Every
landed value is Tier B / AI_SYNTHESIS / UNREVIEWED / non-sizing and keeps its
citation; uncited values are WITHHELD. The AI call runs at ingestion, never in dbt.
"""
