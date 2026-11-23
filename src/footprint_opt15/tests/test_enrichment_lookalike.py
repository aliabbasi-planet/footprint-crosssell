import unittest

from footprint_opt15.enrichment import lookalike


class TestDescriptor(unittest.TestCase):
    def test_minimal(self):
        self.assertEqual(lookalike.descriptor_text("Starbucks"), "Brand: Starbucks.")

    def test_full(self):
        d = lookalike.descriptor_text(
            "X", vertical="F&B", hq_country="UNITED STATES",
            operating_model="FRANCHISE", legal_name="X Corp")
        self.assertIn("Brand: X Corp.", d)
        self.assertIn("Vertical: F&B.", d)
        self.assertIn("HQ: UNITED STATES.", d)
        self.assertIn("Operating model: FRANCHISE.", d)


class TestIcpDescriptors(unittest.TestCase):
    def test_loads_poc_seed(self):
        icp = lookalike.load_icp_descriptors()
        self.assertGreaterEqual(len(icp), 5)
        self.assertTrue(all("brand_key" in r and "descriptor" in r for r in icp))
        self.assertTrue(all(r["brand_key"] == r["brand_key"].upper() for r in icp))


class TestLookalikeSql(unittest.TestCase):
    def test_build_sql(self):
        icp = [{"brand_key": "STARBUCKS", "descriptor": "Brand: Starbucks. Vertical: F&B."}]
        sql = lookalike.build_lookalike_sql("run-1", icp)
        self.assertIn("INSERT INTO", sql)
        self.assertIn("LANDING_ICP_LOOKALIKE", sql)
        self.assertIn("AI_SIMILARITY", sql)
        self.assertIn("'STARBUCKS'", sql)
        self.assertIn("max_by(icp_brand, sim)", sql)
        self.assertIn("'run-1'", sql)

    def test_sql_escapes_quotes(self):
        icp = [{"brand_key": "X", "descriptor": "O'Brien"}]
        sql = lookalike.build_lookalike_sql("r", icp)
        self.assertIn("O''Brien", sql)


if __name__ == "__main__":
    unittest.main()
