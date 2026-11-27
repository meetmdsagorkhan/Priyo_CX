# Saved replies finish review

## Assessment

The picker is a coherent, narrow extension of the approved evergreen inbox. It preserves the rail, separate inbox/channel groups, central conversation and disclosed contextual inspector. The in-flow panel, familiar controls, plain-text notice and unsupported-placeholder state fit the established system. No design-system revision or generated imagery is needed.

## Material findings

**Original P1: fixed.** `SavedReplies.tsx` now reads `latestInsert.current` after the native refresh. Every render supplies the current TicketDesk callback, so insertion uses the latest draft, cursor and send/uncertainty guards. A disabled transition also invalidates the pending request and clears its busy state. This removes the reviewed stale-callback path that could overwrite later draft edits or insert during a send.

No material regressions were identified in this focused source and screenshot pass. The composer is bounded and vertically scrollable at all widths, allowing longer picker/error states to remain within the workspace. Preview and composer scrolling remain distinct, and actions below their initial viewport require scrolling.

## Proposed fixes

None outstanding within this review scope. Retain the delayed-refresh edit, concurrent-send and uncertain-send drills when changing this asynchronous integration.

## Evidence/limitations

Initial review read `DESIGN.md`, `PRODUCT.md`, the Impeccable craft floor, approved concept, picker/draft sources and TicketDesk/design-system integration. Focused re-review inspected the corrected sources and `desktop-after-fix.jpg` (1575×839) / `phone-after-fix.jpg` (390×844). All five source SHA-256 values in `capture-manifest.json` match the current files. The invalid customer-overlay `phone-initial.png` was excluded.

The implementing agent reports a three-second native-read delay preserved newer Bengali draft text, inserted at the current cursor and retained private mode; a concurrent private send canceled insertion and preserved the exact draft; a deliberately truncated article response left insertion/draft disabled and unchanged after timeout, with receipt recovery available. The manifest records these drills and ordinary-agent native list/read/render, Bengali/newline, inactive-revocation and unsupported-variable checks in disposable Zammad. These execution results were supplied by that agent; this reviewer independently inspected source, hashes and recaptures, not the live browser drills or backend execution.

Loading, empty, error/retry, preview, unsupported-placeholder, disabled, Escape dismissal and focus-return paths remain present in source. Computed contrast and assistive-technology behavior were not independently measured in this pass. Screenshots and this verdict do not establish production delivery, full-catalogue completion or product acceptance.

## Disposition

**Accept this picker and integration within the approved inbox composition.** The original P1 is fixed; no material issue remains from this focused finish review. This disposition is limited to the saved-reply picker and its draft integration.
