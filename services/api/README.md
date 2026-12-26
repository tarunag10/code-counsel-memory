# Decision service · synthetic integration build

This service exercises the difficult parts of a legal handover with fictional data. It accepts signed access tokens, loads one authorised matter per transaction, evaluates commands, and commits a new snapshot, receipt and audit together. There is no public deployment. Never connect production identity, documents or model providers.

## Verification for authorised maintainers

From this directory with CPython 3.12, the following checks require no packages.

```sh
python3.12 -m unittest test_protocol test_domain test_governance test_suggestions test_contracts test_controls test_ingestion test_matrix test_retrieval test_connectors test_ops test_adjudication test_admin -v
```

For integration, follow the [CI definition](../../.github/workflows/check.yml) in an isolated Linux x86-64 runner. Use a fresh PostgreSQL 16 cluster with database test_memory. Set ADMIN_URL and DATABASE_URL to separate disposable administrator and ccm_runtime connection strings. The bootstrap creates the restricted runtime account. Set its password on the temporary cluster after bootstrap, before running tests. Keep administrative credentials out of application processes. The seed function creates random synthetic tenants. Tests intentionally exercise denied operations. Destroy the disposable cluster after the run.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-linux-py312.lock
.venv/bin/python -m pip check
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f schema.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/002_sources.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/003_derived.sql
psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f migrations/004_derived_append.sql
# Provision the isolated runtime password as in CI before continuing.
.venv/bin/python -m unittest discover -v
```

requirements.txt records direct inputs. To refresh on the same platform use a fresh environment, pip install --only-binary=:all: --report report.json -r requirements.txt, review every package and wheel digest, then update the lock and rerun in another clean environment. Never commit installation reports or reuse these hashes for other platforms.

See [migration 002 and 003](db.md), [operations drill](ops.md), [the web client](../../apps/web/README.md) and [integration boundaries](../../docs/priority-checkpoint.md). In CI rehearse.sql performs the 002 upgrade with a seed, then 003 applies on top of that seeded revision.

## Administrative CLI (synthetic only)

[admin_cli.py](admin_cli.py) provisions synthetic tenants, members, matters and grants
outside the application role. It reads a disposable administrative connection string
from `ADMIN_URL` (the same role that applied the migrations) and prints JSON. Never pass
production credentials or use it on a live cluster. Every command opens one transaction,
sets the service statement/lock timeouts, takes the same per-tenant
`pg_advisory_xact_lock(hashtextextended(tenant, 0))` as `storage.py`, and lets the schema
triggers bump `access_epoch`. Grant changes therefore invalidate receipts, and owners
inspection runs with transaction-local `ccm.tenant`, `ccm.issuer` and `ccm.subject`
settings so the RLS-compatible `ccm.owners()` helper applies the caller's own grants and
restricted clearance.

```sh
export ADMIN_URL=postgresql://postgres@localhost:5432/test_memory
.venv/bin/python admin_cli.py create-tenant --id <tenant-uuid>
.venv/bin/python admin_cli.py create-member --tenant <tenant-uuid> \
  --issuer https://issuer.example --subject ana
.venv/bin/python admin_cli.py create-matter --tenant <tenant-uuid> --id <matter-uuid> \
  --title "Order 42" --zone Asia/Kolkata --restricted
.venv/bin/python admin_cli.py create-grant --tenant <tenant-uuid> --matter <matter-uuid> \
  --member <member-uuid> --role editor --restricted-ok
.venv/bin/python admin_cli.py update-grant --tenant <tenant-uuid> --matter <matter-uuid> \
  --member <member-uuid> --role editor --no-restricted-ok
.venv/bin/python admin_cli.py revoke-grant --tenant <tenant-uuid> --matter <matter-uuid> \
  --member <member-uuid> --role editor
.venv/bin/python admin_cli.py owners --tenant <tenant-uuid> --matter <matter-uuid> \
  --issuer https://issuer.example --subject ana
