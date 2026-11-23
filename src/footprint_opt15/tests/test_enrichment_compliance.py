import unittest

from footprint_opt15.enrichment import compliance, extract, schema


class TestCompliance(unittest.TestCase):
    def test_apollo_contact_kept_with_basis(self):
        rec = schema.empty_record("X", "X")
        rec["fields"]["contact_email"] = schema.field(
            "a@x.com", source_url="https://apollo",
            method=schema.METHOD_APOLLO, grounded=True)
        rec = compliance.apply(rec)
        f = rec["fields"]["contact_email"]
        self.assertEqual(f["value"], "a@x.com")
        self.assertTrue(f["pii"])
        self.assertEqual(f["lawful_basis"], compliance.LAWFUL_BASIS)
        self.assertTrue(compliance.has_admissible_pii(rec))

    def test_grounded_contact_withheld(self):
        # a contact from grounded AI (not a verified provider) is dropped
        rec = schema.empty_record("X", "X")
        rec["fields"]["contact_name"] = schema.field(
            "Jane Doe", source_url="https://news",
            method=schema.METHOD_GROUNDED, grounded=True)
        rec = compliance.apply(rec)
        self.assertIsNone(rec["fields"]["contact_name"]["value"])
        self.assertEqual(rec["fields"]["contact_name"]["withheld_reason"],
                         "PII_REQUIRES_VERIFIED_SOURCE")
        self.assertFalse(compliance.has_admissible_pii(rec))

    def test_firmographic_untouched(self):
        rec = schema.empty_record("X", "X")
        rec["fields"]["legal_name"] = schema.field(
            "Legal Inc", source_url="https://sec",
            method=schema.METHOD_GROUNDED, grounded=True)
        rec = compliance.apply(rec)
        self.assertEqual(rec["fields"]["legal_name"]["value"], "Legal Inc")

    def test_pipeline_grounded_contact_dropped(self):
        # end-to-end: extract keeps a cited contact, compliance then drops it
        rec = extract.build_record(
            "X", "X",
            extracted_fields={"contact_email": {"value": "ceo@x.com",
                                                "source_url": "https://news"}},
            citations=["https://news"],
            as_of=None,
        )
        self.assertEqual(rec["fields"]["contact_email"]["value"], "ceo@x.com")
        rec = compliance.apply(rec)
        self.assertIsNone(rec["fields"]["contact_email"]["value"])
        self.assertEqual(rec["pii_policy"], compliance.PII_POLICY)


if __name__ == "__main__":
    unittest.main()
