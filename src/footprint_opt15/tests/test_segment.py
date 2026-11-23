import unittest

from footprint_opt15.analytics import segment


class TestFootprintQualifying(unittest.TestCase):
    def test_sizing_total_qualifies(self):
        self.assertTrue(segment.footprint_qualifying(option_a_sizing_total=40199))

    def test_multi_country_qualifies(self):
        self.assertTrue(segment.footprint_qualifying(option_a_countries=5))
        self.assertTrue(segment.footprint_qualifying(internal_served_countries=2))

    def test_single_country_no_total_does_not_qualify(self):
        self.assertFalse(segment.footprint_qualifying(
            option_a_sizing_total=None, option_a_countries=1, internal_served_countries=1))

    def test_nothing_does_not_qualify(self):
        self.assertFalse(segment.footprint_qualifying())
        self.assertFalse(segment.footprint_qualifying(option_a_sizing_total=0))


class TestRoute(unittest.TestCase):
    def test_hybrid_enterprise_and_qualifying_is_footprint(self):
        self.assertEqual(segment.route("Y", True), segment.ENTERPRISE_FOOTPRINT)

    def test_enterprise_but_not_qualifying_is_midmarket(self):
        self.assertEqual(segment.route("Y", False), segment.MID_MARKET)

    def test_qualifying_but_not_enterprise_is_midmarket(self):
        # N flag -> mid-market headline even if sizeable (the ledger still sizes it).
        self.assertEqual(segment.route("N", True), segment.MID_MARKET)

    def test_route_brand_convenience(self):
        track, qualifying = segment.route_brand(enterprise_flag="Y", option_a_sizing_total=5682)
        self.assertEqual(track, segment.ENTERPRISE_FOOTPRINT)
        self.assertTrue(qualifying)
        track, qualifying = segment.route_brand(enterprise_flag="Y", internal_served_countries=1)
        self.assertEqual(track, segment.MID_MARKET)
        self.assertFalse(qualifying)


if __name__ == "__main__":
    unittest.main()
