import unittest

from footprint_opt15.analytics import confidence


class TestConfidence(unittest.TestCase):
    def test_all_present(self):
        r = confidence.confidence_score({
            "source_admissibility": 1.0, "coverage_completeness": 1.0,
            "benchmark_support": 1.0, "freshness": 1.0, "relationship_corroboration": 1.0,
        })
        self.assertEqual(r["score"], 1.0)
        self.assertEqual(r["tier"], "HIGH")
        self.assertEqual(r["weight_covered"], 1.0)

    def test_partial_renormalised_not_high(self):
        # one strong component renormalises to 1.0 but low coverage -> not HIGH
        r = confidence.confidence_score({"source_admissibility": 1.0})
        self.assertEqual(r["score"], 1.0)
        self.assertEqual(r["weight_covered"], 0.30)
        self.assertEqual(r["tier"], "MEDIUM")

    def test_none(self):
        r = confidence.confidence_score({})
        self.assertIsNone(r["score"])
        self.assertEqual(r["tier"], "LOW")

    def test_low(self):
        r = confidence.confidence_score({"freshness": 0.2, "relationship_corroboration": 0.1})
        self.assertLess(r["score"], 0.4)
        self.assertEqual(r["tier"], "LOW")

    def test_ignores_unknown_components(self):
        r = confidence.confidence_score({"source_admissibility": 1.0, "bogus": 1.0})
        self.assertEqual(r["components_used"], ["source_admissibility"])


if __name__ == "__main__":
    unittest.main()
