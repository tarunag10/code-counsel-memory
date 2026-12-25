# Governance and suggestion reference contracts

X01 and X02 are isolated Python exercises for fictional data. Neither module registers HTTP routes, persists state, executes actions, calls providers or authenticates users. Their classes are internal values. Never construct a trusted context or job by unpacking client JSON. Run `python3.12 -m unittest test_governance test_suggestions -v` here.

## X01 · Single-writer rehearsal

Create one `Governance(tenant, matter)` per simulated scope. Supply a fresh trusted `Snapshot` on every call. Its inventory lists every affected artifact version and copy identifier. Custodians and auditors are separate grants. Times are integer seconds on a trusted clock. The policy revision identifies a previously reviewed schedule. The repository supplies each disposal eligibility timestamp. Missing eligibility blocks disposal.

1. Call `propose(snapshot, actor, action, objects, reason, prior_hold_id=...)` with a tuple of 1–100 distinct object IDs. The prior ID applies only to release_hold. Unknown objects reject the batch. A hold immediately covers the specified logical IDs across versions. A matter-wide hold in the eventual service must also cover later objects.
2. Pass the returned ID, revision and digest to `approve` with a second custodian. It checks both users against current grants and rebuilds the manifest. A release must cover the original hold exactly. Overlapping holds remain independent. Any hold transition conservatively invalidates earlier manifests across the simulated matter. Export requires both custodians to retain content access and expires 900 seconds after proposal creation. This is a test setting.
3. Internal `rehearse(snapshot, proposal_id)` repeats validation and returns a copy count only. It never deletes, releases content or issues download links. An approved state records consent, never completed disposal. `get` exposes a minimal proposal to custodians. `audit` returns successful state events to auditors without reasons or object lists. `pause()` disables new proposals and approvals while `get`, `audit` and active-hold enforcement remain available; `resume()` re-enables requests. A reference rollback preserves holds and requires fresh proposals after resume. The reference does not implement HTTP routes; example route pairs are marked `reference_only`.

## X02 · Inert suggestions

Supply only authorised, current segments in a trusted `Context`. Bind 1–8 distinct IDs at `start`. Access epoch, scope, actor, model, region, immutable versions and exact text digests must match at completion, read and review. Expiry is exclusive. Use a server-approved language code. The reference performs only a bounded syntax check.

`complete` takes a single UTF-8 JSON byte string up to 128 KiB. A response for E1 containing “😀 cap 2x.” could be

```json
{"claims":[{"kind":"fact","text":"Check the cap","language":"en","uncertain":true,"citations":[{"segment_id":"E1","start":2,"end":8,"quote":"cap 2x"}]}]}
```

Use half-open Unicode code point offsets on original text. No normalisation or UTF-16 offsets. Reject the whole message on an invalid claim, unknown key, duplicate key or invalid span. Empty claims mean abstention. A source instruction stays inert text. Exact quotes do not establish support for a conclusion.

Each operation returns an immutable job snapshot. Use the latest revision for `review`. Each index receives one attributed accept, edit or dismiss decision. Only edit accepts replacement text. Preserve original claims alongside reviewer edits. Edits need independent evidence checks before entering a normal draft. No disposition publishes a decision.

## Outstanding integration gates

Implement B08 locking, denial auditing, idempotency, complete inventory reconciliation, durable holds, encrypted storage, approved retention, immutable logs, policy-controlled region checks and restoration tests before deployment. X02 additionally needs worker cancellation, error audit, storage-level revision checks and a separately reviewed draft handoff. Python references can be forged, stale values replayed and process memory inspected. Keep both integrations disabled. Discarding the synthetic process resets the examples. Never use it as an operational hold register.
