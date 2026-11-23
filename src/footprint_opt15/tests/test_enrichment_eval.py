import unittest

from footprint_opt15.enrichment import eval as ev
from footprint_opt15.enrichment import schema


def _rec(brand_key, **vals):
    rec = schema.empty_record(brand_key.title(), brand_key)
    for field, value in vals.items():
        rec["fields"][field] = schema.field(value, source_url="https://src", grounded=True)
    return rec


class TestEvaluate(unittest.TestCase):
    def test_precision_and_coverage(self):
        records = {
            "STARBUCKS": _rec("STARBUCKS", legal_name="Starbucks Corporation",
                              hq_country="UNITED STATES"),   # 2 correct
            "ACCOR": _rec("ACCOR", hq_country="GERMANY"),     # 1 wrong
            "INDITEX": _rec("INDITEX"),                       # withheld (no value)
        }
        labels = [
            {"brand_key": "STARBUCKS", "field": "legal_name", "expected": "Starbucks"},
            {"brand_key": "STARBUCKS", "field": "hq_country", "expected": "UNITED STATES"},
            {"brand_key": "ACCOR", "field": "hq_country", "expected": "FRANCE"},
            {"brand_key": "INDITEX", "field": "hq_country", "expected": "SPAIN"},
            {"brand_key": "MISSING", "field": "hq_country", "expected": "X"},  # no record -> skipped
        ]
        result = ev.evaluate(records, labels)
        self.assertEqual(result["checked"], 4)
        self.assertEqual(result["matched"], 2)
        self.assertEqual(result["grounded_but_wrong"], 1)
        self.assertEqual(result["withheld"], 1)
        self.assertEqual(result["precision"], round(2 / 3, 3))
        self.assertEqual(result["coverage"], round(3 / 4, 3))

    def test_no_grounded_precision_none(self):
        records = {"X": _rec("X")}
        labels = [{"brand_key": "X", "field": "hq_country", "expected": "Y"}]
        result = ev.evaluate(records, labels)
        self.assertIsNone(result["precision"])
        self.assertEqual(result["withheld"], 1)

    def test_labels_fixture_loads(self):
        labels = ev.load_labels()
        self.assertTrue(labels)
        self.assertTrue(all({"brand_key", "field", "expected"} <= set(x) for x in labels))


if __name__ == "__main__":
    unittest.main()
