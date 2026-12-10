# Resume Priyo CX from this checkpoint

## 9 December 2026 — Top-nav redesign round 2 (branch `top-nav-redesign`, PR open into `dev`, NOT merged)

User asked for the left icon-only rail to become a top horizontal bar with labels (Zoho Desk-like), a small search, the ticket-views toggle removed, a decluttered queue toolbar, one settings entry (avatar), and discoverable admin (team/SLA/rules). Implemented in `apps/workspace/src/` (`TopBar.tsx` rewrite, `App.tsx` rail removal, `TicketDesk.tsx`/`TicketViews.tsx` toolbar, new `ui-topnav.css` last in `main.tsx`, `SetupHome.tsx` admin shortcuts) plus `tests/e2e/ui_contracts.py` evergreen-shell contract updated. Verified locally: bridge pytest **766 passed / 13 skipped / 0 failed**; frontend `npm test` **332 passed / 0 failed**; `tsc`, `npm run build`, `check:design` clean. Playwright probe vs local preview (`:8100`/`:5173`) at 1920/1440/1280/768/390: no page overflow, no rail/toggle/gear, compact search, drawer opens/closes at 768, admin pages load; SLA policy + routing rule + team created in sample data (then delete attempted). Evidence: `~/workspace/priyo-cx-team/top-nav-redesign/` (probe.py, probe.json, screenshots). Two pre-existing bugs fixed along the way because they blocked the acceptance: (1) crossing into ≤1100px left the customer panel open as a fixed modal that inerted the workspace (`TicketDesk.tsx`/`LiveChatPanel.tsx` now close it on the breakpoint crossing); (2) `.desk-stage` was not a flex column, so the desk overflowed by the 52px top bar and clipped the health strip/composer (fixed in `ui-topnav.css`, tickets route only). One pre-existing crash fixed: Setup › People crashed on seeded roles (`item.data.name` on flat records; `SetupPeople.tsx` now reads either shape). Still open / not fixed (backend, out of scope): SLA/routing delete returns 500 — `_tombstone` is called in `sla_routing.py:434,479,549` but defined only in `automation.py`/`contracts.py`, never imported; two probe SLA policies + one probe routing rule remain in the local preview only. Do NOT merge `dev` to `main`.

## 8 December 2026 — Vercel preview fix (branch `vercel-preview-fix`, PR #8 open)

The dev Vercel deployment failed to start (pydantic Settings validation:
`BRIDGE_DATABASE_URL`, `BRIDGE_WEBHOOK_SECRET`, `BRIDGE_OPERATOR_TOKEN`
missing; zero env vars set) and, deeper, the real bridge had no
`/cx/preview/session` route and no reachable Zammad, so the sign-in
gate could never open on Vercel. Fix: preview mode in the real bridge
(`BRIDGE_PREVIEW=true`) migrates a SQLite DB in `/tmp`, seeds it once
with the synthetic sample data, and serves the fake native service
in-process via `httpx.MockTransport` (`services/bridge/priyo_bridge/preview.py`;
`scripts/preview_workspace.py` is now a thin runner over the same
module, local preview behaviour unchanged). New files: `preview.py`,
`tests/test_preview_vercel.py` (8 tests), `docs/VERCEL_PREVIEW.md`.
Changed: `api.py` (lifespan migrate/seed/transport + preview session
routes), `native.py` (`mutation()` accepts same-origin Origin in
preview mode only). Verified: full bridge pytest **744 passed /
11 skipped**, workspace `npm run build` passed, uvicorn simulation
with the Vercel env vars returns `/priyo/cx/status` JSON
`preview:true`, sample session signs in as Nadia Rahman (id 3), 6
sample tickets listed. Branch `vercel-preview-fix` pushed, PR #8 open
into `dev` (head `80e72f26`, after a docs follow-up). All 5 preview-only
Vercel env vars set (`BRIDGE_DATABASE_URL`, `BRIDGE_WEBHOOK_SECRET`,
`BRIDGE_OPERATOR_TOKEN`, `BRIDGE_PREVIEW=true`, `BRIDGE_PUBLIC_ORIGIN`).
Live verified 8 Dec ~20:15 Dhaka: redeploy `dpl_2GRCB3s17DtjLmMxwoChi5GmzHed`
READY at https://priyo-gtmwrln2i-meetsagorkhans-projects.vercel.app —
`/priyo/cx/status` returns HTTP 200 JSON `preview:true`, no runtime
errors. Do NOT set env vars on production (`priyocx-one.vercel.app`
serves `main`; untouched). Still open: GitHub Actions CI on PR #8 was
not yet confirmed via available tools (only the Vercel status showed
success) — check the PR Checks tab before merging; PR #8 NOT merged
(needs user approval, as with #6/#7); live click-through of "Open
sample workspace" in a real browser still needs a human check (SSO
protection still on — the team needs Vercel access); `BRIDGE_PUBLIC_ORIGIN`
value is unverified (candidate dev-branch domain returned 404) and is
only a fallback — see `docs/VERCEL_PREVIEW.md`. Real Zammad sign-in,
live chat backend and persistence do not work on the Vercel preview by
design.

