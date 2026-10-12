#!/usr/bin/env python3
"""Check retained history structurally, or enforce reviewed Option A promotion.

No URL is fetched: a passing result verifies metadata, not the truth of a claim.
Promotion requires an independent review file bound to the candidate file's SHA256.
"""
import argparse
import calendar
import csv
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
MERCHANTS = {
    "Starbucks", "SSP", "Burger King / King Foods", "Accor", "Marriott",
    "Four Seasons", "Luxottica", "Dolce & Gabbana", "Subdued",
}
KEYS = {
    "country_units": ["merchant", "country", "source_url", "as_of_period"],
    "brand_totals": ["merchant", "source_url", "as_of_period"],
    "operator_map": ["merchant", "country", "operator_name", "source_url", "as_of_period"],
}
COMMON = ["merchant", "source_id", "source_kind", "source_name", "source_url",
          "as_of_period", "as_of_basis", "review_state"]
REQUIRED = {
    "country_units": COMMON + ["country", "external_units", "value_qualifier", "granularity"],
    "brand_totals": COMMON + ["unit_type", "brand_total_units", "units_qualifier",
                             "brand_total_countries", "countries_qualifier", "country_definition"],
    "operator_map": COMMON + ["country", "operator_name", "operator_role", "planet_existing_relationship"],
}
QUALIFIERS = {"AS_PUBLISHED", "LOWER_BOUND", "APPROXIMATE"}
KINDS = {"BRAND_FILING", "BRAND_PRESS", "BRAND_DIRECTORY", "PUBLIC_REGISTER",
         "OPERATOR_PUBLISHED", "THIRD_PARTY_COMPILATION", "THIRD_PARTY_PRESS", "COUNTERPARTY_PRESS"}
BASES = {"PERIOD_END", "PUBLICATION_DATE", "RETRIEVAL_DATE", "UNSTATED"}


def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        return list(reader), reader.fieldnames or []


def period_bounds(value):
    if not re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}){0,2}", value):
        raise ValueError("as_of_period must be YYYY, YYYY-MM or YYYY-MM-DD")
    parts = [int(part) for part in value.split("-")]
    year = parts[0]
    month = parts[1] if len(parts) > 1 else 1
    day = parts[2] if len(parts) > 2 else 1
    start = date(year, month, day)
    end = start if len(parts) == 3 else (
        date(year, month, calendar.monthrange(year, month)[1]) if len(parts) == 2 else date(year, 12, 31)
    )
    return start, end


