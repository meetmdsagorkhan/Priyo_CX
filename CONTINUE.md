# Resume Priyo CX from this checkpoint

## 24 December 2026 (latest) — audit-fix Waves 3+4 (core + UI polish) complete locally, NOT deployed, NOT pushed

- Core: routing round-robin/capacity race-safe, automation/form/macro/webhook/import live triggers
  (dry-run writes:0 + rollback), SLA warning/breach notifications, duplicate suggestions + merge UI,
  CSAT, scheduled reports + CSV, email threading/CC/BCC/bounce/spam/loop guards; RBAC Lead/Viewer/custom
  roles server-enforced, 2FA recovery codes, session revoke, login audit, export rate limit, SSO labelled
  not-available; concurrency typing/collision/409, bulk all-or-nothing; core erasure closed, exports
  department-scoped + CSV formula-safe, audit search/export, backup/restore drill proven, 1k-ticket
  queue/search/detail 17–58 ms; branded public help centre + portal (Bangla en/bn), attachments
  scan-honest with removal, onboarding checklist from real state.
- UI polish: D1–D19/D32/D33/D47/D65 fixed, one loading + one empty-state system everywhere, ≥36/44px
  targets, tooltips on all 81 desk-icon buttons, muted contrast ≥4.5:1 all surfaces, platform shortcuts.
  Screenshot matrix 90 entries (9 screens × 5 widths × light/dark): 0 horizontal scroll, 0 overflow.
- Independent tester found D-T1..D-T12 (cross-department duplicate leak, scheduled-report export bypass,
  CSV formula injection incl. leading-space bypass, rate-limit header bypass, non-atomic bulk, Viewer
  presence/semantics, custom-role admin.user, LIKE wildcards, matrix overflow, mobile search reflow,
  plain-text loaders, tooltip gaps) — all fixed, retest 10 PASS + 2 minor FAIL → fixed.
- Checks: pytest batched full suite 1188 passed / 0 failed / 15 skipped (single-process run exceeds VM
  limits; 86 files in 12 batches + reruns), npm 562/562, build/tsc/check:design clean.
- **Still external:** deploy + push (owner approval), Cloudflare widget exemption, live test-token
  server-side revoke (dev team), Google/Microsoft/Meta provider approvals + first real connect,
  priyo.com widget origin/install, SSO sign-in build, real-device pass. Pre-existing report schedules
  stop firing until recreated by a manager (export gate); check live custom roles for `admin.user`.

## 24 December 2026 — audit-fix Wave 2 (channels) complete locally, NOT deployed, NOT pushed

- Channel connections rebuilt Crisp/Zoho-easy; old manual settings never connected, demoted to Advanced
  (masked, test-before-save, field errors). Built + fake-verified, **nothing live with a real account**:
  common platform (connection cards, encrypted token vault, signed webhook gateway with idempotency/
  retry/dead-letter/replay, delivery log, send-test, not-live until inbound+outbound tests pass);
  Google OAuth/Gmail API + Pub/Sub (watch required to go live), Microsoft Graph OAuth, forwarding address,
  SendGrid API (masked key, SPF/DKIM status, signed Event Webhook, suppressions, Inbound Parse, test +
  delivery log), Custom SMTP Advanced (test before save), WhatsApp Embedded Signup + Cloud API (templates,
  24h window, receipts, quality/limit, coexistence), Messenger/Instagram Login for Business Page picker
  (multi-Page safe, 24h/tag policy, private replies). Desk replies route through live connections;
  queued is not delivered; ambiguous sends never auto-retry. Disconnect stops sending everywhere;
  reconnect rebinds same account/number/Page and resets tests.
- Independent tester first pass FAIL/PARTIAL on all 8 areas → gap fixes → retest 7 PASS / 1 PARTIAL →
  final fixes (malformed webhook payloads 400 not 500 across all providers, WhatsApp per-number
  disconnect, Meta secrets out of URL query except Meta-defined `input_token`).
- Checks: full pytest 1084 passed / 15 skipped (before final gap-fix; final scoped 131 + 35 neighbours
  green), npm 533/533, build/tsc/check:design clean. Run pytest with `--basetemp` off `/tmp` (tmpfs fills).
- **External blockers (owner/dev):** Google OAuth app + Pub/Sub topic + restricted-scope verification;
  Microsoft Entra app registration; Meta App Review advanced access + Embedded Signup/Login-for-Business
  configs + business verification; forwarding domain routing/SPF; first real connect needs owner approval
  with test mailbox/number/Page. Until env credentials exist, Setup plainly says sign-in is not set up.
- Next: Wave 3 core remainder + Wave 4 UI polish/responsive, then final verification.

## 23 December 2026 — audit-fix Wave 1 (Critical/P0) complete locally, NOT deployed, NOT pushed

- Owner instruction: complete everything in the 23 Dec helpdesk audit report (defects D1–D67, Overall 4.8/10)
  on the dev-team tree. Wave 1 = Critical/P0. Work is in this tree only; pushing needs the owner's fresh
  approval, deploying is the dev team's step.
- Fixed + independently verified (evidence in the audit-fix workspace): D52 API token scopes (read/write/admin,
  default read-only) + expiry + in-app confirm/audit revoke (live `[TEST UI AUDIT — DELETE]` token still needs
  server-side revoke by the dev team; live re-test after deploy); D35 Urgent priority + real Pending status
  end-to-end incl. one-form create with assignee; D36 false conflict banner; D50 real merge (conversation
  carried, merged banner); D51 recycle bin with restore; D53 sole-manager knowledge publish; D54/D43 reversed
  text (RichEditor); D38 timeline formatting/Bangla; D40/D37/D58 counts reconciled (HQ, rail, queue health,
  Reports); D41 notifications fire (incl. pre-first-tick backlog); D42 honest public-reply path; D49 channel
  contract (Instagram real, Discord/LINE/WeChat/WeCom labelled not available); D57/D59 field-level errors +
  idempotent mailbox save; D20 Setup 58/58 cards land on named section; D21 placeholder Preview labels;
  D22/D6 raw-internal purge (58→0, guard-tested); D23 labels/widths/required; D24 fixed top nav; D28 Add opens
  forms 6/6; D46 scroll reset; D14/D44/D30/D34/D29; P0-12 due schedules run in background tick + default SLA
  seeded (Urgent 15m/6h, High 30m/12h, Normal 1h/24h, Low 2h/48h); D25/D45 one presence truth + audit
  hysteresis; D26 filter reset; D39 snooze feedback/undo; attachment sizes; widget D60–D67 code side
  (diagnostics for all silent modes, preview = real component, guest ticket route origin-checked/rate-limited,
  source=widget, agent-reply thread, publish readiness, honest modes) proven end-to-end locally.
- Schema revision 10 → 11 (token scopes/expiry, ticket soft-delete, widened state/priority checks).
  Old-database upgrade tested; no downgrade path.
- Checks: pytest 1010 passed / 15 skipped; npm test 497/497; build, tsc, check:design clean.
  Independent tester: 14 PASS, 3 PARTIAL → gaps fixed and re-proven (one-form create, notification watermark,
  StaffCommunity raw IDs).
- **Open / blockers:** Cloudflare managed challenge still 403s widget paths on helpdesk.priyospace.com —
  owner must exempt `/priyo/workspace/widget.js`, `widget.html`, assets, `/priyo/cx/widget/*`, `/ws`
  (no code renders through a 403; widget proven locally only). Staging widget page is Vercel-protected.
  Next waves: channels (Google/Microsoft OAuth, forwarding, SendGrid, SMTP advanced, WhatsApp Embedded
  Signup, Messenger Page picker — never connect old manual settings), core remainder, UI polish +
  responsive/dark screenshots.

## 23 December 2026 — locked scrolling fixed, `9a1cd6a` DEPLOYED

- Owner report: the helpdesk does not scroll. Cause: `.desk-stage` hides overflow, and Setup (all pages) and every
  Operations page had no scroll area of their own, so anything below the screen was unreachable. An open ticket on a
  short screen also lost the note/send button and the details tabs below the edge.
- Fix, CSS only, in `zoho-inc26.css`: those pages scroll inside the frame; at 900px height or less the reply box and
  details tabs shrink and scroll inside with the button row pinned; at 640px or less the ticket column scrolls.
- Checks: 35 routes at 5 sizes (1366x640, 1366x500, 1920x1080, 820x1100, 390x780) with no clipped page; real wheel
  scrolling on Setup and Community; npm test 451, build, check:design. Signed-in customer portal not checked.
- Deployed with backup `priyo_bridge-20261223T124833Z.dump`, rollback image `rollback-bf4189b`. Checked at the origin:
  health ready (schema 10), served CSS/JS equal the local build, no bridge/worker errors.
- **Open:** the public address now answers scripts with a Cloudflare managed challenge (403, `cf-mitigated: challenge`)
  on every path tried, `/priyo/health/ready` included. It was not added by this repo. Uptime checks, provider webhooks
  and API clients cannot pass it; the owner should look at the Cloudflare rules for helpdesk.priyospace.com.
- A new top-level page must have `overflow-y:auto` and `min-height:0`, or it will be cut off the same way.

## 23 December 2026 — new mailboxes start from now, `bf4189b` DEPLOYED

