# Building CodeCounsel Memory

**Goal** · A newly assigned lawyer can reconstruct one business decision, distinguish a one-off exception from policy, inspect the exact evidence, identify changed assumptions and route any doubt to its accountable reviewer. A user outside the matter cannot tell that the decision exists.

**First buyer hypothesis** · A commercial legal team that regularly hands complex customer agreements between offices. Test the hypothesis on negotiated exceptions before expanding to investigations, board records or disputes. The first usable service is manual. It must remain usable with every connector and model disabled.

## Progress and execution order

G0 is complete. G1–G6 have executable components in the [service build](services/api/README.md). The statuses below are scoped to synthetic integration. The [ten-priority checkpoint](docs/priority-checkpoint.md) records working screens, migration 002 and the remaining release gates. The order below resolves dependencies across the two manuals. Within a row proceed left to right. Keep features off outside synthetic environments until the final review. Record completed ticket IDs and evidence here as work lands.

| Goal | Ordered tickets | Evidence required to close | Status |
|---|---|---|---|
| G0 Reconstruct a change | Core, CLI, cases | Offline baseline and D1 impact walkthrough | Implemented |
| G1 Establish a private workspace | B01, B02, P01, C01 | Clean service build, authenticated empty workspace, isolation checks, derived-field isolation | Authenticated service pilot; C01 migration 003 verified in synthetic integration |
| G2 Capture a reason | B03, B04, P02, P03 | Two citations on one draft, blocked wrong-source link | Evidence and draft pilot |
| G3 Publish safely | B05, P04 | Independent review, stale-write conflict, preserved predecessor | Approval pilot |
| G4 Recover and reassess | B06, B07, P05, P06 | Revoked access, historical replay and transitive impact | Search and impact pilot |
| G5 Govern and import | B08, X01, B09, P07, P09 | Hold, deletion rehearsal, fake import and revocation | Hold register and offline imports |
| G6 Optional assistance | X02, P08 | Bounded, attributable suggestions with human decisions | Labelled minutes and quotation review |
| G7 Qualify a release | B10, P10 | Signed scope, restore rehearsal, evaluation and rollback evidence | CI benchmark, restore rehearsal and C04a synthetic service evaluation corpus (109 pass, 1 unsupported, 0 fail) |

B01–B10 are specified in [service orders](docs/backend.md). P01–P10 are specified in [product orders](docs/product.md). X01 and X02 below fill the contract gaps before dependent interfaces are built. [Evaluation and release](docs/assurance.md) applies throughout. For a manual pilot still build the offline fake import so P09 can be tested. Disable import routes and omit G6. Maintain a list of omitted paths and prove they cannot be reached. No live connector is required to complete the manual pilot.

## Start the next change

Continue B02–B04 hardening using the [ten-priority checkpoint](docs/priority-checkpoint.md). C01 landed migration 003: derived decision records, versions, event reasons, dependencies and tasks leave matter snapshots for forced-RLS records, verified by restricted replacement isolation tests and old-binary readiness. Holds and quotation review notes still live in snapshots. C02 landed typed API generation: `services/api/contracts/generate.py` emits deterministic OpenAPI 3.1 and `apps/web/contracts.generated.mjs`; reviewed synthetic example pairs validate against the generated schemas, and X01/X02 reference contract tests cover governance permission/hold/approval/audit/pause behavior and suggestion validation/review; governance and suggestion HTTP routes remain reference-only. C03 landed the remaining supported workspace flows (history/case comparison, revisions with base_id, withdrawal, dependency pinning, structured entity/translation and owner/roles display), the synthetic admin CLI (`services/api/admin_cli.py`, shared tenant advisory lock and RLS-compatible owners read) and the accessibility audit checklist with automated browser checks. The workspace remains dependency-free ES modules. C04a landed the synthetic service evaluation programme (`evals/service/`: 110 cases, independent `expected/` outputs, PostgreSQL-backed `runner.py`, committed `reports/summary.{json,md}`, `services/api/test_evals_service.py` schema/count/contrast/determinism checks and a CI runner step). Report for corpus `2026-12-25.1`: 109 pass, 1 unsupported (external model-inference strategy), 0 fail; governance export/hold and suggestion-validation reference paths are exercised directly where HTTP routes are not registered. Remaining interface work is the real test issuer browser journey, manual screen-reader testing, CSP deployment and session expiry across devices; identity rollout, external legal review and the production evaluation programme remain open.

## Module ownership and contract precedence

| Path | Owner and boundary |
|---|---|
| memory/, examples/, tests/, evals/ | G0 reference. No network, identity provider, database or external document reads |
| services/api/ | B01 onward. Sole authority for identity, transactions, access checks and status |
| services/api/contracts/ | Generated OpenAPI and reviewed example pairs. X01 and X02 add contract tests here |
| apps/web/ | P01 onward. Use generated types. Never recompute grants or applicability |
| services/api/src/ccmemory/workers/ | B09 and X02. Separate processes, independent credentials, same service policies |
| evals/service/ | G2 onward. Versioned synthetic corpus, expected results and per-case evidence |
| ops/ | B10. Deployment manifests, backup drills and runbooks with no credentials |

