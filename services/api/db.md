# PostgreSQL source migration

## Upgrade

Use only fictional data on an isolated PostgreSQL 16 cluster. Bootstrap ccm-001 with schema.sql, then apply migrations/002_sources.sql as the bootstrap administrator before starting this service. In CI, migrations/rehearse.sql may replace the second command on an empty test cluster to insert two versions of a synthetic matter, run that same upgrade and assert exact Unicode, deduplication and historical redaction.

```sh
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f schema.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/002_sources.sql
```

For an existing 001 database skip bootstrap. Drain clients, stop workers, confirm a restorable backup, rehearse on its isolated copy and then run the upgrade once. It requires an exclusive maintenance window. It aborts for the wrong starting revision, conflicting text for an evidence ID, invalid UUIDs, missing fields, lock delays over five seconds or any statement over 90 seconds. The transaction preserves the prior revision on failure. After commit verify the schema marker, source counts, access matrix, API replays and restore test before enabling reads. The previous binary intentionally fails readiness on 002. Roll forward with a reviewed repair, or restore the full prior backup in isolation with its matching binary before any new writes. Never mix old projections and new payloads.

## Data path and remaining work

A single evidence ID has a single immutable payload containing its original label, locator and quotation. Forced row policies apply the **latest** matter grants, visibility, source state and provider freshness to every historical payload. The service first reads the current projection and checks that the set of database-visible excerpts agrees with the caller's expected scope. Disagreement fails closed. Snapshots and evidence receipts omit those three fields. A successful retry restores them only from the current authorised payload. Old provider expiry conservatively blocks receipt replay in that matter until refresh.

The service still serialises writes per tenant. Source ACLs, digests, version identifiers and derived decision text remain in the matter snapshot. The domain layer filters their visibility. The database login and request context are trusted infrastructure. Do not give either to clients. An editor acting as the synthetic connector is trusted to reconcile provider permissions. Independent worker credentials, protected derived records, online incremental backfill for large databases and purge of pre-upgrade backups are future controls. The upgrade changes logical storage only. It cannot remove data from prior backups or logs.
