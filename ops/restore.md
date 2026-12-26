# Restore rehearsal runbook

Synthetic fixtures only. The rehearsal follows [services/api/ops.md](../services/api/ops.md)
and uses the disposable PostgreSQL 16 cluster with the `ccm-004` schema. It
proves record, access and audit reconciliation for one cluster-local restore;
it does not prove regional recovery, off-site recovery or production recovery.

## Prerequisites

* Fresh disposable `test_memory` database with `schema.sql`,
  `migrations/002_sources.sql`, `migrations/003_derived.sql` and
  `migrations/004_derived_append.sql` applied.
* `ADMIN_URL` (postgres administrator) and `DATABASE_URL` (`ccm_runtime`) for
  `localhost:5432/test_memory`. No credentials are stored in this repository.
* `pg_dump` and `pg_restore` on `PATH`, compatible with PostgreSQL 16.
* All other writers stopped; run once over the synthetic seed.

## Procedure

1. Seed one isolated synthetic matter and capture a fake excerpt as an editor
   through the runtime role.
2. Snapshot every `ccm` table in a repeatable-read, read-only transaction:
   UTC, C-collated complete-row lines hashed with SHA-256, row counts per
   table and the latest hold register per matter.
3. Export audit rows to a private single-writer directory and append them to
   the chained audit sink.
4. `pg_dump --format=custom --schema=ccm`; seal the archive with a fresh
   in-memory AES-256-GCM key and nonce bound to the inventory, creation time,
   expiry and format version.
5. Gate checks: corrupted ciphertext and altered expiry must fail
   authentication; hold, schedule, clock and inventory drift rules from
   `ops.check` must hold.
6. Create a new random test database on the same disposable instance; restore
   in one transaction; verify every row count and digest plus audit rows before
   application reads. Confirm runtime readiness, authorised excerpt retrieval
   and outsider denial (404).
7. Confirm the restored audit adds two events, reconcile the audit export, and
   re-check the original inventory is unchanged. Keep the restored database
   offline on failure; do not retry against an existing target.

```sh
cd services/api
export ADMIN_URL=postgresql://postgres@localhost:5432/test_memory
export DATABASE_URL=postgresql://ccm_runtime@localhost:5432/test_memory
.venv/bin/python ops_drill.py
```

The drill prints a human summary and a `restore:` JSON line with observed
elapsed seconds, row counts per table, total rows, archive bytes, audit entry
count, last recovered audit timestamp, added audit events and reconciliation
status. Copy the observed line into
[reports/restore-rehearsal.md](reports/restore-rehearsal.md); do not invent
values.

## Reconciliation checklist

| Item | Required | Observed |
|---|---|---|
| Tables hashed | 9 (`tenants`, `members`, `matters`, `grants`, `receipts`, `snapshots`, `audit`, `source_payloads`, `derived_records`) | see report |
| Row counts and SHA-256 digests | equal to pre-backup inventory | see report |
| Audit entries | equal to verified checkpoint; 2 new events after restore reads | see report |
| Missing rows | 0 | see report |
| Runtime readiness | `storage.ready` true on restored copy | see report |
| Access | reader sees excerpt; outsider 404 | see report |
| Original database | unchanged inventory after drill | see report |

## Recording template

Record date, commit, PostgreSQL and client versions, hardware, dataset size,
`elapsed_seconds`, `rows_total` and per-table counts, `audit_entries`,
`audit_last_recorded_at`, `audit_events_added`, `archive_bytes`, `missing=0`,
and operator (or `unassigned`). Mark pending items explicitly.

## Known limitations and cadence

* The drill window is 600 seconds and fictional; customer schedules are not set.
* Keys and checkpoints are in process memory and discarded at exit; external key
  custody and independently witnessed checkpoints remain open.
* Restore targets a second database on the same cluster, sharing roles; it does
  not exercise region loss, external evidence, identity, credentials, object
  storage or independent encryption keys.
* A hold preserves the archive for an authorised recovery path; expiry implies
  no deletion permission. No production purge exists.
* Rehearse before launch and quarterly; a live release needs an isolated
  recovery network, independently authorised key restoration, protected evidence
  backups, agreed objectives and a signed recovery review. These are pending.
