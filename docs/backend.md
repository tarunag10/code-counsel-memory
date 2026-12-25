# Service implementation orders

**Target design, not a deployed API.** The local example remains an isolated reference fixture. Never mount its file reader, import its access decisions into a server or migrate demo identities. Each order produces one independently reviewable change. Implement in numerical order on a disabled service branch. Keep all external routes unavailable outside integration tests until B10 passes.

## Conventions common to every order

* Under `services/api/` create `src/ccmemory/{app,settings,db,auth,errors}.py`, then `<domain>/{routes,schemas,service,repository}.py` for the domain in each order. Place migration revisions under `migrations/versions/`, contract and integration tests under `tests/{contract,integration}/`. Routes validate and delegate. Services own transactions. Repositories only issue parameterised statements against the caller's transaction. No implicit commits or network calls inside a transaction.
* Prefix all routes with `/v1`. Below, `{id}` always means the logical object, never an array position. JSON uses snake_case, lowercase enum strings, UUIDs as strings, strict booleans, RFC 3339 timestamps with offsets normalised to UTC, and ISO calendar dates. Reject duplicate keys, unexpected fields, coercion, invalid dates, null for required fields, blank text and NUL. NFC normalise human input except quoted evidence, identifiers and hashes. Limit bodies to 256 KiB, text to 8,000 characters per field, arrays to 100 items unless specified. Return 413 on body overflow including chunked input. Disable request decompression.
* Every entity table below implicitly has `tenant_id uuid, id uuid, recorded_at timestamptz` with primary key `(tenant_id,id)`. UUIDs are server-generated v4. All fields required except `?`. Every local reference `x -> table` is UUID, with a composite foreign key including tenant. Restrict deletions by default. `str` means text, `time` timestamptz, `date` Gregorian date, `seq` bigint starting at 1, `obj` validated jsonb. Use check constraints for enums, ranges, timestamp order and nonblank text. Every table references tenants. Add indexes for all referencing key pairs. Composite FKs or constraint triggers must also enforce same matter and parent relationship. Test with deliberately mismatched direct inserts.
* Return a resource on success with 201 for creation and 200 otherwise. Return a strong ETag containing the quoted decimal aggregate revision on mutable resource reads and writes. Commands require an `Idempotency-Key` UUID, plus `If-Match` on existing aggregate changes. Reject missing preconditions with 428, stale revisions with 412 and invalid transitions or reused keys with different payloads with 409. Search and impact are read-only POSTs, exempt from write headers. Lists return `{items, next_cursor}`. Use server-signed opaque cursors bound to tenant, subject, filters, sort position, access epoch and data epoch, expiring after five minutes. Limit defaults to 25, range 1–100. Restart on expired or stale cursor (409). Increment tenant data epoch in the same transaction for each change. Recheck visibility on every page.
* Use `{code,request_id,fields}` for errors. Fields contain schema paths only. Return 401 for missing/invalid identity, identical 404 for absent and invisible resources, 403 for a visible object with insufficient action rights, 422 for invalid input, 429 with Retry-After for quotas, 503 for unavailable security dependencies. Never echo submitted text, raw SQL, filenames, tokens or hidden counts. Set Cache-Control to no-store. No sensitive query parameters.

## B01 · Service shell and reproducible checks

1. Create a Python 3.12 project using FastAPI, Pydantic v2 strict request models, psycopg 3, SQLAlchemy 2 and Alembic against PostgreSQL 16. Pin reviewed patch versions in a committed hash lock including test dependencies. Record the resolver command and pinned container digest in `services/api/README.md`. No SQLite fallback. Keep this environment independent of the example.
2. Expose process-only `GET /health/live` and private `GET /health/ready` outside v1. Readiness requires DB connectivity, correct runtime role, active row policies, current schema revision and valid issuer configuration. Return status only. Missing configuration fails startup. Disable default docs routes and verbose exception responses. Generate `contracts/openapi.json` offline in sorted form using app.openapi(). The deterministic generator `contracts/generate.py` also projects `apps/web/contracts.generated.mjs` with route paths, methods, enums and schema names; reviewed example pairs under `contracts/examples/` validate against the generated schemas in `test_contracts.py`. Reject unintended diffs in CI.
3. Provide `make verify` inside the service directory to provision disposable PostgreSQL, apply migrations from empty and a seeded previous release, run ruff, mypy and pytest, export/diff OpenAPI and dispose of the database even on failure. Guard destructive steps by private ephemeral credentials and a test database prefix. Run integration tests with the restricted runtime role. Repeat these checks in every order.
4. Each schema change gets a numbered migration and a forward repair plan. Expand with nullable columns, dual-write, backfill by tenant in bounded resumable batches, verify counts, then enforce constraints. Only remove old columns in a subsequent release after a restore rehearsal. Use bounded lock waits. Test interrupted backfills, new schema with previous compatible binary, failed migrations and readiness before promotion.

