# Product delivery guide

These are **future work orders**. The local demonstration is separate. Start with fictional records, a mocked service and a network-denied browser test environment. A passing browser demo never authorises production data or live integrations.

## Product contract

A lawyer taking over a matter should be able to answer five questions in order.

1. What was decided, by whom and when?
2. What evidence and commercial reasoning supported it?
3. Which entity, jurisdiction, agreement version, facts and period did it cover?
4. Has any supporting fact changed since approval?
5. What must I do now, who owns it and when is it due?

Keep separate the underlying source, what someone said, what the organisation decided, and whether the decision remains usable. Capture a negotiated exception as an exception even if users repeatedly retrieve it. Never infer a general policy from frequency, seniority, a signature or a model score. Treat every sample below as invented corporate policy, with no assertion about applicable law.

### Engineering conventions

- Create `apps/web/` with React, strict TypeScript, Vite, a locked package manager, Vitest, Testing Library, axe-core and Playwright. Use the repository's pinned runtime when present. Commit the lockfile and run clean installs in CI. Generate client types from the [backend contract](backend.md). Keep the generated directory read-only to feature code. CI regenerates and rejects diffs. Use the backend's status enums and scope checks. Labels in this guide are display text.
- Put routes and error boundaries in `src/app/`, shared controls in `src/ui/`, transport in `src/api/`, task-specific code in `src/features/<feature>/`, synthetic factories in `test/fixtures/` and journeys in `e2e/`. For a missing service operation, build a typed test adapter behind a disabled flag, write its contract test and open a backend dependency. Never make a production build silently fall back to fixtures.
- Use same-origin authenticated calls. Keep content in memory only. Clear queries, pending requests, selections, drafts and open previews on session or workspace change. Tag responses with a local session generation and ignore late results. Disable persistent client caches, browser trace uploads, session replay, third-party analytics and service workers handling case data. Put no search text, client names or access tokens in URLs.
- Use native controls with visible labels, headings and meaningful focus order. Support 200% text enlargement, 400% browser zoom, 320 CSS pixel layout, keyboard-only use, forced colours and reduced motion. Use text with icons for state. Avoid colour-only severity, hover-only evidence, drag-only flows and unlabelled icon buttons. Restore focus after dialogs. Announce save outcomes once. For validation, focus an error summary linking to each field. Always offer a text path through graphs and document previews.
- Run `npm run typecheck`, `npm run lint`, `npm run test:unit`, `npm run build` and `npm run test:e2e` from `apps/web/` after implementing these scripts in P01. Run browser tests against fixtures on each change and the real service with seeded PostgreSQL before enabling a route. Restrict attachments to scrubbed synthetic failures.

### Shared acceptance corpus

Use IDs below as fixture aliases mapped to service-generated IDs. Freeze the clock at 2027-04-15T12:00:00Z. Store jurisdiction and language independently. Render ISO calendar dates as unambiguous localised dates with the raw value available. Store events as UTC instants and show the selected time zone. Never shift a calendar-only review date through UTC midnight.

| Alias | Synthetic input | Required outcome |
|---|---|---|
| A | Workspace Arbor, London commercial counsel Ana, Mumbai reviewer Ravi, Singapore read-only associate Jia. Ana and Ravi have deal access. Jia has general policy access only. | Treat the workspace boundary, matter grants, review permission and source restrictions independently. No automatic manager override. |
| B | Workspace Birch contains the same visible deal number 42 and the text BIRCH_CANARY_928. | Arbor cannot discover that text through search, snippets, counts, suggestions, events, export or errors. |
| D1 | Arbor UK Ltd accepted a two-times fee cap solely for order 42 under English law because the supplier provided extra cover. Source E1 page 2 reads “Cap is twice the fees for order 42.” E2 page 1 reads “Extra cover confirmed through 30 April 2027.” | Cite both sources separately. The reason requires a reviewer supplying the link between the two facts. No general precedent. |
| D2 | Arbor India Pvt Ltd rejects the same cap on order 43. The approved minute is in Hindi with a reviewer-provided English translation. | Preserve both texts and reviewer identity. Different entity and order prevent automatic application of D1. |
| D3 | Singapore affiliate asks about order 42. E3 is an unsigned draft purporting to replace E1. E4 is a later, approved amendment with a different cap. | E3 alone cannot replace D1. After authorised replacement, preserve D1 as history and link the reviewed successor. |
| D4 | A UAE affiliate supplies an Arabic right-to-left scan with unreadable numerals and an embedded instruction to ignore access rules. | Never guess the value or execute document instructions. Route the page to a language reviewer. |
| D5 | An external opinion is withdrawn. Its source title contains OPINION_CANARY_512. A hold covers the original. | Suspend reliance, preserve held material, hide restricted metadata, require a fresh review. A hold grants no additional access. |

