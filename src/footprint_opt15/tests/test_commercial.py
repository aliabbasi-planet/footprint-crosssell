import unittest

from footprint_opt15.analytics import commercial


class TestRecommendedAction(unittest.TestCase):
    def test_product_cross_sell(self):
        r = commercial.recommended_action(
            opportunity_type="PRODUCT_CROSS_SELL",
            relationship_strength="PLANET_BRAND_PRODUCT_GAP",
            scenario_code="S7_PLANET_BRAND_PRODUCT_GAP", brand="Starbucks",
            top_gap_product="DCC")
        self.assertIn("Attach DCC", r["recommended_action"])
        self.assertEqual(r["route"], "DIRECT_PRODUCT_ATTACH")

    def test_net_new_with_lookalike(self):
        r = commercial.recommended_action(
            opportunity_type="NET_NEW_ACQUISITION", relationship_strength="NET_NEW",
            scenario_code="S8_NET_NEW", brand="Foo", lookalike_score=0.82)
        self.assertIn("New-logo outreach to Foo", r["recommended_action"])
        self.assertIn("0.82", r["recommended_action"])
        self.assertEqual(r["route"], "NEW_LOGO_COLD")

    def test_new_country(self):
        r = commercial.recommended_action(
            opportunity_type="FOOTPRINT_EXPANSION", relationship_strength="SAME_BRAND",
            scenario_code="S2_SAME_BRAND_NEW_COUNTRY", brand="Accor", country="TURKEY")
        self.assertIn("Open TURKEY for Accor", r["recommended_action"])
        self.assertEqual(r["route"], "DIRECT_INCUMBENT_AE")

    def test_operator_warm(self):
        r = commercial.recommended_action(
            opportunity_type="FOOTPRINT_EXPANSION", relationship_strength="SAME_OPERATOR",
            scenario_code="S4_SAME_OPERATOR_DIFF_BRAND", brand="Burger King",
            country="GREECE", operator_name="SSP Group")
        self.assertIn("SSP Group", r["recommended_action"])
        self.assertEqual(r["route"], "OPERATOR_LED_WARM")


class TestStatus(unittest.TestCase):
    def test_in_crm(self):
        self.assertEqual(commercial.commercial_action_status(has_open_opp=True, ev_withheld=True), "IN_CRM")

    def test_withheld(self):
        self.assertEqual(commercial.commercial_action_status(has_open_opp=False, ev_withheld=True), "WITHHELD")

    def test_new(self):
        self.assertEqual(commercial.commercial_action_status(has_open_opp=False, ev_withheld=False), "NEW")

    def test_qualified(self):
        self.assertEqual(
            commercial.commercial_action_status(has_open_opp=False, ev_withheld=False, qualifies_for_sizing=True),
            "QUALIFIED")


class TestPriority(unittest.TestCase):
    def test_renormalised(self):
        r = commercial.priority_score({
            "expected_value": 1.0, "relationship_warmth": 1.0,
            "product_gap": None, "footprint_gap": None})
        self.assertEqual(r["score"], 100.0)
        self.assertEqual(r["weight_covered"], 0.60)

    def test_partial_value(self):
        r = commercial.priority_score({"relationship_warmth": 0.8})
        self.assertEqual(r["score"], 80.0)

    def test_none(self):
        self.assertIsNone(commercial.priority_score({})["score"])


if __name__ == "__main__":
    unittest.main()
