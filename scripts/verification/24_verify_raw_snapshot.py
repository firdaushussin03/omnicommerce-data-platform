"""Verify a specific full run locally without opening a database connection."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ingestion.run_full import main


if __name__ == "__main__":
    raise SystemExit(main(verify_only=True))
