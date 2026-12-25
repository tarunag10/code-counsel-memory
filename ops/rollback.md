# Rollback runbook (synthetic release candidate)

Synthetic integration only. No database is dropped, truncated or rewritten in
place by this procedure. The rollback owner is not yet appointed; see
[reports/release-record.md](reports/release-record.md).

## Triggers

Roll back the enabled journey if any of the following is observed on synthetic
seed data:

* protected content appears for an unauthorised member or another tenant;
* approved history is mutated or an incorrect current status is shown;
* a requirement in [docs/assurance.md](../docs/assurance.md) fails, an event is
  lost, an import is unreconciled, or a migration is unreviewed;
* the service cannot pass readiness on schema `ccm-003`, or a restore proof is
  missing.

## Preconditions

1. Record the failing commit, schema marker, dataset seed, time and the exact
   command or request. Keep the failing output redacted; never attach customer
   data.
2. Stop writers (stop the test service process) so no receipts or snapshots are
   created during the rollback. Active holds remain enforced.
3. Confirm a restorable archive exists per [restore.md](restore.md). Do not
   proceed with a data rollback without one.

## Application rollback (preferred, no data change)

1. Stop the running test process and preserve its log; the build is
   source-checked out from Git, no immutable release image exists yet.
2. Check out the previous reviewed commit that is compatible with `ccm-003`
   and rerun the evidence commands in [README.md](README.md). The ccm-002
   binary intentionally fails readiness on `ccm-003` (see
   [services/api/db.md](../services/api/db.md)); do not run it against this
   schema.
3. Start the service, verify `/health/live`, `/health/ready` and a read of a
   known synthetic matter. Re-run isolation checks before re-enabling writes.
4. Keep the schema at `ccm-003`; do not downgrade in place.

## Schema or data rollback (isolated restore)

1. Stop all writers and workers.
2. Restore the full prior archive with its matching binary into a new isolated
   database per [restore.md](restore.md), including audit export, encrypted
   archive gate and row reconciliation.
3. Confirm row counts, table digests, audit continuity, ACLs and decision
   pointers before enabling reads. Roll forward with a reviewed repair or
   operate the restored copy; never mix old projections and new payloads.
4. Record observed recovery time and data loss. Customer targets and measured
   objectives are not yet agreed.

## Verification after rollback

* Readiness passes on the running binary and schema marker.
* A reader sees only their visible matter; an outsider is denied (404).
* Search returns current decisions only and the restored evidence quote is
  visible to an authorised reader.
* Audit sink reconciles; no events were lost across the rollback window.

## Evidence and follow-up

Record ticket, failing commit/restore point, affected paths, commands, observed
failure before and result after, recovery time, rows reconciled and unresolved
risks. Re-run the checks after any access, dependency, parser or model change.
A fresh release decision is required after remediation; a rollback is not a
sign-off.