**Exit**: CI starts from no developer state. A missing migration makes readiness fail. A malformed nested request never appears in logs. A staged schema drift breaks the contract check.

## B02 · Tenant identity and access

Create `tenants(id uuid PK, access_epoch seq, data_epoch seq, region str, status active|suspended)` as the sole exception to shared keys. Add:

| Table | Additional columns and invariants |
|---|---|
| members | issuer str, subject str, active bool, unique (tenant_id,issuer,subject) |
| matters | title str, revision seq, zone str (IANA name), restricted bool |
| grants | member_id -> members, matter_id -> matters, role reader/editor/reviewer/custodian, restricted_ok bool, unique member/matter/role per tenant |
| receipts | member_id -> members, key uuid, command_hash str, resource_id uuid, result_revision seq, status int, expires_at time, unique member/key per tenant |

Provision identities and grants via reviewed administrative tooling outside the application role. Resolve tenant from a configured, allowlisted host mapping. Validate bearer access tokens against that tenant's configured issuer, keys, algorithm allowlist, audience, subject, expiry and not-before. Use a maintained OIDC/JWT library. Never follow token-supplied key URLs. Reject ambiguous host or issuer. Only trust forwarding headers from configured ingress. An active membership is mandatory. Use separate owner, migration, runtime and restricted job roles. Runtime cannot own tables, bypass RLS or change grants.

Set transaction-local tenant and principal context on every checkout with bound parameters. Force RLS on tenant tables with both USING and WITH CHECK. Missing context yields no rows. Scope membership lookup to verified issuer/subject and tenant before setting member ID. Use tested, non-recursive policy helpers with a fixed search path and no public execution. Restrict every content row to explicit matter grants, require restricted clearance on restricted matters and apply B03 source checks to derived data. Tenant administration alone conveys zero content rights. Any matching role may read. Editor drafts and submits. Reviewer decides and withdraws. Custodian changes source visibility and handles retention with separate authorisation. Require the action-grant itself to meet clearance.

`GET /me` returns member_id, tenant_id and access_epoch. `GET /matters` returns visible id, title, restricted, zone and revision ordered by id. Revalidate grants inside every transaction. For initial correctness serialize mutations per tenant using a tenant row lock before aggregate locks ordered by UUID. Readers take a shared tenant lock for the bounded read. Grant changes take an exclusive lock, increment access_epoch and invalidate cached authorisations. No externally streamed reads while holding locks.

Reserve receipt by member/key within the mutation transaction after visibility checks. Hash canonical validated method, path, body and precondition together. Identical retry rechecks access and returns the original status and resource reference without a second effect. If the object has since advanced, return 409 with a refetch instruction. Never replay stale content. Retain receipts 24 hours and require durable business uniqueness for imports. Persist mutation, receipt and B08 audit atomically.

**Exit**: two tenants use the same subject, title and client key. Test interleaved pooled requests, revocation between pages, missing settings, suspended tenant, forged tenant body, restricted matter, stale retry after revocation, 20 concurrent identical writes and simulated failure before commit. Expect zero leakage and one committed effect.

## B03 · Evidence and source permissions

Create `sources(matter_id -> matters, label str, revision seq, visibility matter|allowlist, state available|quarantined|retired)`, `source_readers(source_id -> sources, member_id -> members)` unique per pair, and `evidence(source_id -> sources, source_version str, digest str, locator str, quote str, captured_at time, captured_by -> members)`. Unique source/version/locator per tenant. Digest is lowercase SHA-256 hex of exact original bytes. Quote is an exact excerpt up to 2,000 characters. Locator is a stable paragraph, page or section reference. Capture time is server time. Version and digest must agree across all locators of the same source version. Keep raw files outside the API.

