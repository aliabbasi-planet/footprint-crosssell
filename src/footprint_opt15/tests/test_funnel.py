import unittest

from footprint_opt15.analytics import funnel


class TestFunnel(unittest.TestCase):
    def test_penetration(self):
        self.assertEqual(funnel.penetration(60, 600), 0.1)
        self.assertEqual(funnel.penetration(700, 600), 1.0)  # clamped

    def test_penetration_withheld(self):
        self.assertIsNone(funnel.penetration(60, None))
        self.assertIsNone(funnel.penetration(60, 0))

    def test_footprint_gap(self):
        self.assertEqual(funnel.footprint_gap(600, 60), 540)
        self.assertEqual(funnel.footprint_gap(600, 700), 0)  # never negative
        self.assertEqual(funnel.footprint_gap(600, None), 600)

    def test_footprint_gap_withheld(self):
        self.assertIsNone(funnel.footprint_gap(None, 60))

    def test_eligible_products(self):
        rows = [
            {"vertical": "F&B", "product_family": "Gateway", "is_eligible": "TRUE"},
            {"vertical": "F&B", "product_family": "PMS", "is_eligible": "FALSE"},
            {"vertical": "Hospitality", "product_family": "PMS", "is_eligible": "TRUE"},
        ]
        self.assertEqual(funnel.eligible_product_families("F&B", rows), ["Gateway"])
        self.assertEqual(funnel.eligible_product_families("Hospitality", rows), ["PMS"])

    def test_sam(self):
        self.assertEqual(funnel.sam_eur(540, 1000.0), 540000.0)

    def test_sam_withheld(self):
        self.assertIsNone(funnel.sam_eur(None, 1000.0))
        self.assertIsNone(funnel.sam_eur(540, None))

    def test_product_cross_sell_value(self):
        self.assertEqual(funnel.product_cross_sell_value(2, 50, 300.0), 30000.0)

    def test_product_cross_sell_value_withheld(self):
        # any missing input -> WITHHELD, never a fabricated figure
        self.assertIsNone(funnel.product_cross_sell_value(None, 50, 300.0))
        self.assertIsNone(funnel.product_cross_sell_value(2, None, 300.0))
        self.assertIsNone(funnel.product_cross_sell_value(2, 50, None))


if __name__ == "__main__":
    unittest.main()
