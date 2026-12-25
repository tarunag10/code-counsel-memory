# B10 scale benchmark report (C04b)

Measured 2026-12-25 (UTC) on a disposable local PostgreSQL 16 cluster. Synthetic
data only; no customer input, network clients or production settings.

* Command (from `services/api`, disposable `test_memory` with `ccm-003` applied):
  `.venv/bin/python benchmark.py --b10 --seed 20261225 --duration 900 --cold-seconds 60 --output ../../ops/reports/b10-benchmark.json`
* Raw measurements: [b10-benchmark.json](b10-benchmark.json).
* CI runs the short smoke `benchmark.py --b10 --smoke` (10 tenants x 500
  decisions, 5 s). The default `benchmark.py` invocation remains the five-tenant
  smoke.
* This is a single-laptop run, not a release-image run. Targets below are the
  B10 engineering goals; no projection is substituted for a measurement.

## Hardware and environment

| Item | Value |
|---|---|
| CPU | Apple M1, 8 cores (arm64) |
| Memory | 8 GiB |
| OS | Darwin 25.6.0 (macOS 26.6) |
| Python | 3.12.13 |
| PostgreSQL | 16.16 (Homebrew), aarch64-apple-darwin |
| Server settings | `shared_buffers=16384` (128 MB), `work_mem=4096` (4 MB), `max_connections=100`, `fsync=on`, `synchronous_commit=on` |
| Schema | `ccm-003` |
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
| Seeding elapsed | 17.79 s (build 17.70 s) |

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
* Configured duration: 900 s. Observed elapsed: 912.08 s (in-flight requests
  finish after the deadline). Cold bucket: first 60 s; warm bucket: remaining
  852.08 s. Percentiles are nearest-rank over successful requests.

## Measured latency (ms)

### Overall (912.08 s)

| Operation | Samples | Mean | p50 | p95 | p99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| search (first page) | 6,621 | 1,022.42 | 520.41 | 3,822.35 | 4,334.76 | 4,783.10 |
| revise | 176 | 8,313.33 | 8,066.31 | 14,093.05 | 15,254.25 | 21,691.03 |
| submit | 139 | 8,622.10 | 8,041.74 | 14,328.15 | 14,913.88 | 17,209.99 |
| approve | 112 | 7,860.67 | 7,191.76 | 14,025.39 | 15,862.49 | 17,892.03 |
| approval cycle (revise+submit+approve) | 112 | 24,619.52 | 25,346.47 | 34,011.26 | 39,529.25 | 40,735.96 |

Successful latency samples: 7,160; throughput 7.85 samples/s.

### Cold (first 60 s)

| Operation | Samples | Mean | p50 | p95 | p99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| search | 675 | 723.51 | 507.71 | 2,633.77 | 4,205.34 | 4,524.69 |
| revise | 9 | 10,860.05 | 11,044.89 | 21,691.03 | 21,691.03 | 21,691.03 |
| submit | 5 | 7,865.74 | 6,398.30 | 14,826.28 | 14,826.28 | 14,826.28 |
| approve | 3 | 8,867.07 | 11,101.35 | 11,281.21 | 11,281.21 | 11,281.21 |
| approval cycle | 4 | 32,238.74 | 25,831.00 | 40,735.96 | 40,735.96 | 40,735.96 |

Operations 696; 11.60 samples/s.

### Warm (remaining 852.08 s)

| Operation | Samples | Mean | p50 | p95 | p99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| search | 5,946 | 1,056.36 | 522.03 | 3,873.10 | 4,354.35 | 4,783.10 |
| revise | 167 | 8,176.08 | 8,066.31 | 13,461.32 | 14,622.06 | 14,761.34 |
| submit | 134 | 8,650.32 | 8,041.74 | 14,234.10 | 14,913.88 | 17,209.99 |
| approve | 109 | 7,832.97 | 7,191.76 | 14,025.39 | 15,862.49 | 17,892.03 |
| approval cycle | 108 | 24,337.33 | 25,221.65 | 31,971.71 | 34,357.67 | 39,529.25 |

Operations 6,464; 7.59 samples/s. Cold and warm distributions are close; the
dataset is small enough to remain in memory after the cold window.

## Lock waits, denials and failures

| Observation | Measured value |
|---|---:|
| Advisory-lock monitor samples (0.2 s interval) | 2,703 |
| Samples with at least one session waiting on an advisory lock | 2,685 (99.3%) |
| Maximum concurrent waiters | 23 of 25 client threads |
| Maximum observed wait age | 4.149 s |
| Approximate wait-session time (`sum(waiters) x 0.2 s`) | 9,758.4 s |
| Expected denied reads (limited reader, restricted matter, 404) | 1,403 |
| Unexpected failures | 2,428 (`failure_count`; first 50 recorded samples all `Error: 503`) |
| Missing/incorrect tenant results or writer state assertions | 0 |

Lock waits are sampled from `pg_locks`/`pg_stat_activity` for
`locktype='advisory'`; the approximate wait-session time is an aggregate of
sampled waiter counts, not a database lock-wait metric. `storage.py` sets a 4 s
`lock_timeout` and 8 s `statement_timeout` and maps `psycopg` errors to 503, so
queued requests time out once a writer holds the per-tenant advisory lock longer
than the lock timeout.

## Interpretation against B10 targets

| B10 target | Measured | Result |
|---|---|---|
| First-page search p95 under 500 ms | 3,822 ms overall (2,634 ms cold, 3,873 ms warm) | Missed |
| Ordinary approval p95 under 1 s (excluding bulk impact) | 14,025 ms for approve; 34,011 ms for the revise+submit+approve cycle | Missed |
| 20 concurrent readers + 5 writers for 15 minutes | Completed; 912 s observed, 7,160 successful latency samples + 1,403 expected denials | Completed with 2,428 503 failures |

All traffic for a tenant is serialised by
`pg_advisory_xact_lock(hashtextextended(tenant,0))` in `storage.py` and by the
admin triggers. On a 1,000-decision matter, every write copies the matter
snapshot and reinserts about 2,040 `derived_records` rows under forced RLS, so
writes hold the tenant lock for seconds (quiet, single-client baseline measured
during preparation on the same hardware: search ~0.10 s, revise ~2.03 s,
submit ~3.11 s, approve ~2.19 s). With 20 readers and 5 writers sharing 10
tenant locks, queued readers exceed the 4 s lock timeout and fail with 503;
successful reads then include seconds of lock wait. This confirms that tenant
locking dominates under B10 load. B10 requires a separately reviewed concurrency
redesign that retains the existing race tests; that redesign is **not** part of
C04b and the measured targets are not met.

Consequences for release qualification: the benchmark evidence is complete and
the synthetic integration build is not qualified for production or for a
throughput claim. The failed target values and 503 rate are recorded as
blockers, not waived. No human sign-off is claimed; see
[release-record.md](release-record.md).

## Reproduction notes

* Use a fresh cluster or a new `--seed`; tenant UUIDs derive from the seed and
  duplicate inserts fail on a reused seed.
* The benchmark seeds synthetic fixtures; never point `ADMIN_URL`/`DATABASE_URL`
  at a non-disposable cluster. `ops_drill.local` enforces `test_memory` on
  loopback for `postgres` and `ccm_runtime`.
* The run exits nonzero when `failure_count` is non-zero; collect the JSON even
  from a failed run. The committed JSON above is from the local run with 2,428
  recorded 503 failures.
