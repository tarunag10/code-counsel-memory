"""Compare two independently submitted reviews and a candidate. No model calls."""
import argparse
import json
from pathlib import Path

from protocol import unique


def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"), object_pairs_hook=unique)


def packets():
    return load(Path(__file__).resolve().parents[2] / "evals/review/packets.json")


def checked(row):
    if not isinstance(row,dict) or set(row) != {"answer","references","reason"}:
        raise ValueError("Invalid fields")
    if row["answer"] not in ("supported","outside","refer"):
        raise ValueError("Invalid classification")
    refs = row["references"]
    if (not isinstance(refs,list) or not refs or not all(isinstance(x,str) for x in refs)
            or len(set(refs)) != len(refs) or not isinstance(row["reason"],str)
            or not row["reason"].strip()):
        raise ValueError("Each response needs a reason and distinct source references")
    return row["answer"], set(refs)


def reconcile(cases, left_id, left, right_id, right, candidate):
    ids = [p["id"] for p in cases]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Empty or duplicate packet")
    if (not left_id.strip() or not right_id.strip()
            or left_id.strip().casefold() == right_id.strip().casefold()):
        raise ValueError("Distinct reviewers required")
    if any(not isinstance(rows,dict) or set(rows) != set(ids) for rows in (left,right,candidate)):
        raise ValueError("Incomplete packet")
    unresolved, unsupported, false_reliance = [], [], []
    exact = 0
    for packet in cases:
        key = packet["id"]
        a, b, c = (checked(rows[key]) for rows in (left,right,candidate))
        allowed = set(packet["sources"])
        if not (a[1] | b[1]) <= allowed:
            raise ValueError("Invalid reviewer citation")
        if not c[1] <= allowed:
            unsupported.append(key)
        if a != b:
            unresolved.append(key)
            continue
        if c[0] == "supported" and a[0] != "supported":
            false_reliance.append(key)
        exact += a == c
    return dict(scored=len(ids)-len(unresolved), exact=exact, unresolved=unresolved,
                unsupported=unsupported, false_reliance=false_reliance,
                eligible=exact == len(ids) and not unresolved and not unsupported)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("left_id","left","right_id","right","candidate"):
        parser.add_argument(arg)
    args = parser.parse_args()
    result = reconcile(packets(), args.left_id, load(args.left), args.right_id,
                       load(args.right), load(args.candidate))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["eligible"] else 1)
