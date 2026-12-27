# B10 scale benchmark report (C04b, ccm-004)

Measured 2026-12-26 (UTC) on a disposable local PostgreSQL 16 cluster. Synthetic
data only; no customer input, network clients or production settings.

* Command (from `services/api`, disposable `test_memory` with `ccm-004` applied):
  `.venv/bin/python benchmark.py --b10 --seed 20261225 --duration 900 --cold-seconds 60 --output ../../ops/reports/b10-benchmark.json`
* Raw measurements: [b10-benchmark.json](b10-benchmark.json).
* CI runs the short smoke `benchmark.py --b10 --smoke` (10 tenants x 500
  decisions, 5 s). The default `benchmark.py` invocation remains the five-tenant
  smoke.
* This is a single-laptop run, not a release-image run. Targets below are the
  B10 engineering goals; no projection is substituted for a measurement.
* This run follows the C04b measurements of 2026-12-25 on `ccm-003`. Migration
  004, the storage/domain changes and the GC tuning recorded below were added to
  meet the same targets on the same hardware and dataset.

## Hardware and environment

| Item | Value |
|---|---|
| CPU | Apple M1, 8 cores (arm64) |
| Memory | 8 GiB |
| OS | Darwin 25.6.0 (macOS 26.6) |
| Python | 3.12.13 |
| PostgreSQL | 16.16 (Homebrew), aarch64-apple-darwin |
| Server settings | `shared_buffers=16384` (128 MB), `work_mem=4096` (4 MB), `max_connections=100`, `fsync=on`, `synchronous_commit=on` |
| Schema | `ccm-004` |
| Client | 20 reader threads + 5 writer threads; each request opens its own connection through `storage.run` (no pool), loopback `localhost:5432` |

## Dataset

Seed `20261225`. Tenant UUIDs are derived deterministically from the seed; the
ten tenant identifiers are in the JSON report.

| Property | Value |
|---|---:|
| Synthetic tenants | 10 |
| Matters per tenant | 10 |
| Decisions per matter | 1,000 (service cap) |
| Decisions total | 100,000 |
| Versions total | 104,000 |
| Decisions with five approved versions (sampled 1% per matter) | 1,000 |
| Matters per tenant restricted | 4 (restricted clearance required) |
| Members per tenant | 6 (author editor, reviewer, custodian, reader, limited reader without restricted clearance, outsider with no grant) |
| Sources per matter | 12 (3 reader-allowlisted excluding the limited reader; 1 retired after approvals to represent a revoked source) |
| Evidence payload rows per matter | 12 |
| Writer-eligible decisions | 2,000 (20 per matter, citing only available matter-visible sources) |
| Seeding elapsed | 17.57 s (build 17.49 s) |

Seeding constructs each matter with `domain.Matter` validation in memory and
persists one snapshot revision plus detached `derived_records` and
`source_payloads` rows through the same helpers `storage` uses; seeding every
decision through `storage.run` was too slow for 100,000 decisions. All measured
reader and writer traffic uses the real `storage.run`/`domain.execute` path with
forced RLS. Runtime assertions verify tenant-scoped current results, first-page
slicing, writer state transitions and expected 404 denials.

Permissions exercised: matter-wide readers, restricted matters (limited reader
denied), allowlisted sources hidden from the limited reader, retired sources
whose citing decisions require review, and five-version decisions.

## Workload

* 20 readers: `search` with query `supplier liability ceiling`, literal
  retrieval, first page of 25 current results across all 10 tenants and 10
  matters. Every fifth reader request uses the limited reader against a
  restricted matter and expects a 404 denial.
* 5 writers: disjoint matter ownership; each cycle revises an approved decision
  on a 1,000-decision matter (new version), submits it and approves it as an
  independent reviewer (modelled "ordinary approval", excluding bulk impact).
* Configured duration: 900 s. Observed elapsed: 900.77 s (in-flight requests
  finish after the deadline). Cold bucket: first 60 s; warm bucket: remaining
  840.77 s. Percentiles are nearest-rank over successful requests.

## Measured latency (ms)

### Overall (900.77 s)

| Operation | Samples | Mean | p50 | p95 | p99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| search (first page) | 55,723 | 249.30 | 242.80 | 372.04 | 482.53 | 1,453.70 |
| revise | 2,644 | 572.08 | 525.74 | 815.63 | 1,956.11 | 4,595.58 |
| submit | 2,644 | 563.99 | 516.61 | 806.63 | 1,916.96 | 4,736.40 |
| approve | 2,644 | 566.67 | 518.36 | 814.51 | 1,863.65 | 4,241.37 |
| approval cycle (revise+submit+approve) | 2,644 | 1,702.75 | 1,573.17 | 2,512.64 | 4,672.82 | 10,342.12 |

Successful latency samples: 66,299; throughput 73.60 operations/s.

### Cold (first 60 s)

