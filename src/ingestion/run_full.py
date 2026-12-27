"""Run from the repository root with PYTHONPATH=src."""

import argparse
import sys
from uuid import uuid4

from .records import CheckFailed
from .snapshot import RAW, manifest_path, run_full, verify_run


def main(argv=None, *, verify_only=False):
    parser = argparse.ArgumentParser(description=(
        "Verify an existing full snapshot offline." if verify_only
        else "Land all six development tables using the ingestion accounts."
    ))
    parser.add_argument("--run-id", required=verify_only, default=uuid4().hex)
    if not verify_only:
        parser.add_argument("--page-size", type=int, default=10_000)
    args = parser.parse_args(argv)
    try:
        path = manifest_path(RAW, args.run_id)
        print(f"Run ID: {args.run_id}\nManifest: {path}", flush=True)
        if verify_only:
            result = verify_run(args.run_id)
            for name, info in result["datasets"].items():
                print(f"PASS {name} | {info['raw_controls']}")
        else:
            result = run_full(args.run_id, args.page_size)
        print(f"PASS | {len(result['datasets'])} files | {result['total_rows']:,} rows")
        return 0
    except CheckFailed as exc:
        print(f"FAIL | {exc}", file=sys.stderr)
        return 1
    except FileExistsError:
        print("ERROR | Existing run or output. Verify the previous ID or use a fresh ID.",
              file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR | {type(exc).__name__} | Check arguments and manifest stage.",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