- Before: a newly connected mailbox imported everything already in the folder, marked it read and (acknowledgement is on
  by default) could answer old senders. Now a **live** mailbox reads only mail that arrives after it was switched on or
  last saved before its first read (2 minutes' grace). Same protection when the server renumbers the folder, and when
  the server, username or folder is changed. **Import only** still reads the whole folder; it never sends.
  No migration. Deployed with backup `priyo_bridge-20261223T115802Z.dump`, rollback image `rollback-542a1a6`.
- Checks: mail/inbox/channel tests 50 passed, 1 skipped; test_core_mail on PostgreSQL 25 passed; npm test 450; build.
- Email plan: priyo.com receives on Google Workspace; SendGrid is the sending service (its DKIM records are published;
  production reaches smtp.sendgrid.net:587). support@ has no login of its own. Mail delivered through a mailing-list
  style group (List-Id / Precedence: list) is treated as automatic by core/mail.py: use an alias or routing instead.

## 23 December 2026 — Zammad-era documents refreshed (not deployed; docs + small script fixes)

- Rewritten for the local core: docs/OPERATIONS.md (841 → 457 lines, claims checked against code),
  STAGING-RUNBOOK.md, UPGRADE-RESTORE-REHEARSAL.md and all seven docs/handover files.
- Facts found while checking: the SLA/automation loop runs inside priyo-bridge (not the worker); customer erasure
  deletes bridge records only (core account/tickets not erased: open); `settings.py` still defaults
  `core_backend='zammad'` (compose sets local); `/ops/queue` belongs to the old Zammad webhook path and stays empty.
- Script fixes: `scripts/priyo backup` runs backup_local_core.sh; `verify_backup.py` checks a .dump against its
  .sha256; `lock_images.py` keeps the clamav entry; `deploy_local_core.sh` skips the backup on a first install;
  Zammad-era `scripts/backup.py` removed. Setup › Data backup blurb names the current scripts (needs a deploy to show).
- Checks: npm test 450, build, check:design, foundation 11, scoped pytest 49 passed.

## 23 December 2026 — Zammad/Vercel files removed; `542a1a6` DEPLOYED

- Owner: "Remove the unused vercel.json and Zammad files. Clean the live site", then "Deploy and push to Bitbucket once
  tests pass". `deploy/compose.priyo.yml` is now the whole stack (Zammad base and `compose.local-core.yml` removed);
  rendered production config compared before/after: same apart from the dropped Zammad URL, `PRIYO_DB*` variable
  names and the `priyo-db-init` config. `third_party/zammad/` keeps the AGPL licence and origin record.
- Checks: npm test 450, build, foundation 11, scoped pytest 60, test_postgres (5 files) 58 passed, image build +
  smoke_bridge PASS, Caddyfile validated. test_scanner_profile timed out waiting for ClamAV signatures (config part OK).
  `test_postgres.py` with no paths runs the whole suite and hits its 15-minute limit: pass test files.
- Deployed `542a1a6` (backup taken by the script, rollback image `rollback-a5306b8`); the database container was
  recreated once (renamed variables), volume unchanged. Live: health ready, workspace bundle matches, /help and old
  addresses redirect, no log errors.
- Server clean-up: 24 Zammad entries removed from `.env` (all kept values verified unchanged), rollback images trimmed
  to `rollback-a5306b8` and `rollback-f055f74`, old /tmp bundles removed. Other projects' images and the shared build
  cache were not touched; the final Zammad archive in ~/backups is kept (owner decision 22 Dec).

## 23 December 2026 — code on Bitbucket; `a5306b8` DEPLOYED

- `d988826` (quiet SLA runs no longer audited) deployed with the docs as `a5306b8` (rollback image `rollback-f055f74`,
  backup `priyo_bridge-20261223T044036Z.dump`). Live check: 5 new runs in 90 s, audit count unchanged.
- **Code repository:** private Bitbucket `priyoinc/priyo-helpdesk` (project Priyo System), first pushed 23 Dec with the
  owner's approval. `main` = the former local `lightweight-core` (production); `deploy-20261214` kept for history.
  Each later push still needs the owner's approval.
- **Working folder is now `~/Projects/priyo_system/priyo-helpdesk`** (tracks Bitbucket; `.venv` with Python 3.14 and
  `node_modules` installed there; npm test 450 pass, build and check:design OK, scoped pytest 290 passed).
  The old `~/Projects/cx-priyo-support` has no remote; do not work there. The local-only source tarball is in
  `artifacts/` (git-ignored).
- The server checkout is still on its branch `lightweight-core`; deploy bundles are now made from `main`
  (`git fetch /tmp/x.bundle main`), see docs/DEPLOY_PLAN.md §4.

## 23 December 2026 — production data clean-up; `d988826` committed, deployed later the same day

Owner: "clear all test data and records. We are lived now." Production never held test tickets/customers (the E2E ran
on a local copy). After backup `priyo_bridge-20261223T035452Z.dump` removed: 1 probe chat rating (session deadbeef…),
4 queued emails (3 used invites, 1 expired reset; queued for lack of a mailbox, they would have gone out with dead
links once email is connected), 3 used/expired reset tokens. Kept: sagor, nantu, automation accounts; department;
settings; KB default category; tamper-evident audit rows (incl. the reset-request entry and ~2,900 SLA-run audits from
22–23 Dec, which reference their run records). Local test data and test credentials in the session scratchpad deleted.
`d988826` (quiet SLA runs not audited; quiet runs older than 7 days cleared) was blocked at deploy time and waits for
the owner's go-ahead. Note: no mailbox is connected, so "Forgot password?" emails cannot arrive; to change a password,
an administrator uses Setup › Staff and departments › "New link" for that person and opens the one-time link (there is
no change-password form in the account menu yet).

## 23 December 2026 — final review, `f055f74` DEPLOYED

Owner asked for a final review of everything. Live check first: containers healthy, no restarts, no errors in logs,
nightly backup timer active (priyo-backup.timer, 20:34 UTC) plus a backup per deploy. An independent code review of
16fc8c3..6926511 found 7 issues, all fixed: contract edit with a linked ticket failed/could relink; contract form stuck on
"Saving…" on a bad ticket number; "field changes"/"unassigned" rules ran once per ticket ever (now once per saved change,
key = ticket updated_at); department move unassigning the owner wrote no event; saved-reply placeholders re-read text
from the ticket title; SLA rule errors missing from the stored sweep; TicketNo used the heavy ticket detail and showed
"…" forever on failure. Screen sweep: removed the developer note "Not built yet: today_status …" by building the
today/SLA/response widgets from /desk/reports/analytics (hqToday.ts); "Ticket response time" and "SLA metrics"
dashboards now available; "Open customer_reply" label. Tests: npm 450; pytest scoped 348; PostgreSQL 54. Rollback image
rollback-6926511.

## 22 December 2026 — review rounds 3–4, `6926511` DEPLOYED

Round 3 `15dadc7`: dashboard "Satisfied customers 100%" (was "Happiness 100"), chart ranges "23 Nov – 22 Dec 2026", report
CSV rows in words. Round 4 `6926511`: the live CSP (default-src 'self') blocked one small Manrope subset that Vite
inlined as data:; fonts are never inlined now (vite.config.ts assetsInlineLimit). Verified on the live sign-in page: new
bundle, no CSP error. Rollback images: rollback-5801d4c, rollback-15dadc7. Next candidates: portal re-check as a
customer on the live site (needs the owner to sign in), knowledge approval by a second manager, BOM in CSV for Excel.

## 22 December 2026 — review round 2, `5801d4c` DEPLOYED to helpdesk.priyospace.com

Owner: "Review, fix and deploy. Continue this way" (standing go-ahead for review rounds) and "continue until the
application is ready for production use … professional, modern and fintech friendly". `a5d80d3` deployed first (backup,
rollback image `rollback-16fc8c3`), then `5801d4c` (rollback image `rollback-9ee7364`); health 200, bundle matches,
worker log clean. Round 2 found and fixed: workflow rules for field change / unassigned / SLA breach never ran and staff-
opened tickets skipped "created" rules (core_events.py, sla_enforcement.py); set_field sent text; incidents/approvals/
forms/guides/contracts took the internal ticket id instead of the ticket number (ticketNumber.ts, TicketNo.tsx);
saved-reply placeholders inserted literally; a tab open across a deploy crashed on lazy screens (main.tsx reloads once).
Tested OK locally: invite agent (one-time link), saved reply insert, workflow rule, task, incident, support plan,
contract with linked ticket. Tests: npm 444; pytest scoped 310 + PostgreSQL 36 (`scripts/test_postgres.py` on the
automation/event files). Known gap: workflow rules run once per rule and ticket per trigger (idempotency key).

## 22 December 2026 — tester account and end-to-end run, `a5d80d3` (deployed)

Owner: nantu@priyo.com is the tester/developer; sagor@priyo.com stays manager. Production account nantu@priyo.com
created (Admin + Agent, department 1; backup `priyo_bridge-20261222T140402Z.dump` first); set-password link given in
chat. The owner works remotely and could not sign in to the browser pane, and Claude does not type passwords on the live
site, so the end-to-end run used the exact production build on a fresh local core (127.0.0.1:8300, local tester
account, synthetic data in the session scratchpad). Journeys passed after fixes: customer create; ticket create
(phone, email); assign; private note; status/priority; history; previous/next; other tickets; merge; resolve; portal
link → customer password → portal sign-in → own requests only, no private notes → reply → rating → sign out; SLA policy
→ "SLA · On track" on a new ticket; knowledge draft; macro form; reports numbers equal the data; 45 routes load with no
failed calls, script errors or error alerts; 25 routes fit 390 px. Fixed in `a5d80d3` (see its message): customer reply
reopens a closed ticket; merge/link by ticket number; "Showing only ticket" bar; creation channel shown; portal access
link for customers (`POST /cx/core/customers/{id}/portal-link`, admins); "New article"; profile header; raw
status/priority labels; several wording fixes. Checks: npm test 444 pass, build, check:design, tsc; pytest subset 413
passed 8 skipped (+ `tests/test_e2e_tester_fixes.py` 3). Deploy needs the owner's go-ahead.
Not tested: real email/messenger sending (no channel connected), file uploads (no scanner locally), approval by a
second manager, Zendesk import.

