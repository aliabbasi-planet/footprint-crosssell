import json
import unittest

from footprint_opt15.enrichment import run_enrichment as run
from footprint_opt15.enrichment import schema


class FakeGemini:
    def __init__(self, *, text, citations, data):
        self._text, self._citations, self._data = text, citations, data
        self.model = "fake-model"
        self.grounded_calls = 0
        self.json_calls = 0

    def grounded_retrieve(self, prompt, *, model=None):
        self.grounded_calls += 1
        return {"text": self._text, "citations": self._citations,
                "grounding_enabled": True, "model": self.model, "raw": {"ok": True}}

    def generate_json(self, prompt, *, response_schema=None, model=None):
        self.json_calls += 1
        return {"data": self._data, "raw": {"ok": True}}


class FakeApollo:
    def find_contact(self, *, domain=None, organization=None, titles=None):
        src = "https://apollo/p/1"
        return {
            "contact_email": {"value": "ceo@brand.com", "source_url": src},
            "contact_name": {"value": "Jane Doe", "source_url": src},
            "contact_title": {"value": "CEO", "source_url": src},
        }


class TestPureHelpers(unittest.TestCase):
    def test_firmographic_prompt(self):
        p = run.build_firmographic_prompt("Starbucks")
        self.assertIn("Starbucks", p)
        self.assertIn("hq_country", p)

    def test_extraction_prompt_lists_sources(self):
        p = run.build_extraction_prompt("X", "notes", [{"url": "https://a"}, {"url": "https://b"}])
        self.assertIn("https://a", p)
        self.assertIn("https://b", p)
        self.assertIn("null", p)

    def test_response_schema_has_all_fields(self):
        s = run.gemini_response_schema()
        self.assertEqual(set(s["properties"]), set(schema.ALL_FIELDS))
        self.assertEqual(
            s["properties"]["legal_name"]["properties"]["source_url"]["type"], "STRING")

    def test_domain_from_website(self):
        self.assertEqual(run._domain_from_website("https://www.x.com/stores"), "x.com")
        self.assertIsNone(run._domain_from_website(None))

    def test_to_lead_row(self):
        rec = schema.empty_record("Starbucks", "STARBUCKS")
        rec["fields"]["legal_name"] = schema.field("Starbucks Corp", source_url="u", grounded=True)
        rec["fields"]["hq_country"] = schema.field("UNITED STATES", source_url="u2", grounded=True)
        row = run.to_lead_row(rec)
        self.assertEqual(row["legal_name"], "Starbucks Corp")
        self.assertEqual(row["hq_country"], "UNITED STATES")
        self.assertEqual(row["fields_grounded"], 2)
        self.assertFalse(row["has_contact_pii"])
        self.assertEqual(json.loads(row["fields_json"])["legal_name"]["value"], "Starbucks Corp")


class TestStep1(unittest.TestCase):
    def test_enrich_brand_row(self):
        g = FakeGemini(text="Starbucks is...", citations=[{"url": "https://sec"}], data={})
        row = run.enrich_brand(g, "Starbucks", "STARBUCKS")
        self.assertEqual(row["brand_key"], "STARBUCKS")
        self.assertEqual(row["citation_count"], 1)
        self.assertIsNone(row["dq_flags"])
        self.assertIn("Starbucks", row["prompt"])

    def test_enrich_brand_flags_empty(self):
        g = FakeGemini(text="", citations=[], data={})
        row = run.enrich_brand(g, "X", "X")
        self.assertIn("EMPTY_ANSWER", row["dq_flags"])
        self.assertIn("NO_CITATIONS", row["dq_flags"])

    def test_enrich_all_stats(self):
        g = FakeGemini(text="t", citations=[{"url": "u"}], data={})
        rows, stats = run.enrich_all(g, [{"brand": "A", "brand_key": "A"},
                                         {"brand": "B", "brand_key": "B"}])
        self.assertEqual(stats["brands_processed"], 2)
        self.assertEqual(stats["api_calls"], 2)
        self.assertEqual(len(rows), 2)


class TestStep2(unittest.TestCase):
    def test_keeps_cited_drops_uncited(self):
        data = {
            "legal_name": {"value": "Starbucks Corporation", "source_url": "https://sec"},
            "hq_city": {"value": "Seattle", "source_url": "https://hallucinated"},
        }
        g = FakeGemini(text="notes", citations=[{"url": "https://sec"}], data=data)
        raw = {"brand": "Starbucks", "brand_key": "STARBUCKS", "grounded_text": "notes",
               "citations_json": json.dumps([{"url": "https://sec"}])}
        row = run.structure_brand(g, raw)
        self.assertEqual(row["legal_name"], "Starbucks Corporation")
        self.assertIsNone(row["hq_city"])
        self.assertEqual(row["fields_grounded"], 1)

    def test_empty_text_all_withheld_no_json_call(self):
        g = FakeGemini(text="", citations=[], data={})
        raw = {"brand": "X", "brand_key": "X", "grounded_text": "", "citations_json": "[]"}
        row = run.structure_brand(g, raw)
        self.assertEqual(row["fields_grounded"], 0)
        self.assertEqual(g.json_calls, 0)

    def test_apollo_contact_admitted(self):
        data = {"legal_name": {"value": "X Corp", "source_url": "https://sec"},
                "website": {"value": "https://x.com", "source_url": "https://sec"}}
        g = FakeGemini(text="notes", citations=[{"url": "https://sec"}], data=data)
        raw = {"brand": "X", "brand_key": "X", "grounded_text": "notes",
               "citations_json": json.dumps([{"url": "https://sec"}])}
        row = run.structure_brand(g, raw, apollo=FakeApollo())
        self.assertTrue(row["has_contact_pii"])
        self.assertEqual(row["pii_lawful_basis"], "LEGITIMATE_INTEREST_B2B")
        fj = json.loads(row["fields_json"])
        self.assertEqual(fj["contact_email"]["value"], "ceo@brand.com")
        self.assertEqual(fj["contact_email"]["method"], "APOLLO_VERIFIED")


if __name__ == "__main__":
    unittest.main()
