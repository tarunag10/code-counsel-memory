# Restore rehearsal report (C04b, ccm-004)

Date: 2026-12-27 (UTC). Synthetic integration build on a disposable local
PostgreSQL 16 cluster. No customer data or production credentials.

* Command: `ADMIN_URL=postgresql://postgres@localhost:5432/test_memory DATABASE_URL=postgresql://ccm_runtime@localhost:5432/test_memory .venv/bin/python ops_drill.py`
  from `services/api` after applying `schema.sql`, `migrations/002_sources.sql`,
  `migrations/003_derived.sql` and `migrations/004_derived_append.sql`
  (`ccm-004`).
* Environment: Apple M1 (macOS 26.6), PostgreSQL 16.16 (Homebrew), CPython 3.12.13,
  `psycopg` 3.3.10, local loopback cluster, `test_memory`.
* Dataset: one fresh synthetic matter with one evidence excerpt (one editor,
  reviewer, reader and outsider), audit chain bootstrapped in memory.
* Procedure: [ops/restore.md](../restore.md) / [services/api/ops.md](../../services/api/ops.md).
  Elapsed time is measured by `ops_drill.py` from the restore step through
  inventory and access verification; it excludes `pg_dump` and archive sealing.

## Observed clean-seed rehearsal

```
Disposable restore verified in 0.183s, 9 tables, 1 audit entries, 0 missing
restore: {"archive_bytes": 46478, "audit_entries": 1, "audit_events_added": 2,
 "audit_last_recorded_at": "2026-12-27T00:17:52.910003+00:00",
 "elapsed_seconds": 0.183, "missing": 0, "reconciled": true,
 "rows": {"audit": 1, "derived_records": 0, "grants": 3, "matters": 1,
 "members": 4, "receipts": 1, "snapshots": 1, "source_payloads": 1, "tenants": 1},
 "rows_total": 13, "tables": 9}
```

| Observation | Measured value |
|---|---:|
| Recovery elapsed (restore + verify) | 0.183 s |
| Tables hashed and reconciled | 9 |
| Rows recovered (all tables) | 13 |
| Audit entries recovered | 1 |
| Last recovered audit event | 2026-12-27T00:17:52.910003+00:00 |
| Audit events added by restore reads | 2 |
| Missing rows / digest mismatches | 0 |
| Archive bytes (sealed custom dump) | 46,478 |
| Tamper and altered-expiry negative checks | passed (`ops.open_restore` refused) |
| Runtime readiness, reader excerpt, outsider 404 | passed |
| Original inventory unchanged after drill | passed |

## B10-scale rehearsal

The C04b B10-scale rehearsal was measured on 2026-12-25 on `ccm-003` after the
15-minute benchmark run. It was **not rerun** after `ccm-004`: the post-004 full
B10 run produces a much larger local dataset (8,034 snapshot revisions and about
17.8 million derived rows, roughly 20 GB) and the rehearsal restores a second
database on the same local disk. The earlier measurement is retained as prior
evidence and is not presented as a `ccm-004` measurement.

```
Disposable restore verified in 204.048s, 9 tables, 8479 audit entries, 0 missing
restore: {"archive_bytes": 84683852, "audit_entries": 8479, "audit_events_added": 2,
 "audit_last_recorded_at": "2026-12-25T16:52:52.123295+00:00",
 "elapsed_seconds": 204.048, "missing": 0, "reconciled": true,
 "rows": {"audit": 8479, "derived_records": 1163203, "grants": 503, "matters": 101,
 "members": 64, "receipts": 428, "snapshots": 528, "source_payloads": 1201, "tenants": 11},
 "rows_total": 1174518, "tables": 9}
```

| Observation (2026-12-25, `ccm-003`) | Measured value |
|---|---:|
| Recovery elapsed (restore + verification + audit export) | 204.048 s |
| Tables hashed and reconciled | 9 |
| Rows recovered (all tables) | 1,174,518 |
| Derived records recovered | 1,163,203 |
| Snapshots recovered | 528 (100 seeded B10 matters + benchmark revisions + drill matter) |
| Audit entries recovered | 8,479 |
| Last recovered audit event | 2026-12-25T16:52:52.123295+00:00 |
| Audit events added by restore reads | 2 |
| Missing rows / digest mismatches | 0 |
| Archive bytes (sealed custom dump) | 84,683,852 |
| Tamper and altered-expiry negative checks | passed |
| Runtime readiness, reader excerpt, outsider 404 | passed |
| Original inventory unchanged after drill | passed |

This rehearsal restores to a second database on the same cluster; it is not an
off-site or regional recovery. After `ccm-004` lands, the next B10-scale restore
rehearsal should run on a cluster with enough disk for the larger dataset and
record fresh elapsed time; this report does not claim a post-004 B10-scale
number.

## Limits and pending items

* Measured on one local laptop and a local cluster; no separate release image,
  region, off-site destination, independent key custody or production schedule.
* The drill uses in-memory keys/checkpoints and a 600 s fictional archive window.
* Recovery objectives, witnessed audit checkpoints, retention-locked storage,
  controlled purge and a signed recovery review are not yet agreed; no human
  sign-off is claimed (see [release-record.md](release-record.md)).
