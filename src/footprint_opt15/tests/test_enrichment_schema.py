import unittest

from footprint_opt15.enrichment import schema


class TestField(unittest.TestCase):
    def test_value_field_grounded(self):
        f = schema.field("Starbucks Corporation", source_url="https://sec.gov/x",
                         as_of="2026-11-02", confidence=0.7,
                         method=schema.METHOD_GROUNDED, grounded=True)
        self.assertEqual(f["value"], "Starbucks Corporation")
        self.assertEqual(f["source_url"], "https://sec.gov/x")
        self.assertEqual(f["method"], schema.METHOD_GROUNDED)
        self.assertTrue(f["grounded"])

    def test_empty_value_forced_withheld(self):
        for empty in ("", None, []):
            f = schema.field(empty, source_url="https://x",
                             method=schema.METHOD_GROUNDED, grounded=True)
            self.assertIsNone(f["value"])
            self.assertIsNone(f["source_url"])
            self.assertEqual(f["method"], schema.METHOD_WITHHELD)
            self.assertFalse(f["grounded"])

    def test_withheld_reason(self):
        f = schema.withheld("UNCITED_DROPPED")
        self.assertIsNone(f["value"])
        self.assertEqual(f["withheld_reason"], "UNCITED_DROPPED")


class TestRecord(unittest.TestCase):
    def test_empty_record_all_withheld(self):
        rec = schema.empty_record("Starbucks", "STARBUCKS")
        self.assertEqual(rec["brand"], "Starbucks")
        self.assertEqual(set(rec["fields"]), set(schema.ALL_FIELDS))
        self.assertTrue(all(f["value"] is None for f in rec["fields"].values()))

    def test_is_grounded(self):
        self.assertTrue(schema.is_grounded({"value": "x", "source_url": "u"}))
        self.assertFalse(schema.is_grounded({"value": "x", "source_url": None}))
        self.assertFalse(schema.is_grounded({"value": None, "source_url": "u"}))
        self.assertFalse(schema.is_grounded({}))

    def test_coverage(self):
        rec = schema.empty_record("B", "B")
        rec["fields"]["legal_name"] = schema.field("Legal", source_url="u", grounded=True)
        rec["fields"]["hq_country"] = schema.field("UNITED STATES", source_url="u2", grounded=True)
        cov = schema.coverage(rec)
        self.assertEqual(cov["fields_total"], len(schema.ALL_FIELDS))
        self.assertEqual(cov["fields_grounded"], 2)
        self.assertEqual(cov["fields_withheld"], len(schema.ALL_FIELDS) - 2)


if __name__ == "__main__":
    unittest.main()
