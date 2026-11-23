import unittest

from footprint_opt15.analytics import relationship as rel


class TestRelationship(unittest.TestCase):
    def test_product_gap_first(self):
        code, _, strength = rel.classify(rel.RelationshipSignals(product_gap_only=True, any_relationship=True))
        self.assertEqual(code, "S7_PLANET_BRAND_PRODUCT_GAP")
        self.assertEqual(rel.opportunity_type(strength), "PRODUCT_CROSS_SELL")

    def test_same_brand_new_country(self):
        code, _, strength = rel.classify(
            rel.RelationshipSignals(served_same_brand_other_country=True, any_relationship=True))
        self.assertEqual(code, "S2_SAME_BRAND_NEW_COUNTRY")
        self.assertEqual(rel.opportunity_type(strength), "FOOTPRINT_EXPANSION")

    def test_same_operator_diff_brand(self):
        code, _, strength = rel.classify(
            rel.RelationshipSignals(operator_is_planet_client=True, any_relationship=True))
        self.assertEqual(code, "S4_SAME_OPERATOR_DIFF_BRAND")
        self.assertEqual(strength, "SAME_OPERATOR")

    def test_net_new(self):
        code, _, strength = rel.classify(rel.RelationshipSignals(any_relationship=False))
        self.assertEqual(code, "S8_NET_NEW")
        self.assertEqual(rel.opportunity_type(strength), "NET_NEW_ACQUISITION")


if __name__ == "__main__":
    unittest.main()
