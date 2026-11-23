"""Offline UI tests for the v2 dashboard; every record below is synthetic test data.

These fixtures are not merchant research, are never loaded by the real app and
must not be used as external evidence. No Snowflake connection is opened and no
agent is called: st.connection, get_active_session and CortexAgentClient.ask
are patched.
"""
from __future__ import annotations

import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
from streamlit.testing.v1 import AppTest

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from lib import agent_client  # noqa: E402

APP_PATH = APP_DIR / "streamlit_app.py"
SOURCE_URL = "https://example.invalid/test-fixture"
SNAPSHOT, POLICY = "test-snapshot-1", "test-policy-1"
SECRET_ERROR = "fixture-secret-detail"
MERCHANTS = [f"Test Merchant {index}" for index in range(1, 10)]
# merchant, country, region, opportunity type, legacy 10% / 25% / 100% values
OPPORTUNITIES = [
    ("Test Merchant 1", "Test Country West", "Test West", "DEPTH", 100.0, 250.0, 1000.0),
    ("Test Merchant 1", "Test Country East", "Test East", "NEW_COUNTRY", 200.0, 500.0, 2000.0),
    ("Test Merchant 2", "Test Country East", "Test East", "WIN_BACK", 50.0, 125.0, 500.0),
]
LEGACY = (("legacy_v0_capture_10", 0.10), ("legacy_v0_capture_25", 0.25), ("legacy_v0_capture_100", 1.00))


def ledger_row(opportunity, scenario, kind, output_class, value, status, reasons, capture):
    merchant, country, region, opportunity_type = opportunity[:4]
    opportunity_id = f"{merchant}|{country}"
    return {
        "ledger_row_id": f"{opportunity_id}|{scenario}", "economic_opportunity_id": opportunity_id,
        "merchant": merchant, "country": country, "region": region, "initiative": "FOOTPRINT_EXPANSION",
        "opportunity_type": opportunity_type, "product_scope": "ALL_PRODUCTS", "scenario_id": scenario,
        "scenario_kind": kind, "output_class": output_class, "annual_run_rate_value_eur": value,
        "first_year_value_eur": None, "first_year_status": "NOT_MODELLED_NO_APPROVED_ROLLOUT",
        "value_status": "SYNTHETIC", "capture_fraction": capture, "capture_basis": "SYNTHETIC",
        "additional_units": 5, "units_basis": "SYNTHETIC", "benchmark_per_unit_eur": 20.0,
        "benchmark_basis": "SYNTHETIC", "currency_status": "UNVERIFIED_ASSUMED_EUR",
        "gate_merchant_scope": "UNKNOWN", "gate_physical_grain": "UNKNOWN", "qualification_status": status,
        "withheld_reasons": reasons, "source_url": SOURCE_URL, "source_as_of_period": "2026-01-01",
        "source_admissibility": "ADMISSIBLE_PRIMARY", "operator_count": 1,
        "snapshot_id": SNAPSHOT, "policy_version": POLICY,
    }