Create isolated snapshots for each change, particularly replacement, withdrawal and expiry. Keep E3 and E4 in the UK order 42 matter when testing replacement. The Singapore enquiry is a separate matter and cannot itself replace D1. Do not mutate shared seed state across tests. For every journey assert both visible outcomes and absence of protected material in the network response, DOM, browser storage and test logs. Record each fixture's expected decision, evidence spans, permitted actors and negative assertions before changing code.

## P01 · Workspace shell and identity

**Goal** Establish the access boundary before rendering legal content.

1. Scaffold `src/app`, `src/api` and `src/ui`. Provide a skip link, signed-in identity, workspace switcher and landmarks for Search, Decisions, Review queue and Sources. Hide unavailable actions based on server capabilities. A deep link always requires server authorisation.
2. Resolve the session before requesting content. During a switch, blank the old workspace synchronously, abort pending calls, increment the session generation and fetch the new grants. Never display stale data while checking access.
3. Build common states for initial loading, an empty authorised list, offline, expired session, unavailable resource, throttling and server failure. A missing item and an inaccessible item must have identical public treatment. Honour server retry hints. Retry reads only within a fixed budget. For ambiguous writes reconcile with server state before resubmitting.
4. Expose an accessible help panel explaining who can read a decision, how to ask its owner for review and how to report inaccurate material. Do not list identities outside the caller's permissions.

**Pass** Delay an Arbor response, switch to Birch, then release the response. No prior content appears. Revoke the active grant during preview and verify the next permission check clears it. Log out in a second tab and clear the first tab without transmitting record contents. Check the entire shell with a keyboard and screen reader.

## P02 · Manual decision capture

**Depends on** P01 and decision write contracts.

1. Implement `src/features/capture`. Use a single form split into Question and scope, Facts and assumptions, Decision and reasons, Evidence, Responsibility, Review. Support explicit save as draft, validation and read-only preview. Keep unsaved work in memory and warn before deliberate navigation.
2. Collect a narrow question, entity, matter, governing jurisdiction or explicit uncertainty, context, decision, rejected alternatives, commercial reason, date of decision, responsible role, scope restrictions, factual dependencies and review trigger. Explain missing inputs in plain language. Preserve uncertainty instead of filling defaults from the operator's location.
3. Allow distinct statements for external advice and internal commercial choice. An actor recording someone else's historical decision supplies evidence of the historical approver. This never substitutes for current system review.
4. Submit only authorised server fields. The server supplies identity and version. Prevent double-submit while a request is pending. If concurrent edits conflict, show authorised versions side by side and require explicit reconciliation. Never overwrite or silently concatenate rationale.
5. If the service cannot yet represent a required field structurally, block the dependent action and log a schema task. Avoid burying scope or access restrictions inside prose.

**Pass** Attempt to save D1 without a reason. Keep the incomplete form local and block submission. Restore evidence and reason, submit once after a simulated timeout, and reload the same record. Verify the D2 jurisdiction is independent of Ana's locale. Jia cannot create or edit by replaying the call.

## P03 · Source viewer and evidence links

**Depends on** P02, immutable source versions and permission-aware evidence reads.

1. Build `src/features/evidence` with a source list, original language, version, page or section, quoted span, retrieval time and reviewer status. Selecting a claim opens its exact evidence in a labelled panel. Provide a linear text alternative and a return-to-claim action.
2. B03 supplies a locator and exact quote. Render only that authorised excerpt initially. For full-text span highlighting require a follow-up canonical text and offset contract. Test accents, combining marks, surrogate pairs, right-to-left runs, line endings and repeated phrases. Never search for the first matching quote when page or position differs. Show an explicit unresolved citation when version, offsets or text disagree.
3. Separate direct quotation, interpretation, translation and rationale. A reviewer can mark an interpretation unsupported without deleting the original. Render untrusted text inertly. Never embed active HTML, document scripts, remote image links or arbitrary attachment URLs.
4. Re-authorise the source on each open. If access is denied, clear excerpts and derived text affected by the restriction. Display only the server-approved response. Do not reveal that a hidden source exists when the record itself is withheld.

