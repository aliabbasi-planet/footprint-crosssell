"""Synthetic evidence only. Tests do not assert real merchant counts or approval."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HELPERS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HELPERS))
from validate_candidates import REQUIRED, review_errors, validate_rows  # noqa: E402

REGISTRY = [{"source_id": "synthetic_primary", "enabled": "true", "qualifies_for_sizing": "true"}]
POLICIES = [{"domain": "issuer.example", "admissibility_if_matched": "ADMISSIBLE_PRIMARY",
             "allowed_declared_kinds": "BRAND_FILING", "merchant_scope": "Starbucks"}]


def row():
    return {
        "merchant": "Starbucks", "country": "SYNTHETIC COUNTRY", "external_units": "7",
        "value_qualifier": "AS_PUBLISHED", "granularity": "country",
        "source_id": "synthetic_primary", "source_kind": "BRAND_FILING",
        "source_name": "Synthetic fixture", "source_url": "https://issuer.example/filing",
        "as_of_period": "2025-01-31", "as_of_basis": "PERIOD_END", "review_state": "APPROVED",
    }


def check(rows, mode="promotion"):
    return validate_rows("country_units", rows, list(row()), mode=mode, registry=REGISTRY, policies=POLICIES)


class ProvenanceTests(unittest.TestCase):
    def test_reviewed_primary_metadata(self):
        self.assertEqual(check([row()]), [])

    def test_unknown_publisher_not_primary(self):
        candidate = row() | {"source_url": "https://unknown.example/filing"}
        self.assertTrue(any("not admitted" in error for error in check([candidate])))

    def test_host_spoof_not_primary(self):
        candidate = row() | {"source_url": "https://issuer.example.evil.example/filing"}
        self.assertTrue(check([candidate]))

    def test_secondary_retained_not_promoted(self):
        candidate = row() | {"source_kind": "THIRD_PARTY_PRESS", "review_state": "UNREVIEWED"}
        self.assertEqual(check([candidate], "history"), [])
        self.assertTrue(check([candidate]))

    def test_missing_and_duplicate_keys(self):
        self.assertTrue(check([row() | {"source_url": ""}]))
        self.assertTrue(check([row(), row()]))

    def test_calendar_dates(self):
        for value in ("2025-02-30", "2025-13", "2025-00-01", "2099-01-01"):
            with self.subTest(value=value):
                self.assertTrue(check([row() | {"as_of_period": value}], "history"))

    def test_retrieval_date_cannot_promote(self):
        self.assertTrue(check([row() | {"as_of_basis": "RETRIEVAL_DATE"}]))

    def test_zero_is_valid_but_negative_and_decimal_counts_are_not(self):
        self.assertEqual(check([row() | {"external_units": "0"}]), [])
        self.assertTrue(check([row() | {"external_units": "-1"}]))
        self.assertTrue(check([row() | {"external_units": "1.5"}]))

    def test_region_cannot_be_country(self):
        self.assertTrue(check([row() | {"granularity": "region"}]))

    def test_review_binds_exact_file(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "synthetic.csv"
            candidate.write_bytes(b"synthetic fixture")
            review = Path(directory) / "review.json"
            review.write_text(json.dumps({
                "decision": "APPROVED", "reviewed_by": "SYNTHETIC_REVIEWER",
                "reviewed_at": "2025-01-31", "evidence_ref": "SYNTHETIC-TICKET",
                "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
            }), encoding="utf-8")
            self.assertEqual(review_errors(candidate, review), [])
            candidate.write_bytes(b"changed")
            self.assertTrue(review_errors(candidate, review))

    def test_merge_refuses_missing_review_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "candidate.csv"
            with candidate.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=REQUIRED["country_units"])
                writer.writeheader()
                writer.writerow(row())
            seed = Path(directory) / "seed.csv"
            seed.write_bytes(candidate.read_bytes())
            original = seed.read_bytes()
            result = subprocess.run([
                sys.executable, str(HELPERS / "merge_seed.py"), "--schema", "country_units",
                "--seed", str(seed), "--candidates", str(candidate),
            ], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(seed.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