```

`create-tenant`, `create-member` and `create-matter` generate a v4 UUID when `--id` is
omitted. `update-grant` requires exactly one of `--restricted-ok` or
`--no-restricted-ok`; `revoke-grant` reports an error when the role grant is absent.
`owners` uses the service's visibility predicate and returns only eligible active owner
IDs for that caller, never member names or content. Without `ADMIN_URL` it exits with
status 2. Unit tests in `test_admin.py` validate arguments without a database; the
PostgreSQL cases are skipped unless `ADMIN_URL` and `DATABASE_URL` are set and run in the
normal `unittest discover` integration pass.

## Request contract

[HTTP tests](test_app.py) create an in-process FastAPI TestClient with an ephemeral RSA key pair. The ASGI factory expects DATABASE_URL, CCM_CURSOR_SECRET (at least 32 random bytes encoded in hex) and CCM_TENANTS (a JSON object keyed by exact lowercase host, including port if served with one). Each host has tenant UUID, issuer HTTPS URI, audience and public_key in PEM format. Use a different audience for each workspace. Supply RS256 bearer access tokens with typ at+jwt, iss, aud, sub, exp, nbf and iat. Never accept a client-provided key. Operational key rotation, proxy configuration, identity provisioning and rate limits require a deployment design.

GET /health/live checks process availability. Keep GET /health/ready internal. It checks the expected schema marker, restricted login and RLS configuration. GET /v1/me returns the active member and visible matters. All other operations use POST /v1/matters/{matter_uuid}/{action} with application/json and no query string. This pilot transport differs from the individual resource routes in the [target design](../../docs/backend.md). Use the matter from the path only. Send the resource identifier as id in the body. Responses are scoped to that matter.

| Operation | Body and behaviour |
|---|---|
| evidence | label, source_version, digest, locator, quote. Manual evidence is caller asserted |
| add_evidence | id of source, source_version, digest, locator, quote. A new version reopens dependent reviews |
| get_evidence | id of evidence. Source and matter permission both required |
| source | id of manual source, state, visibility, readers. Custodian only |
| draft | Full decision content, citations and observed dependency revisions. See [example](test_domain.py) |
| revise | Full replacement with id, base_id and reason. Never patches approved history |
| submit, approve, reject, withdraw | id, version_id and reason. Independent reviewer for decisions after submission |
| detail, history | id of decision. History filters invisible versions |
| dependency | kind, label and target_id only for a decision |
| change | id of non-decision dependency, effective_on, summary, evidence_id |
| impact | dependency_id. Preview excludes inaccessible branches |
| search | query and optional retrieval (literal or hybrid), mode, language, jurisdiction, known_at. Current by default. Historical state and today's applicability are separate |
| queue | Empty object. Includes visible pending and review-required items |
| hold, holds | Reason for a new matter hold, empty object to list. Custodian only |
| request_release, release | id and reason. Release also requires request_id and a different custodian. Changed access epoch invalidates the proposal |
| quote_job | evidence_ids, language and optional strategy (literal or minutes). Private 15-minute exercise |
| quotes, review_quote | id. Review adds index, disposition and text only on edit. No auto-drafting or approval |

Writes require a fresh UUID Idempotency-Key. For a retry reuse the same key, body and precondition. Updates also need If-Match with the quoted decimal revision from the prior response. A stale revision returns 412, changed retries 409, missing preconditions 428. Read commands omit both headers. Search, queue, impact, holds and history take limit (1–100) and cursor. Signed cursors expire after five minutes and bind identity, query, local day, access epoch and snapshot revision. On conflict restart at page one. Do not retry rejected commands as new writes without reviewing the current state.

### Example

A verified editor captures an excerpt. This digest is illustrative. The service cannot verify original bytes for a manual submission.

```json
{
  "label": "Pilot committee minute",
  "source_version": "1",
  "digest": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "locator": "Paragraph 2",
  "quote": "Trial limited to test data."
}
```

Use the returned evidence ID in separate outcome and rationale citations. Submit the draft at revision 1. A different reviewer approves the exact version at revision 2. Capture a changed source with add_evidence against its own revision. The decision now leaves current search and appears in the review queue. [The handover test](test_app.py) checks this sequence through the HTTP boundary.

## Typed contracts and examples

Generate the deterministic OpenAPI 3.1 contract from the FastAPI app and the browser route/enum projection with the service environment:

```sh
.venv/bin/python contracts/generate.py
# optional local drift check: .venv/bin/python contracts/generate.py --check
```

This writes [openapi.json](contracts/openapi.json) and [contracts.generated.mjs](../../apps/web/contracts.generated.mjs). The browser client imports generated route paths and the generated read-action list. CI regenerates both files and runs `git diff --exit-code`, so a stale contract fails the build. The OpenAPI document is sorted, uses OpenAPI 3.1 and includes the action-to-schema map in `x-actions` for the pilot command transport. Draft/revise requests accept optional structured `entity` and reviewer-provided `translation` (`language`, `text`, `reviewer_id`); version responses return both as nullable fields and the workspace displays them.

Reviewed synthetic request/response pairs live in [contracts/examples](contracts/examples/README.md). [test_contracts.py](test_contracts.py) validates every pair against the generated component schemas, checks route classification, and exercises the X01/X02 reference contracts. Examples for governance and suggestions are marked `reference_only`: `app.py` does not yet register `/v1/governance/*` or `/v1/suggestions*`; their schemas and tests describe [governance.py](governance.py) and [suggestions.py](suggestions.py). The target resource routes in [the backend orders](../../docs/backend.md) remain planned. See [the governance notes](governance.md) for the reference pause behavior and remaining integration gates.

## Boundaries to preserve

* PostgreSQL enforces tenant, member and matter policies. Source payloads and derived decision records also have forced database policies tied to current grants and latest source permissions and freshness. Matter snapshots omit decision, version, event, dependency and task fields; the service hydrates them from the database for a verified member. Draft visibility and publication guards remain in Python. The service database login must never be handed to clients. A compromised application process is outside this isolation model.
* Append-only JSONB snapshots simplify rollback on command failure. The implementation serialises a tenant's requests and copies the matter on every mutation. It caps decisions at 1,000 per matter. Database growth, snapshot retention, migration, load and recovery qualification are open. Receipt replay requires the same local day, epoch and revision. No automatic purge exists.
* Successful reads, writes and retries append an audit entry. Verified member denials inside storage use a separate transaction without guessed target IDs. Pre-authentication failures, pre-storage parsing failures and unauthorised identities are outside that sink. The audit status uses 200 for successful transactions including creations. An external immutable sink is outstanding.
* Search uses Unicode case folding and substring matching. Known-at reconstructs recorded events under current visibility. It does not infer historical permissions or applicable law. Human-entered language and jurisdiction labels use a limited pilot list. The [matrix](../../evals/service/handover.json) runs 4 languages × 8 conditions × 4 roles, separately from the broader qualification programme.
* The hold register records requests and releases. No disposal worker exists. The [manifest and suggestion simulations](governance.md) remain isolated from destructive actions. `Governance.pause()`/`resume()` cycle the reference rehearsal to test rollback while active holds stay enforced. The connected quotation exercise rechecks source versions, access epoch, actor and expiry. It has no inference provider.
* [Import logic](ingestion.py) is an internal simulation with monotonically increasing provider revisions, claims, lease expiry, retries, permission checks, revocation and quarantine. It requires a trusted caller to pass fresh metadata and serialize state. The durable worker and Graph feed reader require explicit invocation. No live scheduler, provider ACL resolver or parser sandbox is enabled. Never use this path to ingest customer documents.
* Rollback for this test build means stopping the test process, preserving the redacted failing check and recreating an empty isolated cluster at a reviewed revision. No migration or rollback of a real customer database is supported.