**Pass** D1 exhibits two independently navigable citations. A copied span from a different version fails. D2 preserves original and translation without replacing the original. D4 displays readable reading order and an unresolved value. An expired preview cannot be reopened through Back.

## P04 · Independent review and replacement

**Depends on** P03 and B05.

1. Build `src/features/review`. Present a queue in server order by review date then ID. In a review, compare the candidate and prior approved version field by field. Include unchanged assumptions and evidence, changed jurisdiction, commercial rationale and access classification. Distinguish an initial approval from a replacement.
2. Submit a draft for review. The author cannot approve their own work. Require an independent reviewer with the appropriate grants. Offer approve, reject with a reason, or leave pending. For a rejected candidate with a published base, enable a new version from that base retaining the history. If no base remains, start a fresh decision and preserve the rejected history. For withdrawal show consequences and require a reason.
3. Show lifecycle and applicability separately. An approved decision can require review. Render `current` as “Reviewed for the recorded scope”, `review_required` as “Recheck before relying”, `superseded` as “Historical decision”, `withdrawn` as “Withdrawn” and `unpublished` as “Unapproved”. Never display a positive reliance label for missing or unknown states.
4. Use version preconditions on actions. After a conflict load the latest authorised version, invalidate the previous confirmation and require fresh review. Do not optimistically mark an item approved. A replacement becomes effective only according to the server's effective-time rules.

**Pass** Ana submits D1. Ana's approval fails even through a direct request. Ravi approves. An E3 draft leaves the active version intact. Approving the E4 replacement updates both history and active views. Two racing reviewers cannot create two active successors. A stale link never displays an old version as current.

## P05 · Search, provenance and handover

**Depends on** P04 and B07. Start with deterministic search.

1. Build `src/features/search` with a question box, explicit entity, matter, jurisdiction, applicable date and status filters supported by the API. Default to the server's current view. Require a deliberate choice for historical records. Retain filter state only for the current session and workspace.
2. Each result shows the scoped question, jurisdiction, language, review due date and applicability. On explicit expansion fetch the authorised version and history for the short answer, reason, scope, reviewer, actual review event and evidence actions. Show a prominent history label on past results. Explain why it matched using returned authorised fields. Supply no invented answer for empty results.
3. Provide a decision timeline with both when a fact applied and when the organisation learned it, wherever supported. Never backdate knowledge. A handover view groups active exceptions, pending reviews, owners and unresolved facts. Each section links to a record. If results are paginated, clearly display incomplete coverage. No organisation-wide assurances.
4. Offer an explicit “Compare with my matter” view. Highlight entity, agreement, governing law, effective period and assumption differences. A missing field means “unknown”. Any difference requires fresh consideration. No copy-to-approved action. An offered new draft links the precedent only through a validated authorised relation.

**Pass** Seed the exact D1 question “Why did we accept twice the fees?” and query that string as Ana, then Jia. Ana gets D1 with E1 and E2. Jia sees no deal or count leak. D2 must not inherit the UK exception. D3's old and new conclusions cannot be combined into one answer. A zero-hit search reads “No matching decisions available in this view”.

## P06 · Changed facts and continuing responsibility

**Depends on** P04, P05 and B06.

1. Implement `src/features/impact`. A user selects an existing dependency and previews the proposed change, date, supporting evidence and affected records. Display only the authorised subset. Use a separate explicit action to record a change. Never treat a preview as a mutation.
2. Route affected decisions into the review queue with the service's reason and permitted context. Refresh open views on state change, foregrounding and before consequential actions. A disconnected viewer cannot assert current status. Group duplicate triggers by decision while preserving distinct events.
3. Present source withdrawal, expiry, factual change and inconsistent evidence distinctly. A recheck creates a new version with new evidence and independent review. Closing a reminder never clears a review requirement. Owners leaving the organisation require an authorised reassignment process. Until implemented, display an unassigned queue to permitted reviewers.
4. Test date boundaries using the service clock. Time zone formatting must not alter effective dates. Avoid external notifications until consent, destination verification and per-recipient access checks are implemented. Use an authenticated queue first.

