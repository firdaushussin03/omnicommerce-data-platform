"""Reconcile accepted supplier files with their raw copies and normalized rows."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ingestion.run_inventory import main


if __name__ == "__main__":
    raise SystemExit(main([*sys.argv[1:], "verify"]))
