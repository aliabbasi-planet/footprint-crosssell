import unittest

from footprint_opt15.validation import reconcile


class TestReconcile(unittest.TestCase):
    def test_option_a_missing_withholds(self):
        self.assertEqual(reconcile.reconcile(50, None)["status"], "OPTION_A_MISSING")
        self.assertEqual(reconcile.reconcile(50, 0)["status"], "OPTION_A_MISSING")

    def test_agree(self):
        self.assertEqual(reconcile.reconcile(95, 100)["status"], "SOURCE_AGREE")

    def test_high(self):
        self.assertEqual(reconcile.reconcile(200, 100)["status"], "SOURCE_DISAGREEMENT_HIGH")

    def test_low(self):
        self.assertEqual(reconcile.reconcile(40, 100)["status"], "SOURCE_DISAGREEMENT_LOW")


if __name__ == "__main__":
    unittest.main()