def v2_marts(qualified_value=None):
    """Synthetic v2 marts. qualified_value qualifies Test Merchant 1 / Test Country West only."""
    ledger = []
    for opportunity in OPPORTUNITIES:
        for (scenario, capture), value in zip(LEGACY, opportunity[4:]):
            ledger.append(ledger_row(opportunity, scenario, "LEGACY_ILLUSTRATIVE", "ILLUSTRATIVE", value,
                                     "NOT_APPLICABLE", None, capture))
        qualifies = qualified_value is not None and opportunity[:2] == ("Test Merchant 1", "Test Country West")
        ledger.append(ledger_row(
            opportunity, "qualified_v1", "APPROVED_POLICY", "QUALIFIED_SCENARIO" if qualifies else "WITHHELD",
            qualified_value if qualifies else None, "QUALIFIED" if qualifies else "WITHHELD",
            None if qualifies else "gate_physical_grain=UNKNOWN", 0.2 if qualifies else None,
        ))
    summary = []
    for index, merchant in enumerate(MERCHANTS, start=1):
        illustrative = {
            column: (sum(row[4 + position] for row in OPPORTUNITIES if row[0] == merchant)
                     if any(row[0] == merchant for row in OPPORTUNITIES) else None)
            for position, column in enumerate([
                "illustrative_legacy_value_10pct_eur", "illustrative_legacy_value_25pct_eur",
                "illustrative_legacy_value_100pct_eur",
            ])
        }
        qualifies = qualified_value is not None and merchant == "Test Merchant 1"
        summary.append({
            "merchant": merchant, "vertical": "Synthetic", "merchant_scope_status": "UNREVIEWED",
            "active_payment_points": 10 * index, "payment_point_grain": "SOURCE_UID", "served_countries": index,
            "observed_revenue_ttm_eur": None if index == 9 else 1000.0 * index,
            "observed_revenue_status": "NOT_OBSERVED" if index == 9 else "OBSERVED_UNRECONCILED",
            "observed_gmv_ttm_eur": None if index == 9 else 1_000_000.0 * index,
            "observed_take_rate_pct": None if index == 9 else 0.1,
            "observed_take_rate_status": "NOT_OBSERVED" if index == 9 else "OBSERVED",
            "observed_fee_lifetime_eur": None if index == 9 else 2000.0 * index,
            "observed_gmv_lifetime_eur": None if index == 9 else 2_000_000.0 * index,
            "observed_transactions_ttm": None if index == 9 else 100 * index,
            "observed_annual_gmv_per_active_point_eur": None if index == 9 else 100_000.0,
            "reporting_uids": 0 if index == 9 else index,
            "observed_annual_rate_per_active_point_eur": None if index == 9 else 100.0,
            "observed_annual_rate_per_reporting_uid_eur": None if index == 9 else 1000.0,
            "observed_annual_uid_p50_eur": None if index == 9 else 500.0,
            "observed_annual_uid_p90_eur": None if index == 9 else 1500.0,
            "observed_rate_status": "NOT_OBSERVED" if index == 9 else "OBSERVED",
            "observed_revenue_window_start": "2025-10-01", "observed_revenue_window_end": "2026-09-30",
            "revenue_data_through": None if index == 9 else "2026-09-01",
            "shared_uid_revenue_residual_eur": None, "currency_status": "UNVERIFIED_ASSUMED_EUR",
            "brand_total_units": 100 * index, "brand_units_admissibility": "ADMISSIBLE_PRIMARY",
            "brand_countries_admissibility": "QUARANTINED_SECONDARY", "brand_source_url": SOURCE_URL,
            "brand_as_of_period": "2026-01-01", "country_list_status": "PARTIAL_LIST",
            "country_coverage_pct": None, "country_coverage_status": "NOT_COMPUTABLE_PARTIAL_LIST",
            "observed_list_country_count": 0 if index == 9 else 4,
            "served_in_observed_list": None if index == 9 else 2,
            "served_outside_observed_list": None if index == 9 else 1,
            "listed_unserved_in_observed_list": None if index == 9 else 2,
            "listed_unserved_observed_countries": None if index == 9 else "Test Country Z",
            "observed_list_coverage_pct": None if index == 9 else 50.0,
            "observed_list_admissibility": "NONE" if index == 9 else "QUARANTINED_SECONDARY",
            "observed_list_coverage_status": "NO_OBSERVED_LIST" if index == 9 else "OBSERVED_LIST_QUARANTINED_SECONDARY",
            "qualified_annual_value_eur": qualified_value if qualifies else None,
            "qualified_first_year_value_eur": None,
            "qualified_status": "QUALIFIED_PARTIAL" if qualifies else "NO_SUPPORTED_TOTAL_YET",
            **illustrative,
            "share_of_wallet_pct": None, "share_of_wallet_status": "NOT_AVAILABLE_NO_WALLET_DENOMINATOR",
            "gates_passed": 1, "gates_failed": 1, "gates_unknown": 9, "top_blocker_gate": "MERCHANT_SCOPE",
            "next_action": "Synthetic next action", "snapshot_id": SNAPSHOT, "policy_version": POLICY,
        })
    readiness = [
        {
            "merchant": merchant, "gate_id": gate, "gate_order": order, "gate_name": f"Synthetic {gate}",
            "gate_kind": "COMPUTED", "is_mandatory_for_qualification": mandatory, "gate_status": status,
            "status_reason": "Synthetic reason", "evidence_ref": None, "reviewer_role": None, "reviewed_at": None,
            "owner_role": "Synthetic owner", "blocks": "Synthetic", "next_action": "Synthetic next action",
            "snapshot_id": SNAPSHOT, "policy_version": POLICY,
        }
        for merchant in MERCHANTS
        for gate, order, mandatory, status in (
            ("MERCHANT_SCOPE", 1, True, "UNKNOWN"), ("SOURCE_ADMISSIBILITY", 2, True, "FAIL"),
            ("WALLET_DENOMINATOR", 13, False, "FAIL"),
        )
    ]
    insights = []
    for index, merchant in enumerate(MERCHANTS, start=1):
        observed = index != 9
        insights.append({
            "merchant": merchant, "vertical": "Synthetic",
            "opportunity_rank": (9 - index) if observed else 9,
            "opportunity_score": 0.0 if not observed else 1_000_000.0 * index,
            "opportunity_score_basis": "OBSERVED_GMV_TTM_EUR",
            "gap_specificity": "NO_ADMISSIBLE_COUNTRY_LIST" if not observed else "NAMED_COUNTRY_GAPS",
            "observed_gmv_ttm_eur": None if not observed else 1_000_000.0 * index,
            "observed_fee_ttm_eur": None if not observed else 1000.0 * index,
            "observed_take_rate_pct": None if not observed else 0.1,
            "observed_take_rate_status": "NOT_OBSERVED" if not observed else "OBSERVED",
            "observed_fee_lifetime_eur": None if not observed else 2000.0 * index,
            "observed_gmv_lifetime_eur": None if not observed else 2_000_000.0 * index,
            "observed_transactions_ttm": None if not observed else 100 * index,
            "observed_annual_gmv_per_active_point_eur": None if not observed else 100_000.0,
            "active_payment_points": 10 * index, "served_countries": index,
            "observed_list_country_count": None if not observed else 4,
            "observed_list_admissibility": "NONE" if not observed else "QUARANTINED_SECONDARY",
            "observed_list_as_of_period": None if not observed else "2026-01-01",
            "served_in_observed_list": None if not observed else 2,
            "listed_unserved_in_observed_list": None if not observed else 2,
            "listed_unserved_observed_countries": None if not observed else "Test Country Z",
            "country_list_status": "PARTIAL_LIST",
            "brand_total_countries": 3, "brand_countries_admissibility": "QUARANTINED_SECONDARY",
            "brand_source_url": SOURCE_URL, "brand_as_of_period": "2026-01-01",
            "operator_lead_count": 1, "warm_operator_count": 1, "operator_open_gap_countries": 1,
            "templated_narrative": f"Planet processed volume for {merchant} over the last 12 months.",
            "ai_narrative_raw": None if not observed else f"Synthetic grounded narrative for {merchant}.",
            "ai_narrative_status": "TEMPLATED_FALLBACK" if not observed else "AI_GENERATED",
            "opportunity_narrative": f"Synthetic grounded narrative for {merchant}.",
            "grounding_facts": f"Merchant: {merchant} (Synthetic). Observed figures only.",
            "currency_status": "UNVERIFIED_ASSUMED_EUR",
            "snapshot_id": SNAPSHOT, "policy_version": POLICY,
        })
    run = [{
        "contract_version": "footprint-v2.0", "snapshot_id": SNAPSHOT, "policy_version": POLICY,
        "invocation_id": "test-invocation", "built_at": "2026-10-01 00:00:00",
        "revenue_month_completeness_status": "UNVERIFIED",
    }]
    frames = {
        "MART_RUN_CONTEXT": run, "MART_STEERING_SUMMARY": summary,
        "MART_VALUE_LEDGER": ledger, "MART_EVIDENCE_READINESS": readiness,
        "MART_OPPORTUNITY_INSIGHTS": insights,
    }
    return {name: pd.DataFrame(rows).rename(columns=str.upper) for name, rows in frames.items()}