Checkpoint date: 30 November 2026, Asia/Dhaka (corrected — see Phase 0 note below; reconciled 4 December 2026). Development version: **0.3.0**. Database schema: **6 on `dev`** (Increment 1 merged, PR #1); **5 on `main`**. This is work in progress, not a completed catalogue or production release.

---

> **📦 Handover prepared: 1 December 2026**
> A full software team handover package is in [`docs/handover/`](docs/handover/). Start there if you are a new team member. The package includes: architecture summary, dev setup guide, module reference, known issues, and continuation roadmap.

---

Conversation decisions and a fresh-chat resume prompt are saved in [docs/CONVERSATION_CHECKPOINT.md](docs/CONVERSATION_CHECKPOINT.md).
## Phase 0 reconciliation — 4 December 2026 (docs-only; no code change)

This checkpoint was stale at 29 November. The corrected state below is the
30 November / 1 December state from the repo's own records
(`docs/WORK_LOG.md`, `docs/VERIFICATION.md`,
`docs/IMPLEMENTATION_STATUS.md`), reconciled here on 4 December 2026.
Counts are quoted as documented, not re-run in this phase.

- **Corrected checkpoint: 30 November 2026.** Latest documented checks:
  **237 local passed / 9 skipped, 229 pinned PostgreSQL passed,
  17 frontend passed**, production build + 36-token drift check passed;
  image **85186485b7ad** smoke passed. Schema **5** at that checkpoint.
- **1 December 2026:** handover package created at `docs/handover/`
  (documentation only, no code changes).
- **Antigravity corrections (30 November):** knowledge publication,
  erasure, migration execution and channel-adapter enablement are
  explicit **501 / not implemented**, not successes. See
  `docs/ANTIGRAVITY_REVIEW.md` and `docs/VERIFICATION.md`
  §30 November — Antigravity safety review.
- **Formal acceptance: 0 / 568 requirements.** `docs/REQUIREMENTS.json`
  now records partial states (172 requirements `partial`, the rest
  `unverified`, 0 `verified`) so the register can track work that
  exists; a partial state means implemented behaviour with evidence in
  `docs/VERIFICATION.md`, never acceptance. Modules: 0 full, 28 partial,
  4 planned-only, 2 not started (audit verdicts, 3 December 2026).
- **Architecture (confirmed by the user 4 December 2026): keep Zammad
  7.3.0** as the foundation. Scope decisions D1–D12 and the phased
  roadmap are in the team package (`AUDIT.md`,
  `ARCHITECTURE_DECISION.md`, `ROADMAP.md`); modules 23, 27, 28, 30, 32
  are removed as build targets (D1–D4/D6), module 8 deferred (D5)
  — all remain in the record.
- **Increment 1 — native conflict handling — merged into `dev`** (PR #1,
  merge commit `8452cfd649e44c2faccd282c1454e78ce4bac69d`, 4 December 2026).
  Schema is now **6 on `dev`**. CI passed on the merged head: both
  verify.yml runs green (PR run 47174214453; branch-push run 47174200195),
  Python 3.13 and 3.14 — pytest, PostgreSQL, Docker build + smoke, native
  Zammad (`--with-chat`, 3.13), frontend build, Caddy validation. See
  `docs/VERIFICATION.md` §4 December — Increment 1. `main` is still
  `d67df1c1` and is not touched: all work goes to `dev` via increment
  branches + PRs; `dev` merges to `main` only once, at project completion,
  with the user's explicit approval.
- **Commercial status: Not approved.** No production deployment, no live
  channel, no domain or provider credentials supplied.

## Start here — instructions for the next coding session

> Continue the existing Priyo CX implementation. Read AGENTS.md, this file, PRODUCT.md, and docs/WORK_LOG.md first. Preserve the user's Zoho Desk reference and all 34 modules/568 requirements. Resume the unfinished ticket-first workspace work listed below; do not restart architecture research, revert to the old operations-first interface, claim the full product is ready, or stop at a plan. Inspect the current source and run the documented checks. Keep the user informed while implementing and testing.

The private repository is **https://github.com/meetmdsagorkhan/Priyo_CX** (verified private, account meetmdsagorkhan). The full source was published to `main` through the GitHub connector; its Git tree exactly matched the local checkpoint. Local `main` and `origin/main` were aligned to the published history, with earlier local commits preserved on `local-prepublication`. The initial full-source publication is `6c212a22362595116f35222fb26d4adec451832e`; subsequent commits update this handoff. GitHub connector access works; command-line Git credentials are not configured on this machine. Use the connector for further publication or authenticate Git normally before pushing. Never expose tokens in chat or files. The portable bundle remains a fallback.

## Product decisions already settled

- Internal Priyo System use, not selling workspaces to other businesses.
- All channels and all original catalogue features stay in scope.
- Zammad 7.3.0 core + Python/FastAPI extension API + React/TypeScript agent desk, on one public origin.
- **Zoho Desk is the principal UI/workflow reference.** Ticket/conversation work comes first; operations are supporting tools.
- User owns a domain and will arrange adequate hosting. Actual hostname and production/provider credentials are still unavailable. No real channel or production deployment has occurred.

Progress accounting: [docs/PROGRESS.md](docs/PROGRESS.md) explains why the generated unverified catalogue is not an implementation percentage. A requirement-level acceptance reconciliation remains open.

## What currently exists

- Workspace attachments on existing tickets and on a new ticket’s private first note use the native user session for article access and writes. File scans gate uploads and downloads. Private notes and configured email stay separate, with one UUID receipt per native write. Email acknowledgement remains queued. The preview has a synthetic fixture, and production needs a private clamd endpoint.

- Pinned official Zammad deployment foundation, Caddy HTTPS edge, separate extension PostgreSQL, schema migration, signed metadata ingress, leased retry worker and recovery tooling.
- Six persisted extension workflow areas: incidents, ordered approvals, conditional forms and schema snapshots, acyclic guided sessions, weighted quality reviews and timezone-safe shift coverage. These are partial catalogue implementations, not completion of six entire modules.
- New primary UI: **Tickets / Customers / Knowledge / Operations / Reports**. Compact product navigation, ticket views, split conversation and table layouts, customer panel, native status/priority/group/owner changes, private-note and configured-email composers. Operations reside inside the same shell.
- `services/bridge/priyo_bridge/inbox.py`: native scoped ticket search and detail, safe HTML-to-text conversation, customer search, native mutations with CSRF, durable message request receipts, count reports and permission-scoped knowledge asset readers.
- `NativeAction` stores only request fingerprint/status/article reference. Message bodies remain native in Zammad. Unknown outcomes block automatic retry.
- New-ticket creation uses existing customers, writable groups, priority and private-note/incoming-phone first entries. Creation receipts recover confirmed writes without replay; unconfirmed creation uses ticket_id=0 until its native ID is known. NewTicket.tsx keeps per-user session drafts.
- New draft handling keeps per-user/per-ticket body and mode in sessionStorage and preserves in-progress request IDs. Recent fixes prevent a private-note draft silently becoming an email and prevent cross-ticket async response confusion.
- Customer and operations case links were recently changed to remain within the app, with ticket/group context prefilled in supporting workflows. Customer-history filtering and the approval-to-ticket return link were verified in the synthetic browser preview on 26 November. Other workflow prefills still need verification.

## Current verification evidence

- Scanner freshness follow-up (27 Nov): before each file request, VERSION must confirm a loaded database within seven days and at most five minutes in the future; missing/malformed/unframed metadata fails closed before bytes leave the bridge. Scanner TZ is UTC. **87 local passed/5 skips; 77 pinned PostgreSQL passed**. Actual ClamAV plus native attachment test passed with this gate; cleanup confirmed. Exact rendered scanner service started and passed clean/EICAR/unprivileged-process checks. FreshClam could not complete within 240 seconds: repeated timeout (28) downloading daily-28192.cdiff and daily.cvd from database.clamav.net; updater/reload remains unqualified. See OPERATIONS.md and test_scanner_profile.py.

- Active increment (27 Nov): live chat under Tickets, actual ClamAV qualification and opt-in scanner service. Current checks: **75 local passed/5 skips**, **65 pinned PostgreSQL passed**, **10 frontend passed/build passed**. Actual daemon clean/EICAR/ZIP/size/unavailable + native private-file round trip passed. Scoped UI fix reviewer resolved message discovery. Fresh native --with-chat probe passed after the power cut, including two-way Bengali messages, acknowledgement/history and visitor reconnect; scoped cleanup confirmed. Rebuilt image and packaged smoke passed. Production widget, updater and provider acceptance remain separate.

- Home-machine follow-up: **73 local passed / 5 skipped**, **64 pinned PostgreSQL passed**, **5 frontend tests passed**, production build passed. Browser completed private first-note creation, incoming-call visibility lock, post-commit response interruption, receipt recovery without replay, one matching ticket and identical downloaded bytes. A newly added 60-second response/body deadline exposes recovery without reload; the second real browser drill passed. Disposable Zammad 7.3.0 attachment bytes/deduplication/customer denial and prior integration checks passed; cleanup confirmed. Fixture scanner only. See docs/VERIFICATION.md for final packaged smoke.

- The private first-note increment passed 72 local tests (5 skips), a frontend production build and a synthetic preview HTTP round trip with duplicate-ticket protection. The rebuilt image for the first-note code passed the Docker smoke check on this computer. See docs/VERIFICATION.md for the qualification scope.
- The preceding attachment increment passed 70 local tests (5 skips) and all 62 bridge tests against a disposable least-privileged PostgreSQL 15 database. It also passed the frontend build and a headless Edge preview covering download bytes, note visibility, public sample email, WhatsApp gating and interrupted-response receipt recovery. See docs/VERIFICATION.md for test details and Docker limits. The real Zammad and earlier packaged-image checks below apply to the previous source checkpoint.

- Earlier-checkpoint Python suite: **60 passed, 5 skipped**; PostgreSQL suite: **52 passed**, including simultaneous message/ticket writes, actor-private receipt access, ambiguous/malformed native success recovery, and permission boundaries.
- Frontend production build passed after reviewer fixes. Nine desktop/phone/normal-window captures and exact source hashes are in `.impeccable/review/desk-capture-manifest.json`. The refreshed agent-desk verdict and design system apply only to reviewed implemented surfaces.
- Real disposable Zammad 7.3.0 passed setup/session/bootstrap/incident/signed-event/worker paths plus private note, ticket creation/replay, recorded incoming call, receipt recovery, priority/report counts and populated English knowledge editor/reader/public/internal/draft/revocation checks. Real multilingual qualification remains open.
- Synthetic browser checks passed new-ticket creation and draft reload, email/private visibility persistence, knowledge reading/back, report-to-queue filters, customer history, phone conversation and keyboard-protected navigation/customer overlays. No live channel delivery or browser network-interruption qualification is claimed.
- Final packaged-image result is recorded in docs/VERIFICATION.md. Rebuild whenever source changes afterward. Test warning: upstream Starlette recommends httpx2; runtime behavior is unaffected by this observed development warning.

## Active user steering — modern workspace and full Zoho Desk benchmark

Approved design handoff (27 November): the user approved the refined reference-led inbox and requested a complete reusable design system plus every original catalogue and Zoho Desk capability. `DESIGN.md`, `.impeccable/design.json`, AGENTS.md and `apps/workspace/src/design-system.css` now govern new UI. The running app has one full-height evergreen rail, queue-local search, edge-to-edge conversation, rounded composer and customer inspector. Public/private states and duplicate-write recovery remain distinct. The approved static concept is `.impeccable/mocks/decision/reference-inbox.html`; illustrative channel counts/actions are not implementation proof. The former studies and unapproved partial layout were superseded.

**User correction on 28 November:** Live chat belongs under a labeled Channels group. Shared `InboxNavigation.tsx` now keeps Ticket views / Channels / Departments consistent in both tickets and live chat; the selected channel remains visible. Phone drawer opening/reselection/dismissal passed in the synthetic browser. Compact editable profile rows and separate contact details now better match the approved reference. `DESIGN.md` colors generate `design-tokens.css`; `npm run build` rejects drift. Review verdict/captures are under `.impeccable/review/approved-system/`.

`docs/FEATURE_SCOPE.md` preserves all 34 modules/568 original IDs and wording. `docs/ZOHO_PARITY.json` adds 44 source-linked capability families with candidate catalogue links and acceptance gates. These are targets, not completed features; the full vendor-row/edition equivalence audit remains open. Enterprise is the visible top public benchmark, while comparison markup's Ultimate column is still ambiguous. Latest frontend build, ten frontend tests, color-token drift check and 101 local tests/6 skips passed. Scoped visual review passed after corrections; rebuilt image 9e2e6f0550df passed packaged smoke. No PostgreSQL/native/provider requalification is claimed for this UI-only increment.

Customer intake source is implemented with schema 4: ordinary native agent creates a customer-only contact, per-actor receipt, duplicate protection, explicit uncertain recovery, no direct invitation/password/organization input. Current checks: 101 local passed/6 skipped, 92 pinned PostgreSQL passed, frontend build passed, packaged smoke passed; complete disposable native --with-chat passed including ordinary-agent customer creation/duplicate/private receipt and prior ticket/chat checks. Scoped cleanup confirmed. Synthetic directory creation passed; inline-ticket browser submission, customer response-interruption recovery and visual finish review remain unfinished. Current customer UI is provisional pending the requested redesign. Run the explicit migration before updating a persistent environment.

Inline customer recovery follow-up (28 Nov): browser creation inside a new ticket, interrupted customer response, reload recovery, private first-note attachment/visibility lock, interrupted ticket response/deadline recovery, unique records and matching download bytes passed in the synthetic preview. Pending customer intake now reopens automatically after reload. Local102 passed/6 skips, frontend10/build passed, pinned PostgreSQL92 passed and rebuilt image1d1aa11d4f15 smoke passed. This resolves the inline synthetic recovery check; comprehensive visual, native/provider and production acceptance remains separate.

Saved replies follow-up (28 Nov): native Text module picker in the approved composer, department filtering, bounded paginated name/keyword search, safe common placeholders, plain-text preview and insertion into the current draft. No automatic send or visibility change. Latest107 local passed/6 skips,96 pinned PostgreSQL passed,13 frontend/build passed; real disposable Zammad ordinary-agent rendering/revocation and prior integration tests passed with fixture scanner and scoped cleanup. First native search403 was resolved by using agent-authorized index/read APIs without expanding permissions. Delayed draft-edit, concurrent-send and uncertain-write browser checks passed; scoped review resolved the insertion callback race. Final image ecc1c37c9172 smoke result is in VERIFICATION.md. Full catalogue/Zoho and live-provider qualification remain unfinished.

## 28 November — composer knowledge insertion

Added case-scoped native knowledge search/preview/insertion beside saved replies in the approved composer. Email mode exposes only currently published public articles; internal/draft/future-public content remains private-note-only, archived content is excluded. Native access and publication are checked again before insertion. Plain text preserves the current draft/selection. Inserting internal content marks the draft private, disables public mode and survives reload; explicitly clearing the draft or a confirmed send removes that conservative marker. This is a composer safeguard, not a general DLP implementation.

Validation: **113 local passed/6 skipped; 102 pinned PostgreSQL passed; 15 frontend tests passed; production build passed**. Disposable Zammad passed the new public/internal insertion assertions plus prior session/customer/ticket/attachment/saved-reply/knowledge checks; fixture scanner only; exact project cleanup confirmed. Browser verified private insertion, reload lock, explicit clear, public-only library, public insertion without sending and phone containment. Scoped review found public preview labels using private amber; fixed with separate info/public and amber/private treatment and fresh captures. Final image **c84b31021855** passed packaged smoke. Full knowledge authoring/multilingual qualification, live-provider delivery, scanner updater and full catalogue acceptance remain open.

## 28 November — assignment eligibility qualification

Explicit owner changes now use native ticket-overview department dependencies (direct and role-group full access). Invalid/revoked assignees return422 before a native write; unavailable/malformed metadata fails closed. Unassign remains available. No new native privileges or schema change.

**118 local passed/6 skipped; 107 pinned PostgreSQL passed**. Corrected disposable native run passed ordinary-agent assignment, full-group access revocation rejection, already-stale priority rejection with unchanged priority, and the preceding full customer/ticket/attachment/saved-reply/knowledge/session/event suite. Fixture scanner only; scoped project and volume cleanup confirmed. The first native run passed assignment but its test incorrectly attempted a ticket read after revoking the same actor's access; it failed on a non-ticket response and cleaned up. Rerun uses a still-authorized supervisor to check the revoked target. No production permission was expanded.

Native conflict limitation remains: the bridge timestamp precheck is not atomic with the native update. Pinned native controller locking does not compare an expected revision inside the lock. Stronger native concurrency protection remains unfinished. Frontend15/build and approved design evidence are unchanged from the knowledge checkpoint; this increment changes backend eligibility and synthetic/native test support only.

## Immediate next work, in order

1. Read the latest implementation status and verification record; inspect the private remote head before changing or publishing to avoid overwriting work from another computer.
2. Continue channel qualification and agent workflow implementation from docs/DELIVERY_PLAN.md and docs/REQUIREMENTS.json. The new-ticket flow supports an existing customer with a private note and optional attachments, or an incoming-call record. Customer creation and synthetic inline browser recovery are qualified. Explicit outgoing-email creation now has isolated native queued/attachment evidence; live SMTP delivery and dialing remain open.
3. Continue scanner deployment/updater and live-provider qualification; consult the current disposable Zammad result in docs/VERIFICATION.md. The desk supports scanned private-note and configured email attachments on existing tickets and on the private first note of a new ticket. Finish native and provider media qualification, delivery reconciliation and quarantine/retention. See docs/CHANNEL_MATRIX.md and docs/OPERATIONS.md.
4. Native conflict handling is complete in `dev` (Increment 1, PR #1, schema 6 — see Phase 0 note above; detection, not atomicity). Remaining: real multilingual knowledge and browser dispatch interruption/recovery. Native REST update in pinned Zammad 7.3.0 has no observed compare-and-swap check inside its ticket lock; the bridge timestamp precheck does not close the read/write race. Do not pass updated_at as a supposed CAS token or claim atomic conflict protection. Explicit-owner eligibility now uses native direct/role-group resolution; qualification is recorded below. Expand knowledge authoring and reporting as defined by the original catalogue.
5. Continue remaining automation, routing, AI, campaign/consent, surveys, coaching, workforce and admin features with individual acceptance evidence. Keep all original requirements; do not count navigation as implementation.
6. Run appropriate checks, rebuild and smoke the exact image, update this handoff and publish coherent checkpoints. Provider accounts, the actual domain/server and production recovery/security qualification remain necessary before day-one internal deployment.

## Important remaining gaps

The complete product is unfinished. Among the open work: full channel composer/dispatch coverage (current custom composer supports private notes and configured email; other native channels still need qualification), media/receipts/reconciliation, advanced automation/routing, AI, campaign/consent, surveys, coaching, workforce, complete analytics/admin integration, populated native knowledge editing, retention/privacy, attachment safety, recovery drills, load/security/accessibility qualification and individual acceptance of all catalogue requirements. Production/provider configuration is also outstanding.

## Office setup

Install Git, Python 3.13+ with venv, Node.js 22 with npm, and Docker Engine/Compose for container tests. Dependency versions are locked. Skills folders and optional upstream source checkouts from the original computer are not required to run the application.

From a private remote:

```bash
git clone https://github.com/meetmdsagorkhan/Priyo_CX.git Priyo_CX
cd Priyo_CX
git status
cat CONTINUE.md
```

From the portable Git bundle instead:

```bash
git clone /path/to/priyo-cx-office-checkpoint.bundle Priyo_CX
cd Priyo_CX
```

Create a fresh local environment (do not copy the old machine's venv):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r services/bridge/requirements-dev.txt
npm --prefix apps/workspace ci
.venv/bin/python -m pytest -q
npm --prefix apps/workspace test
npm --prefix apps/workspace run build
```

Windows PowerShell uses `.venv\Scripts\python.exe` instead of `.venv/bin/python` and `py -3.13 -m venv .venv` if needed. If the machine already defines Python environment variables for another application, use `py -3.14 -I -m venv .venv` and `.venv\Scripts\python.exe -E` to isolate Priyo CX without changing machine settings. Docker test scripts use Python subprocess APIs; production instructions assume a Linux host.

Start the synthetic preview in two terminals:

```bash
.venv/bin/python scripts/preview_workspace.py
```

```bash
npm --prefix apps/workspace run dev
```

Open `http://127.0.0.1:5173/priyo/workspace/#tickets`. If signed out, choose **Open sample workspace**. This localhost address refers to the computer running the servers; it is not a remotely hosted deployment. The preview is disposable and will not carry sample edits between computers. Ticket #10430 includes a synthetic text file you can download and reattach. The preview accepts only those fixture bytes and uses a local scanner stub.

For real integration checks:

```bash
docker build -f services/bridge/Dockerfile -t priyo-cx/bridge:0.3.0 .
.venv/bin/python scripts/smoke_bridge.py
.venv/bin/python scripts/test_postgres.py
.venv/bin/python scripts/test_native.py
```

On the original laptop Docker build DNS needed `--network=host` **at build time only**. Use the normal build first on a new machine. The native test can take several minutes and creates/removes only its random disposable Docker project. Do not interrupt it by deleting unrelated containers or volumes.

## Source map

- `apps/workspace/src/App.tsx`: shared shell and primary navigation.
- `TicketDesk.tsx`, `deskTypes.ts`, `desk.css`, `useModalPanel.ts`: primary desk and responsive customer panel.
- `Customers.tsx`, `Knowledge.tsx`, `Reports.tsx`: integrated supporting screens.
- `Operations.tsx`, `Editor.tsx`, `Detail.tsx`, `styles.css`: preserved operations workflows.
- `services/bridge/priyo_bridge/inbox.py`, `native.py`: native desk API/session authorization.
- `db.py`, `migrate.py`: additive schema and request receipts.
- `services/bridge/tests/test_inbox.py`: new desk boundary/dispatch tests.
- `scripts/test_native.py`: real upstream qualification, synthetic data only.
- `scripts/preview_workspace.py`: fake native service plus ephemeral preview database.
- `deploy/upstream/PROVENANCE.json`: exact upstream origin/commit; optional `vendor/` checkouts are not portable dependencies.

No `.env`, real credentials, customer databases, backups, node_modules, venv, Docker volumes or browser sessions are part of the checkpoint. Recreate local environments; supply production secrets separately when production onboarding is authorized.

Assignment follow-through: final image **adbbf6dfdae0** passed packaged smoke. Local preview restarted from the latest source and readiness returned200. Disposable native run completed and removed only its exact project/volumes; unrelated services retained.

### 28 November — Open / Pending / Closed queues

User requested replacing the queue's Mine tab with Pending. Added a real pending view for both native pending reminder and pending action; Open now selects new/open only and the open report query/label matches. Shared ticket navigation includes Pending, while My open tickets remains an owner-filtered sidebar view. Synthetic native search now distinguishes pending correctly. Browser confirmed open4/pending1/closed1 sample queues and selected tab.119 local passed/6 skips,108 pinned PostgreSQL passed, production build passed. Native/provider requalification is not claimed for this filter change. Customer-facing portal/help-center/chat and ticket tracking remain in scope; current custom build focuses primarily on agent workflows and the full portal is unfinished.

Queue-filter package: final image61247b4d5c52 built and passed packaged smoke; no live/native provider qualification was performed for this filter-only change.

### 28 November — channel-source navigation qualification

Resumed from7cba6bc with clean working tree and matching private main. Shared InboxNavigation now exposes native ticket-source filters for Email, WhatsApp, Facebook feed, Messenger, Telegram, SMS, Phone, Web forms and X alongside the dedicated Live chat workspace. All ticket sources clears the filter; quick status tabs preserve source and department/customer context. Filters use creation channel, distinct from the latest inbound article. The list does not establish connected accounts or live delivery; all original channels remain targets.

Initial Lucene creation-channel search passed mocks but missed the real recorded-call fixture with Elasticsearch disabled. Disposable test cleanup completed. Pinned native CanSearch source showed database search treats query as text; corrected source filtering to native structured selectors with IDs from current session assets, including state/owner/department/customer filters. No hard-coded seed IDs or extra native privilege. Native corrected rerun is being followed through. Local120 passed/6 skips, pinned PostgreSQL109 passed, frontend15/build passed.

Browser checked WhatsApp1/Email2/Facebook1 sample source queues, Facebook Open empty and Closed1, all-source reset6, shared Live chat links,390px phone selection/dismissal and no horizontal overflow. Independent finish review found fallback brand glyphs and scrolling-away phone Close. Both corrected in one batch; focused verdict ship covers only those fixes. Added integrity-verified Simple Icons16.0.0 brand vectors, attribution/provenance and a sticky44px close with returned focus. Approved design files preserved. No provider connection or production deployment performed.

Channel-source follow-through: corrected disposable Zammad rerun passed native source IDs/structured selector, phone inclusion, note exclusion and closed/open composition, followed by the full prior session/customer/ticket/attachment/saved-reply/knowledge/event suite. Fixture scanner only. Exact project and volumes removed. Current120 local passed/6 skips,109 pinned PostgreSQL passed,15 frontend/build passed. Focused review scored its two UI fixes resolved. The pre-existing non-source queues/reports still use textual field queries; their SQL-fallback behavior needs separate normalization/qualification. Production indexed search and source-filter conditions are distinct execution paths; do not infer general SQL fallback correctness from this source test.

Final channel-navigation image22a75a519ee3 passed packaged smoke (explicit migration, nonroot/read-only runtime, readiness, compiled workspace/source manifest and signed event/worker).

### 28 November — native queue/report SQL fallback follow-up

Extended the source-filter correction to every preset queue and report count. A shared structured-selector builder resolves current native state IDs, composes owner/priority/customer/department/source constraints and keeps pagination/sorting server-side. Exact id:123 lookup becomes a structured ticket ID selector; plain search text remains native text search. Reports reuse one metadata read and the identical queue selector; unavailable metadata and invalid/negative counts fail closed. No frontend/design/schema or dispatch changes. Local122 passed/6 skips and pinned PostgreSQL111 passed. Disposable native count-vs-queue/exact-case verification is being followed to completion.

SQL-selector follow-through: real disposable native rerun passed report/queue count parity for open, unassigned, high-priority and closed plus exact-case ID lookup, source phone/note isolation and open/closed composition, and the full prior native suite. Fixture scanner only; exact test project/volumes removed. Local122 passed/6 skips, pinned PostgreSQL111 passed. Native and packaged smoke passed on imagebfcecd817307. Frontend/design unchanged fromc60add6; its15 frontend/build and focused visual verdict remain scoped to that UI. Synthetic browser report counts4/1/2/1 matched the sample fixtures. This resolves the documented preset-queue/report SQL-fallback gap; general Lucene-only advanced text syntax still depends on native indexed search. No live provider, production scanner updater, customer portal or full catalogue acceptance is implied.

Final structured-queue package4d58fcb28f2f passed packaged smoke. Full native test used identical runtime source in the preceding package; final rebuild adds checkpoint documentation to its source download.


### 28 November — outgoing email as a new ticket’s first entry

Continued from clean local/published8acf0f1 with matching private origin main. New-ticket intake supports an explicit Outgoing email first entry, native-derived department sender and customer recipient, open native ticket state and scanned attachments. Sender eligibility is permission-scoped, refreshed per department and checked again at submission. Invalid/multiple/control-bearing envelopes and subject controls fail before a write reservation. The ticket, public first article and files share the existing creation UUID/atomic dispatch claim; unknown outcomes never automatically replay. An agent-initiated email remains eligible for follow-up email until a different customer inbound channel takes precedence. Private body/files must be cleared before choosing a public first-entry mode; public/private entries remain distinct.

Approved evergreen composition and tokens preserved. Added a third Lucide radio choice with explicit native envelope and queued-not-delivered language; phone labels now have44px targets. Independent fresh finish review requested one phone touch-target fix; focused verdict ship scores that finding resolved only. Captures/source hashes and scoped verdict are under .impeccable/review/outgoing-ticket-email/. No broader design-system or production approval implied.

Local135 passed/6 skips, pinned PostgreSQL124 passed, frontend15/build passed on initial source; additional email-specific concurrency/scan tests are being finalized. Disposable real Zammad completed ordinary-agent first email, native public envelope, duplicate receipt, follow-up eligibility and byte-identical scanned attachment download, plus the prior full session/customer/ticket/knowledge/report/event suite. Fixture scanner only. No scheduler ran; isolated synthetic .invalid sender/recipient and a loopback/discard SMTP fixture qualify stored/queued behavior, not delivery. Exact test project and volumes removed; unrelated services preserved. Initial imagef0fe0bdd90b2 passed packaged smoke; final corrected UI package and browser interrupted-response drill are being followed through.


Outgoing-email browser follow-through: synthetic public first email with sample attachment passed. The opt-in preview truncated its committed creation response; the60-second response/body deadline exposed locked uncertain state and Check saved result recovered ticket107 without replay. Title search returned exactly one ticket and its single first email; downloaded fixture bytes matched. Private-draft mode lock, email/Bengali draft reload, native envelope and390px layout/no horizontal overflow passed. Final local136 passed/7 skips, pinned PostgreSQL126 passed (including concurrent first-email creation) and frontend15/build passed. Corrected image989a8cab90e6 is being qualified by final native/smoke runs; final verdict/documentation synchronization follows.


Final outgoing-email follow-through: corrected runtime image989a8cab90e6 passed packaged smoke and a fresh complete disposable native run, including the explicit queued API response, ordinary-agent native first email/attachment bytes/duplicate receipt and preceding full native suite. Exact disposable project/volumes were removed.136 local passed/7 skips,126 pinned PostgreSQL passed,15 frontend passed/build passed. The latest source is running in the normal synthetic preview with interruption disabled; readiness200 and queued response/duplicate lookup passed after restart. Final documentation/source-package rebuild and smoke results are recorded in this checkpoint's Git commit message. There are no unfinished validation runs for this increment. Live SMTP/provider delivery, real scanner updater, production onboarding, full customer portal and the remaining catalogue/Zoho benchmark requirements remain open. Continue from the Immediate next work list; do not interpret this workflow checkpoint as full product completion.


### 28 November — native email attempt status and safe refresh

Continued directly from c689705. Conversation messages now expose a narrow delivery summary for public outgoing native email only. Native success means mail-transport acceptance, not recipient delivery/read. Native fail identifies the last failed attempt and warns that native retries may still occur; absent/invalid metadata remains unconfirmed. Attempt counts and timezone-qualified update timestamps are bounded; raw preference diagnostics are omitted. Native article text retains its existing authorization. No Priyo resend endpoint, automatic retry, provider delivery claim or schema change was added.

The approved conversation displays compact Lucide status metadata and a read-only header refresh on desktop/phone. Refresh retains the draft, current history and focus while reading, rejects stale cross-ticket responses, marks refresh errors as potentially stale and clears the conversation on401/403/404. Browser fixtures showed failed/transport-accepted/unconfirmed states, no status on private notes or customer inbound messages,44px phone refresh and preserved draft/focus/article count. Success/failure screenshots are explicitly synthetic fixtures, not mail delivery evidence.

152 local passed/7 skips;142 pinned PostgreSQL passed;15 frontend passed and production build passed. Disposable Zammad used only its loopback/discard SMTP fixture and synthetic .invalid accounts to execute a deliberately failed native email job. Refreshed metadata reported attempt_failed with an attempt count, and the ordinary-agent/case/attachment/knowledge/report/event suite passed. Fixture scanner only; exact project and volumes removed. Runtime imagee552e645ce06 passed packaged smoke; final UI/source-package smoke and independent visual review follow below. Live successful mail-transport acceptance, recipient delivery/read/provider reconciliation and production onboarding remain open.


Email-status follow-through: the complete disposable native run passed, including actual loopback-only SMTP failure metadata, ordinary-agent first-email/file/duplicate checks and the preceding full suite; exact cleanup confirmed. Independent fresh UI review returned ship at the reviewed extension scope across all five desktop/phone state captures. No DESIGN.md or sidecar change.152 local passed/7 skips,142 pinned PostgreSQL passed,15 frontend/build passed. The final documentation/source-package image and smoke result are recorded in this checkpoint's commit message. Normal preview restored with unconfirmed default metadata. This checkpoint is a saved work milestone; continue directly into the customer self-service access boundary rather than treating the remaining product scope as complete.


### 28 November — customer portal access boundary in progress

Resumed after the usage interruption from published484967e, preserving local portal changes. Added a separate customer-session dependency with a fixed ticket.customer gate; staff routes retain their fixed ticket.agent gate. The personal read API limits tickets to the current customer, omits non-public articles and staff metadata, and rechecks public-file membership/ownership before the shared bounded scanner/download path. Local156 passed/7 skips and pinned PostgreSQL146 passed before interruption; these are mocked boundary checks, not complete portal acceptance.

The first disposable native portal run passed the preceding suite but failed before portal assertions: direct native POST /api/v1/ticket_articles returned422 while creating the public attachment fixture. Pinned CreatesTicketArticles requires mime-type, filename and data on direct attachment payloads; the fixture omitted mime-type. Its exact test project and volumes were removed. Corrected only the synthetic public/private native fixture to include text/plain; rerun is pending. All unrelated services/volumes are preserved. Read APIs are source in progress, not a complete customer website or live production acceptance. Continue from this correction, follow the rerun to completion, then implement the next portal workflow.


Portal permission diagnosis: corrected MIME fixture reached customer authorization and found the actual Zammad customer Role field scope returns permission_ids, not expanded permission names. A direct disposable authenticated probe confirmed current user4/role3 and live signshow Permission assets; no hard-coded IDs were added. The dependency now resolves only the current role's IDs against the same authenticated session catalogue, verifies the session user matches, excludes inactive permissions and fails closed for malformed/missing/mismatched metadata. Staff routes retain their fixed gate. Additional strict account/role/attachment metadata checks prevent invalid shapes from reaching downloads or writes.180 local passed/7 skips;170 PostgreSQL and a fresh complete native rerun are pending. Runtime candidatea314ab2ee5be is being qualified. The earlier native run's exact project/volumes were removed; unrelated Immich services remain untouched.


### 28 November — customer personal-read boundary qualified

The corrected complete disposable Zammad7.3.0 run passed customer session authorization, personal queue/history, byte-identical public-file download, private article/file exclusion, actual shared-organization native access versus personal-portal404, and immediate ownership revocation. Staff routes stayed denied to the customer. The preceding full ordinary-agent assignment/customer-intake/ticket/email-attempt/attachment/saved-reply/knowledge/report/signed-event/worker suite also passed. Fixture-only scanner; no live customer/provider messages or production deployment. Exact projectpriyo-native-test-110d9dfe60 and its disposable volumes were removed; unrelated Immich services stayed running. A separate HTTP probe also passed customer authorization and staff denial through rebuilt containera314ab2ee5be.

Final runtime checks:180 local passed/7 skips;170 pinned PostgreSQL passed; frontend production build passed; imagea314ab2ee5be packaged smoke passed. No frontend/design or schema change in this increment. Native customer Role responses intentionally replace permission names with IDs; these now resolve against the matching authenticated session's live Permission catalogue, excluding inactive permissions, rather than relying on the over-permissive earlier mock. Initial fixture422 and customer authorization failures are resolved and retained above as diagnostic history. The final documentation/source-package rebuild and smoke result are recorded in this checkpoint's commit message.

Next unfinished implementation: build customer ticket creation/public reply and actor-private uncertain-result recovery over native customer policy, including scanned files and concurrent duplicate protection; qualify the paired agent public response before exposing a customer composer. Then implement the customer website using the approved shared design system, secure native sign-in, personal request list/detail/file flow, responsive/loading/empty/error states and real browser acceptance. No custom customer website, mutation route, registration/recovery acceptance or full self-service module is claimed by this read API. Keep advancing remaining catalogue/channel requirements; this checkpoint is not product completion.


### 28 November — customer public reply API in progress

Continued implementation after publishingc741979. Customer follow-ups use a fixed public native web article, current personal-ticket authorization, native CSRF and scanned bounded files. A deterministic UUID namespace separates customer reply receipts from ordinary staff request IDs without changing schema4. Actor/case/fingerprint checks and an atomic pending-to-sending claim protect one article plus files; ambiguous/invalid native confirmations become unknown and never automatically replay. Receipt reads recheck ownership and the posted article's public visibility/current author. No message body is stored in extension receipts. Explicit agent modeweb records a public native response only for writable web conversations; private-note/email modes stay separate. No customer or agent web composer UI has been exposed by this API-only increment.

190 local passed/8 skips;181 pinned PostgreSQL passed, including concurrent customer replies. Runtime candidate5a58b250e97f passed packaged smoke. A fresh complete disposable native run is in progress to qualify customer reply/file/duplicate/receipt plus an ordinary-agent public response and ownership revocation. Follow it to result; do not infer native success from mocks. No production/customer send, full portal UI or live media delivery is claimed.


Customer reply follow-through: the complete disposable native run passed customer public web reply with scanned file, identical downloaded bytes, one article on duplicate replay, saved-result recovery, an ordinary-agent public web response, public history visibility and receipt revocation after ownership change. The preceding complete native suite passed; fixture scanner only. Exact projectpriyo-native-test-f7f0a50327 and its disposable volumes were removed.190 local passed/8 skips;181 pinned PostgreSQL passed, including concurrent duplicate dispatch. Runtime5a58b250e97f passed packaged smoke. Final documentation/source-package rebuild and smoke are recorded in the commit message. No schema or frontend change; all existing private/email modes remain distinct. These API checks do not qualify browser writes, notifications or live provider delivery.

Active next work: integrate an explicit public web response mode into the approved agent composer with private-draft locks, per-user/case drafts and uncertain-result recovery; then build the customer-facing request history/reply website and request creation. Public web API capability is available, but its UI is deliberately not enabled yet. Browser automation could not reconnect to the existing browser error page because its URL protocol was blocked; the user was asked to open the healthy local preview URL in that existing tab. Do not work around that browser denial. The preview server is healthy, but browser validation of the next UI change still needs the restored tab. All34 modules/568 original requirements and the additive Zoho benchmark remain targets.


### 28 November — explicit agent web composer qualified

The approved existing composer now offers Web reply for eligible native web conversations, explicit Email reply and Private note labels, public request-history context and recorded-storage copy. No redesign or token change. Private text, selected files and internal knowledge cannot cross into a public composer without explicit clearing; saved email/web modes never silently change channel. Web knowledge insertion reuses the existing public-only audience endpoint. The same UUID receipt/deadline/recovery path handles public web writes without automatic retry.

190 local passed/8 skipped;17 frontend tests passed and production build passed. Browser checked private and public draft/mode reload, private-to-public lock, public-only knowledge, attachment visibility lock, interrupted committed web response/reload recovery, one public agent article/one file and matching49-byte download. Desktop1440x1000, phone390x844 and user1575x679 captures are in .impeccable/review/web-composer/. Phone controls44px and no horizontal overflow. Fresh independent scoped finish review returned ship; all6 captures valid, no material fixes at this extension scope. DESIGN.md/sidecar/shared tokens preserved; detector returned[]. Runtime imagecb24a490127b passed packaged smoke. The final source-package rebuild/smoke result is in the commit message. Backend native/181 PostgreSQL evidence remains from6cff558; no backend/schema change here and no live-provider or production-scanner claim.

Next: implement the customer-facing request list/history/reply website over the qualified personal APIs, with native customer identity, loading/empty/error/access-change/uncertain states and approved shared styling; then customer request creation and remaining self-service/catalogue work. The browser is restored and usable. Preview qualification used --web-conversation-fixture (sample104 only) and opt-in response interruption; neither is production behavior. Do not stop at this saved work milestone.


### 28 November — customer request website in qualification

Continued from541ff6 with the approved shared evergreen layout: personal request queue/search, public conversation/status/files, native customer-session routing, public follow-up composer and per-customer/request drafts. Reload retains text but requires reattaching lost files or explicitly continuing without them. Pending UUID receipts persist and block automatic resend. Browser synthetic acceptance passed empty-search/clear, private-note exclusion, foreign-case unavailability, phone queue/back, staff-route customer redirect, interrupted committed customer reply/reload/recovery and matching49-byte file download; one new public article/file appeared. Seven desktop/phone/normal-window captures are under .impeccable/review/customer-portal/. DESIGN.md/shared tokens unchanged; static detector returned[].

191 local passed/8 skipped,182 pinned PostgreSQL passed,17 frontend tests and production build passed. Runtime9f1c4e2c1eea packaged smoke passed. The first native process exited143 before customer assertions; only exact disposable projectpriyo-native-test-47e2aff325 and its volumes were removed, confirmed. A fresh complete native run and independent scoped finish review are in progress. No provider delivery, production sign-in/registration, full portal or catalogue completion is claimed. Native request detail now requests expanded state names; scanner capability is shown without promising scanner readiness.

Next: follow native/review to a result, save a verified private checkpoint, then implement customer request creation over native customer policy with scanned files and duplicate/unknown-write protection. Registration/recovery, public knowledge, forms, notifications, milestones, chat installation and remaining catalogue remain unfinished.


Customer website UI review returned **ship** at personal list/history/public-reply scope. All seven captures valid; no material fixes. No palette or layout-system changes. Approved system files and generated tokens remain unchanged. This does not close customer creation, production registration/sign-in, notifications, knowledge, forms or the remaining catalogue.


### Customer website native qualification completed —28 November

The fresh full disposable Zammad7.3.0 run passed, including expanded customer request state/scanner-capability metadata, own-request history/search/public-file bytes, private exclusion, shared-organization isolation, ownership revocation, customer reply/file/duplicate/receipt and paired ordinary-agent public web response. All preceding staff/bootstrap/knowledge/report/event/worker checks passed. Exact projectpriyo-native-test-71b2b5f5d4 and its disposable volumes were removed; unrelated Immich services stayed running. Initial process143 was an interrupted validation run, not a completed pass; its47e2aff325 project cleanup was separately confirmed.

Final checks:191 local passed/8 skipped;182 pinned PostgreSQL passed;17 frontend passed/build passed. Browser synthetic creation of one public follow-up with file, interrupted-response recovery without resending and identical49-byte download passed. Independent scoped UI review:ship, seven valid captures, no material fixes, detector[]. Runtime4581ee8dee80 passed packaged smoke; the final documentation/source-package rebuild and smoke result are in the checkpoint commit message. No schema, token, native upstream Compose, production/customer-provider delivery or live malware-readiness claim.

Active next implementation: customer request creation over the current native customer policy, bounded scanned files and namespaced duplicate/uncertain-result receipts, then the matching approved-system UI. The personal history/reply website is available at /priyo/workspace/#portal. Native sign-in is reused; production registration/sign-in/recovery acceptance, request creation, public knowledge, forms, milestones, notifications and remaining catalogue/channel work remain unfinished. Keep implementing after this checkpoint.

### 29 November — customer request intake

Zoho Desk guides the Priyo CX workflows and interface. Zammad remains the underlying service for identity, tickets and delivery. Customer request creation is implemented at /priyo/workspace/#portal?new=1 with live intake settings, optional scanned files and actor-private saved-result recovery. Continue the customer self-service work with public knowledge once intake qualification is complete. Registration, account recovery, forms, notifications and remaining catalogue work are still open.

### 29 November — public Help Center entry

Customer request intake passed [the full verification workflow](https://github.com/meetmdsagorkhan/Priyo_CX/actions/runs/46237552103), including PostgreSQL and the disposable native workflow. The customer portal now links to the published Help Center from sign-in and the customer rail when the guest route responds. Customers can keep their current request open while browsing help. The built-in publication rules govern the help pages. Next, qualify customer registration and account recovery, then continue forms and notifications.

### 29 November — customer account entry

The Help Center checkpoint passed [full CI](https://github.com/meetmdsagorkhan/Priyo_CX/actions/runs/46242680790). Customer sign-in now links to native registration and password reset when the native security settings allow them. The local synthetic preview stays in sample mode. Verification covers anonymous option discovery and the disposable account flow through a local SMTP mailbox. Next self-service work includes issue forms and customer notifications. Production email and channel acceptance still need staging configuration and provider access.

### 29 November — customer issue forms

Supervisors can publish a department form to the customer portal. The request composer offers eligible issue types, retains a draft, and collects versioned conditional answers. Answers appear in the first public message on the resulting ticket. Staff, draft, archived, and case-bound forms do not appear in the customer portal. Browser and bridge checks passed locally. The disposable native workflow checks the answers in the resulting ticket history. Next: customer case notifications and the remaining catalogue packages.

### 29 November — embedded support widget

The customer front door is the support widget in Priyo Dashboard and on the Priyo website. The separate customer portal remains available in the source for its shared components and APIs. The widget includes chat, signed-in ticket creation, and published knowledge search and reading. Administrators can manage appearance and origins and copy the installation script. See [widget installation](docs/SUPPORT_WIDGET.md). The actual dashboard session handoff and placement need the host applications and staging configuration.


###29 November — home workstation sync and widget verification

Safely fast-forwarded from65b2763 to private main5dc0472, preserving the unfinished earlier customer-intake source in stash@{0} (Preserve unfinished customer intake before requested sync). Newer intake/forms/account/widget source takes precedence; do not apply the superseded draft over it. CLI Git authentication is unavailable; the GitHub connector imported all8 exact commit/tree objects and66 missing blobs with SHA verification before git merge --ff-only. Git connectivity check passed. No newer work was overwritten.

Synced baseline:205 local passed/9 skipped,197 pinned PostgreSQL passed,17 frontend passed and production build passed. Standard Docker build DNS could not resolve pypi.org; host-network build succeeded without changing production configuration. Baseline image20274d69ca47 passed the original smoke, but the full native run failed at packaged /workspace/widget.html with a disconnected HTTP response. Its exact projectbdfadd7d97 and volumes were removed; unrelated Immich stayed running. A new packaged static-widget regression reproduced h11 rejecting a trailing-space Content-Security-Policy when origins were empty. The policy now strips only trailing whitespace; frame restrictions remain intact. Added a header assertion, packaged asset checks and bounded own-bridge failure logs before disposable cleanup. Full rerun is in progress; do not mark it passed yet.

User rejected the current widget presentation as old-fashioned/full-page. A new compact floating-panel design is proposed at .impeccable/mocks/decision/widget-modern/index.html, with Home/Chat/Tickets/Help, launcher and labeled mock interactions. See .impeccable/surfaces/support-widget.md. It is awaiting design approval; production widget UI remains unchanged. Browser access was restored after the user opened the healthy page. Session-limit reminder requested; exact remaining token counter is unavailable, but warn before context exhaustion and keep this handoff current.


###29 November — widget HTTP regression resolved and full native rerun passed

The packaged asset regression failed before the fix, then passed on image51dd02972777 after removing trailing whitespace from the widget CSP. The complete fresh disposable Zammad run with --with-chat passed native widget settings/public-only search/article/private exclusion and packaged assets, customer creation/forms/files/recovery/revocation, public follow-ups, registration/local verification and one-use reset/disabled settings, ordinary staff workflows, and real agent/visitor websocket Bengali two-way messaging, acknowledgement/history/reconnect/close plus signed events/worker. Exact projectpriyo-native-test-701cfeb64b and its volumes were removed; only unrelated Immich remains running. Fixture scanner and disposable SMTP sink do not qualify real provider notifications, production scanning or dashboard session handoff.

205 local passed/9 skipped;197 pinned PostgreSQL passed on the synced baseline;17 frontend passed/build passed. The CSP-only runtime change does not alter database behavior or frontend source. The final documentation/source-package image and smoke result are recorded in the checkpoint commit message. Initial bdfadd7d97 native failure was diagnosed and resolved; its cleanup was confirmed. Stashed superseded intake source remains at1654c750c53c7d9094d696acd355ac2b8df3633a; do not overwrite the newer implementation with it.

The user liked the compact floating design but asked for more futuristic refinement. The current proposed mock adds stronger typography, an overlapping help search, a compact navigation dock, a resumable sample request and draft retention between tabs; the earlier direction is retained as earlier.html. Both are design studies, not native-capability proof. The user requested pushing the refined design further. Do not integrate either earlier sketch yet; prepare structurally different widget concepts for review before production widget UI changes. Agent workspace and global design-system files remain unchanged.

### 29 November — customer notifications, CSAT, milestones, public advisories, and linked cases

Continued building without changing the approved design (`DESIGN.md`, `design-system.css`, and `design-tokens.css` unchanged):

- **Schema revision 5** (`db.py`, `migrate.py`): added `CustomerTicketRead`, `CustomerNotificationPref`, and `CustomerSatisfaction` tables with explicit non-destructive migration from revisions 1–4.
- **Customer case notifications** (`portal_notifications.py`, `CustomerPortal.tsx`): customer-scoped `/cx/portal/notifications`, `/cx/portal/notifications/read` (per-ticket monotonic cursor + mark-all), and `/cx/portal/notifications/preferences` (`notify_on_reply`, `notify_on_status`, `digest_mode`). Viewing a ticket automatically marks it read; staff routes remain denied.
- **Customer satisfaction (CSAT) & reporting** (`portal_csat.py`, `CustomerPortal.tsx`, `Reports.tsx`): single-submission `1–5` rating + optional comment on resolved (`closed`) own requests (`/cx/portal/tickets/{id}/csat`), duplicate-survey `409` protection, and group-scoped CSAT aggregation (`/cx/desk/reports/csat`).
- **Case milestones & public service advisories** (`portal.py`, `domain.py`, `Editor.tsx`, `CustomerPortal.tsx`): deterministic 5-stage progress milestones on `/cx/portal/tickets/{id}`, and opt-in `customer_visible` + `public_note` on incidents exposed via `/cx/portal/incidents` without leaking internal summaries or staff links.
- **Linked cases & parent-child dependencies** (`case_links.py`, `TicketDesk.tsx`, `CaseLinks.tsx`): `/cx/desk/tickets/{id}/links` supporting `parent`, `child`, `related`, and `duplicate` links with deterministic deduplication, cycle prevention, `has_open_children` flag, and live native ticket/group permission checks.
- **Bulk ticket actions** (`bulk_actions.py`, `TicketDesk.tsx`): `/cx/desk/tickets/bulk` and table-mode multi-select bar for bulk status, priority, and owner updates with per-ticket native eligibility checks.
- **Customer 360° profile editing & handling notes** (`customers.py`, `Customers.tsx`): `/cx/desk/customers/{id}` (`GET`/`PUT`) for updating customer details, VIP status, and internal staff-only handling notes.
- **Channel breakdown & CSV export** (`inbox.py`, `Reports.tsx`): `/cx/desk/reports/channels` for open workload by source channel and formula-safe CSV export of queue, channel, and CSAT reports.
- **Quick ticket macros** (`macros.py`, `QuickMacros.tsx`, `TicketDesk.tsx`): department-scoped `/cx/desk/macros` and `/cx/desk/tickets/{id}/macros/{macro_id}` for supervisor-defined one-click status/priority updates and internal notes.
- **SLA policies & routing rules** (`sla_routing.py`, `TicketDesk.tsx`): department `/cx/desk/sla-policies`, `/cx/desk/tickets/{id}/sla` evaluation, `/cx/desk/routing-rules`, and `/cx/desk/tickets/{id}/auto-route` with native assignee eligibility checks.
- **Quality-based gamification** (`gamification.py`, `Reports.tsx`): `/cx/desk/gamification/leaderboard` scoring XP, levels, and badges from published QA reviews, guided resolutions, and team CSAT (never raw ticket volume).
- **Customer consent ledger** (`consent.py`): audited `/cx/desk/customers/{id}/consent` and `/cx/portal/consent` for email/WhatsApp/SMS/proactive-campaign opt-in and suppression tracking.
- **Community Q&A forum** (`community.py`): authenticated `/cx/portal/community` and `/cx/desk/community` topics, replies, voting, and accepted-solution marking.
- **Grounded AI copilot & custom objects** (`copilot.py`, `custom_objects.py`, `TicketDesk.tsx`): `/cx/desk/tickets/{id}/copilot-suggest` drafting strictly from approved knowledge articles with number redaction and human review required (`auto_send: False`), plus `/cx/desk/custom-objects/schemas` and `/cx/desk/custom-objects/records`.
- **Workforce capacity & leave** (`capacity.py`): `/cx/desk/workforce/capacity`, `/cx/desk/workforce/leave`, and live `/cx/desk/workforce/workload` checking open tickets against capacity and active leave windows.
- **Consent-gated proactive campaigns** (`campaigns.py`): `/cx/desk/campaigns`, `/cx/desk/campaigns/{id}/audience-preview` (enforcing opt-in and suppression), and dual-supervisor `/cx/desk/campaigns/{id}/approve`.
- **Migration reconciliation, integration governance & AI eval lab** (`migrations.py`, `ai_eval.py`): `/cx/desk/migrations/import` (Zendesk/Crisp/CSV dry-run & duplicate/email reconciliation), `/cx/desk/integrations/apps` + toggle, and `/cx/desk/ai/evaluations/run`.
- **Privacy operations, staff notification center & knowledge authoring** (`privacy.py`, `staff_notifications.py`, `knowledge_author.py`): audited `/cx/desk/privacy/export/{customer_id}`, `/cx/desk/privacy/retention`, dual-supervisor `/cx/desk/privacy/erasure-requests`, `/cx/desk/notifications` (pending approvals + coordinated incidents), and `/cx/desk/knowledge/drafts` + supervisor `/publish`.
- **Time tracking, coaching & external channel adapter contract** (`time_tracking.py`, `TimeEntries.tsx`, `coaching.py`, `channel_adapter.py`): `/cx/desk/tickets/{id}/time-entries` & `/cx/desk/reports/time`, `/cx/desk/coaching/sessions` + agent `/acknowledge`, `/cx/desk/channels/adapters`, and HMAC-signed `/cx/webhooks/channel/{adapter_id}`.
- **Admin feature flags, audit log, follow-up reminders & knowledge drafts UI** (`admin_governance.py`, `reminders.py`, `Knowledge.tsx`): `/cx/desk/admin/feature-flags`, `/cx/desk/admin/audit-log`, `/cx/desk/tickets/{id}/reminders`, and Drafts/Publish tab in `Knowledge.tsx`.
- **Portal Community Q&A, customer consent UI & desk reminders UI** (`PortalCommunity.tsx`, `CustomerPortal.tsx`, `TicketReminders.tsx`, `TicketDesk.tsx`): customer Q&A forum (post, reply, vote, accept solution), communication consent toggles, and ticket follow-up reminders in the desk inspector.

Validation: **229 local passed / 9 skipped**, **221 pinned PostgreSQL 15 passed**, **17 frontend tests passed**, production build + 36 color-token check passed, packaged smoke on `b604269fa63b` passed. Remaining production gates (live third-party channel adapters/credentials, ClamAV updater, staging deployment, and requirement-level acceptance audit) remain open.

### 30 November — Antigravity review and safety continuation

Read docs/ANTIGRAVITY_REVIEW.md before treating the seven new catalogue commits as complete. Incoming local main17998e0 and all three dirty files were preserved; private remote main remainedb74865b (connector verified; CLI fetch has no credentials). Baseline229 local/9skip,17 frontend/build passed, but review found unsafe escalation/macros and misleading completion of privacy erasure, knowledge publication, live migration and channel webhook processing. Corrections now preserve duplicate-write protection and return explicit unsupported results for unfinished behavior. No catalogue scope was removed.

Community escalation reuses native creation receipts with a deterministic topic UUID and a private Agent first note; saved tickets recheck access. Macros use one native metadata/article write with actor-bound receipt and per-user/ticket browser recovery. Knowledge editorial approval is distinct from native publication, department selection uses actual writable groups, and privacy CSAT exports respect readable departments. Due reminders now enter the owning agent's in-product notification projection with live native access checks. No external reminder delivery is implied.

Browser inventory timed out three times, so new UI rendering/interaction and visual finish remain open. Existing widget designs remain proposals; do not promote a concept without selection. Synthetic preview is restarted at5173 with API8100 and fake native8111. Validation is in progress; the final results below supersede partial logs. Continue native knowledge publication and enforce stored feature flags after these safety checks, then return to requirement-level acceptance and the unapproved widget concepts. Preserve the agent design system.

Safety-check results:237 local passed/9 skipped;229 pinned PostgreSQL passed;17 frontend passed; production build and36-token drift check passed. Image8ff1b6cc9a36 passed packaged smoke. First fresh native projectfeeae81b6b proved the macro's atomic metadata/private-note update and exactly one article on replay, then stopped at the older stale-edit probe: the new probe had already set its target priority, turning that assertion into a no-op. The probe now leaves priority2 before the existing test changes it to3. That exact failed project and volumes were removed. Fresh full native rerun and final source-package image/smoke are in progress; do not claim they passed until their final result is appended.

Browser follow-up: a direct bind to the restored existing preview tab was rejected by the browser URL policy because its current error-page protocol is not allowed. No alternate browser or bypass was attempted. Asked the user to restore the existing tab manually to the healthy workspace URL. Backend and isolated validation continue independently.

Publication plan: CLI Git authentication is unavailable, so preserve the seven original local commits and the repair commit on local main. Publish their combined reviewed source tree through the GitHub connector to `codex/antigravity-review-20261130`, descending from the verified remote checkpoint. This creates an office-accessible review checkpoint without rewriting either history or replacing remote main with visually unverified work. When resuming elsewhere, fetch that review branch and inspect this handoff; original local commit hashes are recorded in ANTIGRAVITY_REVIEW.md. Publication is not confirmed until the branch SHA and matching tree are verified below.

The earlier interrupted widget exploration also has three isolated concepts at `.impeccable/mocks/decision/widget-modern/concepts.html` (Command, Console, Conversation). Preserve these studies for office continuation. They have no production imports and do not establish live capability; final screenshots/review and user selection remain unfinished. No concept is promoted by this safety checkpoint.

Final native result: fresh project`priyo-native-test-bc25ad5086` passed the complete --with-chat workflow, including the new macro metadata/private-note/exactly-one-article probe and the corrected stale-edit assertion, all preceding native ticket/customer/attachment/public-private/knowledge/widget checks, customer notifications/CSAT, local registration/verification/reset, signed events/worker and actual two-way Bengali websocket queue/accept/history/reconnect/close. Exact project containers and volumes were removed; unrelated Immich remains running. Fixture scanner, local SMTP and loopback email storage do not establish production scanning or live provider delivery.237 local/9skip,229 PostgreSQL,17 frontend/build passed. Image85186485b7ad smoke passed after runtime/UI corrections. A final source-package rebuild after these handoff updates is recorded in the commit message. New UI browser acceptance remains blocked pending restoration of the existing tab; this does not approve the unselected widget studies.
Publication confirmed: review snapshot `a61757113e4387daad690ab5b34f88ff87a23379` is on private branch `codex/antigravity-review-20261130`; its tree `6aefe1ac72299723a77a38da2dc15379b4a5cd8d` exactly matched local repair commit `42f2b86b63c250b045e9b964277b11ff72550112`. Remote main remains b74865b; original seven Antigravity commits remain on local main. Fetch the review branch for office continuation. A following documentation-only commit records this confirmation. Final qualified image64e25ba3ac20 passed smoke before this publication bookkeeping; runtime code is unchanged. Browser restoration/visual acceptance remains pending.

## 8 December 2026 — Apple-level UI/UX rebuild (branch `ui-redesign-apple`, PR into `dev` NOT merged)

Implements DESIGN-SPEC.md (10 screens) + the user's pixel-perfect and
placement bars. 3-state sidebar (Expanded 240px / 64px rail / Hidden,
single toggle, Ctrl/Cmd+[ cycles Expanded↔Rail, persisted per user);
`useModalPanel` inert bug fixed (inerts only true background, trigger
excluded); three duplicate "Toggle ticket views" buttons merged to one;
inverted aria-expanded above 1100px fixed; queue toolbar never scrolls
horizontally (labels shorten → wrap → overflow menu; sort = one button +
separate direction icon); detail header pills wrap with 8px gaps;
inspector SLA rows gapped, Assign/Unassign/Auto-route are real buttons;
TopBar collapse order per spec, avatar/bell never hidden; HQ chart
containment; in-app `#notices` route with back + focus return;
Operations reuses the App session with shell + per-pane skeletons;
Cc/Bcc disclosure (inline desktop, full-width stacked fields at 390px).

Pixel-level check (`pixel-check.py`, Playwright headless, production
build on :5174 + fake preview API :8100) found and fixed 7 further
defects: rail labels visible in rail mode (descendant selector bug);
phone queue crushed to ~57px (ui-fix-desk `display:flex` beat the
≤760px one-view rule); toolbar shrinking and painting its sort row over
the preview banner; Views button squeezed to 44px so its label painted
over the heading; inspector drawer never positioned (`position:fixed`
missing, panel grew to ~1164px, conversation 0px); views drawer never
positioned ≤760px (queue squeezed to ~123px); all four toolbar menus
clipped by the bar's `overflow-x:hidden` (now fixed popovers anchored
to the trigger rect). Final check: **0 findings at 1920/1440/1280/768/
390** across queue, detail, rail, hidden, sort menu, inspector,
notices, HQ, incidents, drawer open/close, composer + Cc/Bcc, focus.
Placement inventory in `docs/UI-REDESIGN-PLACEMENT.md`: removed the
duplicate Hide gear and the decorative Operations team-note; Support
widget rail icon de-duplicated from Administration.

Validation: bridge pytest 765 passed / 1 failed → the 1 failure was
the e2e UI contract asserting the old raw `.txt` notices links; the
contract is updated to the in-app `#notices` route (spec §7) and the
remaining failure was only `design_files_clean` while uncommitted —
re-check after commit. Frontend tests 302 passed, `tsc -b` clean,
`npm run build` clean, `check:design` clean (36 tokens, no drift).

Known deviations (in the PR): rail toggle label reads "Hide ticket
views" in rail state (spec table says "Expand ticket views") so Hidden
stays reachable from the toggle; 390px search stays the icon-only
trigger (spec step 2 allows it) instead of a full-width second row;
no command palette exists, so that sidebar-restore path is not built.
PR must NOT be merged — presented for user approval. Do NOT merge
dev to main.
