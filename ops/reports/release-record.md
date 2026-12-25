# Release record (P10.5 / C04b)

**Status: synthetic integration evidence complete for C04b; NOT a production
release. Every human sign-off below is pending. No production validation has
been performed.**

## Identification

| Field | Value |
|---|---|
| Ticket | C04b (closes G7 / B10 / P10 evidence path) |
| Release candidate | Synthetic integration build, `ccm-003` |
| Implementation commit | `84914e4278a02eae743037a22ca7cd6570f3f7e9` (pushed base) |
| Release evidence commit | The commit that adds this file; identify with `git log -1 --format=%H -- ops/reports/release-record.md` |
| Measurement date | 2026-12-25 (UTC) |
| Scope manifest | [ops/scope.json](../scope.json) |

## Versions

| Component | Version / identifier |
|---|---|
| Schema marker | `ccm-003` (bootstrap `ccm-001` → `ccm-002` → `ccm-003`) |
| Schema/policy manifest | [ops/schema-manifest.json](../schema-manifest.json) — 9 tables, 12 policies, 9 functions, role `ccm_runtime` |
| API contract | OpenAPI `3.1.0`, `info.version` `0.1.0`; `services/api/contracts/openapi.json` sha256 `afdfe9a6c8187bd03f0cfdb2279bd33247716d35c4a73c6713a515ae1735d13a` |
| Browser generated contract | `apps/web/contracts.generated.mjs` sha256 `fae992590f0f2a8c0ffbbf1eae97d5705acf558cfe09fefc64e7be8c6b14ccb3` |
| Evaluation corpus/config | `2026-12-25.1`; `evals/service/reports/summary.json` sha256 `5887dd72e7b2097e87b2b417da09ae72345bf22be8e6e36dfbd56162ba98931e` |
| Python environment | CPython 3.12.13 local; lock `services/api/requirements-linux-py312.lock` (hashed, `pip check` in CI) |
| PostgreSQL | 16.16 (Homebrew) local, `localhost:5432/test_memory`, synthetic only |

## Authorised deployment scope

Authorised scope is **synthetic integration only**, as recorded in
[ops/scope.json](../scope.json):

* Allowed region: `synthetic-local` (no production cloud region assigned).
* Data region: local disposable PostgreSQL 16 cluster in UTC; synthetic
  fixtures only; no customer data.
* Network: no outbound calls; loopback only.
* Enabled feature flags: manual review (evidence capture, draft, submit,
  approve, search, history, impact), workspace UI.
* Disabled feature flags and paths: imports, exports, suggestions,
  governance HTTP routes (`/v1/governance/*`, `/v1/suggestions*`),
  connectors/network feeds and model inference. These are unregistered or
  reference-only; see the scope manifest.
* Deployment host allowlist: `localhost`, `127.0.0.1`; synthetic issuer
  `https://issuer.example`. No production identity provider.

## Test and evidence results

All commands were run on the disposable local cluster described above unless
noted; CI runs the equivalent unit, integration, hardening, benchmark smoke,
restore drill, evaluation and workspace steps.

| Check | Command | Result |
|---|---|---|
| Offline core tests | `python3.12 -m unittest discover -s tests` | 14 passed, 0 failed |
| Service unit + integration | `cd services/api && .venv/bin/python -m unittest discover` | 120 passed, 0 failed (includes PostgreSQL integration) |
| Synthetic service evaluation | `.venv/bin/python ../../evals/service/runner.py` | 110 total: 109 pass, 1 unsupported, 0 fail (corpus `2026-12-25.1`) |
| Workspace node tests | `cd apps/web && node --test` | 9 passed, 0 failed |
| Workspace browser smoke | `cd apps/web && node smoke.mjs` | Passed 1440, 360, 320 and portable viewports |
| Portable HTML drift | `cd apps/web && node portable.mjs && git diff --exit-code -- CodeCounsel-Memory.html` | No diff |
| Contract drift | `.venv/bin/python contracts/generate.py --check` | Current (0 drift) |
| Default benchmark smoke | `.venv/bin/python benchmark.py` | Completed; five tenants, 20 searches + 5 drafts |
| B10 benchmark smoke | `.venv/bin/python benchmark.py --b10 --smoke` | 10 tenants x 500 decisions, 20 readers + 5 writers, 5 s (CI step) |
| B10 full benchmark | `.venv/bin/python benchmark.py --b10 --seed 20261225 --duration 900 --cold-seconds 60 --output ../../ops/reports/b10-benchmark.json` | Completed; **failed targets and 503s recorded** (below) |
| Restore rehearsal | `.venv/bin/python ops_drill.py` | 0 missing, reconciled (clean and B10-scale runs below) |
| Hardening check | `python3.12 ops/hardening.py` | Schema manifest, pinned deps, secrets and evidence checks pass |

### B10 measured summary

Full report: [ops/reports/b10-benchmark.md](b10-benchmark.md) and
[b10-benchmark.json](b10-benchmark.json).

* Dataset: 10 synthetic tenants x 10 matters x 1,000 decisions = 100,000
  decisions, 104,000 versions, 1,000 five-version decisions, 40 restricted
  matters, allowlisted and retired sources; seed `20261225`; seeding 17.79 s.
