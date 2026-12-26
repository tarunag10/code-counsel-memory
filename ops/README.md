# Operations release pack (B10 / P10)

Synthetic integration evidence only. No credentials, customer data, cloud
region or live service is configured here. Everything in this directory is a
maintainer artefact for the disposable PostgreSQL 16 build described in
[services/api/README.md](../services/api/README.md).

## Contents

| File | Purpose |
|---|---|
| [scope.json](scope.json) | Deployment scope manifest: synthetic-only flag, allowed region, feature flags and disabled paths. |
| [schema-manifest.json](schema-manifest.json) | Reviewed tables, forced-RLS policies, functions, role and schema markers for `ccm-004`. |
| [hardening.py](hardening.py) | Offline hardening check: schema/policy manifest, pinned dependencies, obvious secrets and required evidence. |
| [rollback.md](rollback.md) | Rollback runbook for the synthetic release candidate. |
| [restore.md](restore.md) | Restore rehearsal runbook and reconciliation checklist. |
| [reports/b10-benchmark.md](reports/b10-benchmark.md) | Measured B10 scale benchmark (10 tenants x 10,000 decisions, 20 readers + 5 writers, 15 minutes). |
| [reports/b10-benchmark.json](reports/b10-benchmark.json) | Machine-readable benchmark measurements, hardware, seed and lock waits. |
| [reports/restore-rehearsal.md](reports/restore-rehearsal.md) | Observed restore drill time, row counts and reconciliation. |
| [reports/release-record.md](reports/release-record.md) | Release record (P10.5) with scope, versions, evidence, limitations and pending sign-offs. |

## Scope and disabled paths

The deployment scope is the synthetic integration build only: local or CI
PostgreSQL 16 on `localhost`/`127.0.0.1`, synthetic fixtures, no outbound
network. Imports, exports, suggestions, governance HTTP routes, connectors and
model inference remain disabled (see `feature_flags` and `disabled_paths` in
[scope.json](scope.json)). The governance and suggestion modules are reference
implementations plus marked `reference_only` contract examples; no HTTP route
is registered. The manual review journey (evidence, draft, submit, approve,
search, history, impact, hold register) is the enabled journey.

## Credentials

No credentials are committed. Supply the disposable runtime password from the
test environment after bootstrap; never reuse production values. For the CI
database the lock file and workflow use synthetic values.

## Reproduction (local PostgreSQL 16 on macOS or Linux)

From the repository root, with a disposable `test_memory` database:

```sh
cd services/api
export ADMIN_URL=postgresql://postgres@localhost:5432/test_memory
export DATABASE_URL=postgresql://ccm_runtime@localhost:5432/test_memory
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-linux-py312.lock
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f schema.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/002_sources.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/003_derived.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/004_derived_append.sql
# Set the disposable runtime password on the temporary cluster, then:
.venv/bin/python -m unittest discover -v
.venv/bin/python benchmark.py --b10 --smoke
.venv/bin/python benchmark.py --b10 --output ../../ops/reports/b10-benchmark.json
.venv/bin/python ops_drill.py
.venv/bin/python ../../evals/service/runner.py
.venv/bin/python contracts/generate.py --check
python3.12 ../../ops/hardening.py
```

The default `benchmark.py` invocation is the short CI smoke (five tenants,
four batches). `--b10 --smoke` seeds 10 tenants x 500 decisions and runs the
20 reader + 5 writer mix for 5 seconds; `--b10` alone uses the full B10 dataset
and 15-minute duration. The benchmark requires a fresh disposable cluster or a
new `--seed`, because tenant identifiers are derived from the seed.

The full local run recorded in [reports/b10-benchmark.md](reports/b10-benchmark.md)
used PostgreSQL 16.16 (Homebrew) on the hardware recorded in the JSON report.

## Evidence status and limitations

Measured: unit and integration tests, workspace node tests and smoke, synthetic
evaluation corpus (`2026-12-25.1`: 109 pass, 1 unsupported, 0 fail), full B10
benchmark, restore rehearsal, contract drift and hardening check.

Pending (not claimed): human engineering, security, privacy and legal sign-offs
in [reports/release-record.md](reports/release-record.md); failover, offsite
recovery and security assessment; explicit acceptance budgets and operator
appointment; external legal review; production identity rollout and manual
screen-reader testing. The benchmark was run on one local laptop, not the
future release image. See [reports/b10-benchmark.md](reports/b10-benchmark.md)
for measured latencies against the B10 targets rather than projected values.
