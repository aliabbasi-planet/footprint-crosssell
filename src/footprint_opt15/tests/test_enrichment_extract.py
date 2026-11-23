import unittest

from footprint_opt15.enrichment import extract, schema


class TestBuildRecord(unittest.TestCase):
    def test_cited_field_kept(self):
        rec = extract.build_record(
            "Starbucks", "STARBUCKS",
            extracted_fields={"hq_country": {"value": "UNITED STATES",
                                             "source_url": "https://sec.gov/a"}},
            citations=["https://sec.gov/a"],
            as_of="2026-11-02",
        )
        f = rec["fields"]["hq_country"]
        self.assertEqual(f["value"], "UNITED STATES")
        self.assertEqual(f["source_url"], "https://sec.gov/a")
        self.assertTrue(f["grounded"])
        self.assertEqual(f["method"], schema.METHOD_GROUNDED)

    def test_uncited_value_dropped(self):
        # value present but source_url NOT in the citation allowlist -> dropped
        rec = extract.build_record(
            "X", "X",
            extracted_fields={"legal_name": {"value": "Made Up Inc",
                                             "source_url": "https://evil/hallucination"}},
            citations=["https://real/source"],
            as_of="2026-11-02",
        )
        f = rec["fields"]["legal_name"]
        self.assertIsNone(f["value"])
        self.assertEqual(f["withheld_reason"], "UNCITED_DROPPED")

    def test_value_without_source_dropped(self):
        rec = extract.build_record(
            "X", "X",
            extracted_fields={"legal_name": {"value": "No Source Inc", "source_url": None}},
            citations=["https://real/source"],
            as_of=None,
        )
        self.assertIsNone(rec["fields"]["legal_name"]["value"])
        self.assertEqual(rec["fields"]["legal_name"]["withheld_reason"], "UNCITED_DROPPED")

    def test_none_value_withheld(self):
        rec = extract.build_record(
            "X", "X",
            extracted_fields={"legal_name": {"value": None, "source_url": "https://real/source"}},
            citations=["https://real/source"],
            as_of=None,
        )
        self.assertEqual(rec["fields"]["legal_name"]["withheld_reason"], "NO_VALUE")

    def test_citations_as_dicts(self):
        rec = extract.build_record(
            "X", "X",
            extracted_fields={"website": {"value": "https://x.com",
                                          "source_url": "https://real/source"}},
            citations=[{"url": "https://real/source", "title": "Real"}],
            as_of=None,
        )
        self.assertEqual(rec["fields"]["website"]["value"], "https://x.com")
        self.assertTrue(rec["fields"]["website"]["grounded"])

    def test_missing_extracted_fields_all_withheld(self):
        rec = extract.build_record("X", "X", extracted_fields=None, citations=[], as_of=None)
        self.assertTrue(all(f["value"] is None for f in rec["fields"].values()))


class TestMergeContacts(unittest.TestCase):
    def test_apollo_overlay(self):
        rec = schema.empty_record("X", "X")
        rec = extract.merge_contacts(
            rec, {"contact_email": {"value": "a@x.com", "source_url": "https://apollo"}},
            as_of="2026-11-02",
        )
        f = rec["fields"]["contact_email"]
        self.assertEqual(f["value"], "a@x.com")
        self.assertEqual(f["method"], schema.METHOD_APOLLO)

    def test_empty_apollo_value_unchanged(self):
        rec = schema.empty_record("X", "X")
        rec = extract.merge_contacts(rec, {"contact_email": {"value": None}}, as_of=None)
        self.assertIsNone(rec["fields"]["contact_email"]["value"])


if __name__ == "__main__":
    unittest.main()