def legacy_marts():
    """Old-shape marts, including the invalid 115.4% count ratio that must never be shown."""
    coverage = [
        {"merchant": merchant, "vertical": "Synthetic", "planet_countries": 1, "brand_total_countries": 3,
         "country_coverage_pct": 115.4, "planet_stores": 15, "brand_total_units": 13, "store_coverage_pct": 115.4,
         "brand_source_url": SOURCE_URL, "brand_as_of_period": "2026-01-01"}
        for merchant in MERCHANTS[:2]
    ]
    whitespace = [
        {"merchant": merchant, "country": country, "region": region, "gap_kind": kind, "gap_units": 5,
         "benchmark_per_store_eur": 20.0, "value_10pct_eur": v10, "value_25pct_eur": v25, "value_full_eur": v100,
         "source_url": SOURCE_URL, "as_of_period": "2026-01-01"}
        for merchant, country, region, kind, v10, v25, v100 in OPPORTUNITIES
    ]
    operators = [{"merchant": "Test Merchant 1", "country": "Test Country West", "region": "Test West",
                  "operator_name": "Test Operator A", "est_gap_value_25pct_eur": 250.0}]
    frames = {
        "MART_FOOTPRINT_COVERAGE": coverage, "MART_COUNTRY_WHITESPACE": whitespace,
        "MART_OPERATOR_OPPORTUNITIES": operators,
    }
    return {name: pd.DataFrame(rows).rename(columns=str.upper) for name, rows in frames.items()}