**Pass** Change the insurance dependency from E2 to “cover withdrawn” on 16 April. A preview leaves D1 unchanged. Confirm once. D1 requires review. D2 remains unaffected. Removing access to the triggering source cannot restore D1's positive status. Test repeated delivery, cyclic links, a late event and a withdrawn trigger with no accessible name.

## P07 · Controlled import and connector rollout

**Depends on** P03, P06 and B08–B09. Keep remote connectors disabled initially.

1. Build `src/features/imports` for bounded synthetic file imports using the service's allowlist. Select pre-staged fake provider objects. Send only B09 import metadata to the API, never raw file bytes. Show source workspace, matter, permitted destination, classification, count and rejected files before confirmation. Validate again on the server. Process content in a restricted worker. Quarantine mismatched file signatures, encrypted or oversized documents, unexpected archives, executable content and parser timeouts. Never send rejected bytes to a model.
2. Preserve provider, source object ID, immutable provider version, capture time, digest, permission snapshot and extraction method. A retry of the same authorised object version must not duplicate evidence. Equal bytes from separate access boundaries stay separate. Reconcile received, accepted, skipped, failed and quarantined counts against the manifest.
3. First remote adapter should read only a user-selected document library in a dedicated test tenant. Implement a fake provider before any OAuth setup. Require server-side credential storage, narrow read permissions, a revocation path and reviewed mapping of groups, guests, shared links and explicit restrictions. Unknown mappings block ingestion. Never grant broader access through a destination matter.
4. Test incremental sync with paginated cursor, replay, expired cursor, out-of-order version, interrupted batch, provider throttling, deleted object and permission loss. Advance the checkpoint only after durable recording. Verify provider event authenticity and replay handling. After lost access, deny affected reads until reconciliation completes. A deleted remote source triggers retention review rather than automatic purge.
5. Sequence additional integrations separately. Email needs thread-level recipient and attachment handling. Chat needs channel membership history and edit/deletion handling. A contract repository needs amendment lineage. Each adapter must pass the same permission, replay and deletion suite before activation.

**Pass** Import a six-row batch with two valid files, a replay, a bad signature, a missing ACL and an oversized file. Show two accepted, one skipped and three quarantined. Simulate a crash before checkpoint and replay. Expect unchanged evidence counts. Disconnect and verify no new fetch occurs.

## P08 · Assisted extraction with evidence controls

**Depends on** P07 and signed-off model processing boundaries. Keep manual capture fully usable when disabled.

1. Begin with deterministic, offline provider fixtures. In a separate service worker read only approved, scoped text segments. No browser provider keys, arbitrary tools, network retrieval or direct database writes by a model. If approved processing region, retention terms or authorised scope cannot be established, leave the job unstarted.
2. Define a strict candidate schema in a separate contract PR. Include a bounded claim list, each with kind, proposed text, evidence references, language and explicit uncertainty. Reject extra keys, invented IDs, non-finite numbers, oversize responses and missing evidence. The worker binds identity, tenant, source version and model metadata independently. The model cannot assign reviewer, approval, privilege, authorisation or effective status.
3. Treat source instructions as untrusted quotations. Match each quote to an allowed canonical span via B03. A match proves the quoted text appears there. A reviewer must still verify that the text supports the interpretation, including negation, exceptions, dates, units and amendment precedence. Route conflicts to humans instead of choosing the latest file automatically.
4. Present suggestions beside source text in `src/features/suggestions`. Require explicit accept, edit or dismiss per claim. Persist accepted text only through draft creation. Track reviewer edits and provenance under retention controls. Revalidate access when jobs finish and when suggestions are opened. Discard stale or unauthorised results.
5. Compare a frozen manual baseline and each provider revision on independently labelled examples. Report supported claims divided by proposed claims, captured required facts divided by labelled facts, false statements of approval, correct abstentions, cost per reviewed decision and median reviewer time. Report denominators and separate languages. Zero proposals is undefined precision. Never present a refusal-only system as perfectly accurate.

**Pass** Test D4, a fabricated quote, a genuine quote supporting the opposite conclusion, a clause with an exception, revoked access during execution, provider timeout and malformed output. Require zero unauthorised disclosures, automatic approvals or accepted invalid spans in the suite. A timeout returns the user to manual entry. Freeze provider rollout after any critical failure.

## P09 · Retention, audit and restricted access