def source_admissibility(row, registry, policies):
    registration = next((item for item in registry if item["source_id"] == row.get("source_id")), None)
    if not registration or registration.get("enabled", "").lower() != "true":
        return "INELIGIBLE_SOURCE"
    try:
        host = (urlsplit(row.get("source_url", "")).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return "REQUIRES_REVIEW"
    matches = [policy for policy in policies if host == policy["domain"].lower()
               or host.endswith("." + policy["domain"].lower())]
    if not matches:
        return "REQUIRES_REVIEW"
    policy = max(matches, key=lambda item: len(item["domain"]))
    status = policy["admissibility_if_matched"]
    if status == "QUARANTINED_SECONDARY":
        return status
    if row.get("source_kind") not in policy["allowed_declared_kinds"].split("|"):
        return "REQUIRES_REVIEW"
    if policy["merchant_scope"] not in ("*", row.get("merchant")):
        return "REQUIRES_REVIEW"
    if status in {"ADMISSIBLE_PRIMARY", "ADMISSIBLE_REGISTER"} and registration.get("qualifies_for_sizing", "").lower() != "true":
        return "INELIGIBLE_SOURCE"
    return status


def validate_rows(schema, rows, columns, *, mode="history", registry=(), policies=()):
    errors = []
    missing = sorted(set(REQUIRED[schema]) - set(columns))
    if missing:
        return [f"Missing required columns: {missing}"]
    if len(columns) != len(set(columns)):
        errors.append("Duplicate CSV column names")
    if not rows:
        errors.append("Candidate file is empty")
    seen = set()
    for number, row in enumerate(rows, 2):
        prefix = f"Row {number}"
        if None in row or any(value is None for value in row.values()):
            errors.append(f"{prefix}: malformed CSV field count")
            continue
        row = {key: value.strip() for key, value in row.items()}
        nullable = ({"brand_total_units", "units_qualifier", "brand_total_countries", "countries_qualifier"}
                    if schema == "brand_totals" else {"planet_existing_relationship"})
        if any(not row.get(key) for key in REQUIRED[schema] if key not in nullable):
            errors.append(f"{prefix}: required field is blank")
        if row.get("merchant") not in MERCHANTS:
            errors.append(f"{prefix}: merchant outside the nine-merchant scope")
        key = tuple(row.get(column, "") if column == "source_url"
                    else row.get(column, "").casefold() for column in KEYS[schema])
        if key in seen:
            errors.append(f"{prefix}: duplicate natural key {key}")
        seen.add(key)
        try:
            url = urlsplit(row.get("source_url", ""))
            if url.scheme not in {"https", "http"} or not url.hostname or "." not in url.hostname or url.username or url.password or any(char.isspace() for char in row["source_url"]):
                raise ValueError("invalid URL")
        except ValueError:
            errors.append(f"{prefix}: invalid HTTP(S) source URL (syntax check only)")
        try:
            start, _ = period_bounds(row.get("as_of_period", ""))
            if start > date.today():
                errors.append(f"{prefix}: future as-of period")
        except ValueError:
            errors.append(f"{prefix}: invalid calendar as-of period")
        if row.get("as_of_basis") not in BASES:
            errors.append(f"{prefix}: unknown as-of basis")
        if row.get("source_kind") not in KINDS:
            errors.append(f"{prefix}: unknown source kind")
        if row.get("review_state") not in {"UNREVIEWED", "APPROVED", "REJECTED"}:
            errors.append(f"{prefix}: unknown review state")
        count_columns = {"country_units": ["external_units"],
                         "brand_totals": ["brand_total_units", "brand_total_countries"],
                         "operator_map": []}[schema]
        for column in count_columns:
            if schema == "brand_totals" and row.get(column, "") == "":
                continue
            if not re.fullmatch(r"[0-9]+", row.get(column, "")):
                errors.append(f"{prefix}: {column} must be a nonnegative integer")
        if schema == "brand_totals":
            if not row.get("brand_total_units") and not row.get("brand_total_countries"):
                errors.append(f"{prefix}: at least one published count is required")
            for count_name, qualifier in (("brand_total_units", "units_qualifier"),
                                           ("brand_total_countries", "countries_qualifier")):
                if bool(row.get(count_name)) != bool(row.get(qualifier)):
                    errors.append(f"{prefix}: count and qualifier must be supplied together: {count_name}")
        for column in ("value_qualifier", "units_qualifier", "countries_qualifier"):
            if column in row and row[column] and row[column] not in QUALIFIERS:
                errors.append(f"{prefix}: invalid {column}")
        if schema == "country_units" and row.get("granularity") not in {"country", "region"}:
            errors.append(f"{prefix}: invalid granularity")
        if schema == "operator_map" and row.get("planet_existing_relationship", "").lower() not in {"true", "false", ""}:
            errors.append(f"{prefix}: relationship flag must be Boolean or blank (unknown)")
        if mode == "promotion":
            allowed = {"ADMISSIBLE_PRIMARY", "ADMISSIBLE_REGISTER"}
            if schema == "operator_map":
                allowed.add("OPERATOR_SCOPE_ONLY")
            if source_admissibility(row, registry, policies) not in allowed:
                errors.append(f"{prefix}: publisher/source not admitted for this assertion")
            if row.get("review_state") != "APPROVED":
                errors.append(f"{prefix}: assertion has not been reviewed and approved")
            if row.get("as_of_basis") not in {"PERIOD_END", "PUBLICATION_DATE"}:
                errors.append(f"{prefix}: retrieval or unstated date cannot establish factual as-of")
            if schema == "country_units" and row.get("granularity") != "country":
                errors.append(f"{prefix}: regional aggregate cannot be promoted as country units")
    return errors


def review_errors(candidate, review_file):
    if not review_file:
        return ["Promotion requires --review-file with independent reviewer and candidate SHA256"]
    try:
        review = json.loads(Path(review_file).read_text(encoding="utf-8"))
        required = ("reviewed_by", "reviewed_at", "evidence_ref", "candidate_sha256")
        if not isinstance(review, dict) or any(not isinstance(review.get(key), str) or not review[key].strip() for key in required):
            return ["Review metadata missing reviewer/date/reference/file digest"]
        if review.get("decision") != "APPROVED" or date.fromisoformat(review["reviewed_at"]) > date.today():
            return ["Review not approved or future-dated"]
        digest = hashlib.sha256(Path(candidate).read_bytes()).hexdigest()
        if review["candidate_sha256"].lower() != digest:
            return ["Candidate changed after review (SHA256 mismatch)"]
    except (OSError, ValueError, TypeError):
        return ["Invalid independent review file"]
    return []


def candidate_errors(schema, path, *, mode="promotion", review_file=None,
                     registry_path=None, policy_path=None):
    rows, columns = read_rows(path)
    registry, _ = read_rows(registry_path or ROOT / "transform/seeds/external_source_registry.csv")
    policies, _ = read_rows(policy_path or ROOT / "transform/seeds/source_publisher_policy.csv")
    errors = validate_rows(schema, rows, columns, mode=mode, registry=registry, policies=policies)
    if mode == "promotion":
        errors.extend(review_errors(path, review_file))
    return errors


def validate(schema, path, **kwargs):
    errors = candidate_errors(schema, path, **kwargs)
    for error in errors:
        print(f"FAIL: {error}")
    if errors:
        return 1
    print(f"PASS: {kwargs.get('mode', 'promotion')} metadata checks; claim truth and commercial suitability not verified")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", required=True, choices=sorted(REQUIRED))
    parser.add_argument("--mode", choices=("history", "promotion"), default="promotion")
    parser.add_argument("--review-file")
    parser.add_argument("candidates")
    args = parser.parse_args()
    try:
        return validate(args.schema, args.candidates, mode=args.mode, review_file=args.review_file)
    except (OSError, ValueError, csv.Error) as error:
        print(f"FAIL: cannot validate candidate ({type(error).__name__})")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
