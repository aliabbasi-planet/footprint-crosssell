"""`footprint` -- the operator CLI.

One entry point for the config-driven tasks a cloner runs against their own
Snowflake workspace:

  footprint env export --env dev         # print shell exports from the env file
  footprint apply --layer all --env dev  # run the native SQL (functions, research, ...)
  footprint deploy apps --env dev        # deploy both Streamlit apps
  footprint deploy agent --env dev       # create the semantic view + Cortex agent
  footprint seeds                        # regenerate the brand seeds from the workbook
  footprint verify --env dev             # row-count sanity checks on the built marts

Read-only/offline commands (env export, --dry-run) never touch Snowflake.
"""
from __future__ import annotations

import argparse
import json

from . import apply as _apply
from . import config as _config


def _add_env(p: argparse.ArgumentParser) -> None:
    p.add_argument("--env", default="dev", help="Environment file under config/environments (default: dev).")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="footprint", description="Footprint cross-sell operator CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    # env export
    p_env = sub.add_parser("env", help="Environment helpers.")
    env_sub = p_env.add_subparsers(dest="env_command", required=True)
    p_export = env_sub.add_parser("export", help="Print shell exports for the resolved environment.")
    _add_env(p_export)
    p_export.add_argument("--format", choices=["bash", "powershell"], default="bash")

    # apply
    p_apply = sub.add_parser("apply", help="Apply native SQL layers to the workspace.")
    _add_env(p_apply)
    p_apply.add_argument("--layer", default="all",
                         choices=["all", *_apply.ALL_ORDER],
                         help="Which native layer to apply (default: all).")
    p_apply.add_argument("--dry-run", action="store_true", help="Render + split only; do not connect.")

    # deploy apps|agent
    p_deploy = sub.add_parser("deploy", help="Deploy the apps or the agent.")
    _add_env(p_deploy)
    p_deploy.add_argument("target", choices=["apps", "agent"])
    p_deploy.add_argument("--dry-run", action="store_true", help="Show planned actions; do not deploy.")

    # seeds
    p_seeds = sub.add_parser("seeds", help="Regenerate the brand/enterprise seed CSVs from the workbook.")
    p_seeds.add_argument("--workbook", default=None,
                         help="Path to the source .xlsx (defaults to the configured location).")

    # verify
    p_verify = sub.add_parser("verify", help="Row-count sanity checks on the built marts.")
    _add_env(p_verify)

    args = parser.parse_args(argv)

    if args.command == "env" and args.env_command == "export":
        cfg = _config.load(args.env)
        if args.format == "powershell":
            for k, v in cfg.env_vars().items():
                print(f'$env:{k}="{v}"')
        else:
            for line in _config.export_lines(cfg):
                print(line)

    elif args.command == "apply":
        cfg = _config.load(args.env)
        layers = _apply.ALL_ORDER if args.layer == "all" else [args.layer]
        applied: list[str] = []
        for layer in layers:
            applied += _apply.apply_layer(layer, cfg, dry_run=args.dry_run)
        print(json.dumps({"env": cfg.environment, "dry_run": args.dry_run, "applied": applied}, indent=2))

    elif args.command == "deploy":
        from . import deploy as _deploy

        cfg = _config.load(args.env)
        fn = _deploy.deploy_apps if args.target == "apps" else _deploy.deploy_agent
        actions = fn(cfg, dry_run=args.dry_run)
        print(json.dumps({"env": cfg.environment, "target": args.target,
                          "dry_run": args.dry_run, "actions": actions}, indent=2))

    elif args.command == "seeds":
        from . import seeds as _seeds

        written = _seeds.generate(args.workbook)
        print(json.dumps({"written": [str(p) for p in written]}, indent=2))

    elif args.command == "verify":
        from . import verify as _verify

        cfg = _config.load(args.env)
        print(json.dumps(_verify.run_checks(cfg), indent=2, default=str))


if __name__ == "__main__":
    main()
