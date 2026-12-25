# PostgreSQL source and derived-record migrations

## Upgrade

Use only fictional data on an isolated PostgreSQL 16 cluster. Bootstrap ccm-001 with schema.sql, then apply migrations/002_sources.sql and migrations/003_derived.sql as the bootstrap administrator before starting this service. In CI, migrations/rehearse.sql replaces running 002 directly on an empty test cluster to insert two versions of a synthetic matter and run that same upgrade; 003 is then applied on top of the seeded 002 schema.

```sh
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f schema.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/002_sources.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/003_derived.sql
```

For an existing 001 database skip bootstrap and run the remaining upgrades in order. For an existing 002 database apply 003 only. Drain clients, stop workers, confirm a restorable backup, rehearse on its isolated copy and then run the upgrade once. It requires an exclusive maintenance window. Each step aborts for the wrong starting revision, conflicting text for an evidence ID, invalid UUIDs, missing fields, lock delays over five seconds or any statement over 90 seconds. Each transaction preserves the prior revision on failure. After commit verify the schema marker `ccm-003`, source counts, derived row counts, access matrix, API replays and restore test before enabling reads. The previous ccm-002 binary intentionally fails readiness on 003. Roll forward with a reviewed repair, or restore the full prior backup in isolation with its matching binary before any new writes. Never mix old projections and new payloads.

## Data path and remaining work

A single evidence ID has a single immutable payload containing its original label, locator and quotation. Forced row policies apply the **latest** matter grants, visibility, source state and provider freshness to every historical payload. The service first reads the current projection and checks that the set of database-visible excerpts agrees with the caller's expected scope. Disagreement fails closed. Snapshots and evidence receipts omit those three fields. A successful retry restores them only from the current authorised payload. Old provider expiry conservatively blocks receipt replay in that matter until refresh.

Migration 003 moves derived decision data into ccm.derived_records keyed by snapshot revision: decisions, immutable versions with their citations and event reasons, dependencies with change reasons, and review tasks. Snapshots omit those four keys and a check constraint rejects reintroducing them. Forced row policies on the derived table require a current matter grant with restricted clearance; version and dependency rows also require every linked evidence payload to remain visible and fresh under the latest source permissions and freshness, and unpublished versions retain the author/reviewer state guard. The complete logical snapshot for storage hydration comes from ccm.derived_snapshot for a verified matter member, so existing commands keep their domain guards.

The service still serialises writes per tenant. Source ACLs, digests, version identifiers, hold registers and quotation review notes remain in the matter snapshot. Independent worker credentials, online incremental backfill for large databases and purge of pre-upgrade backups are future controls. The upgrade changes logical storage only. It cannot remove data from prior backups or logs.
