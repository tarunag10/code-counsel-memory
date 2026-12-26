#!/usr/bin/env python3
"""Release hardening check for the synthetic CodeCounsel Memory service.

Static, offline and credential-free. Verifies the pinned schema/policy manifest
against schema.sql and migrations, pinned dependencies, obvious secrets and the
required release evidence files. Run from anywhere: python3 ops/hardening.py
"""
from pathlib import Path
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "services" / "api"
OPS = ROOT / "ops"
REPORT = OPS / "reports"

REQUIRED_FILES = (
    "ops/README.md",
    "ops/rollback.md",
    "ops/restore.md",
    "ops/scope.json",
    "ops/schema-manifest.json",
    "ops/hardening.py",
    "ops/reports/b10-benchmark.md",
    "ops/reports/b10-benchmark.json",
    "ops/reports/restore-rehearsal.md",
    "ops/reports/release-record.md",
    "evals/service/reports/summary.json",
    "services/api/contracts/openapi.json",
)

SECRET_DSN = re.compile(r"postgresql://[^/\s:@]+:([^@\s/]+)@")
ALLOWED_SYNTHETIC = {"***", "...", "ci_disposable", "ci_runtime"}


def tracked():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True,
                         text=True, encoding="utf-8")
    if out.returncode == 0:
        return out.stdout.splitlines()
    return [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
            if p.is_file() and not any(part in {".git", ".venv", "node_modules"}
                                       for part in p.parts)]


def schema_manifest():
    manifest = json.loads((OPS / "schema-manifest.json").read_text(encoding="utf-8"))
    sources = [API / "schema.sql", API / "migrations" / "002_sources.sql",
               API / "migrations" / "003_derived.sql",
               API / "migrations" / "004_derived_append.sql"]
    text = "\n".join(path.read_text(encoding="utf-8") for path in sources)

    tables = sorted(set(re.findall(r"CREATE TABLE ccm\.(\w+)", text, re.I)))
    policies = sorted(set(re.findall(r"CREATE POLICY (\w+) ON ccm\.(\w+)", text, re.I)))
    functions = sorted(set(re.findall(r"CREATE FUNCTION ccm\.(\w+)", text, re.I)))
    markers = re.findall(r"COMMENT ON SCHEMA ccm IS '([^']+)'", text, re.I)
    problems = []
    if manifest["tables"] != tables:
        problems.append(f"tables differ: manifest={manifest['tables']} schema={tables}")
    expected_policies = sorted((name, table) for table in manifest["policies"]
                               for name in manifest["policies"][table])
    if expected_policies != policies:
        problems.append(f"policies differ: manifest={expected_policies} schema={policies}")
    if manifest["functions"] != functions:
        problems.append(f"functions differ: manifest={manifest['functions']} schema={functions}")
    if markers != manifest["markers"]:
        problems.append(f"schema markers differ: manifest={manifest['markers']} schema={markers}")
    if markers[-1] != manifest["schema_version"]:
        problems.append("final schema marker is not the manifest schema_version")
    check = (API / "storage.py").read_text(encoding="utf-8")
    if "count(*)=9" not in check or manifest["schema_version"] not in check:
        problems.append("storage readiness check does not pin 9 tables and schema marker")
    for table in manifest["tables"]:
        if table not in check:
            problems.append(f"storage readiness check missing table {table}")
    if manifest["role"] not in (API / "schema.sql").read_text(encoding="utf-8"):
        problems.append("runtime role missing from bootstrap schema")
    return problems


def pinned_dependencies():
    problems = []
    req = API / "requirements.txt"
    lock = API / "requirements-linux-py312.lock"
    direct = {}
    for line in req.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.\-]+(?:\[[A-Za-z0-9_,\-]+\])?)==(\S+)", line)
        if not match:
            problems.append(f"unpinned requirement: {line}")
            continue
        name = re.sub(r"\[.*\]", "", match.group(1)).lower().replace("_", "-")
        direct[name] = match.group(2)
    locked = {}
    for line in lock.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.\-]+)==(\S+)((?:\s+--hash=sha256:[0-9a-f]{64})+)", line)
        if not match:
            problems.append(f"unpinned or unhashed lock line: {line}")
            continue
        name = match.group(1).lower().replace("_", "-")
        if name in locked:
            problems.append(f"duplicate lock entry: {name}")
        locked[name] = match.group(2)
    if not direct or not locked:
        problems.append("empty dependency pin")
    for name, version in direct.items():
        if locked.get(name) != version:
            problems.append(f"lock mismatch for {name}: requirement={version} lock={locked.get(name)}")
    return problems


