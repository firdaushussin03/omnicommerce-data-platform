"""Generate, ingest or verify a bounded supplier inventory exercise."""

import argparse
from datetime import date
import sys
from uuid import uuid4

from .inventory.generate import generate
from .inventory.landing import ingest, verify
from .records import CheckFailed
from .snapshot import RAW, ROOT, manifest_path


INBOX = ROOT / "data" / "generated" / "inventory"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-run-id", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("generate")
    gen.add_argument("--seed", type=int, default=42)
    gen.add_argument("--days", type=int, default=3)
    gen.add_argument("--start", type=date.fromisoformat, default=date(2026, 11, 28))
    load = commands.add_parser("ingest")
    load.add_argument("batch", choices=["initial", "late", "correction"])
    load.add_argument("--run-id", default="inv-" + uuid4().hex)
    commands.add_parser("verify")
    args = parser.parse_args(argv)
    base = args.base_run_id
    try:
        manifest_path(RAW, base)
        if args.command == "generate":
            path = generate(RAW, INBOX, base, seed=args.seed, start=args.start, days=args.days)
            print(f"PASS | Generated {2 * args.days + 1} supplier files in {path}")
        elif args.command == "ingest":
            print(f"Run ID: {args.run_id}")
            result = ingest(base, INBOX / base / args.batch, args.run_id)
            for entry in result["deliveries"]:
                print(entry["kind"], entry["name"], entry["source"])
            print(f"PASS | written={result['written']:,} | units={result['written_units']:,}")
            print("Manifest:", manifest_path(RAW, args.run_id))
        else:
            for field, value in verify(base).items():
                print(f"{field}: {value}")
            print("PASS | Inventory history")
        return 0
    except CheckFailed as exc:
        print(f"FAIL | {exc}", file=sys.stderr)
        return 1
    except FileExistsError:
        print("ERROR | Existing generated folder or run ID. Use the existing input or a new run ID.",
              file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR | {type(exc).__name__} | Check input, run stage and dependencies.",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
