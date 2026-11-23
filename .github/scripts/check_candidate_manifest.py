"""Fail closed before building the isolated Option A candidate. No credentials."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

DESTINATION = ("DEV_PRESENTATION_AAB", "CROSSSELL_FOOTPRINT_OPTA")
RELATION_TYPES = {"model", "seed", "snapshot"}
FROZEN_INPUTS = {
    "baseline_v0_ccl_customer": "BASELINE_V0_CCL_CUSTOMER",
    "baseline_v0_ccl_revenue": "BASELINE_V0_CCL_REVENUE",
}
ALLOWED_OPERATION = "{{ footprint_candidate_run_guard() }}"
REQUIRED_MARTS = {
    "mart_run_context", "mart_value_ledger", "mart_steering_summary",
    "mart_evidence_readiness",
}


def validate_manifest(manifest: dict, destination=DESTINATION, frozen_destination=None) -> list[str]:
    """Inspect parsed relations, hooks and frozen inputs, not model-generated prose.

    destination: where models/seeds/snapshots must write (default OPTA). The opt15
      build passes CROSSSELL_FOOTPRINT_OPT15. frozen_destination: where the frozen
      baseline clones live - always OPTA, for every candidate build.
    """
    frozen_destination = frozen_destination or DESTINATION
    errors: list[str] = []
    nodes = manifest.get("nodes")
    if not isinstance(nodes, dict) or not nodes:
        return ["Manifest has no nodes"]
    relation_names = set()
    for unique_id, node in nodes.items():
        if not isinstance(node, dict):
            errors.append(f"Malformed node: {unique_id}")
            continue
        config = node.get("config") or {}
        if config.get("enabled") is False:
            continue
        kind = node.get("resource_type")
        if kind in RELATION_TYPES:
            relation_names.add(node.get("name"))
            location = tuple(str(node.get(key) or "").upper() for key in ("database", "schema"))
            if location != destination:
                errors.append(f"Off-target relation: {unique_id} -> {'.'.join(location)}")
            if config.get("grants"):
                errors.append(f"Grant side effect: {unique_id}")
            if any(config.get(key) for key in ("pre-hook", "post-hook", "pre_hook", "post_hook")):
                errors.append(f"Unapproved relation hook: {unique_id}")
            if node.get("name") in {"mart_merchant_narratives", "ext_cortex_intelligence"}:
                errors.append(f"AI narrative/recall enabled: {unique_id}")
        elif kind == "operation":
            if str(node.get("raw_code") or "").strip() != ALLOWED_OPERATION:
                errors.append(f"Unapproved run operation: {unique_id}")
    missing = REQUIRED_MARTS - relation_names
    if missing:
        errors.append(f"Missing candidate marts: {', '.join(sorted(missing))}")
    sources = manifest.get("sources") or {}
    for name, identifier in FROZEN_INPUTS.items():
        matches = [source for source in sources.values() if source.get("name") == name]
        if len(matches) != 1:
            errors.append(f"Expected exactly one source definition: {name}")
            continue
        source = matches[0]
        location = tuple(str(source.get(key) or "").upper() for key in ("database", "schema"))
        if location != frozen_destination or str(source.get("identifier") or "").upper() != identifier:
            errors.append(f"Mutable or unexpected candidate input: {name}")
    for model, source in (("stg_ccl_customer", "baseline_v0_ccl_customer"),
                          ("stg_ccl_revenue", "baseline_v0_ccl_revenue")):
        matches = [node for node in nodes.values() if node.get("name") == model]
        expected = f"source.footprint_crosssell.candidate_baseline.{source}"
        if len(matches) != 1 or matches[0].get("depends_on", {}).get("nodes") != [expected]:
            errors.append(f"Staging input is not the frozen candidate source: {model}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--destination",
        default="DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA",
        help="DB.SCHEMA every relation must write to (opt15 build: DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15)",
    )
    args = parser.parse_args()
    parts = tuple(args.destination.upper().split("."))
    if len(parts) != 2:
        print("Destination must be DB.SCHEMA")
        return 1
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        errors = validate_manifest(manifest, destination=parts)
    except (OSError, ValueError, AttributeError, TypeError) as error:
        print(f"Candidate manifest invalid: {type(error).__name__}")
        return 1
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1
    print("PASS: isolated candidate, frozen customer/revenue inputs, no AI or grant side effects")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
