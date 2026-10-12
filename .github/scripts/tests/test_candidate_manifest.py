"""Synthetic manifest fixtures: no Snowflake login, data or model calls."""
import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location(
    "manifest_guard", Path(__file__).resolve().parents[1] / "check_candidate_manifest.py",
)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


def fixture():
    nodes = {
        f"model.test.{name}": {
            "name": name, "resource_type": "model",
            "database": guard.DESTINATION[0], "schema": guard.DESTINATION[1], "config": {},
        }
        for name in guard.REQUIRED_MARTS
    }
    nodes["operation.test.guard"] = {
        "resource_type": "operation", "raw_code": guard.ALLOWED_OPERATION,
    }
    for model, source in (("stg_ccl_customer", "baseline_v0_ccl_customer"),
                          ("stg_ccl_revenue", "baseline_v0_ccl_revenue")):
        nodes[f"model.test.{model}"] = {
            "name": model, "resource_type": "model",
            "database": guard.DESTINATION[0], "schema": guard.DESTINATION[1],
            "depends_on": {"nodes": [f"source.footprint_crosssell.candidate_baseline.{source}"]},
        }
    sources = {
        name: {
            "name": name, "database": guard.DESTINATION[0],
            "schema": guard.DESTINATION[1], "identifier": identifier,
        }
        for name, identifier in guard.FROZEN_INPUTS.items()
    }
    return {"nodes": nodes, "sources": sources}


class ManifestGuardTests(unittest.TestCase):
    def test_safe_candidate(self):
        self.assertEqual(guard.validate_manifest(fixture()), [])

    def test_shared_schema_rejected(self):
        manifest = fixture()
        next(iter(manifest["nodes"].values()))["schema"] = "CROSSSELL_FOOTPRINT"
        self.assertTrue(any("Off-target" in error for error in guard.validate_manifest(manifest)))

    def test_missing_model_rejected(self):
        manifest = fixture()
        del manifest["nodes"]["model.test.mart_value_ledger"]
        self.assertTrue(any("Missing candidate" in error for error in guard.validate_manifest(manifest)))

    def test_grant_rejected(self):
        manifest = fixture()
        next(iter(manifest["nodes"].values()))["config"] = {"grants": {"select": ["TEST_ROLE"]}}
        self.assertTrue(any("Grant" in error for error in guard.validate_manifest(manifest)))

    def test_hook_rejected(self):
        manifest = fixture()
        next(iter(manifest["nodes"].values()))["config"] = {"post-hook": ["select 1"]}
        self.assertTrue(any("hook" in error for error in guard.validate_manifest(manifest)))

    def test_extra_run_operation_rejected(self):
        manifest = fixture()
        manifest["nodes"]["operation.test.guard"]["raw_code"] = "select 1"
        self.assertTrue(any("operation" in error for error in guard.validate_manifest(manifest)))

    def test_narratives_rejected(self):
        manifest = fixture()
        manifest["nodes"]["model.test.narratives"] = {
            "name": "mart_merchant_narratives", "resource_type": "model",
            "database": guard.DESTINATION[0], "schema": guard.DESTINATION[1],
        }
        self.assertTrue(any("AI narrative" in error for error in guard.validate_manifest(manifest)))

    def test_mutable_input_rejected(self):
        manifest = fixture()
        manifest["sources"]["baseline_v0_ccl_revenue"]["database"] = "PROD_PRESENTATION"
        self.assertTrue(any("Mutable" in error for error in guard.validate_manifest(manifest)))

    def test_unused_clone_does_not_prove_input_is_frozen(self):
        manifest = fixture()
        manifest["nodes"]["model.test.stg_ccl_revenue"]["depends_on"]["nodes"] = [
            "source.footprint_crosssell.curated.curated_ccl_revenue",
        ]
        self.assertTrue(any("Staging input" in error for error in guard.validate_manifest(manifest)))

    def test_empty_manifest_rejected(self):
        self.assertTrue(guard.validate_manifest({}))


if __name__ == "__main__":
    unittest.main()
