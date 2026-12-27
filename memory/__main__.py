"""Local walkthrough of the bundled fictional ledger."""
import argparse
import json
from pathlib import Path

from . import __version__
from .core import Memory


def main():
    parser = argparse.ArgumentParser(prog="memory", description=__doc__, allow_abbrev=False)
    parser.add_argument("--as-of", required=True, help="ISO calendar date")
    parser.add_argument("--tenant", default="demo", help="Simulated tenant label")
    parser.add_argument("--group", default="commercial", help="Simulated access group")
    parser.add_argument("--version", action="version",
                        version="%(prog)s " + __version__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--search", default="")
    mode.add_argument("--impact", metavar="ID")
    mode.add_argument("--queue", action="store_true",
                      help="List decisions requiring review on that date")
    mode.add_argument("--trace", metavar="ID",
                      help="Explain the status of a decision and its non-current dependencies")
    args = parser.parse_args()
    ledger = Path(__file__).resolve().parents[1] / "examples" / "ledger.json"
    try:
        memory = Memory.from_json(ledger.read_text(encoding="utf-8"))
        scope = (args.tenant, args.group, args.as_of)
        if args.impact is not None:
            rows = memory.impact(*scope, args.impact)
        elif args.queue:
            rows = memory.queue(*scope)
        elif args.trace is not None:
            rows = memory.trace(*scope, args.trace)
        else:
            rows = memory.search(*scope, args.search)
    except (ValueError, OSError):
        parser.error("Invalid request or invalid example ledger")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
