"""Unit tests for the Streamlit-free helpers; every record is synthetic test data."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from lib import context as ui  # noqa: E402
from lib import data  # noqa: E402
from lib import metrics as m  # noqa: E402


def ledger(rows):
    base = {"snapshot_id": "s1", "policy_version": "p1", "first_year_value_eur": None, "region": "R"}
    return pd.DataFrame([{**base, **row} for row in rows])


def opportunity(opportunity_id, merchant, country, scenario, status, value, **extra):
    return {
        "economic_opportunity_id": opportunity_id, "merchant": merchant, "country": country,
        "scenario_id": scenario, "qualification_status": status, "annual_run_rate_value_eur": value, **extra,
    }


def fake_query(frames, executed):
    def run(sql):
        executed.append(sql)
        table = sql.rsplit(".", 1)[-1]
        if table not in frames:
            raise RuntimeError("synthetic missing table")
        return frames[table]
    return run


def v2_frames(*extra_ledger_rows):
    pin = {"snapshot_id": "s1", "policy_version": "p1"}
    rows = {
        "MART_RUN_CONTEXT": [{**pin, "contract_version": "footprint-v2.0"}],
        "MART_STEERING_SUMMARY": [{**pin, "merchant": f"Synthetic {index}"} for index in range(9)],
        "MART_VALUE_LEDGER": [{**pin, "merchant": "A", "scenario_id": "qualified_v1"}, *extra_ledger_rows],
        "MART_EVIDENCE_READINESS": [{**pin, "merchant": "A", "gate_id": "MERCHANT_SCOPE"}],
        "MART_OPPORTUNITY_INSIGHTS": [{**pin, "merchant": f"Synthetic {index}", "opportunity_rank": index + 1}
                                      for index in range(9)],
    }
    return {name: pd.DataFrame(values).rename(columns=str.upper) for name, values in rows.items()}


class MetricsTests(unittest.TestCase):
    def test_null_safe_sum_keeps_unknown_distinct_from_zero(self):
        self.assertIsNone(m.null_safe_sum([None, float("nan")]))
        self.assertIsNone(m.null_safe_sum([]))
        self.assertEqual(m.null_safe_sum([None, 0]), 0.0)
        self.assertEqual(m.null_safe_sum([1, None, "2"]), 3.0)

    def test_formatting_renders_a_status_for_unknown_values(self):
        self.assertEqual(m.fmt_eur(None, m.NO_SUPPORTED_TOTAL), "No supported total yet")
        self.assertEqual(m.fmt_eur(0), "\u20ac0")
        self.assertEqual(m.fmt_eur(1234.4), "\u20ac1,234")
        self.assertEqual(m.fmt_count(float("nan")), "Not available")
        self.assertEqual(m.coverage_text(None, "PARTIAL_LIST"), "PARTIAL_LIST")
        self.assertEqual(m.coverage_text(50, "SUPPORTED_COMPLETE_LIST_REVIEWED"), "50.0% (SUPPORTED_COMPLETE_LIST_REVIEWED)")
        self.assertEqual(m.coverage_text(115.4, None), "Not available")
        self.assertEqual(m.coverage_text(50, "PARTIAL_LIST"), "PARTIAL_LIST")
        self.assertEqual(m.coverage_text(115.4, "SUPPORTED_COMPLETE_LIST_REVIEWED"), "Not comparable (invalid coverage)")

    def test_scenario_view_never_mixes_scenarios_and_dedupes_opportunities(self):
        rows = ledger([
            opportunity("a", "M", "C1", "qualified_v1", "WITHHELD", None),
            opportunity("a", "M", "C1", "legacy_v0_capture_25", "NOT_APPLICABLE", 25.0),
            opportunity("a", "M", "C1", "legacy_v0_capture_25", "NOT_APPLICABLE", 25.0),
            opportunity("b", "M", "C2", "legacy_v0_capture_25", "NOT_APPLICABLE", 10.0),
        ])
        view, duplicates = m.scenario_view(rows, "legacy_v0_capture_25", {})
        self.assertEqual(duplicates, 1)
        head = m.scenario_headline(view, "legacy_v0_capture_25")
        self.assertEqual((head["annual"], head["status"]), (35.0, "ILLUSTRATIVE_LEGACY_UNVALIDATED"))
        qualified, _ = m.scenario_view(rows, "qualified_v1", {})
        head = m.scenario_headline(qualified, "qualified_v1")
        self.assertEqual((head["annual"], head["status"], head["counted"]), (None, "NO_SUPPORTED_TOTAL_YET", 0))

    def test_rows_from_several_snapshots_are_refused(self):
        rows = ledger([
            opportunity("a", "M", "C1", "qualified_v1", "QUALIFIED", 1.0),
            opportunity("b", "M", "C2", "qualified_v1", "QUALIFIED", 1.0, snapshot_id="s2"),
        ])
        with self.assertRaises(ValueError):
            m.scenario_view(rows, "qualified_v1", {})

    def test_conflicting_duplicate_opportunity_is_rejected(self):
        rows = ledger([
            opportunity("a", "M", "C1", "legacy_v0_capture_25", "NOT_APPLICABLE", 10),
            opportunity("a", "M", "C1", "legacy_v0_capture_25", "NOT_APPLICABLE", 11),
        ])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            m.scenario_view(rows, "legacy_v0_capture_25", {})

    def test_partial_qualified_subtotal_lists_included_and_withheld_scope(self):
        rows = ledger([
            opportunity("a", "M1", "C1", "qualified_v1", "QUALIFIED", 100.0),
            opportunity("b", "M2", "C2", "qualified_v1", "WITHHELD", None),
        ])
        view, _ = m.scenario_view(rows, "qualified_v1", {})
        head = m.scenario_headline(view, "qualified_v1")
        self.assertEqual((head["annual"], head["status"]), (100.0, "QUALIFIED_PARTIAL"))
        self.assertEqual((head["included"], head["excluded"]), (["M1 \u00b7 C1"], ["M2 \u00b7 C2"]))
        self.assertIsNone(head["first_year"])
        empty = m.scenario_headline(view.iloc[0:0], "qualified_v1")
        self.assertEqual((empty["annual"], empty["status"]), (None, "NO_SUPPORTED_TOTAL_YET"))

    def test_filters_report_dimensions_a_frame_cannot_honour(self):
        frame = pd.DataFrame({"merchant": ["A", "B"]})
        out, unapplied = m.apply_filters(frame, {"merchant": ["A"], "country": ["X"], "region": []})
        self.assertEqual(out["merchant"].tolist(), ["A"])
        self.assertEqual(unapplied, ["country"])

    def test_summary_headline_is_partial_unless_every_merchant_fully_qualifies(self):
        summary = pd.DataFrame({
            "merchant": ["A", "B"],
            "qualified_annual_value_eur": [None, None],
            "qualified_first_year_value_eur": [None, None],
            "qualified_status": ["NO_SUPPORTED_TOTAL_YET"] * 2,
        })
        self.assertEqual(m.summary_headline(summary)["status"], "NO_SUPPORTED_TOTAL_YET")
        summary.loc[0, ["qualified_annual_value_eur", "qualified_status"]] = [5.0, "QUALIFIED_ALL_LEDGER_OPPORTUNITIES"]
        head = m.summary_headline(summary)
        self.assertEqual((head["annual"], head["status"]), (5.0, "QUALIFIED_PARTIAL"))
        self.assertEqual((head["included"], head["excluded"]), (["A"], ["B"]))
        summary.loc[1, "qualified_annual_value_eur"] = 9999
        self.assertEqual(m.summary_headline(summary)["annual"], 5.0)

    def test_withhold_figures_masks_every_quantity(self):
        masked = m.withhold_figures("Value \u20ac1,234.5, 12% and 3 sites in 2026.")
        self.assertNotRegex(masked, r"\d")
        self.assertEqual(masked.count(m.FIGURE_WITHHELD), 4)
        self.assertEqual(m.withhold_figures(None), "")

    def test_written_quantity_prose_is_withheld(self):
        text = "Potential value is eight point five million euros."
        self.assertNotIn("eight point five", m.withhold_figures(text))
        self.assertIn("withheld", m.withhold_figures(text))

    def test_export_csv_leads_with_context_even_when_empty(self):
        payload = m.export_csv(pd.DataFrame({"a": []}), {"snapshot_id": "s1", "filters": "merchant: A\nB"})
        lines = payload.decode("utf-8").splitlines()
        self.assertEqual(lines, ["# snapshot_id: s1", "# filters: merchant: A B", "a"])

    def test_export_does_not_execute_source_text_as_spreadsheet_formula(self):
        payload = m.export_csv(pd.DataFrame({"text": ["=1+1", "@SUM(A1)", "safe"], "value": [-2, 0, 4]}), {})
        self.assertIn("'=1+1", payload.decode())
        self.assertIn("'@SUM(A1)", payload.decode())
        self.assertIn(",-2", payload.decode())

    def test_explain_row_is_deterministic(self):
        frame = m.explain_row({
            "scenario_kind": "APPROVED_POLICY", "annual_run_rate_value_eur": None,
            "value_status": "WITHHELD_UNTIL_ALL_GATES_PASS", "gate_physical_grain": "UNKNOWN",
        })
        values = dict(zip(frame["Component"], frame["Value"]))
        self.assertIn("approved capture fraction", values["Formula"])
        self.assertEqual(values["Annual value"], "Not available (WITHHELD_UNTIL_ALL_GATES_PASS)")
        self.assertEqual(values["Gate physical_grain"], "UNKNOWN")

    def test_observed_list_coverage_text_is_a_labelled_subset_ratio(self):
        self.assertEqual(m.observed_list_coverage_text(None, 0, "NONE"), "No source country list")
        self.assertEqual(m.observed_list_coverage_text(None, None, None), "Not available")
        self.assertEqual(
            m.observed_list_coverage_text(50.0, 2, "QUARANTINED_SECONDARY"),
            "50.0% of 2 listed (quarantined secondary)",
        )
        self.assertEqual(m.observed_list_coverage_text(None, 3, "ADMISSIBLE"), "3 listed (admissible)")
        # A subset ratio can never render above 100, even if a bad value is passed in.
        self.assertEqual(m.observed_list_coverage_text(150, 4, "ADMISSIBLE"), "100.0% of 4 listed (admissible)")

    def test_blended_rate_divides_total_revenue_by_total_points(self):
        self.assertEqual(m.blended_rate([100.0, 200.0], [2, 2]), 75.0)
        self.assertIsNone(m.blended_rate([None], [None]))
        self.assertIsNone(m.blended_rate([100.0], [0]))

    def test_expansion_band_is_rate_times_points_times_capture(self):
        band = m.expansion_band(100.0, 300.0, 10, 0.5)
        self.assertEqual((band["low"], band["high"]), (500.0, 1500.0))
        full = m.expansion_band(100.0, 300.0, 10, 1.0)
        self.assertEqual((full["low"], full["high"]), (1000.0, 3000.0))
        # One missing rate still yields a one-sided band from the other.
        one = m.expansion_band(None, 300.0, 10, 1.0)
        self.assertEqual((one["low"], one["high"]), (3000.0, 3000.0))
        # No rate at all, invalid capture, non-numeric or negative points -> None.
        self.assertIsNone(m.expansion_band(None, None, 10, 1.0))
        self.assertIsNone(m.expansion_band(100.0, 300.0, 10, 1.5))
        self.assertIsNone(m.expansion_band(100.0, 300.0, -1, 0.5))
        self.assertIsNone(m.expansion_band(100.0, 300.0, "x", 0.5))

    def test_fmt_eur_compact_scales_large_figures(self):
        self.assertEqual(m.fmt_eur_compact(7_190_000_000), "\u20ac7.19B")
        self.assertEqual(m.fmt_eur_compact(838_580_000), "\u20ac838.58M")
        self.assertEqual(m.fmt_eur_compact(12_300), "\u20ac12.30K")
        self.assertEqual(m.fmt_eur_compact(950), "\u20ac950")
        self.assertEqual(m.fmt_eur_compact(None, "Not observed"), "Not observed")

    def test_fmt_pct_keeps_precision_and_status(self):
        self.assertEqual(m.fmt_pct(0.128), "0.128%")
        self.assertEqual(m.fmt_pct(0.1, digits=1), "0.1%")
        self.assertEqual(m.fmt_pct(None, "Not observed"), "Not observed")

    def test_portfolio_economics_totals_and_real_take_rate(self):
        summary = pd.DataFrame({
            "observed_gmv_ttm_eur": [1_000_000.0, 3_000_000.0, None],
            "observed_revenue_ttm_eur": [1000.0, 3000.0, None],
            "observed_gmv_lifetime_eur": [2_000_000.0, 6_000_000.0, None],
            "observed_fee_lifetime_eur": [2000.0, 6000.0, None],
            "observed_transactions_ttm": [10, 30, None],
            "active_payment_points": [5, 15, 90],
        })
        econ = m.portfolio_economics(summary)
        self.assertEqual(econ["gmv_ttm"], 4_000_000.0)
        self.assertEqual(econ["fee_ttm"], 4000.0)
        self.assertEqual(econ["fee_lifetime"], 8000.0)
        self.assertEqual(econ["transactions_ttm"], 40.0)
        self.assertEqual(econ["active_payment_points"], 110.0)
        # Blended take rate is a real ratio: total fee / total GMV.
        self.assertAlmostEqual(econ["blended_take_rate_pct"], 0.1)
        # Unknown everywhere stays None, never a false zero or division error.
        empty = m.portfolio_economics(pd.DataFrame({"observed_gmv_ttm_eur": [None]}))
        self.assertIsNone(empty["gmv_ttm"])
        self.assertIsNone(empty["blended_take_rate_pct"])

    def test_gmv_fee_plan_sizes_volume_then_fee(self):
        plan = m.gmv_fee_plan(100, 100_000.0, 0.1, 1.0)
        self.assertEqual(plan["added_gmv"], 10_000_000.0)
        self.assertAlmostEqual(plan["added_fee"], 10_000.0)
        # Half capture halves both outputs.
        half = m.gmv_fee_plan(100, 100_000.0, 0.1, 0.5)
        self.assertEqual(half["added_gmv"], 5_000_000.0)
        # No take rate -> added GMV still sized, added fee withheld (never implied).
        no_rate = m.gmv_fee_plan(100, 100_000.0, None, 1.0)
        self.assertEqual(no_rate["added_gmv"], 10_000_000.0)
        self.assertIsNone(no_rate["added_fee"])
        # Invalid capture, missing GMV/point or non-numeric input -> None.
        self.assertIsNone(m.gmv_fee_plan(100, 100_000.0, 0.1, 1.5))
        self.assertIsNone(m.gmv_fee_plan(100, None, 0.1, 1.0))
        self.assertIsNone(m.gmv_fee_plan("x", 100_000.0, 0.1, 1.0))
        self.assertIsNone(m.gmv_fee_plan(-1, 100_000.0, 0.1, 1.0))


class CardValidatorTests(unittest.TestCase):
    """The app's ledger re-derivation: only verbatim, in-scope ledger rows are confirmed."""

    def setUp(self):
        rows = ledger([
            opportunity("a", "M1", "C1", "qualified_v1", "WITHHELD", None),
            opportunity("a", "M1", "C1", "legacy_v0_capture_25", "NOT_APPLICABLE", 25.0),
            opportunity("b", "M2", "C2", "legacy_v0_capture_25", "NOT_APPLICABLE", 10.0),
        ])
        self.validate = m.card_validator([rows])

    @staticmethod
    def card(columns, *rows):
        return type("Card", (), {"columns": columns, "rows": rows})()

    @staticmethod
    def context(scenario, **filters):
        return type("Context", (), {"scenario_id": scenario, "filters": filters})()

    def test_confirms_verbatim_rows_in_scope(self):
        card = self.card(("MERCHANT", "ANNUAL_RUN_RATE_VALUE_EUR"), ("M1", 25.0), ("M2", 10))
        self.assertTrue(self.validate(card, self.context("legacy_v0_capture_25")))
        unknown = self.card(("MERCHANT", "ANNUAL_RUN_RATE_VALUE_EUR"), ("M1", None))
        self.assertTrue(self.validate(unknown, self.context("qualified_v1")))

    def test_rejects_tampered_aggregated_out_of_scope_or_empty_cards(self):
        columns = ("MERCHANT", "ANNUAL_RUN_RATE_VALUE_EUR")
        legacy = self.context("legacy_v0_capture_25")
        self.assertFalse(self.validate(self.card(columns, ("M1", 26.0)), legacy))
        self.assertFalse(self.validate(self.card(columns, ("M1", 0)), self.context("qualified_v1")))
        self.assertFalse(self.validate(self.card(columns, ("ALL", 35.0)), legacy))
        self.assertFalse(self.validate(self.card(("MERCHANT", "TOTAL_EUR"), ("M1", 25.0)), legacy))
        self.assertFalse(self.validate(self.card(columns, ("M2", 10.0)), self.context("legacy_v0_capture_25", merchant=("M1",))))
        self.assertFalse(self.validate(self.card(columns, ("M1", 25.0)), self.context("legacy_v0_capture_10")))
        self.assertFalse(self.validate(self.card(columns), legacy))
        self.assertFalse(self.validate(self.card(("MERCHANT", "MERCHANT"), ("M1", "M1")), legacy))
        self.assertFalse(self.validate(self.card(columns, ("M1", 25.0)), self.context("legacy_v0_capture_25", product=("P",))))

    def test_subsets_and_duplicates_cannot_validate_complete_result(self):
        columns = ("MERCHANT", "ANNUAL_RUN_RATE_VALUE_EUR")
        context = self.context("legacy_v0_capture_25")
        self.assertFalse(self.validate(self.card(columns, ("M1", 25.0)), context))
        self.assertFalse(self.validate(self.card(columns, ("M1", 25.0), ("M1", 25.0)), context))

    def test_truncated_or_incomplete_result_card_is_never_validated(self):
        card = self.card(("MERCHANT", "ANNUAL_RUN_RATE_VALUE_EUR"), ("M1", 25.0), ("M2", 10.0))
        card.truncated = True
        card.row_count = 500
        self.assertFalse(self.validate(card, self.context("legacy_v0_capture_25")))
        card.truncated = False
        self.assertFalse(self.validate(card, self.context("legacy_v0_capture_25")))