def candidate_marts(ai_rows=None):
    """Synthetic Tier-B candidate marts (LEAD_GEN footprint gap, LEAD_GEN mid-market
    cross-sell, AI-Mode lane). ai_rows=None keeps the AI-Mode lane empty - the current
    key-gated state. Not research data; synthetic fixtures only."""
    footprint_gap = [
        {"country": "Test Country West", "vertical": "Retail", "surveyed_places": 100,
         "surveyed_brands": 90, "uncovered_places": 70, "uncovered_brands": 65,
         "existing_client_places": 10, "review_client_places": 20, "icp_qualified_uncovered": 30,
         "reachable_uncovered": 15, "taxfree_signal_places": 25, "payments_signal_places": 12,
         "competitor_provider_places": 3, "revenue_hint_places": 5, "surveyed_penetration_pct": 10.0,
         "market_gap_basis": "Synthetic count-based market gap (non-sizing).",
         "source_id": "opt_b_serpapi_leadgen", "source_kind": "THIRD_PARTY_COMPILATION",
         "source_name": "SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN", "source_tier": "B",
         "review_state": "UNREVIEWED", "qualifies_for_sizing": False, "qualification_status": "WITHHELD",
         "explainability": '{"country":"Test Country West","uncovered_places":70}'},
        {"country": "Test Country East", "vertical": "Hospitality", "surveyed_places": 40,
         "surveyed_brands": 38, "uncovered_places": 30, "uncovered_brands": 28,
         "existing_client_places": 4, "review_client_places": 6, "icp_qualified_uncovered": 12,
         "reachable_uncovered": 7, "taxfree_signal_places": 2, "payments_signal_places": 9,
         "competitor_provider_places": 1, "revenue_hint_places": 2, "surveyed_penetration_pct": 25.0,
         "market_gap_basis": "Synthetic count-based market gap (non-sizing).",
         "source_id": "opt_b_serpapi_leadgen", "source_kind": "THIRD_PARTY_COMPILATION",
         "source_name": "SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN", "source_tier": "B",
         "review_state": "UNREVIEWED", "qualifies_for_sizing": False, "qualification_status": "WITHHELD",
         "explainability": '{"country":"Test Country East","uncovered_places":30}'},
    ]
    midmarket = [
        {"brand_key": "BRAND A", "prospect_name": "Brand A", "country": "Test Country West",
         "vertical": "Retail", "product_family": "Tax Free", "eligibility_rationale": "Synthetic",
         "net_new_status": "CONFIRMED_NET_NEW", "motion": "NET_NEW_ACQUIRE_WITH_PRODUCT",
         "icp_score": 81, "icp_band": "HIGH", "crosssell_wedge": "DISPLACE_COMPETITOR_PROVIDER",
         "competitor_provider": "Global Blue", "taxfree_signal": True, "payments_signal": False,
         "remit_scope": None, "revenue_hint": None, "revenue_basis": "AI_THIRD_PARTY_HINT_NON_SIZING",
         "has_contact": True, "surveyed_places": 1, "rationale_snippet": "on Global Blue",
         "source_id": "opt_b_serpapi_leadgen", "source_kind": "THIRD_PARTY_COMPILATION",
         "source_name": "SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN", "source_tier": "B",
         "review_state": "UNREVIEWED", "qualifies_for_sizing": False,
         "explainability": '{"brand":"Brand A","competitor_provider":"Global Blue"}'},
        {"brand_key": "BRAND B", "prospect_name": "Brand B", "country": "Test Country East",
         "vertical": "Hospitality", "product_family": "PMS", "eligibility_rationale": "Synthetic",
         "net_new_status": "CONFIRMED_NET_NEW", "motion": "NET_NEW_ACQUIRE_WITH_PRODUCT",
         "icp_score": 70, "icp_band": "MEDIUM", "crosssell_wedge": "ELIGIBLE_NO_SIGNAL",
         "competitor_provider": None, "taxfree_signal": False, "payments_signal": False,
         "remit_scope": None, "revenue_hint": None, "revenue_basis": "AI_THIRD_PARTY_HINT_NON_SIZING",
         "has_contact": False, "surveyed_places": 1, "rationale_snippet": None,
         "source_id": "opt_b_serpapi_leadgen", "source_kind": "THIRD_PARTY_COMPILATION",
         "source_name": "SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN", "source_tier": "B",
         "review_state": "UNREVIEWED", "qualifies_for_sizing": False,
         "explainability": '{"brand":"Brand B"}'},
        {"brand_key": "BRAND C", "prospect_name": "Brand C", "country": "Test Country West",
         "vertical": "Retail", "product_family": "DCC", "eligibility_rationale": "Synthetic",
         "net_new_status": "ALREADY_A_PLANET_CLIENT", "motion": "EXISTING_CLIENT_CROSS_SELL",
         "icp_score": 88, "icp_band": "HIGH", "crosssell_wedge": "CONFIRM_PAYMENTS_SIGNAL",
         "competitor_provider": None, "taxfree_signal": False, "payments_signal": True,
         "remit_scope": None, "revenue_hint": None, "revenue_basis": "AI_THIRD_PARTY_HINT_NON_SIZING",
         "has_contact": True, "surveyed_places": 1, "rationale_snippet": "accepts cards",
         "source_id": "opt_b_serpapi_leadgen", "source_kind": "THIRD_PARTY_COMPILATION",
         "source_name": "SerpAPI (Google) + AI ICP via AI_WORKSPACE.LEAD_GEN", "source_tier": "B",
         "review_state": "UNREVIEWED", "qualifies_for_sizing": False,
         "explainability": '{"brand":"Brand C","payments_signal":true}'},
    ]
    frames = {
        "MART_LEADGEN_MARKET_GAP_OPT15": footprint_gap,
        "MART_LEADGEN_MIDMARKET_CROSSSELL_OPT15": midmarket,
        "MART_AI_MODE_DISCOVERY_OPT15": ai_rows or [],
    }
    return {name: pd.DataFrame(rows).rename(columns=str.upper) for name, rows in frames.items()}


def synthetic_card(rows, scope_status=None, details=()):
    return agent_client.ResultCard(
        tool_name="synthetic_sql", tool_type="system_execute_sql", query_id="01-synthetic-query",
        sql="select * from synthetic_ledger", columns=CARD_COLUMNS, rows=tuple(rows), row_count=len(rows),
        truncated=False, evidence=True, read_only_sql=True,
        scope_status=scope_status or agent_client.SCOPE_MATCHED, scope_details=tuple(details),
    )


CARD_COLUMNS = ("MERCHANT", "COUNTRY", "SCENARIO_ID", "SNAPSHOT_ID", "POLICY_VERSION", "VALUE_STATUS",
                "ANNUAL_RUN_RATE_VALUE_EUR")
LEDGER_ROW = ("Test Merchant 1", "Test Country West", "qualified_v1", SNAPSHOT, POLICY, "SYNTHETIC", None)
TAMPERED_ROW = LEDGER_ROW[:-1] + (1234.0,)