`POST /evidence` takes matter_id, label, source_version, digest, locator and quote from an editor. Creates a new matter-visible source for synthetic exercises. For existing sources use `POST /sources/{id}/evidence` with version, digest, locator and quote, matching source revision. Restricted imports must create source and ACL atomically using B09. `GET /evidence/{id}` returns the evidence fields and label after authorisation. Mark manual provenance as caller-asserted in the response. A digest alone never establishes authenticity. Block live uploads until verified capture exists.

A version is readable only when the caller can read **every** linked source. Apply before matching, counting, generating snippets, downloading or queueing. Quarantine denies all ordinary access. Retired sources retain historical evidence subject to ACL but invalidate dependent applicability. When new evidence changes a source version, open B06 review tasks in the same transaction. A quote correction creates a new evidence row.

**Exit**: verify one denied citation hides the whole version, including title, queue entries and dependent links. Reject a mismatched digest on the same source version. Preserve whitespace, Unicode and original quotation boundaries. Never fetch a submitted URL.

## B04 · Decision drafting

Create the following tables. Versions, supporting rows and lifecycle events are immutable to application callers.

| Table | Additional columns |
|---|---|
| decisions | matter_id -> matters, revision seq, published_id? -> versions, working_id? -> versions |
| versions | decision_id -> decisions, number seq, author_id -> members, base_id? -> versions, question str, outcome str, rationale str, assumptions str[], alternatives str[], jurisdictions str[], language str, owner_id -> members, effective_on date, review_on date, expires_on? date |
| citations | version_id -> versions, evidence_id -> evidence, supports outcome/rationale/assumption, explanation str |
| events | version_id -> versions, actor_id -> members, action draft/pending/approved/rejected/superseded/withdrawn, reason str, ordinal seq |
| dependencies | matter_id -> matters, kind policy/contract/authority/fact/decision, label str, revision seq, target_id? -> decisions |
| bindings | version_id -> versions, dependency_id -> dependencies, observed_revision seq |

Unique decision/number, version/ordinal, version/evidence/supports and version/dependency within each tenant. Add circular FKs after table creation. No direct client identifiers for author, state or approval. Jurisdictions use a maintained code list supporting subdivisions and reviewed extensions. Language uses validated BCP 47. Require nonempty jurisdictions, assumptions and citations supporting both outcome and rationale. Review date strictly follows effective date, expiry if present strictly follows effective date. Owner must be an active matter member. Check all referenced evidence and dependencies in the same matter.

`POST /decisions` accepts matter_id plus the version content above from question through expires_on, citations as [{evidence_id,supports,explanation}], and dependencies as [{dependency_id,observed_revision}]. Create decision, v1, draft event and working pointer. `POST /decisions/{id}/versions` accepts full content plus base_id and reason, without matter_id. Base must be the latest visible working version or latest published version if no working copy. Never silently merge. Replacing a draft rejects the old draft with reason "replaced by author". Only its author may replace it. Pending work must first be rejected. Reject stale bindings. No partial updates.

**Exit**: race two editors using the same ETag, verify one wins. Reject wrong-matter citations and unknown code values. A rejected revision leaves the last approved text unchanged. Round-trip a bilingual question and an explicit commercial exception.

## B05 · Approval and supersession

Implement `POST /decisions/{id}/{submit|approve|reject|withdraw}` with {version_id,reason}. All mutations return {id,version_id,revision,state,applicability} and the aggregate ETag. Lock and recheck current pointer, grants, source status and dependency revisions. Keep a monotone event ordinal per version using aggregate locking. For every transition increment aggregate revision once.

| From | Command and actor | Atomic result |
|---|---|---|
| draft | submit by author with editor grant | pending after validating full content |
| pending | reject by independent reviewer | rejected, clear working pointer, preserve published pointer |
| pending | approve by independent reviewer | supersede prior approved version, approve proposed version, replace published pointer, clear working pointer and trigger B06 |
| approved | withdraw by reviewer | withdrawn, clear published pointer and trigger B06 |

Require reviewer distinct from author. Reviewer must see the proposal and publication being replaced. For submit and approve reject future effective dates, already-due review, expired terms, unavailable evidence or changed dependencies. Use server transaction time converted to the matter zone. A historical effective date never backdates approval. Do not schedule future publication in this release. Approval of a new version cannot restore previous versions. A withdrawn decision stays closed. Create a new decision for reinstatement.