class ContextTests(unittest.TestCase):
    def test_reset_filters_keeps_chat_and_clear_chat_keeps_filters(self):
        state = {
            "flt_merchant": ["A"], "flt_illustrative": True, "flt_capture": "10% capture",
            "chat_messages": [1], "chat_turns": [2], data.SESSION_KEY: "kept",
        }
        ui.reset_filters(state)
        self.assertEqual(state, {"chat_messages": [1], "chat_turns": [2], data.SESSION_KEY: "kept"})
        state["flt_country"] = ["C"]
        ui.clear_chat(state)
        self.assertEqual((state["flt_country"], state["chat_messages"], state["chat_turns"]), (["C"], [], []))

    def test_active_scenario_defaults_to_qualified(self):
        self.assertEqual(ui.active_scenario({}), "qualified_v1")
        self.assertEqual(ui.active_scenario({"flt_capture": "10% capture"}), "qualified_v1")
        self.assertEqual(ui.active_scenario({"flt_illustrative": True}), "legacy_v0_capture_25")
        self.assertEqual(
            ui.active_scenario({"flt_illustrative": True, "flt_capture": "10% capture"}), "legacy_v0_capture_10"
        )

    def test_context_change_invalidates_chat_explicitly(self):
        state = {}
        ui.ensure_chat(state)
        first = ui.fingerprint("s1", "qualified_v1", "p1", {"merchant": ["A"]})
        self.assertFalse(ui.sync_chat_context(state, first))
        state["chat_turns"] = ["synthetic turn"]
        same = ui.fingerprint("s1", "qualified_v1", "p1", {"merchant": ["A"], "country": []})
        self.assertFalse(ui.sync_chat_context(state, same))
        changed = ui.fingerprint("s1", "legacy_v0_capture_25", "p1", {"merchant": ["A"]})
        self.assertTrue(ui.sync_chat_context(state, changed))
        self.assertEqual((state["chat_turns"], state["chat_messages"]), ([], []))