class FakeCursor:
    def __init__(self, owner):
        self.owner = owner
        self.table = None

    def execute(self, sql):
        self.owner.executed.append(sql)
        table = sql.rsplit(".", 1)[-1].strip().upper()
        if table not in self.owner.marts:
            raise RuntimeError(f"Object does not exist: {SECRET_ERROR}")
        self.table = table

    def fetch_pandas_all(self):
        return self.owner.marts[self.table].copy()

    def close(self):
        pass


class FakeSession:
    """Stands in for a hosted Snowpark session."""

    def __init__(self, owner):
        self.owner = owner

    def sql(self, sql):
        cursor = FakeCursor(self.owner)
        cursor.execute(sql)
        return types.SimpleNamespace(to_pandas=cursor.fetch_pandas_all)


class DashboardTestCase(unittest.TestCase):
    def setUp(self):
        self.marts = v2_marts()
        self.executed = []
        self.session_module = types.ModuleType("snowflake.snowpark.context")
        self.session_module.get_active_session = Mock(side_effect=RuntimeError("Offline test"))
        self.enterContext(patch.dict("sys.modules", {self.session_module.__name__: self.session_module}))
        self.enterContext(patch.dict("os.environ", {"FOOTPRINT_DB": "TEST_DB", "FOOTPRINT_SCHEMA": "TEST_SCHEMA"}))
        for key in [name for name in os.environ if name.startswith("FOOTPRINT_AGENT_")]:
            del os.environ[key]
        raw = types.SimpleNamespace(cursor=lambda: FakeCursor(self))
        self.connection = self.enterContext(patch(
            "streamlit.connection", return_value=types.SimpleNamespace(raw_connection=raw)
        ))
        self.app = AppTest.from_file(str(APP_PATH), default_timeout=30)

    def run_app(self):
        self.app.run()
        self.assertFalse(self.app.exception, [error.message for error in self.app.exception])
        return self.app

    def select(self, label, values):
        next(widget for widget in self.app.multiselect if widget.label == label).set_value(values)
        return self.run_app()

    def metric(self, label):
        labels = [metric.label for metric in self.app.metric]
        self.assertIn(label, labels)
        return next(metric.value for metric in self.app.metric if metric.label == label)

    def frame_with(self, column):
        return next(table.value for table in self.app.dataframe if column in table.value.columns)

    def values(self, element):
        return [item.value for item in getattr(self.app, element)]


