import unittest

from footprint_opt15.analytics import sizing


class TestArpuBand(unittest.TestCase):
    def test_empty_withheld(self):
        self.assertIsNone(sizing.arpu_band([]))
        self.assertIsNone(sizing.arpu_band(None))
        self.assertIsNone(sizing.arpu_band([None, None]))

    def test_single_value(self):
        band = sizing.arpu_band([200.0])
        self.assertEqual(band["arpu_low_eur"], 200.0)
        self.assertEqual(band["arpu_base_eur"], 200.0)
        self.assertEqual(band["arpu_high_eur"], 200.0)
        self.assertEqual(band["n_observations"], 1)

    def test_percentiles_linear(self):
        band = sizing.arpu_band([100, 200, 300, 400])
        self.assertEqual(band["arpu_low_eur"], 175.0)    # P25
        self.assertEqual(band["arpu_base_eur"], 250.0)   # median
        self.assertEqual(band["arpu_high_eur"], 325.0)   # P75
        self.assertEqual(band["n_observations"], 4)


class TestFunnel(unittest.TestCase):
    def test_tam(self):
        self.assertEqual(sizing.tam_units(40199), 40199)
        self.assertIsNone(sizing.tam_units(None))
        self.assertIsNone(sizing.tam_units(-1))

    def test_sam(self):
        self.assertEqual(sizing.sam_units([100, 200, None, -5, 50]), 350)
        self.assertIsNone(sizing.sam_units([]))
        self.assertIsNone(sizing.sam_units([None]))

    def test_serviceable(self):
        self.assertTrue(sizing.is_serviceable_now(wap_serves_country=True, vertical_has_eligible_product=True))
        self.assertFalse(sizing.is_serviceable_now(wap_serves_country=False, vertical_has_eligible_product=True))
        self.assertFalse(sizing.is_serviceable_now(wap_serves_country=True, vertical_has_eligible_product=False))

    def test_som_units(self):
        band = {"low": 0.10, "mid": 0.15, "high": 0.20}
        som = sizing.som_units(540, band)
        self.assertEqual(som["som_low_units"], 54.0)
        self.assertEqual(som["som_base_units"], 81.0)
        self.assertEqual(som["som_high_units"], 108.0)

    def test_som_units_withheld(self):
        self.assertIsNone(sizing.som_units(None, {"low": 0.1, "mid": 0.15, "high": 0.2}))
        self.assertIsNone(sizing.som_units(540, None))


class TestValue(unittest.TestCase):
    def test_value_range(self):
        band = {"arpu_low_eur": 175.0, "arpu_base_eur": 250.0, "arpu_high_eur": 325.0}
        v = sizing.value_range(540, band)
        self.assertEqual(v["value_low_eur"], 94500)
        self.assertEqual(v["value_base_eur"], 135000)
        self.assertEqual(v["value_high_eur"], 175500)

    def test_value_range_withheld(self):
        self.assertIsNone(sizing.value_range(None, {"arpu_low_eur": 1}))
        self.assertIsNone(sizing.value_range(540, None))

    def test_som_value_range(self):
        som = {"som_low_units": 54.0, "som_base_units": 81.0, "som_high_units": 108.0}
        band = {"arpu_low_eur": 175.0, "arpu_base_eur": 250.0, "arpu_high_eur": 325.0}
        v = sizing.som_value_range(som, band)
        self.assertEqual(v["som_value_low_eur"], 9450)
        self.assertEqual(v["som_value_base_eur"], 20250)
        self.assertEqual(v["som_value_high_eur"], 35100)


class TestPenetration(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(sizing.penetration(60, 600), (0.1, "OK"))

    def test_over_unity_not_clamped(self):
        val, flag = sizing.penetration(700, 600)
        self.assertGreater(val, 1.0)   # NOT clamped
        self.assertEqual(flag, "OVER_UNITY_GRAIN_OR_SOURCE")

    def test_withheld(self):
        self.assertEqual(sizing.penetration(60, None), (None, "WITHHELD_NO_TOTAL"))
        self.assertEqual(sizing.penetration(60, 0), (None, "WITHHELD_NO_TOTAL"))

    def test_gap(self):
        self.assertEqual(sizing.footprint_gap(600, 60), 540)
        self.assertEqual(sizing.footprint_gap(600, 700), 0)
        self.assertEqual(sizing.footprint_gap(600, None), 600)
        self.assertIsNone(sizing.footprint_gap(None, 60))


class TestGrainBridge(unittest.TestCase):
    def test_ok(self):
        b = sizing.grain_bridge(100, 50)
        self.assertEqual(b["points_per_site"], 2.0)
        self.assertEqual(b["flag"], "OK")

    def test_too_few_sites_withheld(self):
        self.assertIsNone(sizing.grain_bridge(100, 4))   # below GRAIN_BRIDGE_MIN_SITES
        self.assertIsNone(sizing.grain_bridge(None, 50))
        self.assertIsNone(sizing.grain_bridge(100, None))

    def test_implausible_flagged(self):
        b = sizing.grain_bridge(1000, 50)   # 20 points/site -> implausible
        self.assertEqual(b["flag"], "IMPLAUSIBLE_REVIEW")


class TestTriangulate(unittest.TestCase):
    def test_statuses(self):
        self.assertEqual(sizing.triangulate(500, 600)["status"], "RECONCILED")
        self.assertEqual(sizing.triangulate(700, 600)["status"], "BOTTOM_UP_EXCEEDS_TOTAL_REVIEW")
        self.assertEqual(sizing.triangulate(300, 600)["status"], "PARTIAL_COUNTRY_COVERAGE")
        self.assertEqual(sizing.triangulate(100, 600)["status"], "SPARSE_COUNTRY_COVERAGE")

    def test_withheld(self):
        self.assertIsNone(sizing.triangulate(None, 600))
        self.assertIsNone(sizing.triangulate(500, None))
        self.assertIsNone(sizing.triangulate(500, 0))


class TestReconcilePlaces(unittest.TestCase):
    def test_lower_bound_ok(self):
        r = sizing.reconcile_places(50, 600)
        self.assertEqual(r["status"], "PLACES_LOWER_BOUND_OK")

    def test_exceeds_review(self):
        r = sizing.reconcile_places(700, 600)
        self.assertEqual(r["status"], "PLACES_EXCEEDS_OPTION_A_REVIEW")

    def test_withheld(self):
        self.assertIsNone(sizing.reconcile_places(50, None))
        self.assertIsNone(sizing.reconcile_places(None, 600))


class TestQualification(unittest.TestCase):
    def test_verdict(self):
        self.assertEqual(sizing.qualification(0), "QUALIFIED")
        self.assertEqual(sizing.qualification(3), "WITHHELD")
        self.assertEqual(sizing.qualification(None), "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