| Operation | Samples | Mean | p50 | p95 | p99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| search | 4,299 | 215.94 | 206.73 | 315.12 | 613.25 | 833.59 |
| revise | 221 | 505.62 | 449.73 | 807.28 | 1,574.27 | 1,604.35 |
| submit | 218 | 432.18 | 412.55 | 565.47 | 763.86 | 1,596.21 |
| approve | 217 | 437.07 | 413.45 | 593.25 | 1,400.97 | 1,614.17 |
| approval cycle | 221 | 1,375.13 | 1,305.98 | 1,678.48 | 2,707.95 | 3,726.94 |

Operations 5,176; 86.27 operations/s.

### Warm (remaining 840.77 s)

| Operation | Samples | Mean | p50 | p95 | p99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| search | 51,424 | 252.09 | 246.67 | 374.34 | 478.92 | 1,453.70 |
| revise | 2,423 | 578.14 | 529.59 | 828.69 | 1,983.30 | 4,595.58 |
| submit | 2,426 | 575.84 | 525.84 | 824.31 | 1,956.03 | 4,736.40 |
| approve | 2,427 | 578.26 | 527.43 | 834.51 | 1,919.12 | 4,241.37 |
| approval cycle | 2,423 | 1,732.63 | 1,596.73 | 2,591.02 | 4,790.27 | 10,342.12 |

Operations 61,123; 72.70 operations/s. Cold and warm distributions are close; the
dataset is small enough to remain in memory after the cold window.

## Lock waits, denials and failures

| Observation | Measured value |
|---|---:|
| Advisory-lock monitor samples (0.2 s interval) | 3,777 |
| Samples with at least one session waiting on an advisory lock | 0 (0.0%) |
| Maximum concurrent waiters | 0 of 25 client threads |
| Maximum observed wait age | 0.000 s |
| Approximate wait-session time (`sum(waiters) x 0.2 s`) | 0.0 s |
| Expected denied reads (limited reader, restricted matter, 404) | 13,919 |
| Unexpected failures | 0 (`failure_count`; `failures` empty) |
| Missing/incorrect tenant results or writer state assertions | 0 |

Lock waits are sampled from `pg_locks`/`pg_stat_activity` for
`locktype='advisory'`; the approximate wait-session time is an aggregate of
sampled waiter counts, not a database lock-wait metric. Readers now use a
`REPEATABLE READ` snapshot without advisory locks, so 20 readers no longer queue
behind writers. Writers take a shared per-tenant advisory lock and a per-matter
advisory lock, so grant/epoch changes still exclude writers while unrelated
matters write concurrently.

## Interpretation against B10 targets

| B10 target | Measured | Result |
|---|---|---|
| First-page search p95 under 500 ms | 372.04 ms overall (315.12 ms cold, 374.34 ms warm) | Met |
| Ordinary approval p95 under 1 s (excluding bulk impact) | 814.51 ms for approve overall (593.25 ms cold, 834.51 ms warm) | Met |
| 20 concurrent readers + 5 writers for 15 minutes | Completed; 900.77 s observed, 66,299 successful operations + 13,919 expected denials, 0 failures | Met |

The single approve operation meets the under-1 s target in every bucket. The
combined revise+submit+approve cycle has p95 2,512.64 ms overall because it is
three sequential writes; the target is stated for ordinary approval (one
approve), not the three-write cycle.

Changes since the C04b `ccm-003` run (search p95 3,822 ms, approve p95 14,025 ms,
2,428 503 failures):

* Migration 004 adds `ccm.append_derived_revision(tenant, matter, revision,
  jsonb)` (SECURITY DEFINER): validates the active writer grant, restricted
  clearance and snapshot revision once, then bulk-inserts the derived rows in
  one call instead of about 2,040 row round trips per write. The existing
  forced-RLS `append_derived` policy remains for direct inserts, and readiness
  checks `ccm-004`.
* `storage.py` uses `REPEATABLE READ` reads without advisory locks; writes hold
  a shared tenant advisory lock plus a per-matter advisory lock. Derived reads
  are memoised in-process per `(tenant, matter, revision)` (max 256 entries)
  and hydrated source payloads are still rechecked against current permissions
  and freshness on every read. Python cyclic-GC thresholds are raised to
  `(20000, 100, 100)`.
* `domain.py` reads avoid deep-copying the whole snapshot; the write path uses
  a JSON-shaped `_clone` instead of `copy.deepcopy`, and reads skip the final
  result deep copy.

These are single-laptop, local-cluster measurements on synthetic data. The
remaining release qualification still requires a run on the release image with
agreed acceptance budgets, load/failover testing and human sign-offs; see
[release-record.md](release-record.md).

## Reproduction notes

* Use a fresh cluster or a new `--seed`; tenant UUIDs derive from the seed and
  duplicate inserts fail on a reused seed.
* The benchmark seeds synthetic fixtures; never point `ADMIN_URL`/`DATABASE_URL`
  at a non-disposable cluster. `ops_drill.local` enforces `test_memory` on
  loopback for `postgres` and `ccm_runtime`.
* The run exits nonzero when `failure_count` is non-zero; collect the JSON even
  from a failed run. The committed JSON above is from the `ccm-004` local run
  with 0 recorded failures and no advisory-lock waiters. A full run writes about
  20 GB of derived rows on this dataset; ensure sufficient local disk before
  repeating it.
