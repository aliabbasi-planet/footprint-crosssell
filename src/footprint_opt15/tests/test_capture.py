import unittest

from footprint_opt15.analytics import capture


class TestCapture(unittest.TestCase):
    def test_band_labelled_unfit(self):
        band = capture.capture_band("SAME_BRAND")
        self.assertEqual(band["label"], "ASSUMPTION_UNFIT")
        self.assertLess(band["low"], band["mid"])
        self.assertLess(band["mid"], band["high"])

    def test_net_new_is_coldest(self):
        self.assertLess(
            capture.capture_band("NET_NEW")["mid"],
            capture.capture_band("SAME_BRAND")["mid"],
        )

    def test_expected_value(self):
        self.assertEqual(capture.expected_value(1_000_000, 0.15), 150000.0)

    def test_expected_value_withheld(self):
        self.assertIsNone(capture.expected_value(None, 0.15))
        self.assertIsNone(capture.expected_value(1_000_000, None))

    def test_ev_range(self):
        rng = capture.expected_value_range(1_000_000, "SAME_OPERATOR")
        self.assertLess(rng["ev_low_eur"], rng["ev_high_eur"])
        self.assertEqual(rng["capture_label"], "ASSUMPTION_UNFIT")

    def test_explainability_block_marks_withheld(self):
        block = capture.explainability_block(
            merchant="Starbucks",
            country="TURKEY",
            scenario_code="S2_SAME_BRAND_NEW_COUNTRY",
            scenario_label="Same brand, new country",
            relationship_strength="SAME_BRAND",
            opportunity_type="FOOTPRINT_EXPANSION",
            internal_served_stores=0,
            internal_revenue_per_store_eur=None,
            option_a_total=None,
            sam_eur=None,
        )
        self.assertTrue(block["funnel"]["withheld"])
        self.assertEqual(block["capture_assumption"]["label"], "ASSUMPTION_UNFIT")


if __name__ == "__main__":
    unittest.main()
