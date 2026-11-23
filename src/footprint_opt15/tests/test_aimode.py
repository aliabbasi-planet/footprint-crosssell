import unittest

from footprint_opt15.aimode import run_ai_mode as run
from footprint_opt15.aimode import serpapi_client as client


FOOTPRINT_PAYLOAD = {
    "search_metadata": {"id": "abc", "status": "Success",
                         "created_at": "2026-02-10 09:39:55 UTC",
                         "google_ai_mode_url": "https://www.google.com/search?udm=50&q=x"},
    "text_blocks": [
        {"type": "paragraph", "snippet": "Starbucks operates about 1,600 stores in France.",
         "reference_indexes": [0]},
    ],
    "references": [
        {"index": 0, "title": "Starbucks FR", "link": "https://example.com/fr", "source": "example.com"},
    ],
    "reconstructed_markdown": "Starbucks operates about 1,600 stores in France.",
}

COMMERCIAL_TEXT = ("In France, Starbucks offers tax-free shopping via Global Blue. "
                   "Its estimated annual revenue is €500 million.")


class FakeClient:
    engine = "google_ai_mode"

    def ai_mode_search(self, query, *, hl="en"):
        if "How many" in query:
            return client.parse_ai_mode(FOOTPRINT_PAYLOAD)
        return {"text": COMMERCIAL_TEXT, "markdown": None,
                "references": [{"index": 0, "url": "https://src/com", "title": "T"}],
                "search_id": "c1", "ai_mode_url": "u", "created_at": "2026-02-10 10:00:00 UTC",
                "raw": {"ok": True}}


class NoCiteClient(FakeClient):
    def ai_mode_search(self, query, *, hl="en"):
        return {"text": COMMERCIAL_TEXT, "markdown": None, "references": [],
                "search_id": "c1", "ai_mode_url": "u", "created_at": None, "raw": {}}


class TestParsing(unittest.TestCase):
    def test_answer_text_flattens_blocks(self):
        self.assertIn("1,600 stores in France", client.answer_text(FOOTPRINT_PAYLOAD))

    def test_references_use_link_as_url(self):
        refs = client.references(FOOTPRINT_PAYLOAD)
        self.assertEqual(refs[0]["url"], "https://example.com/fr")
        self.assertEqual(refs[0]["index"], 0)

    def test_parse_ai_mode_pulls_metadata(self):
        parsed = client.parse_ai_mode(FOOTPRINT_PAYLOAD)
        self.assertEqual(parsed["search_id"], "abc")
        self.assertTrue(parsed["ai_mode_url"].startswith("https://"))


class TestPureHelpers(unittest.TestCase):
    def test_normalize_brand_key(self):
        self.assertEqual(run.normalize_brand_key("Dolce & Gabbana"), "DOLCE GABBANA")
        self.assertEqual(run.normalize_brand_key("burger king"), "BURGER KING")

    def test_build_question_mentions_merchant_country(self):
        q = run.build_question("FOOTPRINT_COUNT", "Starbucks", "FRANCE")
        self.assertIn("Starbucks", q)
        self.assertIn("FRANCE", q)
        self.assertIn("cite", q.lower())

    def test_footprint_count_requires_citation(self):
        self.assertIsNone(run.extract_footprint_count("1,600 stores in France", []))

    def test_footprint_count_extracts_number(self):
        refs = [{"url": "https://x", "title": "t"}]
        sig = run.extract_footprint_count("Starbucks has 1,600 stores in France.", refs, country="FRANCE")
        self.assertEqual(sig["value_number"], 1600)
        self.assertEqual(sig["source_url"], "https://x")
        self.assertEqual(sig["signal_type"], "FOOTPRINT_COUNT")

    def test_commercial_signals_presence_provider_revenue(self):
        refs = [{"url": "https://x", "title": "t"}]
        sigs = run.extract_commercial_signals(COMMERCIAL_TEXT, refs, ["Tax Free"])
        types = {s["signal_type"] for s in sigs}
        self.assertIn("PRODUCT_PRESENCE", types)
        self.assertIn("PRODUCT_PROVIDER", types)
        self.assertIn("REVENUE_HINT", types)
        prov = next(s for s in sigs if s["signal_type"] == "PRODUCT_PROVIDER")
        self.assertEqual(prov["value_text"], "Global Blue")
        self.assertEqual(prov["product_family"], "Tax Free")

    def test_commercial_signals_require_citation(self):
        self.assertEqual(run.extract_commercial_signals(COMMERCIAL_TEXT, [], ["Tax Free"]), [])


class TestDiscoverJob(unittest.TestCase):
    JOB = {"job_id": 7, "merchant": "STARBUCKS", "country": "FRANCE", "enterprise_flag": "Y"}

    def test_lands_raw_and_cited_signals(self):
        raw, signals = run.discover_job(FakeClient(), self.JOB, ["FOOTPRINT_COUNT", "COMMERCIAL"])
        self.assertEqual(len(raw), 2)
        kinds = {r["question_kind"] for r in raw}
        self.assertEqual(kinds, {"FOOTPRINT_COUNT", "COMMERCIAL"})
        sig_types = {s["signal_type"] for s in signals}
        self.assertIn("FOOTPRINT_COUNT", sig_types)
        self.assertIn("PRODUCT_PRESENCE", sig_types)
        for s in signals:
            self.assertTrue(s["source_url"])            # anti-fabrication: always cited
            self.assertEqual(s["brand_key"], "STARBUCKS")
            self.assertEqual(s["method"], "AI_MODE_SYNTHESIS")
            self.assertTrue(s["signal_key"])            # never null (PK safety)

    def test_uncited_answers_withhold_all_signals(self):
        raw, signals = run.discover_job(NoCiteClient(), self.JOB, ["FOOTPRINT_COUNT", "COMMERCIAL"])
        self.assertEqual(len(raw), 2)
        self.assertEqual(signals, [])
        self.assertTrue(all("NO_CITATIONS" in (r["dq_flags"] or "") for r in raw))


if __name__ == "__main__":
    unittest.main()
