"""CLI for incremental ingestion of development orders and payments."""

import argparse
from datetime import UTC, datetime
import sys

from .checkpoints import TRACKED, initialize, latest, transaction
from .incremental import run_incremental, verify_history
from .records import CheckFailed
from .snapshot import RAW


def show(report):
    print(f"Baseline: {report['base_run_id']} | Committed run: {report['run_id']}")
    for table in TRACKED:
        info = report["datasets"][table]
        print(f"{table} | known={info['known_rows']:,} | cursor={tuple(info['after'])}")
        if report["mode"] == "incremental":
            print(f"  read={info['source_controls']['rows']:,} | new={info['new']:,} | "
                  f"updated={info['updated']:,} | unchanged={info['unchanged']:,} | "
                  f"written={info['compared']:,}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    init = commands.add_parser("init", help="Initialize once from a verified full snapshot")
    init.add_argument("--base-run-id", required=True)
    commands.add_parser("status", help="Show the last committed cursors")
    commands.add_parser("verify", help="Verify baseline and committed files offline")
    run = commands.add_parser("run", help="Extract new or changed orders and payments")
    run.add_argument("--run-id", default=datetime.now(UTC).strftime("inc-%Y%m%d-%H%M%S-%f"))
    run.add_argument("--page-size", type=int, default=10_000)
    run.add_argument("--lookback-hours", type=int, default=24)
    args = parser.parse_args(argv)
    try:
        if args.action == "init":
            result = initialize(RAW, args.base_run_id)
        elif args.action == "status":
            with transaction(RAW) as db:
                result = latest(db)
        elif args.action == "verify":
            result = verify_history(RAW)
        else:
            print(f"Requested run: {args.run_id}", flush=True)
            result = run_incremental(args.run_id, args.page_size, args.lookback_hours)
        show(result)
        print(f"PASS | {args.action}")
        return 0
    except CheckFailed as exc:
        print(f"FAIL | {exc}", file=sys.stderr)
        return 1
    except FileExistsError:
        print("ERROR | Existing run ID or directory. Check status.", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR | {type(exc).__name__} | Check status and the run manifest. "
              "Use verify before retrying.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
