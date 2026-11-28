# Outgoing email in new-ticket intake

Mode: Operate. Existing-surface extension of NewTicket.tsx, inheriting DESIGN.md and the approved evergreen inbox; no system-token or layout replacement.

## Direction contract

THESIS: Create a ticket and its first customer-visible email in one explicit, recoverable action.
OWN-WORLD: Preserve the evergreen rail, white ruled intake, Manrope headings, semantic controls, real Lucide icons and responsive stacked form. DESIGN.md and its sidecar remain unchanged.
STORY: Choose customer, department and priority, select outgoing email, read native-derived sender/recipient, write and optionally attach scanned files, then queue once. Clear private text/files before entering a public mode. Unknown writes offer saved-result recovery instead of automatic replay.
FIRST VIEWPORT: Existing new-ticket form, with a third native radio in First entry. Public envelope and queue-only disclosure precede the email textarea; a concrete Create ticket & queue email action remains below. Phone preserves stacked fields and scrolling access.
FORM: Code-led existing-surface extension; seed: none (pinned), user says “make sure you are following the design i approvedd.” No raster asset generation needed.
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

Acceptance scope: browser synthetic create/restore/private-draft lock; scoped desktop/phone visual review; native isolated queued first article, duplicate receipt and attachment bytes. Live SMTP delivery, actual malware scanning/updater and provider production acceptance remain separate.
