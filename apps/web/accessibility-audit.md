# Manual accessibility audit · decision workspace

Scope: `index.html` offline demo and `workspace.html` same-origin client as served by
the synthetic service. No production data, identity provider or assistive technology
configuration is bundled. Automated checks run in `smoke.mjs` at 1440, 360 and 320 CSS
pixels and against the portable HTML. Assistive-technology passes still need a person
with the named software.

## Automated checks (`node smoke.mjs`)

- [x] Landmarks and headings: `header`, `main#main`, labelled `nav`, labelled decision
      list and detail article, one `h1` on the review workspace, no skipped heading levels
      added per view (question `h2`, sections `h3`, sub-sections `h4`).
- [x] Skip link is the first focusable element and targets `#main`.
- [x] Labels: every visible input, select and textarea has a wrapping label, `aria-label`
      or `aria-labelledby`; every visible button has a text name. Re-checked after the
      capture form opens.
- [x] Focus order: no positive `tabindex`; skip link, matter selector and workspace
      controls are in DOM order; selecting a row moves focus to `#detail`.
- [x] `aria-current="true"` is set on exactly one list row and moves when the selection
      changes.
- [x] Live region: `#status` has `role="status"`, `aria-live="polite"`,
      `aria-atomic="true"` and is focusable for error recovery.
- [x] Source excerpt toggle sets `aria-expanded`, points to its panel with
      `aria-controls`, focuses the panel on open and returns focus to the source button
      on close.
- [x] History comparison: two labelled version selectors; the diff table has caption,
      `Field / Version A / Version B` column headers with `scope="col"`, field names with
      `scope="row"`, includes changed citations, effective/review dates, state and
      applicability, and focuses the result heading. The table sits in a labelled
      scrollable group.
- [x] Case-by-case comparison: labelled decision selector, read-only table, heading focus
      after render.
- [x] Capture form: initial focus on Question; dependency fieldset has a legend; one
      dependency creator inside the form with no nested forms.
- [x] Narrow width: no document-level horizontal overflow at 360 and 320 CSS pixels.
- [x] Reduced-motion stylesheet rule is present.
- [x] Portable HTML embeds the same CSS and remains usable offline.

## Keyboard checklist (manual)

- [ ] Tab from the page start reaches the skip link, then Exit, matter selector, Review
      queue, New decision, search fields and list rows in a logical order.
- [ ] All decisions can be reached with Enter/Space only: open row, open/close each
      excerpt, submit review choices, search, switch history mode, compare versions,
      compare two decisions, start a revision, create a dependency, save draft/submit.
- [ ] Focus is always visible (3 px `#00769a` outline; `#ffcf76` in the dark header).
- [ ] History and case comparison tables scroll horizontally with keyboard when narrow
      and never hide controls.
- [ ] No dialog or menu traps focus; no hover-only content; no drag-only interaction.

Observed: automated focus order, row-selection focus, excerpt open/close focus and
comparison heading focus pass in headless Chrome. Full Tab/Shift+Tab walkthrough by a
person is still outstanding.

## Screen-reader checklist (manual)

- [ ] VoiceOver with Safari (macOS) on `index.html` and `workspace.html`.
- [ ] NVDA with Firefox (Windows) on the same journeys.
- [ ] Landmarks and headings are announced in the intended order.
- [ ] `#status` announces saved draft, saved revision, review recorded, evidence saved and
      error messages once; errors are discoverable from the focused status region.
- [ ] List rows announce question, jurisdiction, language, review date, state and
      applicability; the current row is announced as current.
- [ ] History diff is read as a table: column headers first, then row header, base value,
      compare value; unchanged fields are not mixed with changed fields.
- [ ] Translation language, translation text and reviewer ID are read with their labels;
      original language is never replaced by the translation.
- [ ] `aria-expanded` state and excerpt region are announced; closing returns to the
      source control.
- [ ] Mixed-script content (Hindi, Arabic right-to-left, Latin) is readable with the
      intended direction. Prose, excerpts and table cells use `dir="auto"`.

Observed: only headless Chrome DOM/automation checks were run on this host. VoiceOver,
NVDA, Safari and Firefox were not exercised; record versions, findings and fixes when
the manual pass is done.

## Contrast and zoom

Measured CSS colour pairs (WCAG 2.1 relative luminance):

| Pair | Ratio | Use |
|---|---|---|
| Ink `#101d37` on paper `#fdfaf5` | 16.10:1 | body text |
| Wine `#710f2b` on paper `#fdfaf5` | 11.17:1 | buttons and emphasis |
| Muted `#455066` on paper `#fdfaf5` | 7.78:1 | small metadata |
| White on ink `#101d37` | 16.76:1 | header, status bar |
| White on wine `#710f2b` | 11.63:1 | primary buttons, outcome |
| Wine on rose `#f6e6e5` | 9.62:1 | state tags, table header |
| Focus `#00769a` on paper | 4.97:1 | focus ring |
| Focus `#ffcf76` on ink | 11.52:1 | header focus ring |
| Input border `#7e7973` on white | 4.31:1 | control boundary (>3:1 non-text) |

- [ ] 200% text enlargement and 400% browser zoom keep content readable and operable.
- [ ] Forced-colours mode (`forced-colors: active`) keeps the current-row marker and
      focus visible.
- [ ] 320 CSS pixel layout is usable on a phone viewport.

Observed: 360 and 320 px width are automated; 400% zoom and forced colours were not
screenshot-tested.

## Error announcements and state changes

- [x] `#status` is a polite atomic live region; errors also move focus to it.
- [x] Client messages come from status codes only and never include backend details.
- [x] Unsaved-form navigation asks for confirmation.
- [ ] Manual screen-reader check that each write announces exactly once and that 412
      stale-revision recovery asks the user to reopen the record.

## History diff reading order

Order is caption, header row (`Field`, base version, comparison version), then one row
per changed field with a row header and base/compare values. The section heading receives
focus after comparison. Unknown or absent server fields display as “Unknown”; nothing is
recomputed in the browser. Verified by automated DOM checks; screen-reader traversal is
still a manual item.

## Known limitations

- No axe-core or automated contrast scanner is installed; checks are dependency-free
  DOM assertions plus the measured palette above.
- Screen-reader testing with VoiceOver/NVDA, 400% zoom, forced colours and RTL visual
  review remain manual and unrecorded.
- Session expiry announcement across tabs/devices, CSP deployment and a real test issuer
  browser journey remain broader rollout work.
- The comparison and history views are read-only and compare fields returned by the
  service; they do not recompute grants or applicability.
