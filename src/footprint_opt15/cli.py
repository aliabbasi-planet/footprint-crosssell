"""Command line for Option 1.5.

  python -m footprint_opt15 gen-jobs [--merchants Starbucks Accor] [--insert]
  python -m footprint_opt15 discover [--connection NAME] [--limit N] [--keep-jobs]
  python -m footprint_opt15 gen-n8n
  python -m footprint_opt15 enrich [--merchants ...] [--enterprise-only] [--limit N]
  python -m footprint_opt15 enrich-extract --run-id RUN [--contacts] [--limit N]

gen-jobs builds the enterprise-seeded job list (prints INSERT SQL, or --insert runs it).
discover runs the local Places pipeline (mirrors n8n) and MERGEs candidates into OPT15.
Requires GOOGLE_PLACES_API_KEY in the environment for discover.

enrich is lead-gen step 1: per-seed grounded retrieval (Gemini + Google Search) landed as
RAW. enrich-extract is step 2: structure RAW into typed firmographics/contacts with
field-level provenance (uncited values WITHHELD; PII only from a verified provider). Both
require GEMINI_API_KEY; --contacts additionally needs APOLLO_API_KEY. All output is
CANDIDATE / NON-SIZING (feeds mid-market, never footprint sizing).
"""
from __future__ import annotations

import argparse
import datetime as _dt


def _run_id() -> str:
    return "run-" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def cmd_gen_jobs(args) -> int:
    from .discovery import seeds
    from .io import snowflake_io

    region_codes = seeds.load_region_codes()
    option_a_evidence = seeds.load_option_a_evidence()
    brand_hq = seeds.load_brand_hq()

    conn = snowflake_io.get_connection(args.connection)
    try:
        population = snowflake_io.read_population(conn, enterprise_only=args.enterprise_only)
        if args.merchants:
            wanted = [m.lower() for m in args.merchants]
            population = [p for p in population
                          if any(w in (p.get("brand") or "").lower() for w in wanted)]
        jobs, backlog = seeds.build_jobs(
            population,
            option_a_evidence=option_a_evidence,
            brand_hq=brand_hq,
            region_codes=region_codes,
            enterprise_only=args.enterprise_only,
        )
        if not jobs:
            print(f"No jobs built from {len(population)} population brand(s). "
                  f"{len(backlog)} brand(s) in backlog (no Option A country, no HQ seed).")
            return 1
        evidenced = sum(1 for j in jobs if j["country_basis"] == "OPTION_A_EVIDENCED")
        hq = sum(1 for j in jobs if j["country_basis"] == "HQ_FALLBACK_UNVERIFIED")
        sql = seeds.jobs_merge_sql(jobs)
        if args.insert:
            with conn.cursor() as cur:
                cur.execute(sql)
            print(f"MERGEd {len(jobs)} job(s) into OPT15.{seeds.config.JOBS_TABLE} "
                  f"({evidenced} Option-A-evidenced, {hq} HQ-fallback). "
                  f"{len(backlog)} brand(s) in backlog.")
        else:
            print(f"-- {len(jobs)} job(s): {evidenced} Option-A-evidenced, {hq} HQ-fallback; "
                  f"{len(backlog)} brand(s) in backlog (no country evidence)\n{sql}")
    finally:
        conn.close()
    return 0


def cmd_discover(args) -> int:
    from .discovery.places_client import PlacesClient
    from .discovery.run_discovery import discover_all
    from .io import snowflake_io
    from .validation.checks import is_countable

    run_id = _run_id()
    conn = snowflake_io.get_connection(args.connection)
    try:
        jobs = snowflake_io.read_approved_jobs(conn)
        if args.limit:
            jobs = jobs[: args.limit]
        if not jobs:
            print("No APPROVED jobs in FOOTPRINT_DISCOVERY_JOBS.")
            return 1
        rows = discover_all(PlacesClient(), jobs)
        merged = snowflake_io.merge_landing(conn, rows, run_id)
        if not args.keep_jobs:
            snowflake_io.mark_jobs_done(conn, run_id)
    finally:
        conn.close()
    countable = sum(1 for r in rows if is_countable(r))
    print(
        f"run_id={run_id}: {len(jobs)} job(s) -> {len(rows)} place(s) landed "
        f"({merged} merged), {countable} countable candidate(s). All NON-sizing."
    )
    return 0


def cmd_gen_n8n(args) -> int:
    from pathlib import Path

    workflow = Path(__file__).with_name("n8n") / "fp_places_discovery.json"
    print(workflow)
    return 0


