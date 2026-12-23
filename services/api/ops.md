# Recovery and audit drill

This is an authorised maintainer exercise for **synthetic fixtures only**. The audit sink is a directory outside PostgreSQL. The service cannot invoke the drill through HTTP. No public upload, live cloud destination, permanent deletion, or production recovery is configured.

## Run and verify

Run `python3.12 -m unittest test_ops -v` in this directory for the offline checks. Then use the [CI environment](../../.github/workflows/check.yml) with PostgreSQL 16, the migrated schema, the locked Linux Python environment and pg_dump / pg_restore compatible with the server. Stop all other writers on the disposable cluster first. Run `.venv/bin/python ops_drill.py` once after tests. The script checks for loopback test_memory connections as postgres and ccm_runtime. Never supply operational credentials.

1. Seed an isolated matter and capture a synthetic excerpt as an editor through the runtime role. Read a repeatable inventory of every ccm table in UTC. Order complete rendered rows using C collation and hash each stream with SHA-256. Include row counts and the latest hold register for each matter.
2. Export audit metadata to a private, single-writer directory. Seal a custom PostgreSQL archive with a fresh in-memory AES-256-GCM key and nonce. Bind the table inventory, creation time, expiry and format version as authenticated metadata. Corrupted ciphertext and an altered expiry must fail authentication.
3. Re-read current controls. Any drift, unknown hold state, active hold, absent schedule, invalid clock or expiry prevents ordinary restore. A hold preserves the archive for a separately authorised recovery path. An expired archive cannot be opened through this gate. There is no deletion permission implied by expiry.
4. Create a random new test database on the same disposable instance. Restore in a single transaction. Verify all table counts, digests and audit rows before performing application reads. Confirm runtime readiness, authorised excerpt retrieval and outsider denial. Check that the restored audit adds two events, then check the original inventory again. The job reports measured elapsed time, table count and recovered audit count.
5. On failure keep the restored database offline. Do not retry against an existing target. Investigate the failed gate with synthetic logs, recreate the disposable cluster and rerun. CI owns teardown. The script issues no DROP, TRUNCATE or DELETE against a database.

## Independent audit verification

The operator supplies a trusted directory, a dedicated random audit key of at least 32 bytes, and a full source inventory. `ops.audit_events(db)` reads only the audit table. `ops.export(directory, key, events, prior=checkpoint)` validates the complete event shape, rejects lost or rewritten entries, skips identical prior IDs and appends new IDs even if their timestamps sort earlier. The first export bootstraps without a checkpoint. Later runs must verify the previous trusted checkpoint first. If interrupted mid-batch, reconcile the partial sequence privately against the authoritative rows and witnessed prefix before resuming.

Each event includes its ordinal and previous tag. HMAC-SHA256 authenticates the canonical record. A hard link publishes a fully flushed temporary file under a unique sequence number without overwriting an existing entry. A separate verifier calls `ops.verify(directory, key, checkpoint)` with the expected count and final tag from independent custody. Require an exact match. Treat truncation, gaps, mismatched keys or altered records as incidents. Never print the returned rows. The CI drill keeps the checkpoint and keys in process and discards them when the isolated job exits.

## Remaining release work

* External administration and key custody remain open. An administrator with access to both files and keys can rewrite history. The filesystem implementation enforces append-only behaviour through its API, and is not immutable object storage. Require a separately administered retention-locked destination, separately witnessed checkpoints, continuous delivery and alerting on missing acknowledgements.
* The ten-minute drill window is fictional. It cannot define a customer schedule. The current conservative gate declines changed inventories, including a post-backup revocation. Recovering from source loss requires an independently available current control ledger and reconciliation of holds, erasure, user access and key policy before any reads. No production object purge is implemented.
* The drill uses an in-memory archive and a second database on the same cluster, sharing existing roles. It tests neither complete regional loss nor recovery of external evidence, identity, credentials, independent encryption keys or object storage. A live release needs an isolated recovery network, independently authorised key restoration, protected evidence backups, measured objectives, and a signed recovery review.
