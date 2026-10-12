"""Promotion rules against the tracked registry and publisher policy. Synthetic rows only."""
from pathlib import Path
import re
import sys
import unittest

HELPERS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HELPERS))
from validate_candidates import ROOT, read_rows, source_admissibility, validate_rows  # noqa: E402

REGISTRY, _ = read_rows(ROOT / "transform/seeds/external_source_registry.csv")
POLICIES, _ = read_rows(ROOT / "transform/seeds/source_publisher_policy.csv")
SEEDS = {
    "country_units": ROOT / "transform/seeds/ext_country_units.csv",
    "brand_totals": ROOT / "transform/seeds/ext_brand_totals.csv",
    "operator_map": ROOT / "transform/seeds/ext_operator_map.csv",
}
SQL_FIXTURE = ROOT / "transform/tests/assert_v2_fixture_source_gate.sql"
ADMITTED = {"ADMISSIBLE_PRIMARY", "ADMISSIBLE_REGISTER"}
PRIMARY_KINDS = {"BRAND_FILING", "BRAND_PRESS", "BRAND_DIRECTORY", "PUBLIC_REGISTER"}
TOKEN = re.compile(r"'((?:[^']|'')*)'|\bnull\b")


def sql_fixture_cases():
    """(case, merchant, source_id, source_kind, source_url, expected) rows of the dbt source-gate fixture."""
    cases = []
    for line in SQL_FIXTURE.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("('"):
            values = [None if m.group(1) is None else m.group(1).replace("''", "'") for m in TOKEN.finditer(line)]
            if len(values) == 6:
                cases.append(values)
    return cases


def country_row(**overrides):
    return {
        "merchant": "Four Seasons", "country": "SYNTHETIC COUNTRY", "external_units": "3",
        "value_qualifier": "AS_PUBLISHED", "granularity": "country",
        "source_id": "opt_a_directories", "source_kind": "BRAND_DIRECTORY",
        "source_name": "Synthetic fixture", "source_url": "https://www.fourseasons.com/synthetic/",
        "as_of_period": "2025-01-31", "as_of_basis": "PERIOD_END", "review_state": "APPROVED",
    } | overrides


def brand_row(**overrides):
    return {
        "merchant": "Four Seasons", "unit_type": "hotels", "brand_total_units": "3",
        "units_qualifier": "AS_PUBLISHED", "brand_total_countries": "1", "countries_qualifier": "AS_PUBLISHED",
        "country_definition": "COUNTRIES", "source_id": "opt_a_directories", "source_kind": "BRAND_DIRECTORY",
        "source_name": "Synthetic fixture", "source_url": "https://www.fourseasons.com/synthetic/",
        "as_of_period": "2025-01-31", "as_of_basis": "PERIOD_END", "review_state": "APPROVED",
    } | overrides


def promotion_errors(schema, candidate):
    return validate_rows(schema, [candidate], list(candidate), mode="promotion",
                         registry=REGISTRY, policies=POLICIES)


class PolicyContractTests(unittest.TestCase):
    def test_python_validator_and_dbt_classifier_agree_on_admission(self):
        cases = sql_fixture_cases()
        self.assertGreaterEqual(len(cases), 10, "dbt source-gate fixture rows not found")
        for case, merchant, source_id, kind, url, expected in cases:
            with self.subTest(case=case):
                actual = source_admissibility(
                    {"merchant": merchant, "source_id": source_id, "source_kind": kind, "source_url": url},
                    REGISTRY, POLICIES)
                self.assertEqual(actual in ADMITTED, expected in ADMITTED, f"python {actual} vs dbt {expected}")
                self.assertEqual(actual == "OPERATOR_SCOPE_ONLY", expected == "OPERATOR_SCOPE_ONLY")

    def test_tracked_secondary_evidence_is_never_relabelled_primary(self):
        qualifying = {item["source_id"] for item in REGISTRY if item["qualifies_for_sizing"].lower() == "true"}
        for schema, path in SEEDS.items():
            rows, _ = read_rows(path)
            for number, seed_row in enumerate(rows, 2):
                if source_admissibility(seed_row, REGISTRY, POLICIES) != "QUARANTINED_SECONDARY":
                    continue
                with self.subTest(seed=path.name, row=number):
                    self.assertNotIn(seed_row["source_kind"], PRIMARY_KINDS)
                    self.assertNotIn(seed_row["source_id"], qualifying)

    def test_approved_tracked_assertions_meet_promotion_rules(self):
        for schema, path in SEEDS.items():
            rows, columns = read_rows(path)
            for number, seed_row in enumerate(rows, 2):
                if seed_row.get("review_state") == "APPROVED":
                    with self.subTest(seed=path.name, row=number):
                        self.assertEqual(validate_rows(schema, [seed_row], columns, mode="promotion",
                                                       registry=REGISTRY, policies=POLICIES), [])

    def test_reviewed_brand_directory_assertion_is_promotable(self):
        self.assertEqual(promotion_errors("country_units", country_row()), [])

    def test_approved_compilation_cannot_be_promoted(self):
        candidate = country_row(source_id="opt_a_secondary_leads", source_kind="THIRD_PARTY_COMPILATION",
                                source_url="https://en.wikipedia.org/wiki/Synthetic")
        self.assertTrue(any("not admitted" in error for error in promotion_errors("country_units", candidate)))

    def test_compilation_declared_as_filing_cannot_be_promoted(self):
        candidate = country_row(source_id="opt_a_filings", source_kind="BRAND_FILING",
                                source_url="https://en.wikipedia.org/wiki/Synthetic")
        self.assertTrue(any("not admitted" in error for error in promotion_errors("country_units", candidate)))

    def test_brand_domain_is_primary_only_for_its_own_merchant(self):
        candidate = country_row(merchant="Marriott")
        self.assertTrue(any("not admitted" in error for error in promotion_errors("country_units", candidate)))

    def test_operator_site_cannot_promote_a_brand_wide_total(self):
        candidate = brand_row(merchant="Starbucks", source_id="opt_a_filings", source_kind="OPERATOR_PUBLISHED",
                              source_url="https://www.starbucks.com.tr/synthetic")
        self.assertTrue(any("not admitted" in error for error in promotion_errors("brand_totals", candidate)))


if __name__ == "__main__":
    unittest.main()