def secrets():
    problems = []
    patterns = [
        ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
        ("aws key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
        ("github token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
        ("slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
        ("bearer jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
        ("api key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ]
    for name in tracked():
        path = ROOT / name
        if path.suffix.lower() in {".html", ".png", ".ico"} or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for label, pattern in patterns:
            match = pattern.search(text)
            if match:
                problems.append(f"{label} in {name}: {match.group(0)[:24]}")
        for match in SECRET_DSN.finditer(text):
            password = match.group(1)
            if password not in ALLOWED_SYNTHETIC and not password.startswith("$"):
                problems.append(f"literal DSN credential in {name}: {password[:16]}")
    return problems


def evidence():
    problems = []
    for name in REQUIRED_FILES:
        path = ROOT / name
        if not path.is_file() or path.stat().st_size == 0:
            problems.append(f"missing or empty required file: {name}")
    if problems:
        return problems
    try:
        benchmark = json.loads((REPORT / "b10-benchmark.json").read_text(encoding="utf-8"))
    except ValueError as exc:
        return [f"invalid b10-benchmark.json: {exc}"]
    if benchmark.get("mode") != "b10" or "runs" not in benchmark or "lock_waits" not in benchmark:
        problems.append("b10-benchmark.json lacks required measured fields")
    dataset = benchmark.get("dataset", {})
    if dataset.get("tenants", 0) < 10 or dataset.get("decisions_total", 0) < 100000:
        problems.append("full B10 dataset must record 10 tenants and 100000 decisions")
    if benchmark.get("workload", {}).get("duration_seconds", 0) < 900:
        problems.append("full B10 run duration below 15 minutes")
    for run in ("cold", "warm", "overall"):
        if run not in benchmark.get("runs", {}):
            problems.append(f"b10-benchmark.json missing {run} run")
    for bucket in ("p50", "p95", "p99"):
        if benchmark["runs"].get("overall", {}).get("latency_ms", {}).get("search", {}).get(bucket) is None:
            problems.append(f"b10 search {bucket} missing")
    summary = json.loads((ROOT / "evals/service/reports/summary.json").read_text(encoding="utf-8"))
    counts = summary["counts"]
    if (counts["total"], counts["pass"], counts["unsupported"], counts["fail"]) != (110, 109, 1, 0):
        problems.append(f"unexpected evaluation report counts: {counts}")
    openapi = json.loads((API / "contracts" / "openapi.json").read_text(encoding="utf-8"))
    if openapi.get("openapi") != "3.1.0" or openapi.get("info", {}).get("version") != "0.1.0":
        problems.append("unexpected OpenAPI contract version")
    scope = json.loads((OPS / "scope.json").read_text(encoding="utf-8"))
    if scope.get("synthetic_only") is not True:
        problems.append("scope.json must declare synthetic_only true")
    if not scope.get("allowed_region") or not scope.get("data_region"):
        problems.append("scope.json missing region")
    if not isinstance(scope.get("feature_flags"), dict) or not scope["feature_flags"]:
        problems.append("scope.json missing feature flags")
    if not isinstance(scope.get("disabled_paths"), list) or not scope["disabled_paths"]:
        problems.append("scope.json missing disabled paths")
    record = (REPORT / "release-record.md").read_text(encoding="utf-8")
    for needle in ("ccm-004", "C04b", "pending", summary["config_version"]):
        if needle not in record:
            problems.append(f"release record missing {needle}")
    rehearsal = (REPORT / "restore-rehearsal.md").read_text(encoding="utf-8")
    for needle in ("restore:", '"missing": 0', "reconcil", "elapsed"):
        if needle.lower() not in rehearsal.lower():
            problems.append(f"restore rehearsal report missing {needle}")
    return problems


def main():
    results = {}
    for name, check in (("schema_manifest", schema_manifest),
                        ("pinned_dependencies", pinned_dependencies),
                        ("secrets", secrets), ("evidence", evidence)):
        problems = check()
        results[name] = dict(ok=not problems, problems=problems)
    ok = all(item["ok"] for item in results.values())
    print(json.dumps(dict(hardening=results, ok=ok), indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