## 22 December 2026 — live UI review, `16fc8c3` deployed to helpdesk.priyospace.com

Owner: "Fix and deploy" (customer portal sign-in) and "Please review all the UI and fix these design issues. We are in
live now!". Reviewed every route at desktop (1440) and phone (390) width with an automated sweep (overflow, unlabelled
controls, error alerts) plus screenshots of the key screens, and a full customer flow on local synthetic data
(set-password link → portal sign-in → own requests → sign out). Fixed in `16fc8c3`:
- Portal: customers sign in with the shared sign-in card (`LocalSignIn audience="customer" embedded`); the dead links to
  retired Zammad pages are gone; new Sign out button in the portal rail (there was none). A set-password link opened in
  a tab that already shows the helpdesk now shows the password form (hashchange).
- Top bar menus (More, quick add, account) close on navigation and on an outside click.
- Setup pages fit a phone (text, button rows, website-chat settings; business-hours table scrolls in its box).
- Page background reaches the bottom of every screen; Activities/Automation full width; notices box wider.
- 'API channel' label in all channel charts; internal words (native, bridge, test transport, increment numbers,
  analytics endpoint) removed from screen text, guarded by `tests/ui-review-live.test.mjs`; the automation note now
  says schedules do not run on their own yet (true: rules run on ticket events, schedules only on "Run due schedules
  now"); notices header and source manifest no longer say "Development build"; plain role descriptions.
Checks: npm test 439 pass, build, check:design, tsc; pytest subset (desk/ticket/inbox/portal/setup/people/contract/
source/auth) 336 passed 8 skipped; tests/test_foundation.py 14 passed. Deployed ~13:40 UTC with
`scripts/deploy_local_core.sh` (backup first; rollback image `priyo-cx/bridge:rollback-b010e88`); live health ready,
served bundle hashes equal the local build, live portal shows the new sign-in card.
Not verified on production: a customer sign-in (no customer accounts exist yet) and phone screenshots of production.
Still open from the go-live: sagor's set-password link (expires ~11:35 UTC 24 Dec), owner to keep a copy of the new
`BRIDGE_CORE_SECRET_KEY`, remove the cx.priyolab.net DNS record.

## 22 December 2026 — production go-live at helpdesk.priyospace.com

Owner: management confirmed production at **https://helpdesk.priyospace.com/priyo/workspace/** on the same server;
clean the dev application and test data first. Owner choices (asked before anything was removed): archive then remove
Zammad; fresh empty database with new keys; switch cx.priyolab.net off; keep only the final archive. Done ~11:30 UTC:
1. Final archive `~/backups/priyo_cx-final-20261222/` (mode 700, SHA256SUMS): Helpdesk dump (44 tables), Zammad
   `zammad_production` dump (133 tables), Zammad file storage and its own backups, the old `.env` and nginx site.
2. Zammad: 10 containers, 5 volumes (postgresql, elasticsearch, redis, zammad-backup, zammad-storage) and images removed.
3. Helpdesk database volume recreated empty (revision 10); new `BRIDGE_DB_PASS`, `BRIDGE_DB_ADMIN_PASS`,
   `BRIDGE_WEBHOOK_SECRET`, `BRIDGE_OPERATOR_TOKEN`, `BRIDGE_CORE_SECRET_KEY`; `PRIYO_DOMAIN`/`ZAMMAD_FQDN` =
   helpdesk.priyospace.com. Owner should keep a copy of the new `BRIDGE_CORE_SECRET_KEY` off the server.
4. Host nginx: new site `helpdesk.priyospace.com` (same proxy to 127.0.0.1:8480), Let's Encrypt certificate via
   certbot (auto-renew); cx.priyolab.net site and certificate deleted (its DNS record still points at the server).
5. Admins nantu@priyo.com and sagor@priyo.com (admin + agent, full access to "Customer support"); one-time 48 h
   set-password links given to the owner in chat, not stored. Plus the built-in automation account.
6. Deleted: older `~/backups/priyo_cx-*` folders and nightly dumps, `~/priyo_cx.bak-20261214/15`, old deploy logs,
   old `priyo-cx/bridge` rollback images. Other services' backups/containers untouched.
Checked: health ready over HTTPS, HTTP→HTTPS redirect, sign-in page, nightly backup service run OK on the new database.
No tickets, channels or sending mailbox yet: those are set up in Setup by the owner (support@priyo.com stays on Zendesk
until the cut-over decision). Code unchanged (`b010e88` + docs).

Same day ~12:25 UTC, owner: remove nantu@priyo.com; sagor@priyo.com is the superuser and manager of the desk with full
access. Backup `priyo_bridge-20261222T122452Z.dump` first; nantu's account (no tickets, messages or history) deleted
with its roles, department access and unused setup link. sagor@priyo.com already had every right: Admin (which makes
him a manager) + Agent, full access to the only department. Only staff now: sagor@priyo.com (+ automation account).
sagor's set-password link was still unused at that time (expires ~11:35 UTC 24 Dec).

## 22 December 2026 — ticket detail round, deployed

Owner: "Deploy it". `b010e88` **deployed 22 Dec ~11:25 UTC** with `scripts/deploy_local_core.sh` (backup first, no
migration). Health ready; history endpoint answers 401 signed out. Rollback image `priyo-cx/bridge:rollback-aea0ac8`.
Same day the owner announced the production go-live at helpdesk.priyospace.com on the same server, with the dev
application and test data cleaned first; the clean-up scope is being confirmed with the owner before anything is removed.


Owner: "Ticket detail next". Compared the ticket detail screen with the reference helpdesk and built the gaps:
- **History tab** beside Conversation: who changed status, owner, priority, department, subject or customer, merges,
  messages added (kind only, never the text) and delivery outcomes, newest first. Core: `GET /api/v1/ticket_history/{id}`
  (Zammad's shape, agents with read access only; added to `core/calls.py`); bridge: `GET /cx/desk/tickets/{id}/history`.
- **Message filter** in the conversation: All / Replies / Private notes, with counts; resets when another ticket opens.
- **Previous/next arrows** in the conversation header, through the current page of the list ("2/3").
- **Other tickets from this customer** in the side panel (latest five, open in place; same department access as the list).
Tests: `services/bridge/tests/test_ticket_history.py` (also on PostgreSQL), node test in `ticket-list.test.mjs`.
Checked in the browser on synthetic data (desktop and phone). No schema change.

## 22 December 2026 — ticket list rounds 1–2, deployed

Owner: "Deploy both rounds". `aea0ac8` **deployed 22 Dec ~10:07 UTC** with `scripts/deploy_local_core.sh` (backup
`priyo_bridge-20261222T100700Z.dump`, 44 tables; no migration, still revision 10). Health ready, local core, no
tracebacks; `/cx/desk/tickets/counts` answers 401 signed out; served TicketDesk bundle matches the local build.
Rollback: `git checkout ce017ae` in `~/priyo_cx`, `docker tag priyo-cx/bridge:rollback-ce017ae priyo-cx/bridge:0.3.0`,
compose `up -d` with `compose.local-core.yml`. Not yet checked signed in on production (no production password used).


Owner asked to match the reference helpdesk's interface; first screen chosen: the ticket list. Layout and behaviour
only, Priyo's own look (no copied branding). Done:
- Cards: channel icon, owner (or "Unassigned"), priority label (Low/High), "Waiting …" since the customer's last
  unanswered message, alongside the existing due and label chips.
- Checkboxes on cards (on hover/focus, always on touch screens) so bulk actions work in the card list, not only in
  table layout; compact two-column bulk bar there with tags and spam under "More actions".
- Table: column chooser (Customer, Status, Owner, Priority, Channel, Due, Waiting, Created, Updated, Tags, Department;
  show/hide and order, kept per browser), click a column heading to sort (Due, Waiting, Created, Updated), readable
  priority and status names (were "3 high", "pending reminder"), view and sort controls no longer stretch.
- Paging shows the range ("1–30", "last page"); phone + table layout no longer shows a blank screen.
- Backend: the list summary now includes the channel and last customer/agent contact times.
Checked in the browser on synthetic local data (desktop and phone width, a bulk priority change, column choice
surviving a reload, header sorting).
Round 2 (same day): ticket counts beside the standard views (`GET /cx/desk/tickets/counts`, same
department access as the list; unknown counts show no number) and a quick preview from the table layout (eye button
on each row: facts and latest six messages, private notes marked, read only — it does not mark the ticket read;
"Open ticket" goes to the conversation). Checked in the browser on synthetic data, desktop and phone width.

## 21 December 2026 — full review, fixes, application guide and deploy plan — deployed

Owner: "Yes, please" (deploy). `ce017ae` **deployed 21 Dec ~15:52 UTC** with `scripts/deploy_local_core.sh` (git
bundle `00ff820..lightweight-core`, no schema change, revision 10; the database container was recreated for its new
memory settings). Backup `~/backups/priyo_cx-nightly/priyo_bridge-20261221T155206Z.dump` (44 tables, checksum
beside it); previous image `priyo-cx/bridge:rollback-previous-202612211552`. Rollback: `git checkout 00ff820` in
`~/priyo_cx`, `docker tag priyo-cx/bridge:rollback-previous-202612211552 priyo-cx/bridge:0.3.0`, compose `up -d`
(with compose.local-core.yml) without `--build`, restart the edge. Checked: health ready (revision 10, local core),
title "Priyo Helpdesk", no tracebacks, the live source download no longer contains operator notes, the server
address or staff emails. The Zammad containers were not touched (still running; deploy plan §7). Not checked: a
signed-in walkthrough on production, the real client address reaching the sign-in rate limit behind nginx.
**Nightly backup installed** (owner: "Yes, please", 21 Dec ~16:45 UTC): `priyo-backup.timer` enabled from
`deploy/systemd/` (runs ~20:30 UTC = 02:30 Dhaka, keeps 14 days in `~/backups/priyo_cx-nightly`); a manual run of
the service succeeded (44 tables, checksum OK). Owner (21 Dec): keep backups on the server for now; they will prepare Google Drive and say when (then set
`OFFSITE_COMMAND`, e.g. rclone to Drive). Still open: no off-server copy yet, no
uptime monitor, Zammad containers still running.


Owner: "review the full application and complete if anything pending … improve … provide the full application
documentation and deploy plan". Committed on `lightweight-core` as `ce017ae`.
- New documents: `docs/APPLICATION_GUIDE.md` (what the application does, screens, roles, integrations, channel
  status, what is not finished) and `docs/DEPLOY_PLAN.md` (install, deploy, backup/restore, rollback, Zammad
  retirement, Zendesk cut-over, monitoring, open items).
- Security: the public source download (`/priyo/workspace/source.tar.gz`, no sign-in) contained this file and the
  work log, with the server address, SSH user and staff emails. `scripts/package_source.py` now leaves out
  CONTINUE.md, docs/WORK_LOG.md and docs/CONVERSATION_CHECKPOINT.md. Fixed on production by the deploy above. A `From:` like `%@%` could attach an incoming email to any ticket (fixed). The sign-in rate limit and
  lockout saw the host proxy's address for every visitor behind nginx (Caddy now trusts the proxy and passes the
  real address).
- Robustness: unreadable secrets (wrong key) give a clear "cannot be read" error instead of 503s/crash loops in the
  mail worker; a non-ASCII recipient no longer drops the whole message; import-only mailboxes are never used to
  send; deleting a ticket with sent email works; a colleague in the customer's organisation adding a message is
  recorded as themselves; label filter works across all pages; Setup lists show an error with Try again.
- Product name "Priyo Helpdesk" everywhere in the UI; leftover Zammad/"native"/"Zia"/"zoho_desk" wording removed;
  Administration links go to Setup on the local core.
- Deploy: `deploy/compose.local-core.yml` (Zammad services no longer start; key required; database 1 GB and protected
  from the OOM killer), `scripts/deploy_local_core.sh`, `scripts/backup_local_core.sh` with a systemd timer in
  `deploy/systemd/` (backup + restore rehearsed on a throwaway database; not installed on the server).
- **Production finding:** the ten Zammad containers are still running on the server (~4.5 GB memory) although
  production uses the local core since 15 Dec. Stopping them is §7 of the deploy plan and needs approval.

## 21 December 2026 (later still) — round 2.11 deployed to cx.priyolab.net

Round 2.11 (duplicate suggestions, "My teams' tickets", rating on the ticket, label colours and descriptions) and a
clearer message for an administrator without the Agent role: commit `00ff820`, **deployed 21 Dec ~10:10 UTC** (git
bundle `e44c858..lightweight-core`, no schema change, still revision 10). Backup
`~/backups/priyo_cx-20261221-r211/priyo_bridge.dump` (44 tables); previous image tagged
`priyo-cx/bridge:0.3.0-pre-r211-20261221`. Rollback: `git checkout e44c858` in `~/priyo_cx`, `docker tag
priyo-cx/bridge:0.3.0-pre-r211-20261221 priyo-cx/bridge:0.3.0`, compose `up -d` without `--build`, restart the edge.
During this deploy the server cut SSH connections that started background jobs (`nohup … &`) and some rapid
reconnects; running the compose script in the foreground in one connection worked. Full SQLite suite 956 passed; changed files pass on PostgreSQL. On production, sagor@priyo.com
was given the Agent role and full access to "Customer support" (21 Dec, direct database change); three unused
set-password links for that account stay valid until 23 Dec.

## 21 December 2026 (later) — why staff could not sign in on cx.priyolab.net

No staff account there has ever had a password: the 15 Dec invitation links (48 h) expired unused, and "Forgot password" cannot send email because no sending mailbox is set up (Setup › Channels › Email is empty), although it said a link was on its way. Fix (deployed 21 Dec as `e44c858`, git bundle `81555dd..lightweight-core`, no schema change; backup `~/backups/priyo_cx-20261221-forgot/priyo_bridge.dump`, image `priyo-cx/bridge:0.3.0-pre-forgot-20261221`; rollback: `git checkout 81555dd`, retag that image, compose `up -d` without build, restart the edge): "Forgot password" now says plainly that no email can go out and to ask an administrator for a set-password link; it answers every address the same way and queues nothing. Both staff set their passwords on 21 Dec (08:49 and 08:50 UTC) with fresh links; two more unused links were made at 09:03 UTC (not by this session) and expire after 48 h. Over public HTTPS, "Forgot password" now answers 503 with the new message. To let staff in later: `docker exec priyo-cx-priyo-bridge-1 python -m priyo_bridge.core.admin invite --email <address>` on the server prints a 48-hour, one-time link. Full SQLite suite 952 passed; the full PostgreSQL run hit its own 15-minute limit, and the changed test files pass on PostgreSQL (36).

## 21 December 2026 — rounds 2.9 and 2.10 deployed to cx.priyolab.net (schema revision 10)

Owner: "Deploy now". Deployed `81555dd` by git bundle `2ab4a14..lightweight-core` (nothing pushed). Migration 9 → 10 ran ("Bridge schema revision 10 is ready"); `ck_core_channel_kind` now allows `api`. Bridge and worker healthy, edge restarted.
- Backup: `~/backups/priyo_cx-20261221-api/priyo_bridge.dump` (verified, 44 tables); image `priyo-cx/bridge:0.3.0-pre-api-20261221`.
- **Rollback** (revision 10 cannot be downgraded): stop bridge and worker, restore that dump into `priyo_bridge`, `git checkout 2ab4a14` in `~/priyo_cx`, `docker tag priyo-cx/bridge:0.3.0-pre-api-20261221 priyo-cx/bridge:0.3.0`, compose `up -d` without build, restart the edge.
- Checked over public HTTPS: `/priyo/health/ready` reports revision 10; new endpoints answer 401 signed out; `/priyo/cx/api/v1/` reaches the bridge with the Authorization header (a made-up token gets "Unknown or revoked API token"); channel receive addresses reach the bridge (unknown key 404); the served build has the Inboxes/Teams/Satisfaction tabs; no errors after a background tick (the new-customer webhook step set its starting point and sent nothing).
- Still off and unverified on production: webhooks (switch off), any API channel connection (none made), a signed-in walkthrough, real webhook or API-channel traffic.

## 20 December 2026 (late) — round 2.8 deployed to cx.priyolab.net

Owner: "Deploy 2.8 now". Deployed `2ab4a14` by git bundle `00dbb0a..lightweight-core` (nothing pushed). No schema change (still revision 9). Bridge and worker healthy, edge restarted, the served build has the notification settings, `/priyo/cx/desk/me/notification-preferences` answers 401 signed out, no errors after a background tick.
- Backup: `~/backups/priyo_cx-20261220-notify/priyo_bridge.dump` (verified, 44 tables); image `priyo-cx/bridge:0.3.0-pre-notify-20261220`.
- Rollback: `git checkout 00dbb0a` in `~/priyo_cx`, `docker tag priyo-cx/bridge:0.3.0-pre-notify-20261220 priyo-cx/bridge:0.3.0`, compose `up -d` without build, restart the edge. No database restore needed (same revision); agents' notification choices saved since then stay as unused records.
- Notification emails stay off until an administrator turns on Setup › Channels › Advanced › Agent notifications. Not verified on production: a signed-in walkthrough, real browser pop-ups, any email.

## 20 December 2026 (evening) — Zendesk import and unified inbox rounds 1–2.7 deployed to cx.priyolab.net

Owner: "Continue with round 2.7 and deploy all the changes on cx.priyolab.net".
- Deployed `00dbb0a` (git bundle `317165a..lightweight-core`, nothing pushed to GitHub). Migration 8 → 9 ran ("Bridge schema revision 9 is ready"); bridge and worker healthy; edge restarted; the served build contains the new screens; new endpoints answer (401 signed out); no errors in the bridge log after a background tick.
- Backup just before: `~/backups/priyo_cx-20261220-inbox/priyo_bridge.dump` (verified with `pg_restore --list`, 42 tables), image `priyo-cx/bridge:0.3.0-pre-inbox-20261220`.
- **Rollback** (revision 9 cannot be downgraded): stop bridge and worker, restore that dump into `priyo_bridge`, `git checkout 317165a` in `~/priyo_cx`, `docker tag priyo-cx/bridge:0.3.0-pre-inbox-20261220 priyo-cx/bridge:0.3.0`, compose `up -d` without build, restart the edge.
- **Not verified on production:** a signed-in walkthrough (no production sign-in here), live updates through host nginx (`/priyo/cx/desk/stream` unbuffered), any email/messenger delivery. Everything new ships switched off where it sends or routes: website chat extras, transcript/follow-up/satisfaction emails, signed visitors, "Give new tickets only to agents who are Available". On by default: automatic Away after 15 idle minutes (display and website chat only unless the routing switch is turned on).
- After deploy, the owner may want to set Setup › Channels › Advanced › Contacts › country calling code 880 (round 2.1).

## 20 December 2026 — Chatwoot-style unified inbox, round 1 (not deployed)

Owner: "We already build system as like Zammad. Now we need to build Chatwoot with that system. Could you please review and complete the full application?" Review, gap list and build order: **`docs/UNIFIED_INBOX_PLAN.md`**.
- Round 1 built (no schema change; still revision 9): background work on the local core through a built-in automation account (SLA escalation, routing of email/messenger/portal tickets, automation rules — none of these ran in production before, because the loop needed a Zammad token); event processing from `core_ticket_events`; bell notifications (assigned, customer replied, mentioned, snooze ended; Mentions and My tickets tabs); @mentions in private notes; snooze with timed wake-up; live desk updates over server-sent events (`/cx/desk/stream`, hints only).
- New setting: Setup › Channels › Advanced › Background work (every 20 s). New switch `BRIDGE_BACKGROUND_WORK` (default on; the test suite turns it off and runs ticks itself).
- Host nginx in front of the edge must not buffer `/priyo/cx/desk/stream`; the bridge sends `X-Accel-Buffering: no`, which nginx honours. Check after deploy that live updates arrive.
- Checks: 9 new event tests (routing test needs PostgreSQL and passes there), 3 new workspace tests; full pytest, Postgres suite, workspace 400, build, design check; local browser: a note added elsewhere appears in the open conversation within 5 s; snooze 1 hour, Pending shows "Snoozed until … Wake now"; the server's own loop woke it within one cycle and it reappeared in Open; mention search in note mode.
- Not deployed. The Zendesk import (revision 9, commit `0a46c13`) is also still waiting for deploy approval; deploying this deploys both (backup first; migration 8 → 9).
- Round 2.1 built (no schema change): WhatsApp senders join the one customer with that phone number (Setup › Channels › Advanced › Contacts: on by default; country calling code default none — set 880 for Bangladesh after deploy); customer merge on the profile (managers; stricter privacy choices kept); ticket merge fixed on the local core. 7 new Python tests, 1 workspace test; full pytest 901 passed; browser: merged a duplicate customer, 3 tickets on the kept one, phone filled, duplicate gone from search. The confirmation buttons' layout was changed after the browser check and not looked at again.
- Round 2.2 built (no schema change): Setup › Channels › Inbox settings per mailbox/messenger (agents, assignment in turn with open-ticket limit, greeting, business hours, away message; all off by default); teams with members and turn-taking, "Give to a team" in the conversation; ticket header link opens the ticket in the workspace instead of Zammad. 8 new Python tests (assignment test needs PostgreSQL and passes there), 4 workspace tests; browser: saved inbox settings (summary line correct, unsaveable settings explained), made a team with a member, gave a ticket to it — moved and assigned, kept after reload. Automatic messages were not sent to a real provider.
- Round 2.3 built (no schema change): one set of ticket labels (core tags from the Zendesk import now show, filter, count and can be edited in the desk; core search `tag:`), labels on customers (profile, directory filter, kept on merge), Reports › Labels with CSV. 4 new Python tests, 3 workspace tests; browser: imported tags shown on a ticket, labels added to a customer, report counts right, directory filtered from the report link.
- Round 2.4 built (no schema change): "/" saved replies in the ticket composer, emoji, each agent's own signature (Setup › Personal; added by the server to email/web/messenger replies), quoting the customer's last message in email replies. 3 Python tests, 3 workspace tests; browser: signature saved with preview, "/car" replaced by a saved reply with Enter (not sent), emoji inserted at the caret. Not shown in the browser: an email reply with signature and quote (no mailbox in local data; server tests cover it).
- Round 2.5 built (no schema change): website chat greeting/business hours/away message, typing both ways, files in chat (scanned), ended chats filed as tickets with transcript and missed-reply emails, signed visitors (HMAC, secret made in Setup), and a satisfaction email with a 1–5 rating page when a ticket is resolved. All off by default. 6 Python tests, 3 workspace tests; browser: settings saved, greeting in the widget, typing both ways, chat ended, transcript refused honestly without a mailbox, chat filed as a closed ticket with the transcript. Email delivery not verified (no mailbox locally).
- Round 2.6 built (no schema change): custom attribute values on tickets (checked by type, field permissions honoured, "Still needed" for required ones) and macros that also snooze, assign (me/agent/nobody/team), add/remove labels, set attributes and reply to the customer over the ticket's channel; macros can be edited. Reply runs first so a refused reply changes nothing. 5 Python tests, 3 workspace tests; browser: macro made and edited in the editor, refused honestly without a mailbox, applied (snoozed, assigned, labelled, attribute set), attribute edited in the ticket panel. The reply itself was not sent in the browser (no mailbox locally); the tests cover it.
- Round 2.7 built (no schema change): one agent status from the top bar (Available / Busy / On a break / Offline), automatic Away after idle minutes (default 15; Setup › Channels › Advanced › Agent status) and back on use, optional "Give new tickets only to agents who are Available" (off by default), and Agents now on Reports › Live pulse. 4 Python tests, 3 workspace tests; browser: status menu, Busy on the board with open tickets, Away from an idle heartbeat and back on use.
- Round 2.8 built (no schema change): per-agent notification choices (bell / email / browser pop-up) in Setup › Personal › Notifications; emails for mentions, customer messages, ended snoozes and new unowned tickets behind a new helpdesk switch (off by default); browser pop-ups while Priyo is in the background; bell items labelled. 4 Python tests, 3 workspace tests; browser: settings saved and read back, a pop-up from the live connection (stand-in Notification, the pane blocks real ones), none while Priyo is in front. Deployed 20 Dec (see above).
- Round 2.9 part 1 built (no schema change): outgoing webhooks sent by the worker from `core_jobs` (signed, fixed delivery ids, uncertain never retried, private addresses refused, switch off by default), personal API tokens in Setup › Personal, and Priyo's API over HTTP at `/priyo/cx/api/v1/` with token sign-in only. 4 Python tests, 2 workspace tests; browser: token made, used over HTTP (200), refused without it (401) and after revoking (401); subscription made with a one-time secret, ping refused while switched off. Deployed 21 Dec.
- Round 2.9 part 2 built (**schema revision 10**): the API channel. Priyo's own systems post signed customer messages to a receive address, and agent replies go to their callback address, signed (`docs/API_CHANNEL.md`). Revision 10 widens `ck_core_channel_kind` on PostgreSQL; old SQLite preview folders keep the old check, so use a new one. 5 Python tests and 1 migration test, workspace test updated. Browser (new local data folder): connection added with its one-time secret and switched on; a signed message from a script opened a ticket under the "API channel" source with the "API channel reply" composer. No reply was sent to a real outside address (the tests cover sending). Deployed 21 Dec (see the top).
- Round 2.9 part 3 built (no schema change): the four remaining webhook events are sent (ticket resolved, customer created, service level breached, knowledge article published), and API tokens are rate limited per minute (Setup › Channels › Advanced, default 120). 5 Python tests. Browser: the webhook form lists all eight events with none marked "not sent yet", and the new setting shows. No real webhook sent. Deployed 21 Dec.
- Round 2.10 built (no schema change): Reports › Inboxes (tickets per mailbox/connection, others per channel), Teams (per team plus "No team") and Satisfaction (average, stars, per department/agent/channel, latest comments), each with a period and CSV. Local core only. 3 Python tests, 2 workspace tests. Browser (local data): Inboxes listed the API connection with its ticket, the Teams and Satisfaction empty states showed, and a filled Satisfaction page was checked with one made-up rating (deleted afterwards). The group tables were narrowed after they overflowed at 1024 px. Deployed 21 Dec.
- Next: every round in `docs/UNIFIED_INBOX_PLAN.md` is built. What is left there needs an owner decision (campaign sending D8, AI provider) or real provider accounts (SMS/LINE). Rounds 2.9–2.10 are deployed (21 Dec, see the top).

## 17 December 2026 — Zendesk import on Priyo's own core (schema revision 9), built; deploy waiting for approval

Owner: "Build the Zendesk import next."
- **Setup › Import** (administrators, local core only): Zendesk address, the sign-in email of the agent who owns the API token, the API token (stored encrypted with `BRIDGE_CORE_SECRET_KEY`, never returned), optional start date ("which history" — the owner's open question — is this setting), the department for imported tickets, a department for each Zendesk group (listed by "Check connection"), copy internal notes, copy files, and "keep bringing in new and changed tickets every N minutes until the cut-over". Speed settings: requests per minute (60), export pages per minute (10), seconds of import per worker round (20), tries per ticket (3). Nothing is in code or `.env`; nothing runs until an administrator presses Start.
- **Read-only and silent:** `core/zendesk.py` sends GET requests only (any other method raises) and only to the saved `https://<name>.zendesk.com`; files only from Zendesk's own hosts, signed in only to the saved one. Records go straight into the core tables: no outbox row, acknowledgement, assignment notice or automation. Imported replies show no delivery status.
- **Mapping:** Zendesk organisations → organisations (by name); end-users → customers (deduplicated by lower-cased email; a requester the people export has not reached is fetched); Zendesk agents → existing staff with the same email, never new staff (unmatched agents keep their name on their comments as "Name (Zendesk)"); status new/open/pending/hold/solved/closed → new/open/open/open/closed/closed (pending and hold also tagged `zendesk-pending`/`zendesk-hold`); priority low/normal/high/urgent → 1/2/3/3 (+ tag `urgent`); tags kept plus `zendesk`; owner only when the matched agent can work in the target department; original times kept; HTML cleaned with the desk's allow-list; files within the attachment size limit stored with virus scan pending. The Zendesk number is in the ticket's `zendesk_id` field and searchable as "Zendesk #1234".
- **Resumable:** positions in Zendesk's incremental exports are saved after each page; each ticket with all its comments and files is written in one transaction; HTTP 429 waits `Retry-After`; a refused token stops the import with the reason; a ticket that keeps failing is listed (Setup › Import › Tickets that failed) and can be tried again. Re-runs and catch-ups never make a second copy (`core_import_links`). The address and start date are fixed once records were copied.
- Worker: the import runs inside the local-core worker round after email and messengers, at most "import work per round" seconds, and keeps the worker heartbeat fresh.
- Schema **revision 9** adds `core_import_sources` and `core_import_links` (new tables only). Forward-only: a rollback after migrating needs the database restore.
- Commit `0a46c13`. Checks: 9 new import tests against a fake Zendesk (full import, no second copy, catch-up, rate limit, failed ticket and retry, refused token, GET-only client and address rules, admin only) plus the 8 → 9 upgrade test; pytest 885 passed / 11 skipped; Postgres suite 872 passed; workspace 397, build and design check clean; local browser run against the fake Zendesk (save, check lists groups, start, progress, finished: 3 tickets, 6 messages, 1 file; the imported ticket reads correctly in the desk; local database upgraded 8 → 9).
- **Deploy (not done yet; needs the owner's go-ahead in chat):** git bundle of `lightweight-core` from `317165a`; backup `~/backups/priyo_cx-20261217-import/priyo_bridge.dump` checked with `pg_restore --list`; `docker tag priyo-cx/bridge:0.3.0 priyo-cx/bridge:0.3.0-pre-import-20261217`; fast-forward `~/priyo_cx`; the usual compose `up -d --build` (runs migrate 8 → 9); restart the edge. **Rollback:** stop bridge and worker, restore that dump into `priyo_bridge`, `git checkout 317165a`, tag the pre-import image back to `priyo-cx/bridge:0.3.0`, compose `up -d` without build, restart the edge.
- **Not verified:** a real Zendesk (needs the owner's Zendesk address and an API token, entered in Setup › Import); the speed against a large account (at the default 60 requests a minute, about 3,600 tickets an hour, since each ticket needs one comments request; raise it within the Zendesk plan's limit). Not imported: Zendesk custom fields, satisfaction ratings, macros, views, triggers, help-centre articles, side conversations, call recordings; inline images that are only links inside the HTML stay links to Zendesk.

## 16 December 2026 (later) — Website live chat on Priyo's own core, deployed

Owner: "Build the live-chat visitor widget and deploy it."
- The support widget's chat and the agent's Tickets › Live chat screen used Zammad's chat socket. The bridge now serves the same `/ws` events itself (`services/bridge/priyo_bridge/chat_socket.py`); chats are the bridge's own chat records (`live_chat.py`), so the chat report, visitor ratings and chat-to-ticket conversion read the same rows. No schema change (still revision 8); a small index row `chat-live-index` lists open chats (and each agent's chats ended in the last hours) so polling never scans history, and it is rebuilt from the records every 30 s.
- **Off until switched on:** Setup › Channels › Website chat (switch plus limits: waiting visitors, chats per agent, minutes before an unaccepted chat whose visitor left is ended, open widgets, hours ended chats stay listed). The widget must also be published in Support widget with the websites listed; cx.priyolab.net itself is always allowed (for testing in `/priyo/workspace/widget.html`).
- Rules: agents use their own signed-in session (re-checked every 2 minutes, needs `chat.agent`); visitors are anonymous, the random chat id in the widget tab is the only key; only same-origin sockets are accepted; a message is echoed to its writer only after it is stored, nothing is resent automatically, a refused agent message (outbound guard, not your chat) says why; accepted chats are ended only by the agent or the visitor.
- Widget: optional name and email before starting, "Leave the queue" and "End chat", clear "everyone is busy" / "not available" answers. Conversion to a ticket uses the email the visitor gave and reuses an existing customer with that email. Fixed on the way: a status change in the operator console hid the agent from visitors; the visitor's own message bubble was white on near-white.
- Proxy: Caddy sends `/ws` to the bridge when `BRIDGE_CORE_BACKEND=local`. Image adds `websockets==17.4`; uvicorn runs with `--ws websockets --ws-max-size 65536` (uvicorn prints a deprecation notice for this implementation name; harmless, switch to `websockets-sansio` in a later image).
- Deployed at `5952b4e` (git bundle, nothing pushed). Backup before: `~/backups/priyo_cx-20261216-chat/priyo_bridge.dump` (verified), image `priyo-cx/bridge:0.3.0-pre-chat-20261216-chat`. Rollback: tag that image back to `priyo-cx/bridge:0.3.0`, `git checkout a5ccdad` in `~/priyo_cx`, compose `up -d` without build, restart the edge (no database restore needed: no schema change).
- Checks: chat socket tests 13 (repeated runs stable); pytest 876 passed / 11 skipped; Postgres suite 863 passed; workspace 397, build and design check clean; local browser run of a full chat (visitor queue, accept, Bangla text and HTML shown as text, visitor reply, visitor ends, rating, reload keeps the ended chat, ticket created). Live: health ready, `/ws` answers through the edge, other origins refused, website chat reports switched off.
- **Not verified on production yet:** a real chat on cx.priyolab.net (needs the owner to switch website chat on and be available), the widget on a real Priyo website, many simultaneous visitors. Not built: file attachments in chat, typing indicators, chat routing to departments (one queue for all agents), email copy of the transcript to the visitor.

## 16 December 2026 — Setup › Channels deployed (schema revision 8)

Owner: "We should build configuration of all types of messenger including email SMTP. Nothing should be hard coded" and "When needed we will enable by providing the configuration inputs."
- **Setup › Channels** (local core only): Email (IMAP and/or SMTP; separate SMTP sign-in for relay services; server presets are only a shortcut), Messengers (WhatsApp Cloud API, Facebook Messenger, Instagram, Telegram), the Send log for every channel, and Advanced settings. Every connection starts **switched off** and cannot be switched on while a required field is missing. Forms are drawn from the server's field definitions (`core/channels.py` KINDS) and tunables (`core/config.py`).
- No channel value is in code or `.env`: tokens and app secrets are encrypted with `BRIDGE_CORE_SECRET_KEY` and never returned; retries, back-off, time-outs, attachment size, mailbox interval, acknowledgement/assignment texts, Meta Graph address and version, Telegram API address are settings with validated defaults.
- Inbound: one webhook address per connection (`/priyo/cx/channels/hooks/<key>`), shown with Meta's verify token in Setup; requests need the provider signature. "Register webhook" sets Telegram's webhook, and for Meta sets the app callback (when App ID is entered) and subscribes the WABA/Page.
- Outbound: desk composer gets a "<Messenger> reply" mode; replies are queued and sent by the worker with the email rule (uncertain is never resent without an operator); the 24-hour window (Messenger 7 days with the Human Agent tag) is checked before queueing; files cannot be sent on messengers yet (refused with a message).
- Deployed to cx.priyolab.net at `2223cfa` (git bundle, nothing pushed); migration 7 → 8 ran. Backup before: `~/backups/priyo_cx-20261216/priyo_bridge.dump` (verified), image `priyo-cx/bridge:0.3.0-pre-channels-20261216`. Rollback needs that database restore plus the image tag (revision 8 cannot be downgraded).
- Checks: pytest 863 passed / 11 skipped; Postgres suite 849 passed; 7 → 8 upgrade tested on SQLite and on a throwaway Postgres; workspace 397 passed, build and design check clean; browser check of Setup › Channels (add WhatsApp with made-up values: saved switched off, missing field listed, switch-on blocked, webhook address shown).
- **Not verified with a real provider:** no real WhatsApp/Meta/Telegram account or mailbox has been connected; first real use is the owner's configuration. Not built: sending files on messengers, WhatsApp template messages (needed to write first or after 24 hours), SMS/LINE/X/Discord/WeChat providers.

## 15 December 2026 (night) — lightweight core deployed to cx.priyolab.net in local mode (read this for production)

Owner asked to build the full application and deploy it for testing on cx.priyolab.net (owner works remotely and cannot test locally). **Production now runs on Priyo's own core, not Zammad.**
- VM `~/priyo_cx` is on branch **`lightweight-core`** at `287d9fa` (fast-forward from `deploy-20261214@097279a`, moved as a git bundle; nothing pushed to GitHub). `.env` gained `BRIDGE_CORE_BACKEND=local` and `BRIDGE_CORE_SECRET_KEY` (generated on the VM, never printed; losing it means re-entering mailbox passwords and two-step set-ups). Schema migrated 6 → 7.
- Started with the same compose command as 14 Dec (upstream + priyo + behind-proxy, `--profile attachment-scan`), then `docker restart priyo-cx-priyo-edge-1`.
- Edge in local mode: `/` and every old Zammad address redirect to `/priyo/workspace/`; `/help` is the core's public help centre. Zammad's containers still run (untouched, unused) for a quick switch back; stopping them is the owner's decision.
- Accounts carried over from Zammad (0 tickets there): nantu@priyo.com (admin + agent, full access to department 1 "Customer support"), sagor@priyo.com (admin), none2das@gmail.com (customer). Each got a one-time set-password link (48 h) given to the owner in chat; new links: Setup › Helpdesk › Staff › New link, or `docker exec priyo-cx-priyo-bridge-1 python -m priyo_bridge.core.admin invite --email …`.
- Checked over public HTTPS: `/priyo/health/ready` = `{"schema_revision":7,"core_backend":"local"}`, `/priyo/cx/status` `sign_in: local`, redirects as above, `/help/en-us` 200, sign-in screen renders; bridge and worker healthy, no errors in their logs.
- **Backups taken just before:** `~/backups/priyo_cx-20261215/` (`priyo_bridge.dump`, `zammad.dump`, both verified with `pg_restore --list`), folder copy `~/priyo_cx.bak-20261215`, image tag `priyo-cx/bridge:0.3.0-pre-core-20261215`.
- **Switch back to Zammad (keeps the new code):** set `BRIDGE_CORE_BACKEND=zammad` in `.env`, run the compose `up -d` (no build), restart the edge. Data made in the core stays in the core tables, unused.
- **Full rollback to the 14 Dec code:** needs the database restore, because revision 7 cannot be downgraded: stop bridge/worker, restore `priyo_bridge.dump` into `priyo_bridge`, `git checkout deploy-20261214`, `docker tag priyo-cx/bridge:0.3.0-pre-core-20261215 priyo-cx/bridge:0.3.0`, compose `up -d` without build, restart the edge.
- **Owner to configure in Setup › Helpdesk:** email (use a test mailbox such as cx@priyo.com with a Google app password; never support@priyo.com before cut-over), staff and departments, saved replies, two-step sign-in.
- **Not built yet:** WhatsApp/Messenger/Telegram live connections (Phase 4b), the live-chat visitor widget (was Zammad's), Zendesk history import, load test against targets, restore rehearsal.

## 15 December 2026 — lightweight core, Phases 0–2 (branch `lightweight-core`)

This folder is now a git checkout (history from `deploy-20261214`); work happens on branch `lightweight-core`, local only, not pushed. Owner: build the lightweight application first, set up email afterwards.
- `priyo_bridge/core/`: `models.py` (core_* tables, schema revision 7), `calls.py` (catalogue of all 40 Zammad call shapes, by phase), `transport.py` (answers them in-process; unbuilt = 501, unknown = 404).
- Settings: `BRIDGE_CORE_BACKEND=zammad|local` (default zammad, unchanged behaviour); `BRIDGE_FROZEN_MODULES` (JSON list of module names; core modules refused).
- `tests/test_core_contract.py` fails if any module adds an uncatalogued Zammad call.
- Owner decisions (15 Dec): keep all features, nothing frozen; WhatsApp/Messenger/Telegram at launch (plan §7a, Phase 4b; Meta verification should start early); name stays "Priyo Helpdesk".
- **Phase 1 built (accounts):** `core/accounts.py` answers 17 of 39 Zammad calls (users, roles, groups, organisations, signshow, password reset) with Zammad's access rules; `core/auth.py` = `/cx/auth/*` (login, logout, forgot/reset, change password, two-step set-up/confirm/disable; 404 unless local); `core/security.py` (scrypt passwords, SHA-256-hashed tokens, TOTP, AES-GCM secrets with `BRIDGE_CORE_SECRET_KEY`); `core/sessions.py` (`priyo_session` cookie, 8 h idle / 7 days); `core/admin.py` (create-admin, invite, service-token, unlock — prints one-time set-password links, never passwords). Workspace: `LocalSignIn.tsx` shown when `/cx/status` says `sign_in: local`; "Sign out" in the account menu. New dependency: `cryptography==46.0.3` (+ cffi, pycparser in the lock).
- **Phase 2 built (tickets):** `core/tickets.py` — the desk queue, search, ticket detail, notes, replies, state/priority/owner changes, portal list/create/reply and attachments all run with no Zammad (31 of 40 calls built; the rest are Phase 4). Owner id 1 = system user = unassigned; ticket number = 10000 + id; files stored in Postgres by SHA-256 (`core_files`); ticket updates lock the row. Details: plan, "Progress log".
- **Next: Phase 3 (email)** — outbox worker for SMTP, IMAP polling with threading/loops/bounces; test only with a test mailbox (never support@priyo.com before cut-over). Saved-reply and two-step-sign-in screens are still missing.
- Try it locally: `.venv/bin/python scripts/run_local_core.py --sample --data /some/folder` after `npm --prefix apps/workspace run build`, open the printed link on http://127.0.0.1:8200.
- Emails (invites, resets) are queued in `core_outbox` and not sent until Phase 3 (email); until then use the printed links.
- Next: Phase 2 — tickets (tickets/search, tickets CRUD, ticket_articles, attachments, ticket_overview, states, search, text_modules).

## 15 December 2026 — decision: replace Zammad with an own lightweight Python core

Owner asked for a lightweight, faster application of our own in Python. Plan written: `docs/LIGHTWEIGHT_CORE_PLAN.md` (keep the React workspace and the FastAPI bridge; the local core answers the same Zammad calls in-process; Postgres-only stack; ~8–9 weeks). Phase 0 is built (above). Open owner decisions are in section 14 of the plan. support@priyo.com is live on Zendesk (owner, 15 Dec) — do not connect it to Priyo CX before cut-over; use a test mailbox such as cx@priyo.com. Email on production is still unconfigured: waiting for that test mailbox's Google app password (the placeholder notification channel was switched off on 14 Dec so password resets work).


## 14 December 2026 (night) — prod VM cleanup and hardening (51.222.28.107)

Owner-approved host work on the shared VM (affects every app on it, not only Priyo CX):
- **Removed:** PostHog (12 volumes ~5.7 GB, `~/posthog`, its compose files and two secrets files incl. `~/.env`, nginx site and certificate for posthog.priyo.com); Coolify (`/data/coolify`, its volumes and those of the Taiga, Leantime and OpenProject apps it deployed; database copies kept in `~/backups/coolify-20261214/`); Coolify's root SSH key (backup `/root/.ssh/authorized_keys.bak-20261214`); 30 empty anonymous volumes; build cache; old `/tmp` bundles. Disk 31 GB → 22 GB including a new swap file.
- **Added:** 4 GB `/swapfile` (swappiness 10); journald cap 500 MB; weekly btmp rotation; fail2ban sshd jail (office IP 119.40.89.182 exempt); host firewall `priyo-firewall.service` loading `/etc/nftables-priyo.nft` (own `inet priyo_fw` table, input hook only: SSH/HTTP/HTTPS in, Docker and container traffic untouched). Do NOT use Debian's `nftables.service`: its config flushes Docker's rules.
- **Hardened:** SSH keys only (`/etc/ssh/sshd_config.d/05-priyo-no-passwords.conf`, `10-priyo-hardening.conf`), root login off, `debian` account password locked; nginx TLS 1.2/1.3 only and `server_tokens off` (backup `/etc/nginx/nginx.conf.bak-20261214`); LLMNR off; network sysctls (`/etc/sysctl.d/99-priyo-hardening.conf`); secret files and dumps mode 600.
- **Docker Swarm left** (unused). Doing so broke Docker's embedded DNS until `systemctl restart docker` — about 4 minutes of cx.priyolab.net downtime. Then Docker 29.2.1 → 29.10.2 and a reboot onto kernel 6.1.0-58 (was 6.1.0-50, 158 days up); everything restarted on its own.
- Verified from outside: only 22/80/443 reachable; cx.priyolab.net and logging.priyo.com respond; all 18 containers up. deied, ipay-client, ipay-wallet-api and ledger-api were already down before this work (no containers).


## 14 December 2026 (late) — UI, UX and performance round (deployed to cx.priyolab.net)

Owner asked to make the app more professional and modern and faster, then approved deploying it. Commit `bf3558d` on `deploy-20261214`, **deployed** to cx.priyolab.net (VM `~/priyo_cx`, bridge image `d1326b8f6dec`; bridge and worker healthy, migrate exit 0, 14 containers up, public HTTPS serves the 46 kB entry and the new code). **Not pushed to GitHub.** Rollback of this round only: `docker tag priyo-cx/bridge:0.3.0-pre-ui-20261214 priyo-cx/bridge:0.3.0`, `git checkout 83ce484` in `~/priyo_cx`, then the compose `up -d` without `--build` (no schema change; edge untouched). Not verified on production: a signed-in walkthrough.
- **Performance:** every section in `App.tsx` is a `React.lazy` chunk behind `<Suspense>` with a loading state; the ticket desk is prefetched at sign-in. Entry JS 930 kB → 46 kB (231 → 14 kB gzip); the shared vendor chunk is 233 kB (73 kB gzip); each section loads when first opened. CSS that components import themselves is imported first in `App.tsx`, so the built stylesheet is byte-identical apart from one new loading rule (checked).
- **Copy:** build numbers (inc-NN), competitor comparisons and audit jargon removed from Setup, Marketplace and the chat operator console; `tests/ui-polish.test.mjs` fails if they come back in visible strings.
- **Top bar:** six labelled modules (Tickets, Customers, Knowledge, Reports, Operations, Setup) + More; secondary modules live in More at every width and appear in the bar only while open.
- **Controls:** round avatars everywhere, no empty cover band in the customer card, the queue wait warning is a short amber pill (full text in its tooltip), stat cards hide flat sparklines and "No change" lines, the queue toolbar is two rows.
- **Keyboard:** Ctrl/Cmd+K (and /) opens a command palette with Go to / Create commands plus search; arrow keys move through results; J/K move through the queue. Helpers in `src/commandPalette.ts`.
- Checks: frontend 397/397, tsc, build, check:design clean; browser check at 1440/1280/1024/768/375 and dark mode on the synthetic preview. Bridge unchanged.
- Not done from the recommendations: Knowledge reader/manager split, HQ vs Reports merge, Customers A–Z strip, mobile bottom tab bar, Priyo ticket topics and KB content, custom date picker.


## 14 December 2026 (evening) — merged and deployed to cx.priyolab.net (read this for production)

**Production VM** `51.222.28.107` (`ssh ubuntu@...`, a shared host: Priyo Pay logging stack, Coolify and other sites also run there; host nginx owns 80/443 and forwards to the Priyo edge on `127.0.0.1:8480`). Site: **https://cx.priyolab.net**. Code: `~/priyo_cx` on branch **`deploy-20261214`** (head = the merge commit `c4567cc` plus this docs commit). Started with `docker compose --profile attachment-scan --project-directory ~/priyo_cx --env-file .env -f deploy/upstream/compose.yml -f deploy/compose.priyo.yml -f deploy/compose.behind-proxy.yml up -d --build` (equivalent to `scripts/priyo up`, whose preflight refuses on this host because under 10 GiB RAM is free). Schema migration ran: revision 6. Zammad data at deploy: 0 tickets, 3 users.

**What the branch is:** `dev@7f8662d9` (PR #13) + this session's commit (review fixes, profile-timezone due dates, outbound reply safety guard) + the VM's functional commits cherry-picked (chat-to-ticket receipt; CSRF on five desk writes and chat-transcript ticket access; behind-proxy deploy; container caps, worker back-off, narrower scans; "Priyo Helpdesk" wording; session cache and capacity for 10-15 agents) + a `-s ours` merge of the VM branch `review-fixes-20261208` recording what was deliberately **not** taken: the navy/yellow (and red) Priyo brand, Zammad screens restyled at the edge, "CX polish" on the old layout, the VM's UTC-only timezone test fix and its lazy-loaded `App.tsx`. Owner decision: **keep the evergreen design**. Re-applying lazy section loading on the redesign shell is an open, separate change.

**Verified:** merged code — frontend 390/390, `tsc`/build/`check:design` clean, bridge pytest 790 passed / 11 skipped. On the VM: migrate exit 0, bridge + worker healthy, all 14 priyo-cx containers up, logging stack untouched; through the edge and over public HTTPS: `/`, `/priyo/cx/status`, `/priyo/workspace/`, Zammad CSS/logo/favicon 200; `/priyo/cx/desk/outbound-guard/terms` and `/desk/workforce/workload` 401 (exist, need sign-in); old `/desk/capacity/workload` 404; the served bundle contains the guard and the new wording. The edge needed a restart (about 4 s) because Caddy's admin API is off and the brand-only routes were removed from the Caddyfile. Browsers that cached the VM's Priyo-themed Zammad stylesheet may keep it until their cache expires (Zammad admin screens only).

**Not verified:** a signed-in browser walkthrough on production, `test_postgres.py`, Docker `smoke_bridge.py`, native Zammad probe, load. Go-live gates G1-G11 remain unsigned; this is a deployment, not acceptance.

**Rollback** (data volumes are untouched; schema did not change):
- Code and image: `cd ~/priyo_cx && git checkout review-fixes-20261208`, `docker tag priyo-cx/bridge:0.3.0-pre-20261214 priyo-cx/bridge:0.3.0`, then the compose `up -d` above without `--build`, and `docker restart priyo-cx-priyo-edge-1`.
- Full copy of the old folder (with `.env` and git): `~/priyo_cx.bak-20261214`.
- Database dumps taken just before deploy: `~/backups/priyo_cx-20261214/` (`priyo_bridge.dump`, `zammad.dump`, `zammad-storage.tgz`; both dumps verified readable with `pg_restore --list`).

**Not on GitHub yet:** `deploy-20261214` exists on the VM and in a local clone only. Push it and open a PR into `dev` only with the owner's approval.

**Setup after deploy:** supervisors should open Setup › Privacy › *Customer reply safety* and enter the partner, provider and internal names customers must never see (the list is empty until then; card numbers, CVCs, codes and requests for secrets are already checked).


## 14 December 2026 — PRD v1.0 review checkpoint

**Current baseline (from the owner's PRD v1.0, 10 Dec 2026):** PR #13 (Zoho-following redesign + full dark mode + draggable panels) merged into `dev` at `7f8662d9`. `main` is still `d67df1c1` and is not touched. Version 0.3.0, extension schema **6** on `dev`. The two 9 December entries below are **superseded**: PR #12 (top nav) merged and its SLA/routing `_tombstone` 500 was fixed; PR #11 merged. PRD v1.0 is the team handover; its section 10.1 proposals are working defaults, not owner decisions. Go-live is unsigned; 0 of 568 requirements formally accepted.

**This working folder** (`~/Projects/cx-priyo-support`) is **not a git clone**: its code matches the post-dark-round state (PanelSplitter, 37 + 37 dark tokens, `_tombstone` fixed), but it cannot be proven equal to `dev@7f8662d9`. Before committing, copy these changes into a real clone of `dev` on a new short branch; push only with the owner's approval. The PRD's `~/workspace/priyo-cx-team/...` paths do not exist on this machine.

**Fixes made in this review (not yet committed or pushed):**
- R16 closed: Reports › Agent availability called `/desk/capacity/workload` (404). Now `/desk/workforce/workload` in `StaticReports.tsx` and `analyticsHelpers.ts`; new regression test in `tests/inc24-analytics.test.mjs` checks every report/widget source against the bridge's real GET routes.
- Timezone-dependent test fixed: `inc16-tickets.test.mjs` "due bands" passed only in UTC (CI) and failed in Asia/Dhaka. Owner decision (14 Dec 2026): "Due today" follows the agent's **Zammad profile timezone** (`/me` → `preferences.timezone`; the bridge already falls back to the organisation timezone), not the browser. `dueBandMatch(due, band, now, timeZone)` compares `calendarDay()` in that zone; an unknown zone falls back to the browser day. TicketDesk passes `user.timezone`. Tests pass in UTC, Dhaka, Los Angeles and UTC+14.
- `AGENTS.md`: schema revision 5 → 6; `npm test` and `check:design` added to the normal checks; push rule aligned with the owner's no-push-without-approval rule.

**PRD v1.0 corrections found against the code (update the PRD at its next review):**
- R5 is stale: `tests/test_foundation.py::test_every_original_catalogue_bullet_is_traceable` **passes**. Register: 568 = 208 partial / 360 unverified / 0 verified.
- R7 / 7.3 are stale: `privacy.py` `POST /erasure-requests/{id}/execute` erases bridge-held customer records (consent, CSAT, community, surveys, custom-object rows and their audit rows), needs a second supervisor and verifies by absence. Still open: erasure of native Zammad identity/tickets.
- R6: publication is implemented through the native KB API (`knowledge_publish.py`), not a 501; live confirmation against Zammad 7.3.0 is still owed.
- R13 partly closed: `create_task` exists; there is no `add_tag` action kind.
- R15 confirmed still open: `native.py` reads only direct `group_ids`.
- Section 4.6 says "Built and verified" while listing publication as possibly 501; section 5.5 still describes the rail; the repo is called public in the PRD but private in older docs (check which is true: docs contain the owner's account names and the Zoho test org).
- Roadmap gap: no milestone works the 360 unverified requirements toward acceptance, though G11 requires every required ID linked to evidence.

**Checks run here on 14 Dec 2026 (Python 3.14, Node 22, before the fixes):** bridge pytest 771 passed / 11 skipped / 1 failed (the e2e wrapper repeating the frontend failure); frontend 380/381 (the timezone test); build and `check:design` passed. Docker smoke, `test_postgres.py` and native Zammad were not run. Results after the fixes are in `docs/WORK_LOG.md`.


## 9 December 2026 — Top-nav redesign round 2 (SUPERSEDED: merged as PR #12; SLA delete bug fixed)

User asked for the left icon-only rail to become a top horizontal bar with labels (Zoho Desk-like), a small search, the ticket-views toggle removed, a decluttered queue toolbar, one settings entry (avatar), and discoverable admin (team/SLA/rules). Implemented in `apps/workspace/src/` (`TopBar.tsx` rewrite, `App.tsx` rail removal, `TicketDesk.tsx`/`TicketViews.tsx` toolbar, new `ui-topnav.css` last in `main.tsx`, `SetupHome.tsx` admin shortcuts) plus `tests/e2e/ui_contracts.py` evergreen-shell contract updated. Verified locally: bridge pytest **766 passed / 13 skipped / 0 failed**; frontend `npm test` **332 passed / 0 failed**; `tsc`, `npm run build`, `check:design` clean. Playwright probe vs local preview (`:8100`/`:5173`) at 1920/1440/1280/768/390: no page overflow, no rail/toggle/gear, compact search, drawer opens/closes at 768, admin pages load; SLA policy + routing rule + team created in sample data (then delete attempted). Evidence: `~/workspace/priyo-cx-team/top-nav-redesign/` (probe.py, probe.json, screenshots). Two pre-existing bugs fixed along the way because they blocked the acceptance: (1) crossing into ≤1100px left the customer panel open as a fixed modal that inerted the workspace (`TicketDesk.tsx`/`LiveChatPanel.tsx` now close it on the breakpoint crossing); (2) `.desk-stage` was not a flex column, so the desk overflowed by the 52px top bar and clipped the health strip/composer (fixed in `ui-topnav.css`, tickets route only). One pre-existing crash fixed: Setup › People crashed on seeded roles (`item.data.name` on flat records; `SetupPeople.tsx` now reads either shape). Still open / not fixed (backend, out of scope): SLA/routing delete returns 500 — `_tombstone` is called in `sla_routing.py:434,479,549` but defined only in `automation.py`/`contracts.py`, never imported; two probe SLA policies + one probe routing rule remain in the local preview only. Do NOT merge `dev` to `main`.

## 8 December 2026 — Vercel preview fix (branch `vercel-preview-fix`, PR #8; historical entry, see 14 Dec)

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
python3.14 -m venv .venv   # any Python 3.13 or later; plain python3 may be older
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