class V2DashboardTests(DashboardTestCase):
    def test_published_counts_keep_qualifier_type_and_admissibility_visible(self):
        summary = self.marts["MART_STEERING_SUMMARY"]
        summary["BRAND_UNITS_QUALIFIER"] = "LOWER_BOUND"
        summary["BRAND_UNIT_TYPE"] = "synthetic_outlets"
        self.run_app()
        table = self.frame_with("Published units qualifier")
        self.assertTrue(table["Published units qualifier"].eq("LOWER_BOUND").all())
        self.assertTrue(table["Published unit type"].eq("synthetic_outlets").all())
        self.assertIn("Published units evidence", table.columns)

    def test_renders_all_nine_merchants_without_credentials(self):
        self.run_app()
        self.assertFalse(self.app.error)
        self.assertEqual(len(self.app.tabs), 8)
        self.assertEqual(self.metric("Merchants in view"), "9")
        self.assertEqual(len(self.frame_with("Payment points (source UIDs, not stores)")), 9)
        self.assertEqual(len(self.app.get("download_button")), 4)
        self.connection.assert_called_with("snowflake")
        self.assertEqual(self.executed[0], "select * from TEST_DB.TEST_SCHEMA.MART_RUN_CONTEXT")
        self.assertEqual(len(self.executed), 8)

    def test_nothing_qualified_shows_no_supported_total_not_zero(self):
        self.run_app()
        self.assertEqual(self.metric("Qualified annual run-rate"), "No supported total yet")
        self.assertEqual(self.metric("Qualified annual run-rate (filtered)"), "No supported total yet")
        self.assertEqual(self.metric("Qualified first-year"), "Not modelled")
        # The headline leads with observed scale/economics; the Finance total is demoted.
        self.assertEqual(self.metric("Finance-grade run-rate"), "Pending sign-off")
        self.assertEqual(self.metric("Processed volume (GMV, TTM)"), "\u20ac36.00M")
        self.assertEqual(self.metric("Planet fee revenue (TTM)"), "\u20ac36.00K")
        self.assertEqual(self.metric("Planet fee revenue (lifetime)"), "\u20ac72.00K")
        self.assertEqual(self.metric("Blended take rate (observed)"), "0.100%")
        self.assertEqual(set(self.frame_with("Qualified annual")["Qualified annual"]), {"No supported total yet"})
        self.assertEqual(set(self.frame_with("annual_value")["annual_value"]), {"Withheld"})
        self.assertNotIn("\u20ac0", self.values("metric"))
        self.assertTrue(any("Share of wallet: not available" in text for text in self.values("caption")))

    def test_partial_qualified_subtotal_is_labelled_partial(self):
        self.marts = v2_marts(qualified_value=1000.0)
        self.run_app()
        self.assertEqual(self.metric("Qualified annual run-rate (partial)"), "\u20ac1,000")
        self.assertEqual(self.metric("Qualified annual run-rate (filtered) (partial)"), "\u20ac1,000")
        self.assertEqual(self.metric("Qualified / withheld opportunities"), "1 / 2")
        self.assertTrue(any("Partial subtotal" in text for text in self.values("caption")))

    def test_merchant_filter_limits_summary_and_ledger(self):
        self.run_app()
        self.select("Merchant", ["Test Merchant 2"])
        self.assertEqual(self.metric("Merchants in view"), "1")
        self.assertEqual(set(self.frame_with("annual_value")["merchant"]), {"Test Merchant 2"})
        self.assertEqual(set(self.frame_with("gate_status")["merchant"]), {"Test Merchant 2"})

    def test_country_filter_marks_summary_portfolio_global(self):
        self.run_app()
        self.select("Country", ["Test Country East"])
        self.assertEqual(self.metric("Merchants in view"), "9")
        self.assertTrue(any("portfolio-global" in text for text in self.values("info")))
        self.assertEqual(set(self.frame_with("annual_value")["country"]), {"Test Country East"})

    def test_illustrative_capture_scenario_is_separate_and_labelled(self):
        self.run_app()
        self.app.toggle(key="flt_illustrative").set_value(True)
        self.run_app()
        self.assertEqual(self.metric("Illustrative annual value (25% capture)"), "\u20ac875")
        self.app.radio(key="flt_capture").set_value("10% capture")
        self.run_app()
        self.assertEqual(self.metric("Illustrative annual value (10% capture)"), "\u20ac350")
        self.assertEqual(self.metric("Illustrative annual value, all merchants in view (10% capture)"), "\u20ac350")
        self.assertEqual(self.metric("Qualified annual run-rate"), "No supported total yet")
        self.assertTrue(any("ILLUSTRATIVE_LEGACY_UNVALIDATED" in text for text in self.values("warning")))
        self.select("Region", ["Test West"])
        self.assertEqual(self.metric("Illustrative annual value (10% capture)"), "\u20ac100")

    def test_reruns_use_session_cache_and_refresh_reloads(self):
        self.run_app()
        self.select("Merchant", ["Test Merchant 1"])
        self.assertEqual(len(self.executed), 8)
        self.app.button(key="refresh_data").click()
        self.run_app()
        self.assertEqual(len(self.executed), 16)

    def test_reset_filters_and_clear_chat_are_separate(self):
        self.run_app()
        self.select("Merchant", ["Test Merchant 1"])
        self.app.session_state["chat_messages"] = [{"role": "user", "content": "Synthetic question"}]
        self.app.button(key="clear_chat").click()
        self.run_app()
        self.assertEqual(self.app.session_state["chat_messages"], [])
        self.assertEqual(self.app.multiselect(key="flt_merchant").value, ["Test Merchant 1"])
        self.app.button(key="reset_filters").click()
        self.run_app()
        self.assertEqual(self.app.multiselect(key="flt_merchant").value, [])
        self.assertEqual(self.metric("Merchants in view"), "9")
        self.assertEqual(len(self.executed), 8)

    def test_missing_marts_show_generic_error_without_raw_detail(self):
        self.marts = {}
        self.run_app()
        self.assertEqual(len(self.app.error), 1)
        self.assertIn("Could not load the footprint marts", self.app.error[0].value)
        self.assertNotIn(SECRET_ERROR, self.app.error[0].value)
        self.assertEqual(len(self.app.tabs), 0)

    def test_invalid_target_identifier_is_rejected_before_any_query(self):
        os.environ["FOOTPRINT_SCHEMA"] = "TEST_SCHEMA; drop table x"
        self.run_app()
        self.assertIn("FOOTPRINT_SCHEMA must be an unquoted", self.app.error[0].value)
        self.assertEqual(self.executed, [])

    def test_scale_economics_and_observed_list_coverage_render(self):
        self.run_app()
        # Headline leads with observed scale; active points is a real count, not a forecast.
        self.assertEqual(self.metric("Active payment points in view"), "450")
        self.assertEqual(self.metric("Transactions (TTM)"), "3,600")
        table = self.frame_with("Observed-list coverage")
        coverage = set(table["Observed-list coverage"])
        # A labelled subset ratio with its basis - never a bare percentage read as brand coverage.
        self.assertIn("50.0% of 4 listed (quarantined secondary)", coverage)
        self.assertIn("No source country list", coverage)
        # GMV and take rate appear per merchant; the unobserved merchant shows a status, not a zero.
        gmv = set(table["Processed volume (GMV, TTM)"])
        self.assertIn("\u20ac8.00M", gmv)
        self.assertIn("Not observed", gmv)
        self.assertIn("0.100%", set(table["Take rate (observed)"]))
        self.assertIn("Not observed", set(table["Revenue / active point"]))
        self.assertNotIn("\u20ac0", set(table["Processed volume (GMV, TTM)"]))

    def test_expansion_planner_sizes_gmv_then_fee(self):
        self.run_app()
        # Default planner merchant Test Merchant 1: EUR100,000 GMV/active point, 0.1% take rate.
        # 100 added points at 100% capture -> EUR10,000,000 added GMV -> EUR10,000 added fee.
        self.assertEqual(self.metric("GMV / active point (annualised)"), "\u20ac100.00K")
        self.assertEqual(self.metric("Take rate (observed)"), "0.100%")
        self.assertEqual(self.metric("Added processed volume (GMV)"), "\u20ac10.00M")
        self.assertEqual(self.metric("Added Planet fee revenue"), "\u20ac10.00K")

    def test_insights_tab_ranks_merchants_with_grounded_narrative(self):
        self.run_app()
        # The grounded narrative and its evidence block both render.
        self.assertTrue(any("Synthetic grounded narrative for Test Merchant 8." in text
                            for text in self.values("markdown") + self.values("text")))
        self.assertTrue(any("Observed figures only" in text for text in self.values("text")))
        # The insights mart is downloadable alongside the other three.
        self.assertEqual(len(self.app.get("download_button")), 4)

    def test_candidate_tabs_unavailable_in_non_candidate_schema(self):
        self.run_app()
        infos = self.values("info")
        self.assertEqual(sum("populates only in the OPT15 candidate schema" in text for text in infos), 3)
        # No candidate figure is fabricated when the marts are absent.
        self.assertNotIn("Uncovered (net-new)", [metric.label for metric in self.app.metric])
        self.assertFalse(any("AI vs Option A" in table.value.columns for table in self.app.dataframe))


class LegacyFallbackTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        self.marts = legacy_marts()

    def test_falls_back_to_labelled_legacy_marts(self):
        self.run_app()
        self.assertTrue(any("Legacy marts" in text for text in self.values("warning")))
        self.assertTrue(any("v2 marts not available" in text for text in self.values("caption")))
        self.assertEqual(self.metric("Qualified annual run-rate"), "No supported total yet")
        self.assertEqual(self.metric("Processed volume (GMV, TTM)"), "Not observed")
        summary = self.frame_with("Country coverage (gated, complete list)")
        self.assertEqual(set(summary["Country coverage (gated, complete list)"]),
                         {"LEGACY_COUNT_RATIO_HIDDEN_NOT_SET_COVERAGE"})
        for table in self.app.dataframe:
            self.assertNotIn("115.4", table.value.astype(str).to_string())
        self.assertTrue(any("Chat needs the v2 marts" in text for text in self.values("info")))

    def test_legacy_values_appear_only_under_illustrative_toggle(self):
        self.run_app()
        self.assertEqual(set(self.frame_with("annual_value")["annual_value"]), {"Withheld"})
        self.app.toggle(key="flt_illustrative").set_value(True)
        self.run_app()
        self.assertEqual(self.metric("Illustrative annual value (25% capture)"), "\u20ac875")


class ChatTests(DashboardTestCase):
    def ask_with(self, cards):
        """Patch ask; run the app-wired ledger validator exactly where the client would."""
        calls = []

        def fake_ask(client, question, *, context, history=()):
            calls.append((question, context, list(history)))
            validator = getattr(client, "_result_validator", None)
            self.assertIsNotNone(validator, "the app must inject its ledger validator")
            # The client's own confirmation step, fed by the app's ledger validator.
            checked = tuple(agent_client._apply_validator(card, context, validator) for card in cards)
            validated = all(card.independently_validated for card in checked)
            return agent_client.AgentAnswer(
                status=agent_client.AnswerStatus.VALIDATED if validated else agent_client.AnswerStatus.UNVERIFIED_EVIDENCE,
                safe_message="Synthetic safe message.", question=question,
                narrative="Synthetic narrative: the value is 1,234.", result_cards=checked,
                context_fingerprint=context.fingerprint, run_id="synthetic-run",
            )

        self.enterContext(patch.object(agent_client.CortexAgentClient, "ask", fake_ask))
        return calls

    def test_default_agent_enables_chat_without_explicit_env(self):
        # No FOOTPRINT_AGENT_* env is set in setUp; chat now defaults to the agent
        # deployed alongside the marts (DB.SCHEMA.AGENT_FOOTPRINT_ANALYST).
        self.run_app()
        self.assertFalse(self.app.chat_input[0].disabled)
        self.assertFalse(any("no Cortex Agent is configured" in text for text in self.values("info")))
        self.assertTrue(any("TEST_DB.TEST_SCHEMA.AGENT_FOOTPRINT_ANALYST" in text
                            for text in self.values("caption")))
        self.assertEqual(self.metric("Merchants in view"), "9")

    def test_forbidden_or_malformed_agent_config_disables_chat(self):
        for fqn in ("DEV_PRESENTATION_RT.DATAMART.CROSS_SELL", "not a valid name"):
            os.environ["FOOTPRINT_AGENT_FQN"] = fqn
            self.run_app()
            self.assertTrue(any(text.startswith("Chat is disabled") for text in self.values("info")), fqn)
            self.assertTrue(self.app.chat_input[0].disabled)

    def test_hosted_runtime_keeps_chat_disabled_until_verified(self):
        self.session_module.get_active_session = Mock(return_value=FakeSession(self))
        os.environ["FOOTPRINT_AGENT_FQN"] = "TEST_DB.TEST_SCHEMA.TEST_AGENT"
        self.run_app()
        self.assertTrue(any("hosted" in text for text in self.values("info")))
        self.assertTrue(self.app.chat_input[0].disabled)
        self.assertEqual(self.metric("Merchants in view"), "9")
        self.connection.assert_not_called()

    def test_validated_answer_shows_rows_and_narrative(self):
        os.environ["FOOTPRINT_AGENT_FQN"] = "TEST_DB.TEST_SCHEMA.TEST_AGENT"
        calls = self.ask_with([synthetic_card([LEDGER_ROW])])
        self.run_app()
        self.select("Merchant", ["Test Merchant 1"])
        self.select("Country", ["Test Country West"])
        self.app.chat_input[0].set_value("What is the value for Test Merchant 1?")
        self.run_app()
        question, context, history = calls[0]
        self.assertEqual((context.snapshot_id, context.policy_version, context.scenario_id),
                         (SNAPSHOT, POLICY, "qualified_v1"))
        self.assertEqual(history, [])
        # The agent narrative is now shown (figures visible), labelled agent-generated.
        self.assertTrue(any("1,234" in text for text in self.values("markdown")))
        texts = self.values("text")
        self.assertTrue(any(text.startswith("INDEPENDENTLY_VALIDATED") for text in texts))
        self.assertTrue(any("query ID 01-synthetic-query" in text for text in texts))
        self.assertEqual(self.frame_with("ANNUAL_RUN_RATE_VALUE_EUR")["MERCHANT"].tolist(), ["Test Merchant 1"])
        self.assertEqual(len(self.app.session_state["chat_turns"]), 1)

        self.app.chat_input[0].set_value("And which sources support it?")
        self.run_app()
        self.assertEqual(len(calls[1][2]), 1)

        self.select("Merchant", ["Test Merchant 2"])
        self.assertEqual(self.app.session_state["chat_messages"], [])
        self.assertEqual(self.app.session_state["chat_turns"], [])
        self.assertTrue(any("conversation was cleared" in text for text in self.values("info")))

    def test_scope_matched_rows_shown_and_mismatch_withheld(self):
        os.environ["FOOTPRINT_AGENT_FQN"] = "TEST_DB.TEST_SCHEMA.TEST_AGENT"
        self.ask_with([
            synthetic_card([TAMPERED_ROW]),
            synthetic_card([LEDGER_ROW], agent_client.SCOPE_MISMATCH, ["merchant outside the pinned filter"]),
        ])
        self.run_app()
        self.app.chat_input[0].set_value("Synthetic question")
        self.run_app()
        texts = self.values("text")
        # Scope-matched read-only card is now shown (agent-computed); scope-mismatch is withheld.
        self.assertTrue(any(text.startswith("AGENT_COMPUTED") for text in texts))
        self.assertEqual(sum(text.startswith("Rows withheld") for text in texts), 1)
        self.assertTrue(any("scope does not match" in text for text in texts))
        self.assertTrue(any("ANNUAL_RUN_RATE_VALUE_EUR" in table.value.columns for table in self.app.dataframe))
        self.assertTrue(any("UNVERIFIED_EVIDENCE" in text for text in self.values("info")))


