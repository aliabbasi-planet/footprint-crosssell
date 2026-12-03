"""Footprint cross-sell: configuration, CLI, and deploy helpers.

The heavy lifting lives in dbt (transformations) and native SQL (functions,
research, orchestration). This package is the thin operator layer that resolves
one environment file into the variables every other layer reads, and drives the
connected steps (apply native SQL, deploy the apps and the agent).
"""

__version__ = "1.0.0"