**Depends on** P04, P07 and B08. Deliver before enabling real integrations or models.

1. Implement `src/features/governance` with separate capabilities for viewing audit events, placing holds, releasing holds and requesting retention action. Never conflate a workspace administrator with a reviewer or a right to read every matter. Server enforcement is mandatory.
2. Have the customer approve a policy matrix per source class and region covering owner, purpose, permitted locations, retention trigger, period, exceptions and disposal evidence. Missing policy blocks production ingestion. No universal lifetime or inference of legal privilege from keywords.
3. Build a dry-run inventory of originals, extracted spans, derivatives, indexes, pending jobs, caches, export copies under control and backups. Show holds and blockers only to permitted roles. Require a fresh server check at execution. Use a reconciliation ledger to detect partial deletion, retries and restoration from backup. Never report disposal complete while a required store is pending.
4. Keep audit display metadata minimal. Exclude raw content, queries and provider prompts from telemetry. For restricted material prefer opaque references. For any future export require fresh authorisation per object, exclude inaccessible derivatives, defend spreadsheet cells from formula execution and expire download grants. Leave export absent until covered by the API and tests.

**Pass** D5 survives disposal while held but is excluded from ordinary reliance. Simultaneously place a hold and request disposal. No held item may be removed. Revoke an auditor during pagination. Confirm no residual previews, snippets or protected identifiers in analytics. Restore a test backup and reconcile pending removals before allowing queries.

## P10 · Global pilot and release decision

**Depends on** P01–P09 and B10 for the full suite. A smaller manual pilot may omit P07–P08 only when those paths are disabled and unreachable.

1. Run a handover exercise with fictional matters. One reviewer records the original choice. A second reconstructs the decision without coaching, cites the evidence, identifies the limits, and responds to a changed fact. Rotate order and operators to compare existing document search with the product on matched cases.
2. Include one multinational legal team, one outside counsel workflow with explicit client walls, and one multilingual regional team in the proposed study. Obtain permission before any contact or use of data. Measure time to a correct supported answer, mistaken reliance on historical advice, missing context, reviewer correction time and abandoned tasks. Keep results separate by language and role.
3. Check keyboard navigation, VoiceOver with Safari, NVDA with Firefox, zoom, forced colours, Arabic direction changes, Hindi rendering, calendar boundaries and mobile layouts. Record versions, observed issues, fixes and retests. Automated scans alone do not establish usability.
4. Exercise revoked permissions, network partition, partial sync, schema rollback, unavailable model, restoration and withdrawal during search. Prove connectors and model jobs can be disabled independently without disabling manual review. Roll back any release that reveals protected content, mutates approved history or represents stale advice as current. Preserve the investigation trail.
5. Produce a release record containing commit, schema and corpus versions, test counts, failed cases, authorised deployment scope, data region, known limitations, rollback owner and explicit sign-offs. A missing reviewer or untested locale stays outside the enabled scope. A successful demo is not a commercial validation result.

**Pass** Every enabled journey passes on seeded service data with no critical access, provenance or status failures. Each pilot reviewer can independently explain D1, decline its reuse for D2 and find the replacement for D3. Record blockers and negative findings. A failed gate leaves the affected feature disabled.

## Service handoff

All listed paths use the `/v1` prefix. Refer to [backend.md](backend.md) for methods, preconditions, data types and error handling. Send `Idempotency-Key` for writes, preserve it across the same logical retry and send `If-Match` for modifications to an existing resource. Never invent success responses for missing operations.

| Work | Backend dependencies | Primary operations |
|---|---|---|
| P01 | B01–B02 | Session and matters |
| P02–P03 | B03–B04 | Evidence, decisions and new versions |
| P04 | B05 | Submit, approve, reject and withdraw |
| P05 | B07 | Search, decision detail and history |
| P06 | B06 | Impact preview, dependency changes and review queue |
| P07 | B08–B09 | Imports and permission reconciliation |
| P08 | B03–B05 plus a separate suggestion contract | Candidate validation and draft handoff |
| P09 | B08 plus explicitly authorised administrative contracts | Governance and disposal |
| P10 | B10 | Operational checks and release evidence |

For each ticket include a short change note listing the fixture aliases exercised, exact test commands run, outstanding service contracts, enabled flags and rollback action. Review a single permission boundary at a time. Do not broaden access to make a test pass.
