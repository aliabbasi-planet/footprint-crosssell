import unittest

from footprint_opt15.resolution import normalize


class TestNormalize(unittest.TestCase):
    def test_strip_accents(self):
        self.assertEqual(normalize.strip_accents("hôtel"), "hotel")
        self.assertEqual(normalize.strip_accents("İstanbul").lower(), "istanbul")
        self.assertEqual(normalize.strip_accents("Türkiye"), "Turkiye")

    def test_normalize_name_drops_legal_suffix(self):
        self.assertEqual(normalize.normalize_name("Accor S.A."), "accor")
        self.assertEqual(normalize.normalize_name("Madeho SAS"), "madeho")
        self.assertEqual(normalize.normalize_name("Hôtel Mercure"), "hotel mercure")

    def test_normalize_name_keeps_core_when_only_suffix(self):
        # Must not return empty if the whole string is a suffix-like token.
        self.assertEqual(normalize.normalize_name("Group"), "group")

    def test_normalize_country_aliases(self):
        self.assertEqual(normalize.normalize_country("Türkiye"), "TURKEY")
        self.assertEqual(normalize.normalize_country("USA"), "UNITED STATES")
        self.assertEqual(normalize.normalize_country("uk"), "UNITED KINGDOM")
        self.assertEqual(normalize.normalize_country(" Turkey "), "TURKEY")

    def test_empty(self):
        self.assertEqual(normalize.normalize_name(""), "")
        self.assertEqual(normalize.normalize_country(""), "")

    def test_brand_key_mirrors_sql(self):
        # Uppercase, non-alnum -> single space, trimmed; accents NOT stripped (SQL
        # regexp_replace turns them into spaces too), so both sides stay in lockstep.
        self.assertEqual(normalize.brand_key("Starbucks"), "STARBUCKS")
        self.assertEqual(normalize.brand_key("Dolce & Gabbana"), "DOLCE GABBANA")
        self.assertEqual(normalize.brand_key("Intermarché"), "INTERMARCH")
        self.assertEqual(normalize.brand_key("  burger   king  "), "BURGER KING")
        self.assertEqual(normalize.brand_key(""), "")


if __name__ == "__main__":
    unittest.main()
