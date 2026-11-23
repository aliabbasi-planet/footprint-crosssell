"""Config-integrity tests (pure, no Snowflake)."""
from __future__ import annotations

from footprint_intel import config


def test_scope_is_25_x_21():
    assert len(config.BRANDS) == 25
    assert len(config.COUNTRIES) == 21
    assert len(set(config.COUNTRIES)) == 21  # no duplicate countries


def test_every_brand_has_a_vertical():
    allowed = {"Hotels", "F&B / QSR", "Luxury / Retail", "Travel / Mobility"}
    assert all(v in allowed for v in config.BRANDS.values())


def test_reliability_weights_sum_to_one():
    assert abs(sum(config.RELIABILITY_WEIGHTS.values()) - 1.0) < 1e-9


def test_sql_files_exist():
    assert config.SQL_DIR.is_dir()
    for fname in config.SQL_FILES:
        assert (config.SQL_DIR / fname).exists(), fname
