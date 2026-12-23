"""Local walkthrough of the bundled fictional ledger."""
import argparse
import json
from pathlib import Path

from .core import Memory


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--as-of", required=True, help="ISO calendar date")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--search", default="")
    mode.add_argument("--impact", metavar="ID")
    args = parser.parse_args()
    ledger = Path(__file__).resolve().parents[1] / "examples" / "ledger.json"
    try:
        memory = Memory.from_json(ledger.read_text(encoding="utf-8"))
        scope = ("demo", "commercial", args.as_of)
        if args.impact is not None:
            rows = memory.impact(*scope, args.impact)
        else:
            rows = memory.search(*scope, args.search)
    except (ValueError, OSError):
        parser.error("Invalid request or invalid example ledger")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
