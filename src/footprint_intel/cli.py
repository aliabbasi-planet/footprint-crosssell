"""CLI entrypoint: footprint-intel build|verify|refresh|eval."""
from __future__ import annotations

import argparse
import json

from . import build as _build


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(
        prog="footprint-intel",
        description="Footprint Intelligence (LIMITED) — reproducible Snowflake build/verify.",
    )
    p.add_argument("command", choices=["build", "verify", "refresh", "eval"])
    p.add_argument("--connection", default=None,
                   help="Snowflake connection name (else SNOWFLAKE_DEFAULT_CONNECTION_NAME).")
    p.add_argument("--gold-source", choices=["auto", "table", "csv"], default="auto",
                   help="eval: GOLD_EVAL_LABELS table, the seed CSV, or auto (table, else CSV).")
    p.add_argument("--json", action="store_true",
                   help="eval: print the full metrics dict as JSON instead of the report.")
    args = p.parse_args(argv)
    if args.command == "build":
        print(json.dumps({"built": _build.build(args.connection)}, indent=2))
    elif args.command == "refresh":
        print(json.dumps({"refreshed": _build.refresh(args.connection)}, indent=2))
    elif args.command == "eval":
        from .eval import run_eval

        result = run_eval(args.connection, gold_source=args.gold_source, print_report=not args.json)
        if args.json:
            print(json.dumps(result, indent=2, default=str))
    else:
        print(json.dumps(_build.verify(args.connection), indent=2, default=str))


if __name__ == "__main__":
    main()
