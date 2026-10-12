"""Known contract gaps found in P4 verification (step se702). Synthetic rows only.

Each test states an Option A contract identified in independent review and now
enforced by the promotion/merge helpers and workflow callers.
"""
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HELPERS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HELPERS))
from validate_candidates import ROOT, read_rows, validate_rows  # noqa: E402

SEED_COLUMNS = {
    "country_units": read_rows(ROOT / "transform/seeds/ext_country_units.csv")[1],
    "brand_totals": read_rows(ROOT / "transform/seeds/ext_brand_totals.csv")[1],
    "operator_map": read_rows(ROOT / "transform/seeds/ext_operator_map.csv")[1],
}


def operator_row(**overrides):
    return {
        "merchant": "Starbucks", "country": "SYNTHETIC COUNTRY", "operator_name": "Synthetic Operator",
        "operator_role": "licensee", "planet_existing_relationship": "", "evidence": "Synthetic fixture",
        "source_id": "opt_a_filings", "source_kind": "BRAND_PRESS", "source_name": "Synthetic fixture",
        "source_url": "https://about.starbucks.com/synthetic", "as_of_period": "2025-01-31",
        "as_of_basis": "PUBLICATION_DATE", "review_state": "UNREVIEWED",
    } | overrides


def brand_row(**overrides):
    return {
        "merchant": "Starbucks", "unit_type": "stores", "brand_total_units": "7", "units_qualifier": "AS_PUBLISHED",
        "brand_total_countries": "", "countries_qualifier": "", "country_definition": "UNSTATED",
        "operating_model": "synthetic", "source_id": "opt_a_filings", "source_kind": "BRAND_PRESS",
        "source_name": "Synthetic fixture", "source_url": "https://investor.starbucks.com/synthetic",
        "as_of_period": "2025-01-31", "as_of_basis": "PERIOD_END", "source_tier": "A", "review_state": "UNREVIEWED",
    } | overrides


def country_row(**overrides):
    return {
        "merchant": "Four Seasons", "country": "SYNTHETIC COUNTRY", "external_units": "3",
        "value_qualifier": "AS_PUBLISHED", "granularity": "country", "source_id": "opt_a_secondary_leads",
        "source_kind": "THIRD_PARTY_COMPILATION", "source_name": "Synthetic compilation",
        "source_url": "https://en.wikipedia.org/wiki/Synthetic", "as_of_period": "2024-12-31",
        "as_of_basis": "UNSTATED", "source_tier": "B", "review_state": "UNREVIEWED",
    } | overrides


def write_csv(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


class KnownContractGapTests(unittest.TestCase):
    def test_new_operator_candidate_leaves_relationship_flag_blank(self):
        """transform/seeds/_seeds.yml: new research candidates must leave the flag blank (unknown is not cold)."""
        candidate = operator_row()
        self.assertEqual(validate_rows("operator_map", [candidate], SEED_COLUMNS["operator_map"], mode="history"), [])

    def test_unpublished_country_count_stays_blank_not_zero(self):
        """A brand that publishes units but not countries keeps the country count unknown (NULL), never invented."""
        candidate = brand_row()
        self.assertEqual(validate_rows("brand_totals", [candidate], SEED_COLUMNS["brand_totals"], mode="history"), [])

    def test_promotion_appends_publication_and_keeps_quarantined_history(self):
        """_seeds.yml: one row per assertion (merchant x country x source_url x as_of_period); history is kept."""
        columns = SEED_COLUMNS["country_units"]
        retained = country_row()
        primary = country_row(source_id="opt_a_directories", source_kind="BRAND_DIRECTORY",
                              source_name="Synthetic directory", source_url="https://www.fourseasons.com/synthetic/",
                              as_of_period="2025-01-31", as_of_basis="PERIOD_END", source_tier="A",
                              review_state="APPROVED")
        with tempfile.TemporaryDirectory() as directory:
            seed, candidate, merged = (Path(directory) / name for name in ("seed.csv", "candidate.csv", "merged.csv"))
            write_csv(seed, columns, [retained])
            write_csv(candidate, columns, [primary])
            review = Path(directory) / "review.json"
            review.write_text(json.dumps({
                "decision": "APPROVED", "reviewed_by": "SYNTHETIC_REVIEWER", "reviewed_at": "2025-02-01",
                "evidence_ref": "SYNTHETIC-TICKET", "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
            }), encoding="utf-8")
            result = subprocess.run([
                sys.executable, str(HELPERS / "merge_seed.py"), "--schema", "country_units", "--seed", str(seed),
                "--candidates", str(candidate), "--review-file", str(review), "--out", str(merged),
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            urls = {row["source_url"] for row in read_rows(merged)[0]}
        self.assertEqual(urls, {retained["source_url"], primary["source_url"]})

    def test_workflows_check_tracked_seed_history_not_promotion(self):
        """Tracked seeds hold unreviewed history, so scheduled/deploy checks must pass --mode history explicitly."""
        unchecked = []
        for workflow in sorted((ROOT / ".github/workflows").glob("*.yml")):
            for number, line in enumerate(workflow.read_text(encoding="utf-8").splitlines(), 1):
                if "validate_candidates.py" in line and re.search(r"transform/seeds/\S+\.csv", line) \
                        and "--mode history" not in line:
                    unchecked.append(f"{workflow.name}:{number}")
        self.assertEqual(unchecked, [])


if __name__ == "__main__":
    unittest.main()