Create directories with their first working file. Where the projection and service differ, backend service rules govern the API. Product orders govern the user journey. Resolve a conflict by adding a failing boundary test and agreeing the contract before coding both sides. A new field requires the migration, response filtering, permission test, retention treatment and generated client in the same change set.

## Reference semantics and deliberate differences

G0 dates are inclusive calendar days. All linked rows must be earlier and in the same simulated scope. Compute replacement membership over visible effective records first, then visit in ascending date and ID order. Superseded takes priority over review due. A dependent of any non-current record requires review, even if the replacement itself is current. A replacement never silently rebinds its predecessor's dependants. Search filters after projection so a narrow query cannot erase context. Impact follows reliance edges only. Unknown and hidden seeds return the same empty list.

The demo shows history as effective on a date using the entire bundled ledger. It cannot reconstruct what a person knew before a later correction was recorded. The service must distinguish effective time, recorded time and current access. Its default search returns current records only. Preserve separate version, publication and applicability fields. Map demo D1 to a prior published version and D4 to its successor in service parity tests. Do not import the demo JSON into a customer account. D1–D5 in the product manual are independent aliases in another corpus. Prefix test IDs with demo/ or arbor/ to prevent collisions.

## X01 · Governance contract after B08

Implement under governance/ with separate routes, service and repository. Extend the B08 controls before implementing P09. Use its approved schedule, tenant and matter checks. Add a permission matrix fixture with two custodians, one reader and a revoked custodian. All paths below inherit /v1 and the backend preconditions.

1. POST /governance/proposals accepts matter_id, action (hold, release_hold, dispose or export), reason, a bounded list of object IDs and optional prior_hold_id. Validate action-specific fields and scope. Resolve all copies server-side. A hold takes effect immediately. For other actions return a pending proposal containing only id, revision, action, state and manifest digest. Store the encrypted manifest and initiating principal separately. Reject mixed scopes atomically.
2. POST /governance/proposals/{id}/approve binds the digest and revision to a distinct authorised custodian. Recompute the manifest under lock. A changed manifest requires a new proposal. Enqueue after recording approval in the same transaction. Recheck the hold and permission before each step. Stop on any inconsistency, preserve progress and require reconciliation. An export never bypasses content permissions.
3. GET /governance/proposals/{id} exposes permitted state only. POST /governance/audit/search is read-only, exempt from write headers and restricted to auditors. Accept matter_id, start, end and cursor. Return approved event metadata without document text. Test timing of hold arrival between approval and work, unauthorised read, retry, export expiry and denial after revocation. Roll back by pausing jobs and disabling new requests while keeping active holds enforced. Reference status: `services/api/governance.py` and `test_contracts.py` exercise the permission matrix, immediate hold, bound approval, manifest drift, export permissions, late hold, auditor-only audit without document text and pause/resume. The `/governance/*` HTTP routes remain unimplemented; example pairs are marked `reference_only`.

## X02 · Suggestion contract after G5

Add suggestions/ and a separate worker behind a disabled setting. POST /suggestions accepts matter_id, evidence_ids (1–8 unique authorised immutable segments) and language. Return 202 with job ID. Bind to the actor, region, current access epoch, source digests and configured model version. Store only validated candidates with an expiry under the approved schedule. GET /suggestions/{id} rechecks every input. Remove stale candidates from view and audit the reason privately.

Each candidate has kind (question, fact, rationale or outcome), text (1–2000 characters), language, uncertain (strict boolean) and citations (1–4 segment IDs with exact spans). Limit one response to 12 claims. Validate Unicode code point offsets against the same unmodified segment, half-open intervals, and exact substring equality. A quote confirms text, not inference. Mark reasoning for explicit human review. Reject the entire invalid response. Never turn provider error text into a suggestion.

POST /suggestions/{id}/reviews records the candidate index, disposition (accept, edit, dismiss) and edited text only for edits. Require the job revision. Retain attribution when transferring accepted fields to a B04 draft through its normal validation. No automatic publication. Test invented segments, changed access, prompt instructions, failed provider, late completion and editing unsupported rationale. Rollback cancels open jobs and hides suggestions while preserving the approved record. Reference status: `services/api/suggestions.py` and `test_contracts.py` exercise job binding, the 12-claim limit, 1–2000 character text, 1–4 code-point spans, whole-response rejection, region/access/epoch/model binding and revisioned review dispositions without publication. The `/suggestions*` HTTP routes and external provider configuration remain unimplemented; example pairs are marked `reference_only`. The reference checks model equality against the bound context; a service-level model allowlist is still pending.

## First customer experiment

Run paired handovers using fictional packets with 6–10 corporate lawyers. Counterbalance ordinary folder review and the prototype with equivalent cases. Ask the incoming lawyer to identify scope, quote supporting evidence, state whether reliance remains appropriate and assign follow-up. Record time, incorrect reliance, unnecessary escalation, missed evidence and confidence separately. No live client information. Advance to a limited evaluation only if median time falls by at least 25%, no participant treats a known withdrawn decision as current and at least two teams request another trial. These are proposed decision thresholds. Inspect poor results by task and language before adding automation.
