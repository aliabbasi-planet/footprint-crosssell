"""Extra isolation cases for the candidate manifest guard. Synthetic manifests only."""
import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location(
    "manifest_guard_isolation", Path(__file__).resolve().parents[1] / "check_candidate_manifest.py",
)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)

FIXTURE_SPEC = importlib.util.spec_from_file_location(
    "manifest_guard_fixture", Path(__file__).resolve().parent / "test_candidate_manifest.py",
)
fixtures = importlib.util.module_from_spec(FIXTURE_SPEC)
FIXTURE_SPEC.loader.exec_module(fixtures)


def relation(name, kind, database=guard.DESTINATION[0], schema=guard.DESTINATION[1], **config):
    return {"name": name, "resource_type": kind, "database": database, "schema": schema, "config": config}


class CandidateIsolationTests(unittest.TestCase):
    def test_shared_database_with_candidate_schema_name_rejected(self):
        manifest = fixtures.fixture()
        manifest["nodes"]["model.test.mart_value_ledger"]["database"] = "PROD_PRESENTATION"
        self.assertTrue(any("Off-target" in error and "mart_value_ledger" in error
                            for error in guard.validate_manifest(manifest)))

    def test_off_target_seed_and_snapshot_rejected(self):
        manifest = fixtures.fixture()
        manifest["nodes"]["seed.test.ext_country_units"] = relation(
            "ext_country_units", "seed", schema="CROSSSELL_FOOTPRINT")
        manifest["nodes"]["snapshot.test.footprint_coverage_snapshot"] = relation(
            "footprint_coverage_snapshot", "snapshot", database="UAT_PRESENTATION", schema="CROSSSELL_FOOTPRINT")
        errors = " ".join(guard.validate_manifest(manifest))
        self.assertIn("seed.test.ext_country_units", errors)
        self.assertIn("snapshot.test.footprint_coverage_snapshot", errors)

    def test_location_check_is_case_insensitive(self):
        manifest = fixtures.fixture()
        manifest["nodes"]["model.test.mart_run_context"]["schema"] = guard.DESTINATION[1].lower()
        self.assertEqual(guard.validate_manifest(manifest), [])

    def test_disabled_ai_narrative_is_not_a_side_effect(self):
        manifest = fixtures.fixture()
        manifest["nodes"]["model.test.narratives"] = relation(
            "mart_merchant_narratives", "model", schema="CROSSSELL_FOOTPRINT", enabled=False)
        self.assertEqual(guard.validate_manifest(manifest), [])

    def test_post_hook_on_seed_rejected(self):
        manifest = fixtures.fixture()
        manifest["nodes"]["seed.test.merchant_scope"] = relation(
            "merchant_scope", "seed", post_hook=["grant select on table x to role y"])
        self.assertTrue(any("hook" in error for error in guard.validate_manifest(manifest)))


if __name__ == "__main__":
    unittest.main()