class CandidateTrackTests(DashboardTestCase):
    """The Tier-B, non-sizing LEAD_GEN / AI-Mode tabs, with the candidate marts present."""

    def setUp(self):
        super().setUp()
        self.marts = {**v2_marts(), **candidate_marts()}

    def test_footprint_gap_shows_counts_and_non_sizing(self):
        self.run_app()
        self.assertEqual(len(self.app.tabs), 8)
        # Totals are counts summed across the two synthetic cells: uncovered 70+30=100.
        self.assertEqual(self.metric("Surveyed places"), "140")
        self.assertEqual(self.metric("Uncovered (net-new)"), "100")
        self.assertEqual(self.metric("ICP-qualified uncovered"), "42")
        table = self.frame_with("Uncovered (net-new)")
        self.assertEqual(set(table["Sizing"]), {"WITHHELD"})
        self.assertTrue(any("non-sizing" in text for text in self.values("warning")))
        # Counts only - no euro sizing is introduced on this tab.
        self.assertNotIn("\u20ac", "".join(str(v) for v in table.to_numpy().ravel()))

    def test_midmarket_wedge_motion_and_displacement_leads(self):
        self.run_app()
        self.assertEqual(self.metric("Rows in view"), "3")
        self.assertEqual(self.metric("Signalled rows"), "2")
        self.assertEqual(self.metric("Competitor-displacement leads"), "1")
        leads = self.frame_with("Competitor")
        self.assertIn("Global Blue", set(leads["Competitor"]))
        detail = self.frame_with("Revenue basis")
        self.assertEqual(set(detail["Sizing"]), {"non-sizing (WITHHELD)"})

    def test_ai_mode_empty_shows_gated_panel_without_figures(self):
        self.run_app()
        infos = self.values("info")
        self.assertTrue(any("Built but not yet run" in text for text in infos))
        self.assertTrue(any("SERPAPI key" in text for text in infos))
        # No AI-Mode dataframe is rendered while the lane is empty.
        self.assertFalse(any("AI vs Option A" in table.value.columns for table in self.app.dataframe))

    def test_candidate_load_adds_three_reads_and_caches(self):
        self.run_app()
        # Five v2 reads plus three candidate reads.
        self.assertEqual(len(self.executed), 8)
        self.assertIn("select * from TEST_DB.TEST_SCHEMA.MART_LEADGEN_MARKET_GAP_OPT15", self.executed)
        self.select("Merchant", ["Test Merchant 1"])
        self.assertEqual(len(self.executed), 8)  # cached rerun, no extra reads


if __name__ == "__main__":
    unittest.main()
