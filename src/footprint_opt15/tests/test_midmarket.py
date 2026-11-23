import unittest

from footprint_opt15.analytics import midmarket


class TestFitComponents(unittest.TestCase):
    def test_vertical_relevance_known_and_unknown(self):
        c = midmarket.fit_components(vertical="Hospitality", sites=10, relationship_strength="SAME_BRAND")
        self.assertEqual(c["vertical_relevance"], 1.0)
        self.assertIsNone(midmarket.fit_components(vertical=None, sites=10)["vertical_relevance"])
        self.assertIsNone(midmarket.fit_components(vertical="SpaceTourism")["vertical_relevance"])

    def test_footprint_scale_requires_known_vertical(self):
        # scale is credited only when the vertical is known
        self.assertEqual(midmarket.fit_components(vertical="F&B", sites=0)["footprint_scale"], 0.0)
        self.assertEqual(midmarket.fit_components(vertical="F&B", sites=1000)["footprint_scale"], 1.0)
        mid = midmarket.fit_components(vertical="F&B", sites=30)["footprint_scale"]
        self.assertTrue(0 < mid < 1)
        self.assertIsNone(midmarket.fit_components(vertical="F&B", sites=None)["footprint_scale"])

    def test_scale_withheld_when_vertical_unknown(self):
        # the fix: a big but unclassified brand must NOT earn a scale credit
        self.assertIsNone(midmarket.fit_components(vertical=None, sites=5000)["footprint_scale"])

    def test_relationship_warmth(self):
        self.assertEqual(midmarket.fit_components(relationship_strength="SAME_BRAND")["relationship_warmth"], 1.0)
        self.assertEqual(midmarket.fit_components(relationship_strength="NET_NEW")["relationship_warmth"], 0.1)
        self.assertIsNone(midmarket.fit_components(relationship_strength=None)["relationship_warmth"])


class TestCrossSellFit(unittest.TestCase):
    def test_renormalises_over_present_components(self):
        # vertical missing -> scale withheld too; renormalise over warmth only; LOW + provisional
        comps = midmarket.fit_components(vertical=None, sites=1000, relationship_strength="SAME_BRAND")
        self.assertIsNone(comps["footprint_scale"])
        out = midmarket.cross_sell_fit(comps)
        # 0.2*1.0 / 0.2 * 100 = 100 (warmth only)
        self.assertEqual(out["cross_sell_fit"], 100.0)
        self.assertEqual(out["confidence_tier"], "LOW")  # no vertical
        self.assertTrue(out["provisional"])
        self.assertNotIn("product_whitespace", out["components_used"])
        self.assertNotIn("footprint_scale", out["components_used"])

    def test_vertical_present_is_med(self):
        comps = midmarket.fit_components(vertical="F&B", sites=1, relationship_strength="NET_NEW")
        out = midmarket.cross_sell_fit(comps)
        self.assertEqual(out["confidence_tier"], "MED")
        self.assertFalse(out["provisional"])
        self.assertEqual(out["label"], "CROSS_SELL_PRIORITY")

    def test_no_components_returns_none_not_zero(self):
        out = midmarket.cross_sell_fit({"product_whitespace": None, "vertical_relevance": None,
                                        "footprint_scale": None, "relationship_warmth": None})
        self.assertIsNone(out["cross_sell_fit"])

    def test_score_is_bounded_0_100(self):
        comps = midmarket.fit_components(vertical="Hospitality", sites=5000, relationship_strength="SAME_BRAND")
        out = midmarket.cross_sell_fit(comps)
        self.assertLessEqual(out["cross_sell_fit"], 100.0)
        self.assertGreaterEqual(out["cross_sell_fit"], 0.0)


class TestExpectedDealValue(unittest.TestCase):
    def test_withheld_on_missing_input(self):
        self.assertIsNone(midmarket.expected_deal_value(None, 10, 500))
        self.assertIsNone(midmarket.expected_deal_value(3, None, 500))
        self.assertIsNone(midmarket.expected_deal_value(3, 10, None))

    def test_value_when_all_present(self):
        self.assertEqual(midmarket.expected_deal_value(3, 10, 500), 15000.0)


if __name__ == "__main__":
    unittest.main()
