# Decision workspace

[CodeCounsel-Memory.html](CodeCounsel-Memory.html) is a single-file offline build. Use Download raw file on GitHub and open the saved HTML locally. The build denies outbound connections. It contains only fictional data. Run `node portable.mjs` after edits. CI checks the committed file for drift and opens it directly in headless Chrome.

The API serves the demo at /ui/index.html and the test client at /ui/workspace.html. No separate host is required.

Two distinct entry points share the same accessible workspace. Both are for synthetic tests only.

* **index.html** starts the isolated fictional Arbor demo. It makes no API requests. Select the first question, expand each supporting excerpt and record a review, or search the current decisions for “renewal”. Select Birch to test an empty matter. Refresh to discard the entire session.
* **workspace.html** requires an existing same-origin test service. Serve these static files off the same HTTPS origin as /v1/me and /v1/matters on a trusted synthetic environment. A short-lived RS256 access token from the test issuer lives only in the current page's memory. Never paste production credentials. There is no automatic fallback to demo data. For integration requirements see the [service guide](../../services/api/README.md).

For an authorised demo run from this directory, use a loopback static server, for instance Python 3.12's http.server on 127.0.0.1 port 8080, then load http://127.0.0.1:8080/index.html. Serve only the required HTML, CSS and modules. Do not expose the repository root, tests, logs or secrets. Disable access logging of sensitive identifiers, set no-store response headers and send frame-ancestors 'none' via a server Content-Security-Policy header. Use Exit to clear the session.

## Handover rehearsal

1. Start on the review queue. Select a decision and open each supporting quote. Inspect effective and review dates separately from when the review was recorded. Entity, original language and reviewer-provided translation are shown beside owner, author and your roles.
2. For a pending decision from someone else, enter a reason and approve or reject after reviewing the exact version. The service checks the current grant and revision. Reopen a conflicted record to check its current state. If a write times out, reconcile it through search before retrying. A reviewer may withdraw an approved version with a reason; history remains available.
3. Choose New decision. In Arbor demo use E1 and E2 as existing evidence IDs or record new excerpts with the exact original digest. Saved evidence is a separate action from drafting. Use an explicit supported jurisdiction and language such as GB-ENG and en. Owner defaults to you and accepts another visible member ID. Create a dependency to pin its observed revision, then save and submit. Authors cannot approve their own submission.
4. History is read-only. The current status and recorded lifecycle are shown independently. A later withdrawal or a changed basis can make an earlier approval unusable. Compare any two authorised versions field by field (citations, dates, state, applicability and other changed fields) and compare two decisions case by case.
5. Choose Create revision on a published or own draft to open a pre-filled replacement with a reason; the published version stays visible until independent review. All comparisons are read-only and display server-returned values.

## Tests and boundaries

Run Node 22 or later with `node --test` then `node smoke.mjs` in this directory. The smoke check uses a disposable loopback server and a temporary headless Chrome profile at desktop and narrow widths. It exercises the synthetic UI only and runs automated accessibility checks for labels, landmarks, focus order, `aria-current`, the live region, source focus return, history/case comparison reading order and narrow-width overflow. Chrome must be installed. No npm packages are needed. `contracts.generated.mjs` is read-only generated output from `services/api/contracts/generate.py`; the client imports its route paths and read-action list. Regenerate the portable HTML with `node portable.mjs` after contract or client edits.

The dependency-free ES module pilot covers selected P01–P06 journeys against the command API: review decisions, structured entity and reviewer-provided translation, owner assignment by member ID, revisions with `base_id`, reviewer withdrawal, dependency creation pinned at the observed revision, version history comparison and case-by-case decision comparison. It does not implement a complete production web application. Owner/author labels show member IDs because the API has no member directory; full document previews remain excerpts only; the demo simulates only the visible flow with a fixed set of fictional states and cannot validate grants, actual calendar applicability or persistence. See [accessibility-audit.md](accessibility-audit.md) for the checklist and measured checks. Outstanding checks include a real test issuer browser journey, manual screen-reader testing (VoiceOver/NVDA), CSP deployment and session expiry across devices.
