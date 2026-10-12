#!/usr/bin/env python3
"""Merge validated Option A candidate rows into a dbt seed CSV (for a PR).

Upserts on the assertion key (including source URL and as-of period): corrections
to the same assertion update it; new publications append without erasing history.
Prints an added/updated/unchanged summary. Writes in-place (or to --out) so the
change can be reviewed as a git diff and merged via pull request.

Usage:
    python merge_seed.py --schema country_units \
        --candidates candidates.csv \
        --seed ../../transform/seeds/ext_country_units.csv

This script validates promotion itself and never backfills candidate provenance.
Stdlib only.
"""
import argparse
import csv
import sys

from validate_candidates import KEYS, candidate_errors


def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        return list(reader), (reader.fieldnames or [])


def key_of(row, keycols):
    return tuple((row.get(column) or "").strip() if column == "source_url"
                 else (row.get(column) or "").strip().upper() for column in keycols)


def main() -> int:
    ap = argparse.ArgumentParser(description="Merge candidates into a seed CSV.")
    ap.add_argument("--schema", required=True, choices=sorted(KEYS.keys()))
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--seed", required=True)
    ap.add_argument("--out", help="output path (default: overwrite --seed)")
    ap.add_argument("--review-file", required=True, help="approved independent review bound to candidate SHA256")
    ap.add_argument("--dry-run", action="store_true", help="validate and report without writing")
    args = ap.parse_args()

    keycols = KEYS[args.schema]
    seed_rows, seed_cols = read_rows(args.seed)
    cand_rows, cand_cols = read_rows(args.candidates)

    errors = candidate_errors(args.schema, args.candidates, review_file=args.review_file)
    if errors:
        for error in errors:
            print(f"FAIL: {error}")
        return 1
    seed_keys = [key_of(row, keycols) for row in seed_rows]
    if len(seed_keys) != len(set(seed_keys)):
        print("FAIL: seed contains duplicate natural keys")
        return 1

    extra = [c for c in cand_cols if c not in seed_cols]
    if extra:
        print(f"FAIL: candidate has columns not in the seed: {extra}")
        print(f"      seed columns: {seed_cols}")
        return 1
    if set(cand_cols) != set(seed_cols):
        print("FAIL: candidate must supply the complete seed schema; no old-field backfill")
        return 1

    index = {key_of(r, keycols): i for i, r in enumerate(seed_rows)}
    added, updated, unchanged = 0, 0, 0

    for cand in cand_rows:
        k = key_of(cand, keycols)
        merged = {c: (cand.get(c) if cand.get(c) not in (None, "") else "") for c in seed_cols}
        if k in index:
            existing = seed_rows[index[k]]
            if {c: existing.get(c, "") for c in seed_cols} == merged:
                unchanged += 1
            else:
                seed_rows[index[k]] = merged
                updated += 1
        else:
            seed_rows.append(merged)
            index[k] = len(seed_rows) - 1
            added += 1

    out = args.out or args.seed
    if args.dry_run:
        print(f"DRY RUN: {added} added; {updated} updated; {unchanged} unchanged. No file written.")
        return 0
    with open(out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=seed_cols)
        writer.writeheader()
        writer.writerows(seed_rows)

    print(f"Merged into {out}")
    print(f"  added:     {added}")
    print(f"  updated:   {updated}")
    print(f"  unchanged: {unchanged}")
    print(f"  total now: {len(seed_rows)}")
    print("\nReview the git diff and open a PR; every new source_url is verified at review.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
