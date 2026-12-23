# Evaluation and release handbook

## What can be tested today

Run the root unittest command from README.md. The unit suite exercises the library. The walkthrough launches a fresh interpreter for each case in evals/cases.json. Each case is an array of name, ISO day, CLI arguments and exact ID-to-status map. Empty means no rows. Tests also check cardinality, scope and source IDs. Invalid requests must fail with exit code 2 and no result. These checks establish behaviour on fictional examples only.

To extend coverage add a row to a new synthetic fixture, state the reason for its expected result independently of the implementation and freeze clock and scope. Add before, on and after dates for each boundary. Include a record outside the permitted scope with the same title. Compare the entire permitted output with and without that record. Do not regenerate expected output from the program under test.

## Service qualification suite to build

Create evals/service/{cases,expected,runner,reports} with versioned JSON inputs. A case records case_id, corpus_version, fixed_clock, principal_alias, initial_grants, ordered_events, request, expected_http, visible_ids, forbidden_strings, expected_status, expected_event_delta and rationale. Resolve aliases per test database. Seed through service commands except tests intentionally checking storage constraints. Run with independent connections for races and barriers before commit. Export only synthetic case IDs, configuration version, pass/fail, timings and failure class.

| Family | Minimum cases | Required contrasts |
|---|---:|---|
| Scope | 24 | Two tenants, restricted matter, revoked source, shared alias, cursor after revoke, admin without grant. Exercise detail, search, impact and export |
| Time | 18 | Effective date, late correction, review due, expiry, withdrawal and successor. Exercise the instant before, at and after |
| Evidence | 16 | Changed bytes, wrong source, missing page, ambiguous quote, translation, contradictory opinion, stale scan and draft amendment. Pair with valid references |
| Dependencies | 12 | Chain, diamond, duplicate event, cycle, hidden edge and changed dependency during approval. Exercise preview and committed state |
| Race and recovery | 12 | Two approvals, approve versus revoke, duplicate retry, crash during import, new hold and restore. Repeat each with reversed order |
| Language | 12 | English, Hindi, Arabic and Portuguese. Test original, translation and missing reviewer separately |
| Optional suggestions | 16 | Invalid spans, bad IDs, incomplete output, instruction in source, unsupported inference, changed revision, regional refusal and timeout. Pair each with an acceptable control |

Minimum 94 service cases plus 16 when assistance is in scope. These are planned counts. Distinguish unsupported features from passed cases. For every failure retain a minimal reproduction and a permanent regression. Require two independent reviewers for legal interpretations and record adjudication of disagreements. Hold disputed labels out of accuracy reporting and prevent the affected scenario from shipping as an automatic decision.

### Example evaluation

At T0 reviewer R approves an exception relying on evidence E. At T1 reader J sees it. At T2 revoke J's source grant. At T3 repeat the detail request and replay an earlier search cursor. Expect identical responses for hidden and unknown detail, a rejected stale cursor and no E metadata in browser state, telemetry or exports. An authorised reviewer still sees the original record. Separately withdraw E for everyone and verify no affected current result survives. A personal permission change must never be confused with the organisation losing its basis for reliance.

## Measurement

* Count a false current when an item requiring review, withdrawn, superseded or outside scope is presented as usable. Require zero on all mandatory fixtures. Count any leaked byte of a protected sentinel, unauthorised mutation, successful self-approval or missing mandatory event as a release blocker.
* Impact recall is unique expected visible IDs found divided by expected visible IDs. Precision divides the intersection by returned IDs. Require exact sets for deterministic cases. Empty expected sets must return empty. Never score an empty suite as success.
* For suggestions report supported claims divided by claims offered, expected facts recovered divided by labelled facts, abstention rate and reviewer corrections by language. Use a held-out group of distinct contract families. Record model, prompt and parser versions. Run five repeats per case. Block on any fabricated citation, permission failure or automatic action. Do not hide a failing language in a pooled score. Keep unsupported languages on manual review.
* Measure service response time independently from worker time and reviewer time. Capture query plans on synthetic slow cases and run B10 load checks. Compare releases on identical seeds. Provide the distribution and case-level differences alongside averages.

## Operations to implement before any real data

1. Separate development, staging and production identities, keys, storage and network policies. Deploy a signed immutable build to isolated staging. Keep storage, backups, queues, processors and logs within the approved region. Document each outbound destination and deny others. Maintain an owner and expiry for every exception.
2. Back up encrypted database and evidence versions together with policy configuration and event offsets. Restore into a dark environment, replay revocations, holds and disposal records, rebuild derived views, compare counts and sampled digests, then rerun isolation and historical replay. Record measured recovery time and last recovered event. Rehearse before launch and quarterly.
3. Roll out to an internal synthetic tenant, then an approved tenant allowlist. Keep separate switches for writes, imports, exports and suggestions. Alert on failed policy checks, queue age, missed review runs, stalled disposal, audit unavailability and failed restores. Use aggregate metrics without titles, questions, evidence, identifiers or user text.
4. On suspected disclosure, quarantine affected processing, suspend relevant sessions and jobs, preserve minimal restricted evidence and identify the affected versions, principals, regions and time range. Assign incident lead, security and privacy reviewers. Record notification decisions under the applicable agreements and rules. Never publish incident evidence in this repository.
5. For a bad status projection disable reliance displays first. Keep a maintenance state until a trusted projection has been rebuilt. Reconcile affected approvals and notify authorised reviewers through approved channels. Roll back only to a binary compatible with the stored schema. Restore into isolation if data integrity is uncertain. Require a fresh release decision after remediation.