def cmd_enrich(args) -> int:
    """Step 1: grounded-retrieve firmographics per seed brand; land RAW + log run."""
    from .enrichment.gemini_client import GeminiClient
    from .enrichment.run_enrichment import enrich_all
    from .io import snowflake_io

    run_id = _run_id()
    gemini = GeminiClient(model=args.model)
    conn = snowflake_io.get_connection(args.connection)
    try:
        seeds = snowflake_io.read_population(conn, enterprise_only=args.enterprise_only)
        if args.merchants:
            wanted = [m.lower() for m in args.merchants]
            seeds = [s for s in seeds
                     if any(w in (s.get("brand") or "").lower() for w in wanted)]
        if args.limit:
            seeds = seeds[: args.limit]
        if not seeds:
            print("No brands to enrich from ENTERPRISE_POPULATION.")
            return 1
        snowflake_io.start_enrichment_run(
            conn, run_id, model=gemini.model, grounding_enabled=True,
            apollo_enabled=False, brands_requested=len(seeds),
        )
        rows, stats = enrich_all(gemini, seeds)
        merged = snowflake_io.merge_enrichment_raw(conn, rows, run_id)
        snowflake_io.update_enrichment_run(
            conn, run_id, brands_processed=stats["brands_processed"],
            api_calls=stats["api_calls"], est_cost_usd=stats["est_cost_usd"],
            status="RETRIEVED",
        )
    finally:
        conn.close()
    print(
        f"run_id={run_id}: grounded-retrieved {stats['brands_processed']} brand(s) "
        f"({merged} landed). Next: enrich-extract --run-id {run_id}. All NON-sizing."
    )
    return 0


def cmd_enrich_extract(args) -> int:
    """Step 2: structure landed RAW into typed LEAD_ENRICHMENT (+ optional contacts)."""
    from .enrichment import apollo_client
    from .enrichment.gemini_client import GeminiClient
    from .enrichment.run_enrichment import structure_all
    from .io import snowflake_io

    run_id = args.run_id
    gemini = GeminiClient(model=args.model)
    apollo = None
    if args.contacts:
        if apollo_client.available():
            apollo = apollo_client.ApolloClient()
        else:
            print("--contacts requested but no Apollo key set; contacts stay WITHHELD.")
    conn = snowflake_io.get_connection(args.connection)
    try:
        raw = snowflake_io.read_enrichment_raw(conn, run_id=run_id)
        if args.limit:
            raw = raw[: args.limit]
        if not raw:
            print(f"No landed enrichment rows for run_id={run_id}.")
            return 1
        rows, stats = structure_all(gemini, raw, apollo=apollo)
        merged = snowflake_io.merge_enrichment(conn, rows, run_id)
        snowflake_io.update_enrichment_run(
            conn, run_id,
            fields_grounded_total=stats["fields_grounded_total"],
            fields_withheld_total=stats["fields_withheld_total"],
            contacts_admitted=stats["contacts_admitted"],
            apollo_enabled=bool(apollo), status="COMPLETE",
        )
    finally:
        conn.close()
    print(
        f"run_id={run_id}: structured {stats['brands_processed']} brand(s) "
        f"({merged} upserted); {stats['fields_grounded_total']} grounded field(s), "
        f"{stats['contacts_admitted']} with verified contact(s). All NON-sizing."
    )
    return 0


def cmd_lookalike(args) -> int:
    """Score net-new brands' similarity to the known ICP (Cortex AI_SIMILARITY)."""
    from .enrichment.lookalike import DEFAULT_MODEL, run_lookalike
    from .io import snowflake_io

    run_id = _run_id()
    conn = snowflake_io.get_connection(args.connection)
    try:
        scored = run_lookalike(conn, run_id, model=args.model or DEFAULT_MODEL)
    finally:
        conn.close()
    print(
        f"run_id={run_id}: scored {scored} net-new brand(s) for ICP lookalike. "
        f"All NON-sizing (net-new prioritization signal only)."
    )
    return 0


