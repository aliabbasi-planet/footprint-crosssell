import unittest

from footprint_opt15.enterprise import load_population as lp


class TestHeaderParsing(unittest.TestCase):
    def test_norm_header(self):
        self.assertEqual(lp._norm_header("SUM(CCC_REV)"), "sumcccrev")
        self.assertEqual(lp._norm_header("COUNT (*)"), "count")
        self.assertEqual(lp._norm_header("Enterprise Y/N"), "enterpriseyn")
        self.assertEqual(lp._norm_header("SF_ACCOUNT_ID"), "sfaccountid")
        self.assertEqual(lp._norm_header(None), "")

    def test_find_header_skips_stray_rows(self):
        rows = iter([
            (None, None, None, None, None, None, 13340, None),       # stray total row
            ("Enterprise_Brand", "Enterprise Y/N", "BRAND", "SF_ACCOUNT_ID"),  # real header
            ("GSH HOTELS", "Y", "GSH HOTELS", "001R..."),            # first data row
        ])
        idx = lp._find_header(rows, {"brand"})
        self.assertEqual(idx["brand"], 2)
        self.assertEqual(idx["enterpriseyn"], 1)
        # iterator now positioned on the first data row
        self.assertEqual(next(rows)[0], "GSH HOTELS")

    def test_find_header_raises_when_absent(self):
        with self.assertRaises(ValueError):
            lp._find_header(iter([(1, 2, 3)]), {"brand"})


class TestValueCoercion(unittest.TestCase):
    def test_as_number(self):
        self.assertEqual(lp._as_number("3,619,162"), 3619162.0)
        self.assertEqual(lp._as_number(42), 42.0)
        self.assertIsNone(lp._as_number(""))
        self.assertIsNone(lp._as_number(None))
        self.assertIsNone(lp._as_number("n/a"))

    def test_as_int(self):
        self.assertEqual(lp._as_int(53.0), 53)
        self.assertEqual(lp._as_int("334"), 334)
        self.assertIsNone(lp._as_int(None))

    def test_as_text(self):
        self.assertEqual(lp._as_text("  Accor  "), "Accor")
        self.assertIsNone(lp._as_text(None))
        self.assertIsNone(lp._as_text("   "))


if __name__ == "__main__":
    unittest.main()