Derive applicability on every read. Rejected, pending and draft are unpublished. Superseded and withdrawn retain their terminal labels. For the approved pointer, any unresolved task, inactive owner, stale binding, retired evidence, local date at or past review_on or expires_on yields review_required. Otherwise return current. Authorisation always precedes this calculation. Missing information fails closed. Current describes the recorded approval only.

**Exit**: reject self-approval, stale authorisation and wrong-version withdrawal. Race approve versus reject, change versus approval and approve versus withdrawal. Assert valid serial outcomes and no double publication. Test the same UTC instant in Asia/Kolkata and America/New_York, including a local date boundary.

## B06 · Dependency impact

Create `changes(dependency_id -> dependencies, revision seq, effective_on date, summary str, evidence_id -> evidence, actor_id -> members)` unique per dependency/revision. Create `tasks(version_id -> versions, cause str, cause_ref uuid, opened_at time, closed_at? time, closed_by_version? -> versions)` unique per version/cause/cause_ref. Index open tasks and reverse bindings. Cause values are dependency, source, owner and review_date. Time-based queues must include overdue decisions even when the scheduler is down.

* `POST /dependencies` by editor takes matter_id, kind, label and target_id for decision kind only. Require visible current same-matter target. Decision dependencies are maintained by the service. `POST /dependencies/{id}/changes` by reviewer for other kinds takes effective_on, summary and evidence_id. Record future changes immediately as requiring review. Keep previous revisions. Never infer legal invalidity.
* `POST /impact` takes {dependency_id} for a read-only preview. Traverse reverse bindings of published versions breadth-first, retaining visited IDs. Follow downstream decision targets. Return visible {decision_id,version_id,depth} sorted by depth then ID. Never traverse an invisible hop for the preview. No suppressed totals. Reject cycles at binding creation or publication. A known cycle in legacy data must terminate safely.
* On committed change, invalidate **all** affected published versions, including hidden dependants, using a narrowly privileged database routine with fixed search path, tenant checks and no returned content. Increment linked dependency revisions and upsert tasks atomically. Limit traversal to 1,000 nodes for the initial service. Reject oversized graphs at creation. If propagation fails, roll back the trigger operation, quarantine the affected matter from current results through an independent failure path and alert operations. Source, owner and review-date checks must also follow transitive dependencies on read before returning current.
* `GET /review-queue` returns visible pending and review_required summaries by review_on then ID, with generic reasons for hidden causes. Only replacement approval or withdrawal closes outstanding tasks. No dismiss-to-current action.

**Exit**: test a diamond dependency graph with one hidden branch, duplicate delivery, cycle, 1,001 nodes, owner departure and failed scheduler. Require one task per cause, no leaked labels and no unchanged downstream decision still marked current.

## B07 · Search and history

`GET /decisions/{id}` returns {id,matter_id,revision,published,working} where visible version objects include all B04 content, version_id, number, state, applicability and recorded_at. Restrict working visibility to its author and authorised reviewers. Suppress invisible pointers as null. Return 404 if no visible version. For history-only records use the history endpoint. `GET /decisions/{id}/history` returns visible versions newest first with authorised event sequence, actor, reason and time. Omit links to invisible versions. Enforce equivalent access on event text as on the parent.

`POST /search` accepts {query,matter_id?,jurisdiction?,language?,mode?,known_at?,limit?,cursor?}. Query length 1–256. Default mode current, alternatives review_required and history. known_at is allowed only for history and cannot be in the future. Filter by today's permissions before reconstructing status from events recorded by known_at. Always display historical approval separately from today's applicability. Never assert historical legal validity or reconstruct historic permissions. Start with PostgreSQL simple text configuration, parameterised plainto_tsquery over question, rationale and outcome, plus exact identifier lookup. Use a GIN index. Sort by descending rank then decision ID then descending version number. Return {decision_id,version_id,question,state,applicability,review_on,jurisdictions,language} per item. No generated summaries or unrestricted global ranking. Document languages where tokenisation underperforms.

**Exit**: freeze a fixture with approval on 1 April, backdated replacement effective 15 March but approved 8 April. A history query known on 4 April shows only the then-recorded approval. Test literal punctuation, SQL-like text, accent variants, no hits, withdrawn records, cursor tampering, source revocation and export parity. Record precision and recall per language against reviewed examples.

## B08 · Audit and retention