def cmd_ai_mode(args) -> int:
    """Merchant-seeded Google AI Mode discovery (SerpApi google_ai_mode): ask per
    merchant x country, land RAW answers + citation-gated SIGNALs. All NON-sizing."""
    from . import config
    from .aimode.run_ai_mode import discover_all
    from .aimode.serpapi_client import SerpApiAiModeClient
    from .io import snowflake_io

    run_id = _run_id()
    client = SerpApiAiModeClient()
    kinds = args.question_kinds or config.AI_MODE_QUESTION_KINDS
    conn = snowflake_io.get_connection(args.connection)
    try:
        jobs = snowflake_io.read_discovery_jobs_full(conn, enterprise_only=args.enterprise_only)
        if args.merchants:
            wanted = [m.lower() for m in args.merchants]
            jobs = [j for j in jobs
                    if any(w in (j.get("merchant") or "").lower() for w in wanted)]
        if args.limit:
            jobs = jobs[: args.limit]
        if not jobs:
            print("No APPROVED jobs in FOOTPRINT_DISCOVERY_JOBS for that filter.")
            return 1
        snowflake_io.start_ai_mode_run(conn, run_id, engine=client.engine, jobs_requested=len(jobs))
        raw_rows, signal_rows, stats = discover_all(client, jobs, kinds=kinds)
        n_raw = snowflake_io.merge_ai_mode_raw(conn, raw_rows, run_id)
        n_sig = snowflake_io.merge_ai_mode_signal(conn, signal_rows, run_id)
        snowflake_io.update_ai_mode_run(
            conn, run_id, jobs_processed=stats["jobs_processed"],
            questions_asked=stats["questions_asked"], signals_grounded=stats["signals_grounded"],
            signals_withheld=stats["signals_withheld"], api_calls=stats["api_calls"],
            est_cost_usd=stats["est_cost_usd"], status="COMPLETE",
        )
    finally:
        conn.close()
    print(
        f"run_id={run_id}: asked {stats['questions_asked']} AI Mode question(s) over "
        f"{stats['jobs_processed']} job(s) -> {n_raw} answer(s) landed, {n_sig} cited "
        f"signal(s) ({stats['signals_withheld']} uncited WITHHELD). All NON-sizing."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="footprint_opt15", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    gen = sub.add_parser("gen-jobs", help="Build the enterprise-population discovery job list")
    gen.add_argument("--merchants", nargs="*", help="Filter to these brands (substring match)")
    gen.add_argument("--enterprise-only", action="store_true",
                     help="Only brands flagged Enterprise=Y in the population")
    gen.add_argument("--insert", action="store_true", help="Execute the MERGE (else print SQL)")
    gen.add_argument("--connection", help="Snowflake connection name")
    gen.set_defaults(func=cmd_gen_jobs)

    disc = sub.add_parser("discover", help="Run the local Places pipeline and MERGE candidates")
    disc.add_argument("--connection", help="Snowflake connection name")
    disc.add_argument("--limit", type=int, help="Only process the first N jobs")
    disc.add_argument("--keep-jobs", action="store_true", help="Do not mark jobs DONE")
    disc.set_defaults(func=cmd_discover)

    n8n = sub.add_parser("gen-n8n", help="Print the path to the importable n8n workflow JSON")
    n8n.set_defaults(func=cmd_gen_n8n)

    enr = sub.add_parser("enrich",
                         help="Lead-gen step 1: grounded-retrieve firmographics per seed, land RAW")
    enr.add_argument("--connection", help="Snowflake connection name")
    enr.add_argument("--limit", type=int, help="Only enrich the first N brands")
    enr.add_argument("--merchants", nargs="*", help="Filter to these brands (substring match)")
    enr.add_argument("--enterprise-only", action="store_true",
                     help="Only brands flagged Enterprise=Y in the population")
    enr.add_argument("--model", help="Override the Gemini model")
    enr.set_defaults(func=cmd_enrich)

    exr = sub.add_parser("enrich-extract",
                         help="Lead-gen step 2: structure landed RAW into typed LEAD_ENRICHMENT")
    exr.add_argument("--run-id", required=True, help="enrichment_run_id from a prior enrich run")
    exr.add_argument("--connection", help="Snowflake connection name")
    exr.add_argument("--limit", type=int, help="Only structure the first N landed rows")
    exr.add_argument("--contacts", action="store_true",
                     help="Also fetch verified contacts (needs APOLLO_API_KEY)")
    exr.add_argument("--model", help="Override the Gemini model")
    exr.set_defaults(func=cmd_enrich_extract)

    lka = sub.add_parser("lookalike",
                         help="Score net-new brands vs known ICP (Cortex AI_SIMILARITY)")
    lka.add_argument("--connection", help="Snowflake connection name")
    lka.add_argument("--model", help="Override the similarity model label")
    lka.set_defaults(func=cmd_lookalike)

    aim = sub.add_parser("ai-mode",
                         help="Merchant-seeded Google AI Mode discovery (SerpApi google_ai_mode)")
    aim.add_argument("--connection", help="Snowflake connection name")
    aim.add_argument("--limit", type=int, help="Only process the first N jobs")
    aim.add_argument("--merchants", nargs="*", help="Filter to these merchants (substring match)")
    aim.add_argument("--enterprise-only", action="store_true",
                     help="Only jobs flagged enterprise (uncovered-footprint focus)")
    aim.add_argument("--question-kinds", nargs="*",
                     help="Subset of FOOTPRINT_COUNT COMMERCIAL (default both)")
    aim.set_defaults(func=cmd_ai_mode)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