class DataTests(unittest.TestCase):
    def test_v2_rejects_mixed_snapshots_and_policies(self):
        executed = []
        foreign = {"snapshot_id": "s0", "policy_version": "p1", "merchant": "A", "scenario_id": "qualified_v1"}
        with self.assertRaisesRegex(RuntimeError, "mixes snapshots"):
            data.load_bundle(fake_query(v2_frames(foreign), executed), "DB", "SCH")
        self.assertEqual(executed[0], "select * from DB.SCH.MART_RUN_CONTEXT")

    def test_ambiguous_run_context_never_falls_back_to_legacy(self):
        frames = v2_frames()
        frames["MART_RUN_CONTEXT"] = pd.concat([frames["MART_RUN_CONTEXT"]] * 2)
        frames["MART_FOOTPRINT_COVERAGE"] = pd.DataFrame({"MERCHANT": ["A"]})
        frames["MART_COUNTRY_WHITESPACE"] = pd.DataFrame({"MERCHANT": ["A"], "COUNTRY": ["C"]})
        with self.assertRaisesRegex(RuntimeError, "exactly one row"):
            data.load_bundle(fake_query(frames, []), "DB", "SCH")

    def test_incomplete_nine_merchant_contract_is_rejected(self):
        frames = v2_frames()
        frames["MART_STEERING_SUMMARY"] = frames["MART_STEERING_SUMMARY"].iloc[:8]
        with self.assertRaisesRegex(RuntimeError, "exactly nine"):
            data.load_bundle(fake_query(frames, []), "DB", "SCH")

    def test_legacy_fallback_labels_values_and_hides_count_ratios(self):
        frames = {
            "MART_FOOTPRINT_COVERAGE": pd.DataFrame({
                "MERCHANT": ["A"], "PLANET_STORES": [15], "BRAND_TOTAL_UNITS": [13], "COUNTRY_COVERAGE_PCT": [115.4],
            }),
            "MART_COUNTRY_WHITESPACE": pd.DataFrame({
                "MERCHANT": ["A", "A"], "COUNTRY": ["C1", "C2"], "GAP_KIND": ["DEPTH", "NEW_COUNTRY"],
                "VALUE_10PCT_EUR": [1.0, None], "VALUE_25PCT_EUR": [2.5, None], "VALUE_FULL_EUR": [10.0, None],
            }),
        }
        bundle = data.load_bundle(fake_query(frames, []), "DB", "SCH")
        self.assertEqual(bundle.mode, "legacy")
        self.assertIn("v2 marts not available", bundle.notices[0])
        self.assertIn("MART_OPERATOR_OPPORTUNITIES unavailable", bundle.notices[1])
        row = bundle.summary.iloc[0]
        self.assertTrue(m.is_missing(row["country_coverage_pct"]))
        self.assertEqual(row["active_payment_points"], 15)
        self.assertEqual(row["qualified_status"], "NO_SUPPORTED_TOTAL_YET")
        self.assertEqual(row["illustrative_legacy_value_25pct_eur"], 2.5)
        self.assertEqual(len(bundle.ledger), 8)
        qualified = bundle.ledger[bundle.ledger["scenario_id"] == "qualified_v1"]
        self.assertTrue(qualified["annual_run_rate_value_eur"].isna().all())
        self.assertEqual(set(bundle.ledger["snapshot_id"]), {data.LEGACY_SNAPSHOT})

    def test_invalid_identifiers_are_rejected_before_any_query(self):
        executed = []
        for db, schema in (("DB", "S; drop table x"), ('"DB"', "S"), ("", "S")):
            with self.assertRaises(data.InvalidTarget):
                data.load_bundle(fake_query({}, executed), db, schema)
        self.assertEqual(executed, [])

    def test_session_cache_honours_ttl_refresh_and_never_caches_failures(self):
        state, calls = {}, []

        def loader():
            calls.append(1)
            return "bundle"

        self.assertEqual(data.session_bundle(state, loader, ttl_seconds=60, now=0), ("bundle", 0))
        data.session_bundle(state, loader, ttl_seconds=60, now=30)
        self.assertEqual(len(calls), 1)
        data.session_bundle(state, loader, ttl_seconds=60, now=61)
        data.session_bundle(state, loader, ttl_seconds=60, now=62, refresh=True)
        self.assertEqual(len(calls), 3)

        def failing():
            raise RuntimeError("synthetic outage")

        empty = {}
        with self.assertRaises(RuntimeError):
            data.session_bundle(empty, failing, ttl_seconds=60, now=0)
        self.assertNotIn(data.SESSION_KEY, empty)