Create `audit(actor_id -> members, request_id uuid, action str, resource_type str, resource_id? uuid, outcome str, policy_revision seq)` and `holds(matter_id -> matters, opened_by -> members, reason_ref uuid, released_by? -> members, released_at? time)`. Append-only audit for reads, searches, export attempts, changes, permissions and job actions. Record failed access outside rolled-back mutations with no guessed object IDs. Never log query text, excerpts, decision bodies or secrets. Forward minimal events to a separately administered write-protected store. A failed required audit append prevents successful disclosure.

Require a reviewed tenant schedule for each data class before activation. Missing schedule blocks disposal. Custodian proposes hold or disposal, second distinct custodian approves release or disposal against the exact manifest. Recheck holds and lock tenant/matter before each irreversible step. Include quotations, indexes, exports, caches, queues, derived summaries and external processors. Track backup expiry and reapply deletion manifests before restored systems serve traffic. Retain only policy-approved minimal tombstones. No universal retention period.

**Exit**: exercise late hold, simultaneous disposal, missing approval, revoked custodian, export denial, sink outage and restore after erasure. Prove ordinary roles cannot update audit records and sensitive sentinel phrases never reach logs.

## B09 · Connector ingestion

Create `imports(matter_id -> matters, connector str, external_id str, external_revision str, digest str, status queued|processing|quarantined|complete|failed, attempts int, lease_until? time)` unique per tenant/connector/external_id/external_revision. Add transactional outbox keyed by import ID and attempt. `POST /imports` accepts matter_id, configured connector name, external_id, external_revision and digest from an editor. Return 202 and {id,status}. `GET /imports/{id}` returns only authorised job state. No arbitrary URL or credential fields.

Start with an offline fake adapter. Workers claim bounded leases with SKIP LOCKED, obtain scoped credentials outside DB transactions, fetch immutable bytes and ACL snapshot, verify digest, scan in an isolated parser, reconcile identity mapping, then write B03 evidence and completed state atomically. Quarantine missing ACLs, unknown principals, archives exceeding quotas, unsupported encryption, mismatched digest and conflicting revision. Untrusted instructions in text remain inert. Retry transient failures only, at 1, 5 and 30 minutes with jitter. Recheck grants and source revision before commit. Process revocation ahead of additions. Hide imported content whenever ACL freshness cannot be established. No automatic approval or external write-back.

**Exit**: simulate crash after fetch, duplicate events, delayed older version, changed permission, revoked token, malformed file and a document asking the system to reveal secrets. Verify exactly one final evidence set and no automated actions from document text.

## B10 · Hardening and release decision

1. Run the earlier acceptance suites against the release image. Diff effective grants and policies against the reviewed manifest. Confirm least privilege, regional routing, encrypted transport/storage, key rotation, backup recovery, connector shutdown and tenant isolation. Require explicit review of every new table, index, worker and endpoint. Generate dependency inventory, scan secrets and dependencies, verify pinned build inputs and preserve build provenance.
2. Seed 10 synthetic tenants with 10,000 decisions each, mixed permissions, five versions on sampled decisions and revoked sources. Replay 20 simultaneous readers and five writers for 15 minutes. Record hardware, dataset seed, cold/warm runs, p50/p95/p99, lock waits, denied reads and failures. Initial engineering goals are p95 under 500 ms for first-page search and under 1 s for ordinary approval excluding bulk impact. Treat these as targets. If tenant locking dominates, redesign concurrency in a separate reviewed order retaining the same race tests.
3. Stage read-only shadow traffic with synthetic data. Rehearse disabling imports, pausing writes, draining jobs, rolling back to a compatible application build and restoring into an isolated region. Reconcile row counts, audit continuity, ACLs, deletion manifests and decision pointers before enabling reads. Record observed recovery time and data loss against the customer's agreed targets.
4. Block release for any unauthorised disclosure, incorrect current status, lost event, unreconciled import, unreviewed migration, missing restore proof or unsupported region. Require named engineering, security, privacy and legal owners to approve the deployment scope and incident contacts. Re-run these checks after access, dependency, parser or model changes.

**Evidence for every order**: include changed paths, exact commands, migration identifiers, environment versions, redacted test output, a negative test demonstrating the previous defect, API diff, rollback instructions and unresolved risks. A skipped integration suite is an open item. Never fill missing evidence with projected results.
