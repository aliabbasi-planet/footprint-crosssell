import unittest

from footprint_opt15.resolution.matcher import BrandMatcher, jaro_winkler


class TestJaroWinkler(unittest.TestCase):
    def test_identical(self):
        self.assertEqual(jaro_winkler("starbucks", "starbucks"), 1.0)

    def test_close(self):
        self.assertGreater(jaro_winkler("starbuck", "starbucks"), 0.9)

    def test_distant(self):
        self.assertLess(jaro_winkler("random cafe", "starbucks"), 0.7)


class TestBrandMatcher(unittest.TestCase):
    def setUp(self):
        self.matcher = BrandMatcher(
            aliases={"starbucks": {"starbucks"}},
            operators={"starbucks": [("alshaya", "TURKEY")]},
            threshold=0.85,
        )

    def test_alias_substring(self):
        result = self.matcher.match("Starbucks Istanbul Airport", "Starbucks", "TURKEY")
        self.assertEqual(result.method, "alias_substring")
        self.assertEqual(result.score, 1.0)

    def test_fuzzy_spelling(self):
        result = self.matcher.match("Starbuck", "Starbucks", "TURKEY")
        self.assertEqual(result.method, "fuzzy_jaro_winkler")
        self.assertGreaterEqual(result.score, 0.85)

    def test_operator_map_same_country(self):
        result = self.matcher.match("Alshaya Coffee", "Starbucks", "TURKEY")
        self.assertEqual(result.method, "operator_map")
        self.assertEqual(result.score, 0.9)

    def test_operator_map_wrong_country(self):
        result = self.matcher.match("Alshaya Coffee", "Starbucks", "QATAR")
        self.assertEqual(result.method, "no_match")

    def test_no_match(self):
        result = self.matcher.match("Random Cafe", "Starbucks", "TURKEY")
        self.assertEqual(result.method, "no_match")

    def test_merchant_label_variant_bridge(self):
        # Aliases stored under the scope label "Burger King / King Foods" must be
        # found when the job names the brand "Burger King".
        matcher = BrandMatcher(
            aliases={"burger king king foods": {"king food"}},
            operators={},
            threshold=0.85,
        )
        result = matcher.match("King Food Oslo", "Burger King", "NORWAY")
        self.assertEqual(result.method, "alias_substring")


class TestBrandMatcherFromSeeds(unittest.TestCase):
    def test_loads_and_matches(self):
        try:
            matcher = BrandMatcher.from_seeds()
        except FileNotFoundError:
            self.skipTest("seed CSVs not available in this checkout")
        # Starbucks alias is present in the PoC seed.
        self.assertEqual(
            matcher.match("Starbucks Reserve", "Starbucks", "TURKEY").method,
            "alias_substring",
        )
        # Operator crosswalk: Alshaya runs Starbucks in Turkey.
        self.assertEqual(
            matcher.match("Alshaya", "Starbucks", "TURKEY").method,
            "operator_map",
        )


if __name__ == "__main__":
    unittest.main()