* Workload: 20 concurrent readers + 5 writers for 900 s configured (912.08 s
  observed) on Apple M1 8-core, 8 GiB, PostgreSQL 16.16.
* Overall latency: search p50 520.41 ms / p95 3,822.35 ms / p99 4,334.76 ms;
  approve p50 7,191.76 ms / p95 14,025.39 ms; approval cycle p95 34,011.26 ms.
  Cold (first 60 s) search p95 2,633.77 ms; warm search p95 3,873.10 ms.
* Lock waits: 2,685 of 2,703 samples had waiters, max 23 concurrent waiters,
  max observed wait 4.149 s, ~9,758 wait-session seconds.
* Denied reads: 1,403 expected 404s (limited reader on restricted matters).
* Failures: 2,428 requests returned 503 (first 50 recorded samples all 503)
  from the 4 s lock timeout / 8 s statement timeout under tenant serialisation.
* Targets: first-page search p95 <500 ms and ordinary approval p95 <1 s are
  **missed**. Tenant locking dominates; a reviewed concurrency redesign is a
  separate open order and was not attempted in C04b.

### Restore rehearsal summary

Full report: [ops/reports/restore-rehearsal.md](restore-rehearsal.md).

* Clean-seed rehearsal: 0.248 s, 9 tables, 13 rows, 1 audit entry, 2 events
  added, archive 42,842 bytes, 0 missing, reconciled.
* B10-dataset rehearsal: 204.048 s, 9 tables, 1,174,518 rows (1,163,203 derived
  records, 528 snapshots), 8,479 audit entries, last recovered audit event
  `2026-12-25T16:52:52.123295+00:00`, 2 events added, archive 84,683,852 bytes,
  0 missing, reconciled. Same cluster/disk, not off-site.

## Failed and unsupported cases

* Synthetic service evaluation: no failing cases. One unsupported case:
  `opt-009-unsupported-inference` (external model-inference strategy; reported
  unsupported, not passed).
* B10 full benchmark: 2,428 unexpected 503 failures at full scale; no incorrect
  tenant result, writer state or missing first-page assertion was observed in
  successful responses. Target latencies missed as recorded above.
* No migration, restore or access-check failure was observed in the runs above.

## Known limitations

* Performance and recovery figures come from one local laptop (`Apple M1`,
  8 GiB) and a local disposable PostgreSQL cluster, not the future release
  image, managed PostgreSQL, staging or production. No failover test.
* Tenant serialisation (`pg_advisory_xact_lock`) plus per-write reinsertion of
  all derived records makes writes take seconds at 1,000 decisions/matter and
  causes 503 lock/statement timeouts under the B10 mix. Search p95 and approval
  p95 targets are unmet.
* Restore uses in-memory keys/checkpoints, a 600 s fictional window, a second
  database on the same cluster and shared roles; no off-site recovery,
  independent key custody, retention-locked audit destination, controlled purge
  or customer-agreed recovery objective exists.
* Identity is a synthetic test issuer (`https://issuer.example`); no
  production identity provider, real browser issuer journey, CSP deployment or
  cross-device session expiry. Manual screen-reader sign-off is outstanding.
* Governance export/hold and suggestion-validation paths remain reference
  modules; their HTTP routes are disabled/unimplemented. No live connectors or
  model inference provider; imports and exports are disabled.
* Holds and quotation review notes still live in matter snapshots (not
  normalised into derived records). No production data or corpus exists; no
  external legal review has been received.
* All performance, race and legal checks are on synthetic data; a successful
  demo is not commercial validation.

## Rollback

* Runbook: [ops/rollback.md](../rollback.md). Restore procedure:
  [ops/restore.md](../restore.md).
* Rollback owner: **unassigned — pending appointment of a named engineering
  owner**. No human has accepted rollback ownership.
* Summary: stop writers; roll back only to a reviewed binary compatible with
  `ccm-003` (the `ccm-002` binary fails readiness on `ccm-003`); for data
  issues restore the full encrypted archive into an isolated database with its
  matching binary, reconcile rows/audit/ACLs and re-run isolation checks; never
  downgrade schema in place; require a fresh release decision after remediation.

## Sign-offs (explicit; all pending)

| Role | Required for | Name | Status | Date |
|---|---|---|---|---|
| Engineering owner | Deployment scope, rollback ownership, benchmark acceptance | — | **pending** | — |
| Security reviewer | Least privilege, key custody, lock/regression review | — | **pending** | — |
| Privacy reviewer | Data region, retention, synthetic-only scope | — | **pending** | — |
| Legal reviewer | External legal assessment and accuracy claims | — | **pending** | — |
| Operator / release approver | Production enablement decision | — | **pending** | — |

No signature is implied by this record. P10.5 requires explicit sign-offs and
B10 requires named engineering, security, privacy and legal owners; those
appointments have not happened. Features stay disabled for any scope outside
synthetic integration.

## Remaining gate

Before any real data or production claim: obtain the sign-offs above; address
the B10 target misses and 503 behaviour through a reviewed concurrency redesign
that retains the race tests; re-run B10 on the release image with agreed
acceptance budgets; complete failover/off-site recovery and independent audit
key custody; appoint rollback and incident owners; complete the enterprise
identity browser rollout, CSP deployment, session expiry testing, manual
screen-reader sign-off and external legal review. A failed gate keeps the
affected feature disabled.
