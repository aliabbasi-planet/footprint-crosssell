import unittest

from footprint_opt15.discovery import seeds


class TestSeedLoaders(unittest.TestCase):
    def test_option_a_evidence_has_country_sets_and_segment_keys(self):
        ev = seeds.load_option_a_evidence()
        # Starbucks is evidenced in several countries (country-granularity rows).
        self.assertIn("STARBUCKS", ev)
        self.assertIn("TURKEY", ev["STARBUCKS"])
        # 'Burger King / King Foods' yields both the full key and the first segment,
        # so it lines up with a population brand stored as just 'BURGER KING'.
        self.assertIn("BURGER KING", ev)

    def test_option_a_evidence_skips_region_granularity(self):
        # Luxottica's only ext_country_units row is region-granularity (NORTH AMERICA),
        # which cannot map to a Places regionCode -> must NOT seed a country.
        ev = seeds.load_option_a_evidence()
        self.assertNotIn("LUXOTTICA", ev)

    def test_brand_hq_loads_canonical_country(self):
        hq = seeds.load_brand_hq()
        self.assertEqual(hq.get("GUCCI"), "ITALY")
        self.assertEqual(hq.get("STARBUCKS"), "UNITED STATES")

    def test_region_codes(self):
        rc = seeds.load_region_codes()
        self.assertEqual(rc["TURKEY"], "TR")
        self.assertEqual(rc["UNITED STATES"], "US")


class TestBuildJobs(unittest.TestCase):
    def setUp(self):
        self.ev = {"STARBUCKS": {"TURKEY", "JAPAN"}, "BURGER KING": {"SPAIN"}}
        self.hq = {"GUCCI": "ITALY"}
        self.rc = {"TURKEY": "TR", "JAPAN": "JP", "SPAIN": "ES", "ITALY": "IT"}
        self.pop = [
            {"brand": "Starbucks", "brand_key": "STARBUCKS", "enterprise_flag": "Y"},
            {"brand": "Gucci", "brand_key": "GUCCI", "enterprise_flag": "Y"},
            {"brand": "Burger King", "brand_key": "BURGER KING", "enterprise_flag": "N"},
            {"brand": "Nowhere", "brand_key": "NOWHERE", "enterprise_flag": "N"},
        ]

    def _build(self, **kw):
        return seeds.build_jobs(
            self.pop, option_a_evidence=self.ev, brand_hq=self.hq,
            region_codes=self.rc, **kw,
        )

    def test_evidenced_hq_and_backlog(self):
        jobs, backlog = self._build()
        bases = {(j["merchant"], j["country"]): j["country_basis"] for j in jobs}
        self.assertEqual(bases[("Starbucks", "TURKEY")], "OPTION_A_EVIDENCED")
        self.assertEqual(bases[("Gucci", "ITALY")], "HQ_FALLBACK_UNVERIFIED")
        self.assertEqual(bases[("Burger King", "SPAIN")], "OPTION_A_EVIDENCED")
        # Nowhere has neither Option A nor an HQ -> backlog, never a guessed country.
        self.assertEqual([b["brand"] for b in backlog], ["Nowhere"])
        self.assertNotIn("Nowhere", {j["merchant"] for j in jobs})

    def test_region_code_attached(self):
        jobs, _ = self._build()
        starbucks_tr = next(j for j in jobs if j["merchant"] == "Starbucks" and j["country"] == "TURKEY")
        self.assertEqual(starbucks_tr["region_code"], "TR")
        self.assertEqual(starbucks_tr["status"], "APPROVED")

    def test_enterprise_only_filters(self):
        jobs, backlog = self._build(enterprise_only=True)
        merchants = {j["merchant"] for j in jobs}
        self.assertIn("Starbucks", merchants)
        self.assertIn("Gucci", merchants)
        self.assertNotIn("Burger King", merchants)  # flag N excluded
        self.assertEqual(backlog, [])  # N brands skipped entirely, not backlogged

    def test_merge_sql_is_idempotent_on_merchant_country(self):
        jobs, _ = self._build()
        sql = seeds.jobs_merge_sql(jobs)
        self.assertIn("MERGE INTO", sql)
        self.assertIn("ON t.merchant = s.merchant AND t.country = s.country", sql)
        self.assertIn("country_basis", sql)
        self.assertIn("enterprise_flag", sql)

    def test_dedupes_repeated_brand_country(self):
        pop = self.pop + [{"brand": "Starbucks", "brand_key": "STARBUCKS", "enterprise_flag": "Y"}]
        jobs, _ = seeds.build_jobs(
            pop, option_a_evidence=self.ev, brand_hq=self.hq, region_codes=self.rc,
        )
        pairs = [(j["merchant"], j["country"]) for j in jobs]
        self.assertEqual(len(pairs), len(set(pairs)))


if __name__ == "__main__":
    unittest.main()