class CandidateTrackDataTests(unittest.TestCase):
    """load_candidate_tracks (defensive) and the explainability JSON helper."""

    def _frames(self, include=("MART_LEADGEN_MARKET_GAP_OPT15", "MART_LEADGEN_MIDMARKET_CROSSSELL_OPT15",
                               "MART_AI_MODE_DISCOVERY_OPT15")):
        all_frames = {
            "MART_LEADGEN_MARKET_GAP_OPT15": pd.DataFrame([{"COUNTRY": "X", "UNCOVERED_PLACES": 5}]),
            "MART_LEADGEN_MIDMARKET_CROSSSELL_OPT15": pd.DataFrame([{"BRAND_KEY": "B", "CROSSSELL_WEDGE": "W"}]),
            "MART_AI_MODE_DISCOVERY_OPT15": pd.DataFrame([]),
        }
        return {name: all_frames[name] for name in include}

    def test_all_present_lowercases_columns_and_marks_available(self):
        tracks = data.load_candidate_tracks(fake_query(self._frames(), []), "DB", "SCH")
        self.assertEqual(tracks.available,
                         {"footprint_gap": True, "midmarket": True, "ai_mode": True})
        self.assertIn("uncovered_places", tracks.footprint_gap.columns)
        self.assertTrue(tracks.ai_mode.empty)  # present but key-gated: available, zero rows
        self.assertEqual(tracks.notices, [])

    def test_missing_mart_is_unavailable_not_an_error(self):
        frames = self._frames(include=("MART_LEADGEN_MARKET_GAP_OPT15",))
        tracks = data.load_candidate_tracks(fake_query(frames, []), "DB", "SCH")
        self.assertTrue(tracks.available["footprint_gap"])
        self.assertFalse(tracks.available["midmarket"])
        self.assertFalse(tracks.available["ai_mode"])
        self.assertTrue(tracks.midmarket.empty)
        self.assertEqual(len(tracks.notices), 2)

    def test_invalid_identifier_still_rejected(self):
        with self.assertRaises(data.InvalidTarget):
            data.load_candidate_tracks(fake_query({}, []), "DB", "S; drop table x")

    def test_parse_json_dict_round_trips_and_is_safe(self):
        self.assertEqual(m.parse_json_dict('{"a": 1, "b": "x"}'), {"a": 1, "b": "x"})
        self.assertEqual(m.parse_json_dict({"a": 1}), {"a": 1})
        self.assertIsNone(m.parse_json_dict(None))
        self.assertIsNone(m.parse_json_dict("not json"))
        self.assertIsNone(m.parse_json_dict("[1, 2, 3]"))  # a JSON list is not an object


if __name__ == "__main__":
    unittest.main()
