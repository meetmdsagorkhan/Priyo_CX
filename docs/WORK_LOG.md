# Work log

## 24 December 2026 — Audit-fix Waves 3+4 (core + UI polish), local only

Routing/automation/SLA/duplicates/CSAT/scheduled reports/email quality; RBAC Lead/Viewer/custom roles,
2FA recovery, session revoke, erasure closed, backup/restore drill, 1k-ticket performance 17–58 ms;
branded public help centre + Bangla portal/help/widget; UI polish D1–D19/D32/D33/D47/D65, one
loading/empty system, 90-entry screenshot matrix 0 h-scroll/0 overflow. Tester defects D-T1..D-T12
(leaks, export bypass, CSV formula, rate-limit, bulk atomicity, Viewer semantics, LIKE, matrix, mobile
search, loaders, tooltips) fixed and retested. Checks: pytest 1188/0/15 batched, npm 562/562.
See CONTINUE.md for external blockers.

## 24 December 2026 — Audit-fix Wave 2 (channels), local only

Channel connections rebuilt: Google/Microsoft OAuth, forwarding address, SendGrid API, SMTP Advanced,
WhatsApp Embedded Signup, Messenger/Instagram Page picker, on a common connection platform (vault,
signed webhook gateway, delivery log, send-test, not-live until both tests pass). Old manual settings
demoted to Advanced, never connected. Fake-verified only; nothing live with a real account. Independent
tester broke all 8 areas first pass; gap fixes + retest 7 PASS/1 PARTIAL; final malformed-payload and
disconnect/secret-hygiene fixes done. Checks: pytest 1084/15 skipped, npm 533/533. See CONTINUE.md
for provider-approval blockers.

## 23 December 2026 — Audit-fix Wave 1 (Critical/P0), local only

Completed the Critical/P0 items from the 23 Dec helpdesk audit in this tree (not deployed, not pushed):
token scopes/expiry/revoke, Urgent + real Pending, conflict banner, real merge, recycle bin, sole-manager
publish, reversed-text editor fix, counts/notifications/public-reply honesty, Setup anchoring 58/58,
placeholder Preview labels, raw-internal purge, fixed nav, scheduler + seeded SLA, widget guest route +
diagnostics + preview=production proven locally. Schema revision 11. Checks: pytest 1010 passed/15 skipped,
npm 497/497, build/tsc/check:design clean. See CONTINUE.md for blockers (Cloudflare widget exemption,
live token server-side revoke).

## 23 December 2026 — Locked scrolling fixed

Setup and Operations pages could not be scrolled, and an open ticket was cut off on short screens. Fixed in
`zoho-inc26.css` (deployed as `9a1cd6a`). See CONTINUE.md.

## 23 December 2026 — New mailboxes start from now

A newly connected live mailbox no longer turns old mail into tickets or answers old senders (deployed as `bf4189b`).
See CONTINUE.md.

## 23 December 2026 — Production clean-up

Stale queued emails, a probe record and used sign-in links removed after a backup; SLA-run log growth fixed in
`d988826` (not deployed yet). See CONTINUE.md.

## 23 December 2026 — Final review (deployed `f055f74`)

Independent code review (7 findings fixed) and full screen sweep; dashboards complete. See CONTINUE.md.

## 22 December 2026 — Review rounds 3–4 (deployed `6926511`)

Dashboard and report wording; fonts no longer blocked by the security policy. See CONTINUE.md.

## 22 December 2026 — Review round 2 (deployed `5801d4c`)

Automation rules for field changes, unassigned and SLA breach now run; ticket numbers accepted and shown across
operations and contracts; saved-reply placeholders; reload after a deploy. See CONTINUE.md.

## 22 December 2026 — Tester account and end-to-end run

nantu@priyo.com created on production as tester. End-to-end run on the production build locally; four bugs (customer
reply did not reopen, merge by number, hidden single-ticket filter, channel label), two missing pieces (customer portal
link, New article) and design/wording issues fixed in `a5d80d3`. See CONTINUE.md.

## 22 December 2026 — Live UI review

Every screen reviewed at desktop and phone width. Customer portal sign-in and sign-out, phone layout of Setup,
page backgrounds, menus closing, API channel label, internal words removed from screen text. `16fc8c3` deployed to
helpdesk.priyospace.com. See CONTINUE.md.

## 22 December 2026 — Production go-live at helpdesk.priyospace.com

Final archive, Zammad removed, fresh empty database with new keys, new domain with HTTPS, cx.priyolab.net switched off,
admins re-created with one-time links, old backups and images removed. See CONTINUE.md.

## 22 December 2026 — Ticket detail round

History tab (core ticket_history call + desk endpoint), message filter, previous/next ticket arrows, the customer's
other tickets in the side panel. No schema change. Deployed `b010e88` 22 Dec ~11:25 UTC.

## 22 December 2026 — Ticket list rounds 1–2

Deployed `aea0ac8` to production 22 Dec ~10:07 UTC (backup first, no migration). Health ready.

Round 2: ticket counts beside views; read-only quick preview from the table layout. Not deployed.

Cards show channel, owner, priority and customer waiting time; bulk selection in the card list; table column chooser,
header sorting and readable priority/status; paging range; phone fix for table layout. Not deployed.

## 21 December 2026 — Full review, fixes, application guide and deploy plan

Reviewed backend, frontend and deployment. Fixed: public source download exposed operator notes; email thread
matching by wildcard sender; client address behind the host proxy (rate limit/lockout); unreadable-secret handling;
non-ASCII recipients; import-only mailbox used to send; ticket delete with sent mail; author in a shared
organisation; label filter across pages; Setup list error states; product name and leftover wording; Administration
link on the local core; activity/assistant loading states; input labels. Added the local-core Compose override,
deploy and backup scripts, a nightly backup timer, `docs/APPLICATION_GUIDE.md` and `docs/DEPLOY_PLAN.md`. Deployed to cx.priyolab.net as `ce017ae` (rollback in
CONTINUE.md).

## 21 December 2026 — Round 2.11: duplicates, team filter, rating on the ticket, label colours

Deployed to cx.priyolab.net as `00ff820` (no schema change; rollback in CONTINUE.md).

Possible-duplicate customers in the merge panel; "My teams' tickets" filter; the customer's rating and comment in
the ticket panel; label colours and descriptions in the Tags view. No schema change. Checked in the browser on
local synthetic data (sign-in, filter, rating panel, Tags view colour save, merge suggestion up to the confirmation;
no merge made). Fresh set-password links for sagor@priyo.com were made on production at the owner's request. Sagor's password then
worked, but the account had only the Admin role, and the workspace needs the Agent role, so it refused right after
sign-in. At the owner's request the Agent role and full access to "Customer support" were added on production
(direct database change, matching nantu@priyo.com). An administrator without the Agent role now gets a message saying
exactly that (`native.py`), instead of being pointed at the customer portal.

## 21 December 2026 — Staff sign-in explained; forgot-password fix deployed

Staff could not sign in because no password had ever been set (15 Dec invitation links expired unused) and no
sending mailbox exists for reset emails. Fresh one-time links were given; both staff set passwords. "Forgot password"
now says when no email can be sent (deployed `e44c858`, no schema change; rollback in CONTINUE.md).

## 21 December 2026 — Rounds 2.9 and 2.10 deployed to cx.priyolab.net

`81555dd` deployed by git bundle (nothing pushed); migration 9 → 10; backup
`~/backups/priyo_cx-20261221-api/priyo_bridge.dump` (44 tables), image `priyo-cx/bridge:0.3.0-pre-api-20261221`. Health
reports revision 10, the API path and Authorization header pass the edge, new tabs served, no errors after a tick.
Rollback (needs the database restore) in CONTINUE.md.

## 21 December 2026 — Unified inbox round 2.10: inbox, team and satisfaction reports

Three new Reports tabs on the local core with periods and CSV export: tickets per inbox, per team, and customer
ratings per department, agent and channel with the latest comments. No schema change. Not deployed.

## 21 December 2026 — Unified inbox round 2.9 part 3: remaining webhook events, API rate limit

Ticket resolved, customer created, service level breached and knowledge article published are now really queued and
sent (still behind the Webhooks switch); customer contact details only to subscriptions that ask for content. API
tokens limited per minute (429 with Retry-After). No schema change. Not deployed.

## 20 December 2026 — Unified inbox round 2.9 part 2: API channel (schema revision 10)

A fifth channel kind for Priyo's own systems: signed customer messages in, signed agent replies out through the
outbox (uncertain sends never retried, private callback addresses refused), secret made and shown once, "API channel"
inbox source. Revision 10 widens the channel-kind check on PostgreSQL (forward-only). Not deployed.

## 20 December 2026 — Unified inbox round 2.9 part 1: webhooks and API tokens

Outgoing webhooks are really sent from the job table (switched off by default); personal API tokens from the screen;
the local core's API reachable over HTTP with token sign-in only. The API channel follows in part 2 (revision 10).

## 20 December 2026 — Round 2.8 deployed to cx.priyolab.net

`2ab4a14` deployed by git bundle; no migration; backup `~/backups/priyo_cx-20261220-notify/priyo_bridge.dump`
verified; rollback tag `0.3.0-pre-notify-20261220`. Checked from outside; no signed-in walkthrough.

## 20 December 2026 — Unified inbox round 2.8: notification choices

Each agent chooses bell, email and browser pop-up per kind of ticket notification; notification emails behind a new
switch (off by default); a new optional "new ticket nobody owns" notice; browser pop-ups. No schema change.

## 20 December 2026 — Deployed to cx.priyolab.net

Owner approved deploying everything. `00dbb0a` deployed by git bundle (nothing pushed); migration 8 → 9; backup
`~/backups/priyo_cx-20261220-inbox/priyo_bridge.dump` verified; rollback image tag `0.3.0-pre-inbox-20261220`.
Health and served build checked from outside; no signed-in walkthrough on production.

## 20 December 2026 — Unified inbox round 2.7: agent status

One status from the top bar for chat and tickets, automatic Away when idle, optional assignment only to Available
agents, and Agents now on the live board. No schema change; tests and local browser checks pass.

## 20 December 2026 — Unified inbox round 2.6: custom attributes and macros

Custom attribute values on tickets with type checks and field permissions; macros that snooze, assign or give to a
team, label, set attributes and reply to the customer, applied once in a safe order, and editable. No schema change;
tests and local browser checks pass; not deployed.

## 20 December 2026 — Unified inbox round 2.5: website chat widget

Away hours and greeting, typing, files, chats filed as tickets with transcript and missed-reply emails, signed
visitors (HMAC) and a satisfaction email on resolve. No schema change; all off by default. Tests and local browser
checks pass; email delivery not verified; not deployed.

## 20 December 2026 — Unified inbox round 2.4: composer extras

"/" saved replies, emoji, agent signatures and quoted email replies. No schema change. Tests and local browser
checks pass; not deployed.

## 20 December 2026 — Unified inbox round 2.3: labels everywhere

Ticket tags read and written in both stores (bridge overlay and core), labels on customers with a directory filter,
and a label report. No schema change. Tests and local browser checks pass; not deployed.

## 20 December 2026 — Unified inbox round 2.2: inbox settings and teams

Per-connection settings (agents, assignment in turn, greeting, business hours, away message) and teams as
assignees with members and turn-taking. No schema change. Tests and local browser checks pass; not deployed.

## 20 December 2026 — Unified inbox round 2.1: one customer across channels

WhatsApp senders join the single existing customer with that phone number (setting, with country code); customer
merge (server and profile screen, privacy choices kept strictest); ticket merge on the local core fixed. Not deployed.

## 20 December 2026 — Unified inbox round 1 (Chatwoot-style)

Reviewed 28 Chatwoot features against the code (`docs/UNIFIED_INBOX_PLAN.md`). Built: automation account and
always-on background loop on the local core (SLA, routing and rules now run), event processing from the core's
ticket history, bell notifications, @mentions, snooze with wake-up, live desk updates over server-sent events.
No schema change. Tests and local browser checks pass; not deployed.

## 17 December 2026 — Zendesk import (revision 9)

Setup › Import copies Zendesk organisations, customers, tickets, comments, internal notes and files into the core,
read-only on the Zendesk side (GET only), with nobody contacted; resumable, paced, no second copies, optional catch-up
until the cut-over, failed tickets listed and retryable. Checks: 9 import tests with a fake Zendesk plus the 8 → 9
upgrade test, pytest 885/11 skipped, Postgres 872, workspace 397, local browser import. Commit `0a46c13`; deploy waits
for the owner's approval. Not tested against a real Zendesk yet.

## 16 December 2026 (later) — Website live chat on the local core

`/ws` chat socket in the bridge for the support widget and the agent live-chat screen (same events as before, stored
in the bridge's chat records); Setup › Channels › Website chat with every limit as a setting, off by default; widget
name/email, leave and end; conversion uses the visitor's email. Two bugs fixed (presence change hid agents; unreadable
visitor bubble). Checks: 13 new tests, pytest 876/11 skipped, Postgres 863, workspace 397, local browser chat end to end.
Deployed `5952b4e` to cx.priyolab.net (no schema change); live socket answers through the edge. No real chat on
production yet.

## 16 December 2026 — Setup › Channels: every channel configured in the app (revision 8)

Messenger connections (WhatsApp Cloud API, Messenger, Instagram, Telegram) and email (with separate SMTP sign-in) are
configured in Setup › Channels, start switched off, and keep secrets encrypted; delivery tunables and automatic email
texts moved from code to validated settings. Webhooks per connection with provider signatures; events stored before
filing; replies through the outbox with the uncertain-send rule. Checks: pytest 863/11 skipped, Postgres 849, workspace
397, migration 7 → 8 on SQLite and Postgres, browser check. Deployed to cx.priyolab.net. No real provider tested yet.

## 15 December 2026 — lightweight core Phases 3–4, Setup › Helpdesk, deployed in local mode

Email (outbox sender with the uncertain-send rule, IMAP fetch, threading, loop and bounce handling, acknowledgement and
assignment emails), knowledge base and public help centre, chat report from the bridge's own records, and Setup ›
Helpdesk (staff invitations, departments, mailboxes and send log, saved replies, switches, two-step sign-in). Every
Zammad call the bridge makes is answered by the local core; a route sweep finds no server error as staff or customer.
Checks: pytest 844 passed / 11 skipped; Postgres 831 passed; workspace 397 passed; build and design check clean;
browser check of Setup › Helpdesk (invite, two-step sign-in). Deployed to cx.priyolab.net with BRIDGE_CORE_BACKEND=local
after verified database dumps (see CONTINUE.md for rollback). Not live-tested: a real mailbox round trip.

## 15 December 2026 — lightweight core, Phase 2 (tickets)

The local core now answers the ticket calls, so the desk (queue, search, detail, notes, replies, resolve, priority and
owner changes, attachments) and the customer portal (own tickets, new request, reply) run with no Zammad. Customers see
only their own (or their shared organisation's) tickets and never private notes; an outgoing email is queued in the
outbox, never marked sent; ticket updates lock the row. Attachments live in Postgres, once per SHA-256. Id 1 is the
system user so owner 1 still means unassigned. Checked in the browser with `run_local_core.py --sample` (sign in, open
queue, read a ticket, add a note, resolve); fixed there: a customer's message logged by an agent showed the agent as
author. Checks: pytest 815 passed / 11 skipped; Postgres 802 passed; core tests 25 passed after the last fix.
Coverage 31 of 40 calls; chat search moved to Phase 4 (no chat in the core yet).

## 15 December 2026 — lightweight core, Phase 1 (accounts and sign-in)

The local core now answers the 17 account calls (users/me, users CRUD and search, roles, groups, organisations,
signshow, password reset) with Zammad's access rules, so `/cx/me`, `/cx/groups`, `/cx/people` and
`/cx/desk/customers` run unchanged with no Zammad. Own sign-in under `/cx/auth` (scrypt passwords; hashed session,
reset and API tokens; 5 failures lock 15 minutes; 20 attempts a minute per address; one-time 30-minute reset links that
end other sessions; TOTP two-step sign-in with one-use codes; secrets encrypted with AES-GCM). First administrator by
server command (`python -m priyo_bridge.core.admin create-admin`), never a public page. Workspace sign-in screen for
local mode, checked in the browser (set password → sign in → desk → sign out); the ticket list shows an error until
Phase 2. Checks: pytest 808 passed / 11 skipped; Postgres 795 passed (account tests included); workspace 397 passed;
build and design check clean.

## 15 December 2026 — lightweight core, Phase 0

Owner decided to replace Zammad with Priyo's own Python core (`docs/LIGHTWEIGHT_CORE_PLAN.md`). Phase 0 on branch
`lightweight-core`: core tables (revision 7, migrates up from 6), the catalogue of every Zammad call (39 shapes; a test
scans the source so none can be added unlisted), an in-process transport that answers them under
`BRIDGE_CORE_BACKEND=local`, and `BRIDGE_FROZEN_MODULES` to switch modules off. Design change from the first draft of
the plan: the core is a drop-in for Zammad's API through the existing `native_transport` hook, so the 33 calling
modules need no rewrite before cut-over. Default stays `zammad`; nothing is deployed. Performance baseline is the
9 December load test below, re-run today on this branch (`scripts/load_test.py --agents 15 --seconds 60`, fake
helpdesk 4 slots × 40 ms): open desk p50 323 ms / p95 1441 ms, open ticket p50 398 / p95 1122 ms, single desk request
p50 120 / p95 776 ms, 1.01 helpdesk calls per bridge request, 1 × 503 in 4252 requests. The plan's target (reads
p95 ≤ 150 ms) is what the local core must beat. Checks: pytest 799 passed / 11 skipped; `scripts/test_postgres.py`
786 passed.

## 9 December 2026 — capacity for 10–15 agents at once

Measured first with `scripts/load_test.py` (15 simulated agents on the real bridge against a slowed, counting fake
helpdesk). Every bridge request re-asked Zammad who the caller was (`users/me` plus one call per role): two of every
2.86 helpdesk calls. Fixes:
- A verified session is cached for 20 s (`native.SESSION_CACHE_SECONDS`), keyed by a hash of the whole cookie header
  and the permission, with one check per session at a time. A signed-out or demoted session keeps bridge-only access
  for at most 20 s; anything that reaches Zammad is refused by Zammad at once. Tests run with it off
  (`conftest._no_session_cache`); `test_session_cache.py` covers it.
- Bridge request threads 40 → 80, Postgres pool 15 → 30.
- Zammad web processes 2 → 3 (memory cap 1280m → 1792m), behind-proxy deploys.
Result at 15 agents, same simulated helpdesk: median desk open 2.6 s → 0.33 s, p95 4.9 s → 1.8 s, helpdesk calls per
bridge request 2.86 → 1.02, no errors. Not changed: ticket reads are not shared between requests (would show stale
ticket data and weaken the edit-conflict check).

## 9 December 2026 — navy and yellow Priyo mark

The user does not use the red Priyo mark. The brand is navy `#191970` and yellow `#ffbf00`; the mark is the yellow
P on navy (source: `priyo-agent-frontend/public/priyo-mark.png`, the same mark uploaded as the helpdesk product
logo). It replaces the red vector everywhere: workspace rail, folder header, sign-in pages, favicon, touch icon,
Zammad's default logo and the `icon-logo` symbol (now a 64px PNG inside the sprite; Zammad allows data: images).
The `brand` token is now Priyo yellow, used only for the active-rail marker. The red files are removed.

## 9 December 2026 — "Zammad" becomes "Priyo Helpdesk"

- Live settings on cx.priyolab.net (rails runner): `product_name` "Zammad Helpdesk" → "Priyo Helpdesk" (browser
  title, sign-in page) and `notification_sender` → `"Priyo Helpdesk" <noreply@cx.priyolab.net>` (the From of
  every customer email). `config/bootstrap.json` now says "Priyo Helpdesk" too, so a bootstrap run keeps it.
- Every user-visible string in the workspace and the bridge that said "Zammad" now says "Priyo Helpdesk" or
  "the helpdesk" (51 strings; e.g. "Tickets visible to your account", "The helpdesk did not confirm the message").
  Code, comments, docstrings and identifiers still name Zammad, which is the engine underneath.

## 8 December 2026 — CX polish of the ticket desk

The user handed over ownership of the UI/UX. A browser review of the ticket desk at 1440, 1280 and 390px found
layouts that had drifted from DESIGN.md; fixed in `apps/workspace/src/cx-polish.css` (imported last) with
`tests/cx-polish.test.mjs`:

- The customer profile now becomes a floating drawer (with scrim) below 1440px, as DESIGN.md specifies; it was
  1100px. The drawer already had dialog semantics but no positioning, so below 1100px it sat inline and crushed
  the conversation, and on a phone the profile filled the screen with no conversation visible. Crossing the
  breakpoint now closes or reopens the profile. Same change in the live-chat panel.
- Queue, message and profile avatars are circles with centred, readable initials again (their shape rules were
  missing: squares with 8-10px initials in the corner; the profile avatar's 61px size never applied).
- Queue controls are two rows that fit the queue (views, filters, more / sort field and direction). The one-row
  version from `ui-fix-desk.css` scrolled sideways, cut off Sort and clipped its own menus. "Saved filters" is
  labelled "Filters" to fit.
- Status and SLA beside Resolve are centred pills instead of 36px-tall boxes with the text at the top.
- The full logo is a PNG (`brand/priyo-logo.png`): as an SVG wrapping a PNG it loaded but never painted behind
  the bridge's CSP.
- Zammad's stylesheet was already cached long-term by browsers that visited before this deploy; they keep the
  old look until a hard refresh. New visitors get the Priyo version.

## 8 December 2026 — Priyo branding

The user chose to keep the evergreen design system and add Priyo red as an accent only (DESIGN.md gains the
`brand` token; red never carries state), and to remove the "Powered by Zammad" footer.

- Official Priyo mark and logo in `apps/workspace/public/brand/` (mark from the priyomoney frontend's vector
  favicon; logo, favicon and touch icon from the 2045px Priyo logo). The letter-P placeholders on the rail, the
  folder header and both sign-in pages are now the real mark and logo; the workspace has a favicon.
- Native Zammad screens, without touching `deploy/upstream/`: the edge routes `/favicon.ico`,
  `/apple-touch-icon.png`, `/assets/images/logo.svg`, the icon sprite and the hashed application stylesheet to the
  bridge (`priyo_bridge/brand.py`). The sprite is Zammad's own with only `icon-logo` (the bird on the splash,
  navigation, sign-in and system avatar) swapped for the Priyo mark; the stylesheet gets a short appendix that
  hides the footer and gives the sign-in, sign-up, password reset and setup pages the CX colours.
- Rail: a short red bar marks the active destination; Support widget and Administration no longer share the
  Setup gear icon. Sign-in content sits on a card.
- UI contract: token count 36 → 37.

## 8 December 2026 — performance on the shared logging VM

CX shares 51.222.28.107 with Loki and Grafana (logging.priyo.com), so it must never starve them.

- `deploy/compose.behind-proxy.yml` caps every CX container (memory and CPU, about 10.25 GiB in all), gives them
  a quarter of the default CPU weight (`cpu_shares: 256`) and a raised `oom_score_adj`, so under pressure the
  kernel and scheduler pick CX before the logging stack. Elasticsearch heap is fixed at 1 GiB inside a 2 GiB cap.
- Worker: an empty queue is polled with a back-off from 1 to 5 seconds instead of a write transaction every second
  (idle CPU of the worker and `priyo-db` was about 6% and 4.5%).
- Workspace: the 20 sections load on demand (`React.lazy`); the entry script fell from about 1.1 MB to 275 KB.
  CSS stays eager and in the same order, and the built CSS is byte-identical. Hashed assets under
  `/workspace/assets/` are served `immutable` for a year; HTML and API answers stay `no-store`.
- Bridge: the routing sweep reuses its `fallback_queued` allocation for the same rule and ticket state instead of
  adding a row and an audit entry every tick (it still retries routing each tick). The automation run lookup,
  community duplicate-report check and contract-link lookups now filter in SQL instead of loading the whole kind.
  Not changed: the per-contract link counts in the contract lists still read every link row (small table).

## 8 December 2026 — review of `dev` (branch `review-fixes-20261208`)

Reviewed `dev` at f7564d4 (security, write paths and concurrency, frontend). Fixed:

- Chat to ticket now claims a `NativeAction` receipt before any native write. A double click, two agents or a
  retry after a timeout can no longer create a second ticket; an unknown outcome is recovered by a transcript marker.
- CSRF (`mutation`) added to the SLA sweep, escalation resolve, routing sweep and ticket presence POST/DELETE.
  `api()` now sends the request marker and a JSON body on every write.
- `GET /chat/tickets/{id}/session` and `link-ticket` now require access to the ticket (transcripts leaked across groups).
- Two frontend due-date tests passed only on a UTC machine; they now pass in every time zone.

Checks: 772 Python passed / 11 skipped, 287 frontend passed, tsc clean, production build passed. PostgreSQL,
native Zammad and Docker smoke were not re-run.

Still open, confirmed by reading the code:

- `automation.py`: event-hook run receipts are only flushed inside one transaction with the native PUTs, so a
  timeout rolls back the receipts of actions that already landed and the next event repeats them (duplicate
  internal notes). No unique key on runs; `_find_run` scans every run row. Blueprint transitions and
  `POST /tickets/{id}/assign` have no receipt or lock.
- `sla_routing.py`: the routing sweep adds a `fallback_queued` allocation and audit row for every unroutable
  ticket on every tick.
- Community votes and knowledge view/vote counters lose concurrent updates (read-modify-write, no lock).
- `knowledgeDraft.ts` `sanitizeRichHtml` lets entity-encoded or space-prefixed `javascript:` links through, and
  `RichEditor.tsx` loads server HTML unsanitised. Only the CSP (`script-src 'self'`) stops them today.
- Anonymous `POST /chat/sessions` and chat ratings have no widget-enabled/origin check or rate limit.
- One webhook secret is shared by Zammad, the channel adapters and Telegram's secret-token.
- Workspace assets are served `no-store`; the 905 kB main chunk loads on every visit, portal included.

Hosting: the shared dev server (2 CPUs, ~3 GB free) cannot hold the full stack without risking the other
services on it. Deployed instead to the logging VM (6 CPUs, 11 GiB, also running Loki/Grafana for
logging.priyo.com) at https://cx.priyolab.net, from commit cf90928 in `~/priyo_cx`:

- `PRIYO_BEHIND_PROXY=true` (`deploy/compose.behind-proxy.yml`): Caddy on 127.0.0.1:8480 over HTTP; the host
  nginx site `/etc/nginx/sites-available/cx.priyolab.net` terminates HTTPS (Let's Encrypt via certbot).
- Elasticsearch 1g heap / 2g cap, ClamAV 3g cap; `vm.max_map_count=1048576` in `/etc/sysctl.d/99-priyo-cx.conf`.
- ClamAV exited on first start because the image's signatures were over 7 days old and clamd started before
  freshclam finished; a restart after the update made it healthy. A fresh host will hit this again.
- `ACME_EMAIL` is a placeholder (`ops@priyolab.net`); Caddy never requests certificates behind the proxy.
- Verified: Zammad, bridge (`preview:false`) and workspace answer over HTTPS; Loki ready and Grafana up
  afterwards, ~6.3 GB still available. Zammad first-run wizard and `scripts/bootstrap_zammad.py` not yet run.

## 27 November 2026 — customer intake and design steering

Continued beyond published scanner checkpoint 2b4d2a0. Added native customer intake with actor-private CustomerCreation receipts, atomic dispatch claim, no replay after ambiguous/malformed/rejected results, current native read access on saved-result lookup, writable-department guard and customer-only default-role verification. Browser accepts contact fields only; passwords/invitations/privileged role/group/organization fields are rejected. Additive schema revision 4 preserves prior native receipts and workspace/events. Added provisional inline intake to Customers and New ticket. Synthetic browser saved a Bengali contact into the directory. No inline-ticket/response-interruption browser or final visual approval is claimed.

Observed 101 local passed/6 skipped; pinned PostgreSQL 92 passed including concurrent creation; frontend build and packaged smoke passed. Complete disposable Zammad --with-chat passed ordinary-agent customer creation/customer-only role/duplicate/private receipt plus prior native ticket/attachment/knowledge/chat checks; own project cleanup confirmed. Fixture scanner for this run; earlier actual scanner evidence is separate.

User then requested every highest-tier Zoho Desk software capability and a modern redesign, rejecting the incumbent dated-looking interface/colors. Preserved work and paused old-world styling. Research and design-direction preparation continue; original 34 modules/568 IDs, native foundation and private/public boundaries remain intact. DESIGN.md has not been replaced without a concrete reviewed direction.

## 27 November 2026 — continuous scanner freshness

Published the live-chat/scanner checkpoint as 2875e2b on private main, verified its Git tree locally, and independently cloned the portable bundle. Continued implementation: every production workspace scan now queries the loaded database VERSION and rejects missing, malformed, unframed, over-seven-day or more-than-five-minute future timestamps before transmitting file bytes. Bundled scanner explicitly uses UTC; external scanners must use UTC as documented. A running daemon/updater is not a freshness verdict.

87 local tests passed/5 skipped; pinned PostgreSQL 77 passed. The actual daemon clean/EICAR/ZIP/stream-limit/unavailable checks and disposable native private-file round trip passed with the new gate. Exact rendered scanner profile startup, private socket, clean/EICAR and unprivileged daemon/updater process checks passed. FreshClam repeatedly timed out (28) downloading daily-28192.cdiff and daily.cvd from database.clamav.net; initial update did not finish within 240 seconds. Recorded this concrete network blocker; update/reload, retention and production scanner acceptance remain open. Both isolated scanner projects and the native project reported scoped cleanup. Final packaged evidence is in VERIFICATION.md.

## 27 November 2026 — live chat and real scanner, power-loss recovery

Uncommitted implementation survived the electricity loss. Added native live chat under Tickets: cookie WebSocket login, explicit chat.agent capability check, availability, accept-next, public text replies, native acknowledgement/history, reconnect without message replay, uncertain-draft recovery, close confirmation and phone queue/conversation replacement. Browser synthetic checks passed. Independent finish reviewer scored its one message-discovery correction resolved (bottom-follow, preserve older-history position, accessible new-message jump); verdict/captures are in .impeccable/review/live-chat. DESIGN.md/sidecar preserved as an ordinary extension.

Pinned ClamAV 1.5.5 actual daemon checks passed clean/EICAR/nested-ZIP/stream-limit/unavailable behavior; the disposable real Zammad private-first-note byte round trip, duplicate protection and customer denial passed with the actual daemon instead of the fixture. Added opt-in private scanner deployment profile and reproducible test_clamd.py. Production signature freshness/update/retention and provider paths remain open.

Native chat probe first consumed the visitor's own acknowledgement instead of the agent's reply. Corrected event filter and added visitor reconnect/history. That rerun was interrupted by power loss: do not claim its result. Power-loss recovery could not restart priyo-native-test-09b706c759 because reboot cleared its mounted /tmp initialization file. Removed only that exact labelled disposable project and volumes; unrelated Immich and cx-reporting resources were untouched. Fresh test_native.py --with-chat subsequently passed agent cookie login, availability, visitor queue/acceptance, Bengali messages both ways, native acknowledgement/history, visitor reconnect and close/offline plus all prior native checks. Scoped cleanup confirmed. Added dry-run cleanup_native_test.py for exact labelled disposable projects. Final checks: 75 local passed/5 skipped, 65 pinned PostgreSQL passed, 10 frontend passed/build passed; scanner-profile focused check passed. Image rebuilt and packaged smoke passed. CI now includes --with-chat; no remote CI result is claimed.


## 26 November 2026 — home-machine continuation and response recovery

Clean checkout fast-forwarded safely to 6a58d36 using SHA-verified GitHub objects because CLI credentials were absent. Finished the browser private-first-note attachment flow: customer/department/priority selection, call visibility lock, post-commit truncated response, receipt recovery, one case and identical file bytes. Found that the proxy could leave a response pending indefinitely; implemented a 60-second API/body deadline and uncertain-result guidance with no automatic retry. Added five frontend tests and CI execution, plus an opt-in preview interruption wrapper and its Python regression. Local 73 passed / 5 skipped, pinned PostgreSQL 64 passed, frontend five passed/build passed. Disposable Zammad attachment/deduplication/customer denial and prior native checks passed; exact test-project cleanup confirmed. Final packaged result is recorded in VERIFICATION.md. No unrelated containers or volumes changed.

## 26 November 2026 — private first-note attachments

New ticket creation now scans and submits files with the private first article under the same native creation receipt. Incoming-call intake remains customer-visible and cannot reuse selected private files. The shared picker keeps file selections in memory. The disposable native test now checks matching file bytes and customer-session denial using a scanner that accepts only the fixture. See VERIFICATION.md for observed checks.

## 26 November 2026 — scoped workspace attachments

Resumed from the clean private-main checkpoint `e03b72a`. Existing-ticket notes and eligible email replies can now send a bounded, scanned attachment batch with the message in one native article write. Workspace downloads recheck native ticket, article and file authorization and scan before release. The extension retains its UUID receipt and stores no attachment payload. Channel labels now distinguish Facebook feed articles from Messenger and preserve private notes on channels without a supported desk reply. See VERIFICATION.md for the observed checks and CHANNEL_MATRIX.md for the remaining live qualification.

## 26 November 2026 — office handoff checkpoint

User requested continuity from their office before further implementation and chose a new private GitHub repository named Priyo_CX. There was no existing Git repository or remote, and the GitHub plugin was not connected. Prepared local Git history, a portable bundle and source archive; remote publication must be explicitly verified before claiming cloud sync.

Current source is development 0.3.0 / schema 3. The active work is a Zoho Desk-referenced ticket-first shell replacing the rejected operations-first interface. The core desk API and native integration passed initial qualification. Most recent frontend changes add in-app case deep links and ticket/group context in operations; browser validation and updated UI/design evidence remain pending. See ../CONTINUE.md for exact next steps and setup.

Prior observed checks: 53 local passed with 4 skips; 44 PostgreSQL passed; current frontend build passed; real native setup/session/search/detail/private-note/deduplication/priority/report counts/empty knowledge initialization and signed-event/worker checks passed. Packaged 0.3.0 smoke passed before later frontend edits. Rebuild to package the latest source.

This log supersedes the older operations-only UI review for current development status. No production approval or full catalogue completion is claimed.

Follow-up saved in the office checkpoint: validated hash view names, explicit deep-link ticket selection (including compact screens), Operations tab selection with case query parameters, stable view URLs, and synthetic preview ticket-ID filtering. Removed nonfunctional chevrons and the customer presence implication. Frontend production build passed; browser confirmed customer history filters to its one sample ticket and approval links return to the correct in-app ticket. Full mobile/UI finish review remains pending. The local Git bundle was independently cloned and its HEAD/resume file verified. No remote upload has occurred.

GitHub connected as meetmdsagorkhan; user created Priyo_CX, verified private with push/admin rights. Publication in progress. Fixed multilingual category lookup and added knowledge/report authorization and invalid-response checks: full local suite 55 passed / 4 skipped. Real populated native knowledge remains unqualified.

Private GitHub publication completed: initial full source commit 6c212a22362595116f35222fb26d4adec451832e, tree 5dce04dd98a2e44f592f0330ad41df8f1c2d9700 exactly matched all 95 local tracked files. Connector-created commit objects were imported and hash verified locally; main/origin/main now share the published history. Earlier laptop commits preserved on local-prepublication. CLI authentication is separate and remains unconfigured; future connector publication must verify branch SHA and source tree.

## Ticket desk implementation follow-up — 26 November 2026

Added native ticket creation inside the shared dashboard: existing customer, writable department, priority and a private first note or recorded incoming call. Durable UUID reservations guard concurrent duplicates and uncertain dispatch; private request lookup recovers confirmed creations without resending. Added private message receipt lookup and UI recovery action; default email draft mode is now saved with entered content. Report queue definitions now match drill-through views, including high priority; native queues explicitly sort by updated_at descending. Knowledge article loading guards against older requests replacing newer choices; native nested asset names and localized categories are handled. Phone conversation replaces its hidden toolbar; ticket navigation/customer panels trap focus and restore it. Customer history and repeated Tickets navigation return to the queue. Metadata colors were darkened after measured contrast checks.

Observed local suite 60 passed / 5 skipped, PostgreSQL 52 passed, real Zammad ticket creation/private-note/call-record/deduplication/knowledge-scope/revocation and prior integration checks passed. UI review/design refresh completed: all three scored fixes resolved, scoped ship. Image rebuilt from reviewed runtime/UI source and packaged smoke passed (unprivileged/read-only/no network, migration/readiness, source manifest, signed ingress and worker). No live provider or production acceptance is claimed.

## Conversation context checkpoint — 26 November 2026

At the user's explicit request, saved docs/CONVERSATION_CHECKPOINT.md with settled product/UI decisions, implementation baseline c075693, observed checks, limitations, next work and a fresh-chat resume prompt. Linked it from CONTINUE.md. This documentation checkpoint does not change runtime behavior or imply that a full chat transcript is portable.


### 27 November — reference-led inbox design, awaiting review

User supplied three inbox examples and rejected a color-only restyle. They then explicitly asked to see the design before implementation. Preserved the unapproved application attempt in ignored `artifacts/unapproved-layout-work/` and restored App.tsx/TicketDesk.tsx to the published HEAD, removing the unapplied theme file. Created `.impeccable/mocks/decision/reference-inbox.html`, a static desktop concept with synthetic content. Rendered and inspected at 1440×1000; screenshot saved in `.impeccable/review/reference-inbox-concept/desktop.png`. No new application behavior or production acceptance is claimed. Design feedback is pending.


### 27 November — inbox concept refinement

User found the reference-led concept cleaner and asked for further refinement and real channel icons, specifically WhatsApp. Replaced hand-authored utility symbols with the existing Lucide 0.468.0 vectors and used the Simple Icons WhatsApp vector consistently in navigation and queue channel badges. Icon source/license notes are beside the HTML. Increased conversation and metadata reading sizes, strengthened secondary text contrast, refined selected rows and composer hierarchy, and removed implied online-presence dots from sample email customers. Rendered/inspected the complete static concept at 1440×1000; refined capture at `.impeccable/review/reference-inbox-concept/desktop-refined.png`. The app source remains unchanged. User approval to implement the layout is still pending. Restarted the localhost-only design server as a detached process; its URL remains ephemeral to this computer.


### 27 November — approved system implementation and combined scope

User approved the refined reference-led design and authorized its implementation plus the reusable system. Replaced the duplicated top navigation and spanning ticket toolbar with the full-height evergreen rail, queue-local search/tabs, conversation header/tools, message treatments, rounded composer and customer profile. Added shared CSS tokens/control styles, recognizable WhatsApp channel SVG with source notice, updated DESIGN.md/sidecar and frontend continuity instructions. Applied the visual family to supporting screens. Existing write/session/visibility protection remains in place.

Generated FEATURE_SCOPE.md preserving all 568 original IDs/wording in 34 modules, plus ZOHO_PARITY.json with 44 additive functional families, official sources, candidate module links and acceptance gates. This is an initial mapping, not exhaustive vendor-row certification or delivery of all those functions. Research retains the visible Enterprise/hidden Ultimate edition ambiguity.

Validation so far: 101 local passed/6 skipped; ten frontend tests and production build passed. Synthetic browser saved one private note, switched table/conversation mode and opened/closed phone navigation/customer dialogs. Independent review requested larger essential text, 44px touch targets and removal of one residual blue tab; corrected. Invalid initial phone PNG captures were rejected; direct viewport captures replace them. Final visual verdict, exact image rebuild and smoke remain in progress at this entry.


### 28 November — approved navigation correction, verification complete

User identified Live chat being mixed with ticket views. Extracted InboxNavigation shared by tickets and live chat with separate Ticket views, Channels and Departments. Live chat stays selected on its own route; phone drawer dismisses on current-channel selection. Department links route back to a scoped native ticket queue. The customer inspector now uses compact editable property rows, a reassignment disclosure, Note/history shortcuts and separate contact details, preserving authorization and visibility protections.

DESIGN.md color vocabulary now generates design-tokens.css, checked by the production build. Docker builds include the generator and approved design file. Color enforcement does not claim to enforce all typography, component behavior or every inherited style.

Final checks: 101 local passed/6 skipped, ten frontend tests/build passed,36 colors synchronized. Scoped independent review SHIP covers the rendered layout/system and Channels navigation only. Image9e2e6f0550df packaged smoke passed. First normal build ended143 during npm ci with unconfirmed cause; host-network build-only retry succeeded. No runtime isolation was weakened or unrelated containers/volumes stopped. Current catalogue/Zoho functions remain unfinished as tracked; live providers and scanner updating retain prior open checks.

### 28 November — progress accounting and inline customer recovery

User requested an honest completion percentage before continued implementation. Inspected the source registers: all 568 generated requirement entries remain unverified and all 44 Zoho families remain targets. Recorded PROGRESS.md explaining that these are scope registers, not a measured implementation percentage; no guessed overall figure or production readiness claim was supplied.

Added an opt-in customer response interruption to the existing synthetic preview fault wrapper, independently selectable alongside ticket interruption. Regression checks cover validation failures, other write routes, one lost committed response and readable receipt lookup. Customer search now retains entered preview phone details. NewTicket automatically reveals a pending customer receipt after reload rather than hiding recovery behind Add a new customer.

Browser qualification: entered a synthetic Bengali customer inside a new ticket, lost its committed response, reloaded, recovered the same customer, selected Specialist operations/high priority, attached the sample bytes to a private first note and observed the incoming-call lock. Lost the committed ticket response; its 60-second deadline exposed recovery, which opened ticket107/#10436 without resending. Its attachment downloaded with identical bytes. Directory and queue checks verify uniqueness. No actual provider, customer or notification was used. Fixture scanner only.

Local suite102 passed/6 skips, frontend10 passed, production build passed, pinned PostgreSQL92 passed with scoped cleanup, rebuilt image1d1aa11d4f15 packaged smoke passed. Native/provider/ClamAV updater qualification is unchanged from the preceding evidence. All catalogue and Zoho additions remain targets until their individual acceptance is established.

### 28 November — native saved replies, qualification in progress

Extended the approved composer with a native Text module picker: department-scoped list/read under the individual native session, bounded paginated name/keyword search, plain-text preview, selected common scalar placeholders, and explicit unsupported-placeholder blocking. Insertion replaces only the current selection and keeps existing draft text and private/public mode; it does not send. Module revocation/content changes are rechecked before insertion. No shared token, duplicate ticket store or schema migration was introduced.

Independent review found a stale insertion callback could overwrite edits made during its awaited refresh. Added a latest-callback ref and invalidation when send/uncertain state disables the picker. Delayed browser reads preserved a newer Bengali draft and mode; a concurrent private send canceled insertion and retained the exact draft. Uncertain receipt recovery and final scoped verdict remain in progress. Phone expanded composer is bounded with scrolling rather than spilling below the viewport.

First disposable native run failed403 on the generic Text module search route; its controller policy requires admin.text_module. Test project cleanup completed. Replaced that route with ordinary-agent policy-scoped index/read, retaining numeric association IDs and bounded search continuation. No permission expansion. Native rerun is active. Initial107 local/6 skips, frontend13/build passed; latest PostgreSQL and final packaged build/smoke are being followed through. These are intermediate results, not full catalogue completion.

Saved-reply follow-through: corrected native index/read passed the ordinary-agent native probe, Bengali/line-break rendering, inactive revocation, unsupported variables and the preceding full native suite. Exact test project cleanup confirmed. Latest local107 passed/6 skips, pinned PostgreSQL96 passed, frontend13/build passed. Reviewer scored the original P1 fixed with no material regressions in its focused review. Three-second delayed insert preserved newer draft text; concurrent private send canceled insertion, held the exact draft through its60-second uncertain result and recovered the original saved article. Real provider delivery and the real scanner updater are unchanged open checks.

Final image ecc1c37c9172 packaged smoke passed. The native run used the preceding packaged UI (same backend); final CSS containment and reviewed insertion guards are included in the final rebuilt/smoked image. No native/provider run is claimed beyond its recorded scope.

## 28 November — composer knowledge insertion

Added case-scoped native knowledge search/preview/insertion beside saved replies in the approved composer. Email mode exposes only currently published public articles; internal/draft/future-public content remains private-note-only, archived content is excluded. Native access and publication are checked again before insertion. Plain text preserves the current draft/selection. Inserting internal content marks the draft private, disables public mode and survives reload; explicitly clearing the draft or a confirmed send removes that conservative marker. This is a composer safeguard, not a general DLP implementation.

Validation: **113 local passed/6 skipped; 102 pinned PostgreSQL passed; 15 frontend tests passed; production build passed**. Disposable Zammad passed the new public/internal insertion assertions plus prior session/customer/ticket/attachment/saved-reply/knowledge checks; fixture scanner only; exact project cleanup confirmed. Browser verified private insertion, reload lock, explicit clear, public-only library, public insertion without sending and phone containment. Scoped review found public preview labels using private amber; fixed with separate info/public and amber/private treatment and fresh captures. Final image **c84b31021855** passed packaged smoke. Full knowledge authoring/multilingual qualification, live-provider delivery, scanner updater and full catalogue acceptance remain open.


## 28 November — native owner eligibility

Explicit owner changes now consult Zammad's ticket-overview department dependencies, which include native direct and role-derived full-group eligibility. Ineligible owners return422 before dispatch; missing/malformed eligibility fails closed. Unassign remains available. Preview mirrors the native metadata shape; no new permission or shared token. Local118 passed/6 skipped; pinned PostgreSQL107 passed. Native qualification and final image evidence are followed below.

Pinned native source inspection: tickets_controller#update locks the row but does not compare an expected revision inside that lock. The bridge updated_at precheck only rejects already-observed stale state; a concurrent native edit between read and write remains possible. A future native atomic extension is needed for stronger conflict protection; passing updated_at through would not establish it.

First disposable native qualification confirmed ordinary-agent assignment, then its test tried reading with that same agent after revoking full group access and failed with KeyError on a non-ticket response. Scoped cleanup completed. Corrected the test to use a still-authorized supervisor to check the revoked target; permissions were not expanded. Rerun is being followed to completion.


## 28 November — assignment eligibility qualification

Explicit owner changes now use native ticket-overview department dependencies (direct and role-group full access). Invalid/revoked assignees return422 before a native write; unavailable/malformed metadata fails closed. Unassign remains available. No new native privileges or schema change.

**118 local passed/6 skipped; 107 pinned PostgreSQL passed**. Corrected disposable native run passed ordinary-agent assignment, full-group access revocation rejection, already-stale priority rejection with unchanged priority, and the preceding full customer/ticket/attachment/saved-reply/knowledge/session/event suite. Fixture scanner only; scoped project and volume cleanup confirmed. The first native run passed assignment but its test incorrectly attempted a ticket read after revoking the same actor's access; it failed on a non-ticket response and cleaned up. Rerun uses a still-authorized supervisor to check the revoked target. No production permission was expanded.

Native conflict limitation remains: the bridge timestamp precheck is not atomic with the native update. Pinned native controller locking does not compare an expected revision inside the lock. Stronger native concurrency protection remains unfinished. Frontend15/build and approved design evidence are unchanged from the knowledge checkpoint; this increment changes backend eligibility and synthetic/native test support only.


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

### 29 November — customer request intake implementation

Continued from 65b2763. Zoho Desk remains the feature and workflow benchmark for Priyo CX. Zammad supplies the underlying session, ticket and delivery services. Customers use the Priyo CX portal to submit a subject, message and optional scanned files to a department enabled for customer intake. The bridge writes a public web article under the customer session; a private receipt supports duplicate protection and recovery after an interrupted response.

Local checks so far: TypeScript and the production frontend build passed, along with all 17 frontend tests. The synthetic preview round-tripped a public first message and attachment bytes and returned the same ticket on duplicate submission and receipt lookup. The initial disposable PostgreSQL run timed out initializing the application role. Native and packaged verification results are tracked separately from these local checks.

The targeted portal tests passed (4 passed, with the PostgreSQL-only test skipped locally). A Chromium check passed at 320px and desktop widths, including draft reload, a response interrupted after the write, recovery without resending, and identical downloaded file bytes. CI passed the Python 3.14 job and packaged smoke. Its first native run reached creation and receipt recovery, then exposed an overly strict test assumption about total public history entries. The revised test checks that the original customer message appears exactly once while allowing native entries.

### 29 November — Help Center from the customer portal

Added a guest Help Center availability check and customer links for signed-out and signed-in visitors. The signed-in link opens separately to preserve draft work. Local preview uses sample articles. The disposable native test checks that guests can open the published procedure and receive unavailable responses for direct internal and draft article URLs.

### 29 November — customer account entry and recovery

Added policy-aware registration and password reset links, with synthetic preview unchanged. Browser checks passed for enabled, disabled and sample options at 375px. Five targeted bridge tests and all 17 frontend tests passed, and the production frontend build succeeded. Added disposable checks for signup, verification, password reset, one-use tokens and customer-only access using a pinned mailbox container. Local Docker was unavailable, so full native qualification runs in GitHub Actions.

### 29 November — customer issue types and forms

Reused supervisor-managed forms and existing server-side conditional validation. Customer visibility requires explicit publication for an eligible department, and answers are stored in the native ticket's first web message. Verified cross-department and stale/archived-form rejection, missing and hidden answers, and duplicate receipt recovery after archival. Local targeted bridge checks passed (9 passed, 1 PostgreSQL-only skip), all 17 frontend tests and the production frontend build passed, and Chromium accepted a conditional form at 375px after draft reload. Structured response reporting remains a separate workflow.

The first native account run completed signup, mail delivery, verification, one-use password reset and customer access. Its final assertion read disabled settings immediately after a separate Rails process changed them. The test now waits for the native settings cache to expire before checking the portal options.


###29 November — home workstation sync and widget verification

Safely fast-forwarded from65b2763 to private main5dc0472, preserving the unfinished earlier customer-intake source in stash@{0} (Preserve unfinished customer intake before requested sync). Newer intake/forms/account/widget source takes precedence; do not apply the superseded draft over it. CLI Git authentication is unavailable; the GitHub connector imported all8 exact commit/tree objects and66 missing blobs with SHA verification before git merge --ff-only. Git connectivity check passed. No newer work was overwritten.

Synced baseline:205 local passed/9 skipped,197 pinned PostgreSQL passed,17 frontend passed and production build passed. Standard Docker build DNS could not resolve pypi.org; host-network build succeeded without changing production configuration. Baseline image20274d69ca47 passed the original smoke, but the full native run failed at packaged /workspace/widget.html with a disconnected HTTP response. Its exact projectbdfadd7d97 and volumes were removed; unrelated Immich stayed running. A new packaged static-widget regression reproduced h11 rejecting a trailing-space Content-Security-Policy when origins were empty. The policy now strips only trailing whitespace; frame restrictions remain intact. Added a header assertion, packaged asset checks and bounded own-bridge failure logs before disposable cleanup. Full rerun is in progress; do not mark it passed yet.

User rejected the current widget presentation as old-fashioned/full-page. A new compact floating-panel design is proposed at .impeccable/mocks/decision/widget-modern/index.html, with Home/Chat/Tickets/Help, launcher and labeled mock interactions. See .impeccable/surfaces/support-widget.md. It is awaiting design approval; production widget UI remains unchanged. Browser access was restored after the user opened the healthy page. Session-limit reminder requested; exact remaining token counter is unavailable, but warn before context exhaustion and keep this handoff current.


###29 November — widget HTTP regression resolved and full native rerun passed

The packaged asset regression failed before the fix, then passed on image51dd02972777 after removing trailing whitespace from the widget CSP. The complete fresh disposable Zammad run with --with-chat passed native widget settings/public-only search/article/private exclusion and packaged assets, customer creation/forms/files/recovery/revocation, public follow-ups, registration/local verification and one-use reset/disabled settings, ordinary staff workflows, and real agent/visitor websocket Bengali two-way messaging, acknowledgement/history/reconnect/close plus signed events/worker. Exact projectpriyo-native-test-701cfeb64b and its volumes were removed; only unrelated Immich remains running. Fixture scanner and disposable SMTP sink do not qualify real provider notifications, production scanning or dashboard session handoff.

205 local passed/9 skipped;197 pinned PostgreSQL passed on the synced baseline;17 frontend passed/build passed. The CSP-only runtime change does not alter database behavior or frontend source. The final documentation/source-package image and smoke result are recorded in the checkpoint commit message. Initial bdfadd7d97 native failure was diagnosed and resolved; its cleanup was confirmed. Stashed superseded intake source remains at1654c750c53c7d9094d696acd355ac2b8df3633a; do not overwrite the newer implementation with it.

The user liked the compact floating design but asked for more futuristic refinement. The current proposed mock adds stronger typography, an overlapping help search, a compact navigation dock, a resumable sample request and draft retention between tabs; the earlier direction is retained as earlier.html. Both are design studies, not native-capability proof. The user requested pushing the refined design further. Do not integrate either earlier sketch yet; prepare structurally different widget concepts for review before production widget UI changes. Agent workspace and global design-system files remain unchanged.

### 29 November — customer notifications, CSAT, milestones, public advisories, and linked cases

Continued implementation without modifying `DESIGN.md`, `design-system.css`, or `design-tokens.css`:

- **Schema revision 5** (`services/bridge/priyo_bridge/db.py`, `migrate.py`): added `CustomerTicketRead`, `CustomerNotificationPref`, and `CustomerSatisfaction` with explicit non-destructive migration from revisions 1–4.
- **Customer case notifications** (`services/bridge/priyo_bridge/portal_notifications.py`, `apps/workspace/src/CustomerPortal.tsx`): added `/cx/portal/notifications`, `/cx/portal/notifications/read`, and `/cx/portal/notifications/preferences` with customer-scoped filtering, monotonic read cursors, and portal notification toggle/preferences.
- **Customer satisfaction (CSAT) & reporting** (`services/bridge/priyo_bridge/portal_csat.py`, `CustomerPortal.tsx`, `Reports.tsx`): added 1–5 rating + optional comment on resolved (`closed`) customer tickets with `409` duplicate protection, plus group-scoped `/cx/desk/reports/csat` aggregation in `Reports`.
- **Case milestones & public service advisories** (`services/bridge/priyo_bridge/portal.py`, `domain.py`, `Editor.tsx`, `CustomerPortal.tsx`): added 5-stage customer progress milestones on `/cx/portal/tickets/{id}` and opt-in `customer_visible` + `public_note` service advisories on `/cx/portal/incidents`.
- **Linked cases & parent-child dependencies** (`services/bridge/priyo_bridge/case_links.py`, `TicketDesk.tsx`, `CaseLinks.tsx`): added `/cx/desk/tickets/{id}/links` for `parent`, `child`, `related`, and `duplicate` links with deterministic deduplication, cycle prevention, `has_open_children` status, and native ticket/group permission checks.
- **Bulk ticket actions** (`services/bridge/priyo_bridge/bulk_actions.py`, `TicketDesk.tsx`): added `/cx/desk/tickets/bulk` and table-mode multi-select bar for bulk status, priority, and owner updates.
- **Customer 360° profile editing & handling notes** (`services/bridge/priyo_bridge/customers.py`, `Customers.tsx`): added `/cx/desk/customers/{id}` (`GET`/`PUT`) for updating customer details, VIP flag, and internal staff-only handling notes.
- **Channel breakdown & CSV export** (`services/bridge/priyo_bridge/inbox.py`, `Reports.tsx`): added `/cx/desk/reports/channels` and formula-safe CSV export of queue, channel, and CSAT reports.
- **Quick ticket macros** (`services/bridge/priyo_bridge/macros.py`, `QuickMacros.tsx`, `TicketDesk.tsx`): added department-scoped `/cx/desk/macros` and `/cx/desk/tickets/{id}/macros/{macro_id}` for supervisor-defined one-click status/priority updates and internal notes.
- **SLA policies & routing rules** (`services/bridge/priyo_bridge/sla_routing.py`, `TicketDesk.tsx`): added `/cx/desk/sla-policies`, `/cx/desk/tickets/{id}/sla`, `/cx/desk/routing-rules`, and `/cx/desk/tickets/{id}/auto-route`.
- **Quality-based gamification** (`services/bridge/priyo_bridge/gamification.py`, `Reports.tsx`): added `/cx/desk/gamification/leaderboard` scoring XP, levels, and badges from published QA reviews and guided resolutions.
- **Customer consent ledger & Community Q&A** (`services/bridge/priyo_bridge/consent.py`, `community.py`): added audited consent preferences and authenticated Q&A topics, replies, votes, and accepted solutions.
- **Grounded AI copilot & custom objects** (`services/bridge/priyo_bridge/copilot.py`, `custom_objects.py`, `TicketDesk.tsx`): added `/cx/desk/tickets/{id}/copilot-suggest` (human-review-required, no auto-send) and `/cx/desk/custom-objects/*`.
- **Workforce capacity, campaigns, migrations & AI eval lab** (`capacity.py`, `campaigns.py`, `migrations.py`, `ai_eval.py`): added agent capacity/leave/workload checks, consent-gated campaigns with dual-supervisor approval, Zendesk/Crisp/CSV migration reconciliation, integration app governance, and AI guardrail evaluation runs.
- **Privacy operations, staff notification center & knowledge authoring** (`privacy.py`, `staff_notifications.py`, `knowledge_author.py`): added audited customer data export, retention policies, dual-approved erasure, staff notification aggregation, and knowledge draft/publish workflow.
- **Time tracking, coaching & channel adapter contract** (`time_tracking.py`, `TimeEntries.tsx`, `coaching.py`, `channel_adapter.py`): added ticket time entries & effort reports, coaching sessions with agent acknowledgement, and signed external channel webhook ingress.
- **Admin feature flags, audit log, follow-up reminders & knowledge drafts UI** (`admin_governance.py`, `reminders.py`, `Knowledge.tsx`): added department feature flags, read-only audit log, scheduled ticket reminders, and Drafts/Publish tab in `Knowledge.tsx`.
- **Portal Community Q&A, customer consent UI & desk reminders UI** (`PortalCommunity.tsx`, `CustomerPortal.tsx`, `TicketReminders.tsx`, `TicketDesk.tsx`): added customer Q&A forum, communication consent preferences, and desk follow-up reminders.

Checks: **229 local passed / 9 skipped**, **221 pinned PostgreSQL 15 passed**, **17 frontend tests passed**, production build + 36 color-token check passed, packaged smoke on `b604269fa63b` passed. Remaining production gates (live third-party channel adapters/credentials, ClamAV updater, staging deployment, and requirement-level acceptance audit) remain open.

## 30 November 2026 — Antigravity review

Preserved incoming seven commits through17998e0 and uncommitted Operations/community/test changes. Verified private remote stillb74865b; CLI fetch blocked by absent credentials. Incoming tests229/9skip and frontend17/build passed. Found and corrected unsafe escalation replay, two-write macros without receipts, false full-erasure/publication/import/webhook acceptance, and hard-coded knowledge department. Added failure/replay/access/privacy regression checks and a native macro exact-once article probe. Continued due-reminder notification projection with actor privacy and current native ticket access. See ANTIGRAVITY_REVIEW.md for precise limits; these additions remain partial catalogue implementations. Browser connection inventory timed out twice; no new visual approval is claimed. Final check outcomes follow after all started runs finish.

Validation update:237 local/9skip;229 pinned PostgreSQL;17 frontend/build and36-token drift check passed. Image8ff1b6cc9a36 smoke passed. Fresh nativefeeae81b6b passed the new macro atomicity/replay/exactly-one-note check but failed the subsequent stale-edit probe because the new test had already selected that test's target priority. Corrected the probe to leave priority2; complete --with-chat rerun started. Exact failed project cleanup confirmed. Final source-package rebuild/smoke started after the reminder/privacy/UI changes. Browser verification remains blocked after a third inventory timeout even with previews restored.

Final result: fresh disposable native`bc25ad5086` passed full --with-chat, including the native macro one-write/exactly-one-private-note replay probe and corrected stale-edit check, native ticket/customer/file/knowledge/widget/customer notifications/CSAT/account flow and Bengali websocket history/reconnect/close plus signed events/worker. Containers and volumes for that exact project were removed; unrelated Immich stayed up.237 local/9skip,229 PostgreSQL,17 frontend/build passed;85186485b7ad smoke passed. Final documentation/source-package image is rebuilt before commit. Fixture scanning/local SMTP are qualification fixtures, not provider/production approval. Browser acceptance remains concretely blocked by the existing tab's error-page URL policy; user restoration was requested and independent work continued.
Publication confirmed: private review branch `codex/antigravity-review-20261130` snapshot a61757113e4387daad690ab5b34f88ff87a23379 has exactly the source tree of local repair42f2b86; main and original local history remain intact. Final image64e25ba3ac20 smoke passed. This final publication note is documentation-only; it does not change the qualified runtime code. Office continuation should fetch the review branch.


## 1 December 2026 — Software team handover

Handover package created at `docs/handover/` for smooth project transfer to the incoming software team. Contains: `README.md` (index), `HANDOVER_OVERVIEW.md` (executive summary + ground rules), `ARCHITECTURE_SUMMARY.md` (system diagram + data flow), `DEV_SETUP.md` (step-by-step local setup), `MODULE_REFERENCE.md` (all 45 backend modules + 34 frontend components), `KNOWN_ISSUES.md` (blockers + tech debt), `CONTINUATION_ROADMAP.md` (phased backlog). Root `README.md` updated to link to handover package. `CONTINUE.md` annotated with handover notice. No code changes; documentation only.

## 8 December 2026 — Vercel preview fix (branch `vercel-preview-fix`, PR into `dev` pending)

Vercel dev deployment failed to start (Settings validation: `BRIDGE_DATABASE_URL`, `BRIDGE_WEBHOOK_SECRET`, `BRIDGE_OPERATOR_TOKEN` missing; no env vars set) and the real bridge had no `/cx/preview/session` route and no reachable Zammad, so the sign-in gate could never open. Added preview mode to the real bridge: with `BRIDGE_PREVIEW=true` the lifespan migrates a SQLite DB in `/tmp`, seeds synthetic workspace records once, and serves the fake native service in-process via `httpx.MockTransport` (`priyo_bridge/preview.py`, shared with the local preview script, now a thin runner). Preview session routes return 404 unless preview is on; `mutation()` accepts same-origin Origin in preview mode only. Env vars set on Vercel (preview only): `BRIDGE_DATABASE_URL=sqlite:////tmp/priyo-preview.db`, `BRIDGE_WEBHOOK_SECRET`, `BRIDGE_OPERATOR_TOKEN` (random 64-hex), `BRIDGE_PREVIEW=true`, `BRIDGE_PUBLIC_ORIGIN` (dev preview domain). No production env vars touched. Checks: bridge pytest 744 passed / 11 skipped, workspace build passed, uvicorn simulation with the Vercel env vars verified `/priyo/cx/status` JSON `preview:true`, sample session as Nadia Rahman, 6 sample tickets. Live PR preview deployment verification still pending. See `docs/VERCEL_PREVIEW.md` for what works and what does not on Vercel.

Update 8 December 2026 (evening): branch `vercel-preview-fix` pushed, PR #8 opened into `dev` (head `80e72f26`). All 5 preview-only Vercel env vars set. Live verification: redeploy `dpl_2GRCB3s17DtjLmMxwoChi5GmzHed` READY at https://priyo-gtmwrln2i-meetsagorkhans-projects.vercel.app; `/priyo/cx/status` returns HTTP 200 JSON `preview:true`; no runtime errors. Still open: CI on PR #8 not yet confirmed via available tooling (check the PR Checks tab before merging), PR not merged, live browser click-through of "Open sample workspace" still needs a human check, and the `BRIDGE_PUBLIC_ORIGIN` value is unverified (candidate dev-branch domain returned 404; same-origin rule covers mutations meanwhile).

## 8 December 2026 — Apple-level UI/UX rebuild (branch `ui-redesign-apple`)

Spec implementation + pixel-perfect (0 findings at 1920/1440/1280/768/
390) + placement inventory (`docs/UI-REDESIGN-PLACEMENT.md`). 7 extra
defects found by the pixel check and fixed: rail label selector,
phone queue crush, toolbar shrink-overlap, Views button squeeze,
inspector/drawer missing `position:fixed`, toolbar menus clipped.
E2E UI contract updated for the in-app `#notices` route. Frontend
302 passed, bridge pytest 765 passed (+1 contract failure fixed by
the contract update; re-verify after commit), build + check:design
clean. PR into `dev` opened, NOT merged — awaiting user approval.

Follow-up 8 December 2026 (evening) — toggle defects F1–F4 fixed on
`ui-redesign-apple` (local commit `6b7d3ed`, 7 files, +169/−23; PR #9
head unchanged until this is pushed). F1: the 768px drawer opened as
an icon-only rail (persisted rail default) with every label at 1px;
the open narrow drawer now renders expanded (`mode` forced when
`navigationOpen`), plus a `.desk-menu-open .desk-views-rail` CSS guard
so a drawer never renders rail styling. F2: the fixed drawer covered
the queue-header Views toggle and `useModalPanel` inerted the rail
toggle, so the drawer could not be closed with the same toggle at
768/390px. The drawer now starts below the measured queue-header
bottom (`--desk-drawer-top`, set by `TicketDesk` with
`useLayoutEffect`; full-height fallback when the header is hidden at
390px with a ticket open), both owning toggles are excluded from
inerting and join the focus-trap cycle, and focus returns to the
trigger that opened it. X and Escape still close with focus return.
F3: Knowledge Published/Drafts tabs at 390px no longer shrink below
their text (row wraps, tabs `flex-shrink:0`, search takes its own
row). F4: opening a ticket no longer auto-scrolls the timeline to
the bottom at 390px (scrollTop 224 hid "Ticket opened" for ticket
10430); the timeline starts at the top and only appended messages
jump to the newest. Local pixel check (production build, Playwright):
768/390 drawer opens with full labels, closes with the same toggle
(mouse, Tab+Enter, rail toggle, X, Escape — focus returns to the
trigger each time); 390 ticket 10430 opens at scrollTop 0 with
"Ticket opened" visible; Knowledge Published reads in full with an
8px gap to Drafts; desktop 3-state cycle Expanded → Rail (64px) →
Hidden → Expanded intact; inspector drawer still opens with Ctrl+I
and closes with Escape. Frontend 307 passed (302 + 5 new F1–F4
tests), tsc/build/check:design clean. Bridge pytest full re-run
after the fix: 766 passed / 13 skipped / 0 failed. One interim
contract failure — `#10430` in a code comment tripping the
hex-literal scan and uncommitted `design-system.css` — was fixed by
rewording the comment and committing. Nothing merged; PR #9 still
open, awaiting independent re-verification and the user's merge
decision.
Follow-up 9 December 2026 (early hours) — desktop toggle-cycle fix on
`ui-redesign-apple` (local commit `63c1693`, 3 files, +95/−1; PR #9 head unchanged until
this is pushed). Live-browser click-through on the fix deployment
(00:22–00:25 Dhaka, 1920px) reported the rail toggle cycling
Collapse → Hide → Show → Collapse without the original expanded
navigation ever returning in 7 clicks. Root cause was NOT the 3-state
cycle — reproduced locally with real clicks, it is correct
(Expanded → Rail 64px → Hidden → Expanded, clicks 3 and 6 return to
exactly the starting layout: views 210px at x=60, queue at x=270,
label "Collapse ticket views", aria-expanded true) — but a SECOND,
dead toggle: the queue-header "Views" button was meant to be
narrow-only (`design-system.css:63` display:none), yet the later
`.desk-icon{display:inline-grid}` (`design-system.css:613`, same
specificity) kept it visible at desktop, where it only flips the
`desk-menu-open` class (no desktop effect; `navigationOpen` is always
false above 1100px), its aria-expanded never changes, and it never
touches the sidebar state. Three clicks on it changed nothing visible
in the local reproduction. Fix: one desktop-only rule in
`ui-redesign.css` hides the queue toggle at >=1101px
(`.inbox-queue-header .inbox-nav-toggle{display:none}`, specificity
0,2,0 beats `.desk-icon` 0,1,0); the rail toggle is now the one
desktop toggle. Narrow widths untouched — the button stays the drawer
toggle there, and the F2 close paths were re-verified live at 768px
(drawer opens/closes with the same queue toggle, opens/closes with
the rail toggle, Escape closes, focus returns to the trigger each
time) and 390px (opens/closes with the same queue toggle, focus
returns). Post-fix 1920px probe: queue toggle display:none at every
step; 7-click rail cycle returns to expanded at clicks 3 and 6 with
identical layout; rail state persists across reload (per-user
localStorage, as specified). New frontend test simulates the full
cycle from the transition written in App.tsx and pins the desktop
hide rule plus the narrow rule. Frontend 308 passed (307 + 1 new),
tsc/build/check:design clean. Bridge pytest full re-run after the
fix: 766 passed / 13 skipped / 0 failed. Nothing merged; PR #9 still
open, awaiting independent re-verification and the user's merge
decision.

## Green-dot fix (2026-12-09, branch green-dot-fix, PR open, NOT merged)

What the dot means: the green dot beside a queue customer name marks an
unread ticket (row also bold). It was 8px #196E4B with no gap to the name
(measured 0-2px), so it read as part of the first letter. Fix: 8px gap
(margin-right:8px) plus a brighter green (#16865B focus token) and an
accessible name/tooltip ("Unread ticket"). Measured gap 8px for all 4
queue names at 1920 (Nusrat, Farhan, Nabil, Amina); at 1440/1280/768/390
the remaining unread rows also measure 8px (opening a ticket marks it
read, so later widths in one probe run show fewer dots — fresh bridge
state at 1920 shows all 4). No dot exists anywhere else (conversation
header, messages, customer panel, top bar, Nadia Rahman footer all
checked — none found, none added).

Other defects fixed in the same branch:
1. Queue rows: subject now clamps to one line (display:-webkit-box was
   missing, so -webkit-line-clamp:1 did nothing and Amina's subject
   wrapped to 2 lines / 3 at 768). Full subject in a title tooltip.
   Row heights now 106px at 1920/1440/1280/768 and 108px at 390
   (were 99/99/99/120, 120/141 at 768).
2. Left nav: Channels list is taller than the pane (scrollHeight 1617
   vs 884-1064 clientHeight); added a sticky bottom fade plus a thin
   scrollbar and tightened the views nav margin so the cut-off reads
   as "more below" instead of a dead end. Departments scroll with it
   in the same single scroll region.
3. Conversation message avatar initials: #5d7666 on #e5eee5 at 8px was
   4.16:1 (below AA). Now agent-text #315b40 on #dcecdf at 9px bold
   (~6.6:1); agent avatars use the same text colour.
4. Disabled "Assign to me": opacity-only fading left a solid green
   button. Disabled primary/secondary/icon buttons now get a subdued
   fill (subtle-surface, muted text, border) per DESIGN.md, and when
   the ticket is already yours the button reads "Assigned to you"
   (title "Already assigned to you"). Verified on Nabil #10431 (owner
   Nadia Rahman): grey, disabled, label "Assigned to you".
5. Detail tabs: the collapsed dock repeated the tab names as plain
   text ("Resolution · Time entry · Attachments") and a tab click
   while collapsed showed no content. The generic summary is gone
   (only a latest-resolution summary shows when one exists) and a
   tab click now expands the dock and shows its panel.
6. Private note labelled twice: channel "note" also resolves to
   "Private note", so the header read "Rafi Ahmed — Private note —
   Private note — …". The channel span is now omitted for private
   messages; header reads once.
7. "Delivery unconfirmed": no resend exists for an ambiguous send
   (house rule: never auto-retry, never promise a resend), so the
   notice now says not to send again and offers "Check delivery
   status" (refreshes the conversation), with "Resend is not
   available in the sample workspace" in preview. Verified clickable
   on Amina #10430 with no page errors. Note: in the sample data the
   unconfirmed delivery is on Amina's agent reply; Farhan's ticket
   has no outbound message and shows no delivery block.
8. "Open native ticket" hidden in preview instead of shown disabled.
   Queue-health bar: full-width green read as healthy with a 48m
   wait. New waitLevel() (ok <15m, attention 15-45m, critical >45m):
   at 48m the bar is red with "Needs attention — longest wait over
   45 minutes" in red beside "Oldest waiting 48m".

Verification (own checks only — independent re-verification still
pending): frontend 318 passed (308 baseline + 10 new
green-dot-fix.test.mjs), tsc clean, npm run build clean,
check:design clean (36 tokens), bridge pytest 744 passed / 11
skipped. Pixel probe at 1920/1440/1280/768/390 against the local
production build + sample bridge (probe.json + screenshots kept
with the branch evidence, not in the repo). No backend, bridge,
Zammad, Vercel or env changes. Nothing merged.

## 10 December 2026 — Zoho-structure / Priyo-expression redesign (in progress, local only, no push)

Base: dev @ bd201c3e (PR #12 top bar, PR #11 green-dot, PR #7 fixes, SLA delete fix).
Spec: REDESIGN-SPEC.md (S0–S19) + ZOHO-VISUAL-AUDIT.md + ZOHO-VISUAL-REFERENCE.md.
Baseline (before any redesign code): bridge pytest 769 passed / 13 skipped;
frontend npm test 332 passed; tsc, build, check:design clean (36 tokens).
Before-screenshots: screenshots/before/ at 1920/1440/1280/768/390 (75 shots;
ticket-detail re-captured with a working row click).

Batch 1 — tokens (commit 907ce80): DESIGN.md gains typography.display
(Manrope 32px/700, tnum) and colors.scrim rgba(9,28,20,.32);
scripts/design-tokens.mjs now accepts rgba() values; generated CSS has 37
tokens; .cx-display utility added; .stat-value uses the display spec; palette
and social-modal backdrops use var(--cx-color-scrim).

Batch 2 — tickets S1/S2 (commit 54c8927): Merge / Split / Link visible in the
ticket More menu (open the inspector's new #linked-cases anchor + focus);
stateLabel/priorityLabel ('open'->'Open', '2 normal'->'Normal') used by the
inspector selects and the new-ticket priority select; unconfigured SLA reads
'No SLA policy for this ticket' with a link to SLA policies; empty ticket
fields read 'Not set'. The 'handshake' work-mode key is unchanged (API +
stored views): its UI label is already Priyo's 'Awaiting pick-up'. No
suggested-articles panel exists in the build, so S2's card styling has
nothing to restyle.

Batch 3 — dashboards S4/S5 (commit c22493d): HQ heading is the dashboard's
own name; Happiness KPI renamed 'Happiness'; delta reworded to 'No change
since you opened this page' and shown only when the session recorded a
comparison; all-zero sparklines read 'No activity yet'; reports list is a
ruled table (Report / Description / Last run / Updated) with 'Never run'
and per-row Run now + Schedule... (preselects the schedule form); 'Create
new report' is primary; static report titles in sentence case; happiness
donut is 'Customer satisfaction'. Frontend 335 passed after this batch;
tsc/build clean. Full bridge pytest re-run pending at the next checkpoint.

Batch 4-6 — knowledge S6, customers S7, community S8 (commit fe78a17):
'Manage knowledge' rail label; article visibility as dot+text badge
(Published/Internal/Not set, green dot for Published); gallery empty
'No files yet'; moderation empty 'No comments waiting for review';
Insights 'Articles to revisit' / 'Article helpfulness'. Customers:
'Conversations' tab (was 'Ticket interaction'); stats 'How customers
reach us' / 'Response'; ticket Status uses stateLabel. Community:
sort 'Recent topics'; 'Notify by email (up to 5, comma-separated)',
'Follow', 'Pin this topic (pinned first)'; categories fall back to
'Not set'; linked ticket is a Priyo link chip (.cx-link-chip in
zoho-inc18.css — class ownership test requires it there). The link
chip has no state dot: no ticket state exists in the topic payload.

Batch 7-8 — activities S9, contracts S10 (commit 90f2310): Activities
tab 'All'; empty All is a designed state ('No activities yet' +
'Add your first task'); reminder submit 'Set a reminder'. Scheduled
replies empty gains 'Set up scheduled replies' (links to #tickets) +
'Learn how scheduled replies work' (links to #knowledge; no dedicated
help article exists). Contracts empty is Priyo's own geometric
document mark + 'New contract'; header count always real; form label
'Notify before expiry — choose agents'; support plan is a searchable
PlanPicker (filters loaded plans by name).

Batch 9-10 — setup S11, marketplace S12 (commit dc8610b): Setup groups
are Priyo's ('People & access', 'Data', 'Developer', 'Personal');
'Assistant' (was 'Zia / AI'); Automation 'Process' (was 'Blueprint',
user-facing labels only); chat settings 'Help centre' (was 'Answer
Hub'); Gamescope removed from setup search + quality-board blurb;
'What's new in Priyo CX' card on Setup home (dated, verifiable lines);
no Videos link (no video library exists). SLA seed tiers renamed
Standard / Priority / Premium (group-scoped; Premium is group 2
default). Marketplace: Featured badges + featured-first ordering
removed (installed-first, then alphabetical); category counts are
registry counts only; 'Buy' / 'Visit site'; installs ask first via a
confirmation banner (registry-only, no live connection, payment on
the provider's site); installed cards show Configure + Remove.
Buy/Visit buttons stay disabled in the detail dialog: no provider
URL exists in the registry data.

E2E token-check fix (commit 2e2908a): tests/e2e/ui_contracts.py now
accepts rgba() token values and expects 37 tokens (the authorised
scrim token from Batch 1); the single e2e test passes.

Batch 11 — social S13, live chat S14, portal S15, feeds S17, shared
S19 (commit 08e64a3): Social onboarding is 'Connect your social
accounts' + 'Reply to Facebook, X and Instagram comments from the
ticket queue.' + 'How it works' 3-step explainer + 'Connect an
account'; brand status reads 'Connected' (dot+text). IM hub needs no
splash: its channels always list with real states. Live chat:
not-enabled 'Live chat is not enabled' + 'Enable live chat'
(managers; opens Chat settings, with the owner note); empty 'No
chats right now' + 'Chats appear here when visitors write in.' +
'Open the widget settings'; 'Create ticket' (ChatConvertButton) is
now in the conversation header; closed chats get a neutral
subtle-surface strip, never a green banner; console queue 'Active
over 5 minutes'. Canned replies are Priyo's own 6 (Acknowledge,
Apology, Issue fixed, Pricing question, Transfer, Greeting), replacing
Zoho's 9 defaults (chat_ops.py + test updated). Widget: 'Powered by'
footer removed (coordinator decision 4); offline copy "We're not
available right now. / Leave a message and we'll get back to you.";
launcher round; ticket CTAs now say 'request'. Portal request rows
carry the PR #11 green unread dot; new-request flow already said
'Submit request'. Feeds: composer 'Share an update with your
team…', filter 'All posts'; publish feedback was already working.
Shared: notifications tab 'Email failures'; preferences 'Dashboard
scope'; quick-add hint 'Build a dashboard'. S15 public hero/tiles/
escalation band/footer: no such page exists in this codebase (the
public help centre is native Zammad / the widget) — flagged, not
built. Top-bar 'Headquarters' label stays per coordinator decision.

Seed enrichment (commit bdced7a): community topics 2 -> 4, approvals
3 -> 5, forms 3 -> 4, submissions 1 -> 2, reviews 2 -> 3, shifts
4 -> 6, routing rules 2 -> 3, macros 2 -> 3, consents 2 -> 3, time
entries 3 -> 5. Deliberately NOT enlarged (pinned by tests): tickets
stay 101-106, incidents stay 5, guides stay 1, KB answers stay 3, no
seeded social brands (onboarding is a designed screen) and no seeded
chat sessions ('No chats right now' is a designed empty state).

Final verification (2026-12-10): bridge pytest 769 passed / 13
skipped / 15 warnings (matches baseline exactly — seed enrichment
broke nothing); frontend npm test 335 passed; tsc clean; build
clean; check:design 37 tokens clean. After-screenshots:
screenshots/after/ at 1920/1440/1280/1024/768/390 (96 shots;
screenshots.py WIDTHS updated to include 1024 per the skills
briefing). Before set has no 1024px shots: the baseline code is no
longer checked out, so a 1024 'before' taken now would show the
redesigned UI — flagged as a coverage gap, not faked.

Dark-mode + draggable-panels round — checkpoint 1: theme plumbing +
splitter infrastructure (engineer, 2026-12-10, pre-spec).
DARK-SPEC.md had not landed yet, so this checkpoint builds only what
does not depend on the final palette and invents no colours: theme.ts
(resolve/apply/init, System live-updates via one matchMedia listener,
localStorage priyo:theme, shared by workspace + portal + widget
entries), PanelSplitter.tsx + panelWidths.ts (composer-pattern drag,
arrow keys, persisted widths), TicketDesk queue|conversation and
conversation|inspector splitters (280/230–420, 260/220–400 — CSS
defaults, spec may adjust), design-tokens.mjs now also accepts an
optional colors-dark: section (emits :root[data-theme="dark"], dark
keys must exist in light). SetupPersonal Theme now applies
immediately; PreferencesPanel Night still drives the scoped treatment
until the spec unifies it. Verified: npm test 353 passed (335
baseline + 18 new), tsc clean, build clean, check:design 37 tokens
clean; bridge pytest 769 passed / 13 skipped, 1 e2e failure that is
only the uncommitted-design-files contract (design-system.css was
uncommitted) — fixed by committing this checkpoint. Dark token values,
Night deletion, per-screen dark work and the leak sweep are NOT in
this checkpoint; they follow DARK-SPEC.md.

Dark-mode + draggable-panels round — complete (engineer, 2026-12-10).
Implemented DARK-SPEC.md exactly; all 20 screens S0–S19 + widget +
portal + sign-in gate render dark, verified by screenshot (see below).
No push / PR / merge; dev workflow untouched.

Theme plumbing (spec §3 — supersedes checkpoint-1 theme.ts, deleted).
Server /hq/preferences `appearance` ('light'|'dark'|'auto') is the
source of truth; localStorage `priyo:appearance` caches only the
resolved mode for pre-paint; server wins on reconciliation. hqTypes.ts
owns normalizeAppearance ('night'→'dark', 'system'→'auto'),
normalizePreferences (drops legacy/unknown keys — the bridge
StrictModel has extra='forbid', so the spec's "server ignores unknown
fields" does not hold here), resolveAppearance, get/setAppearance,
applyPreferences (sets dataset.theme, deletes stale hqAppearance /
hqLightPanel), one matchMedia listener live-updating Auto. Night is
deleted everywhere: PreferencesPanel (Dark, new hint, "Light side
panels" section gone), all seven html[data-hq-appearance="night"]
rules in zoho-inc17.css, SetupPersonal's Theme field now reads/writes
the SAME /hq/preferences value via the shared getter/setter (Auto /
Light / Dark, applies immediately). Bridge change was required despite
the spec saying none: hq.py Literal had to become
'literal light/dark/auto' (it would 422 a 'dark' PUT) and
left_panel_light was removed from the payload model and defaults.
Portal / sign-in gates / widget resolve from the visitor's OS
(applyOsTheme), never the agent preference.

Splitters (spec §6–§7). One shared PanelSplitter (pointer capture,
arrows ±20 / Shift ±100 / Home / End, double-click reset clears the
key, role="separator" + aria-valuenow/min/max/controls, three-dot
grip, 1px divider / 9px hit area, splitter-dragging class kills the
desk-views transition and selection). Sites: TicketDesk queue
(priyo:panel-queue, 230–420) and inspector (priyo:panel-inspector,
230–420) with a hard 360px conversation floor computed sequentially
from measured widths; Knowledge list|reader (priyo:panel-knowledge,
260–520, reader floor 480); Operations inspector
(priyo:panel-ops-inspector, 300–560, queue floor 480); portal
request list (priyo:panel-portal, 240–480, detail floor 480). Chat
console and IM hub inherit S2's splitters/keys. Gates: >=1101px
(ticket/knowledge/portal), >=901px Operations; below, no splitter in
the DOM and stored widths re-apply on return to desktop. Composer
dock resize untouched. No inline width until the first drag; stored
values are clamped, not discarded.

Tokens + leak sweep (spec §9). 37 dark values in DESIGN.md
colors_dark: (commit 668a0e0); generator enforces identical key sets
and emits html[data-theme="dark"]. design-system.css swept to tokens
(the only remaining literals are the intended dark overrides:
scrollbar, selection, workspace square, tab/menu/toast/drawer
shadows, desk-views::after fade). dark-theme.css (imported last in
main.tsx and widget-entry.tsx) holds the dark overrides: color-scheme
dark, selection/scrollbar, shadows, toast #1e4a32 + ink text, brand
marks (primary square + #062015 glyph; the desk-rail brand is a bare
glyph, so it takes primary with no square — deliberate), Operations
overrides (150 rules + 2 media queries, generated from the §9.3 table
from styles.css; :root vars --green/--ink/--muted/--line/--surface/
--nav flip to the dark tokens, so var() usages need no override).
Deviations from the §9.3 table, for designer review: Operations
.nav-section a:hover bg #224d3f → subtle-surface, not rail (rail
would erase the hover state); inputs #fff → field-surface, not
surface. Light-side shifts from the sweep: desk-primary text
color:white → var(--cx-color-surface); secondary border/text →
control-border/primary; rail tooltip/hover → rail/rail-text and
primary; #cbdccc → control-border; meters bar/optimum →
subtle-surface/primary; private-note colours → private-* tokens.

Widget (spec §5 S14, §3.7). The widget's --widget-* variables are
inline styles, so their dark mapping lives in widgetTypes.ts, not in
CSS: dark → accent #5cc394, background #132a1e, text #c8dccd,
on-accent #062015; light keeps the configured colours. New config
setting theme ('light'|'dark'|'system', default system) in the bridge
schema and WidgetAdmin (Light / Dark / Follow visitor's system);
SupportWidget resolves it against the visitor's OS (own matchMedia
listener for live updates) and applies an explicit choice via
applyFixedTheme — which deliberately does NOT write the
priyo:appearance cache, since the widget page shares the console's
origin localStorage. Launcher contrast validation at save:
widgetLauncherCheck refuses an accent/background pair under 4.5:1
with the reason shown. Dark sheet adds the launcher-shadow override
(#162b243b → menu shadow). Note for the record: the spec's 7.91:1 is
#062015 on #5cc394; primary #5cc394 on surface #132a1e is 7.03:1
(still passes 4.5:1) — the first widget test asserted the wrong pair
and was corrected, the implementation was right.

Tests. Frontend npm test 381 passed / 0 fail (372 + 9 new
widget-theme tests). tsc clean, build clean, check:design 37 tokens
+ 37 dark clean. Bridge pytest 769 passed / 13 skipped / 0 failed
after commit (the e2e design_files_clean contract fails only while
design files are uncommitted). One test updated for the sweep:
inc13-charts D14 pins the tokenised heading colour
(var(--cx-color-body)) instead of the swept literal #355340. One
e2e checker update: ui_contracts.py token-sync now parses the dark
block, and the hex allowlist gains the four dark widget token values
(they must live in widgetTypes.ts — see above).

Screenshots (screenshots.py extended: `python3 screenshots.py
light|dark <light|dark>`). Light and dark passes at 1440 and 390:
38 shots each (16 screens + sign-in gate + widget collapsed/open).
Dark forcing is three-way because the app has three theme sources:
route interception rewrites the /hq/preferences GET to appearance
'dark' (the preview server defaults to light and TopBar
reconciliation would flip a localStorage-only setting back), an init
script sets the priyo:appearance pre-paint cache (sign-in gate),
and color_scheme='dark' covers the portal/widget OS resolution.
The portal shot now opens the sample customer session first, so it
captures the request list, not the gate. Every dark shot at both
widths was inspected: no white cards/menus/flash, no unreadable
text; Operations, Setup, search, sign-in gate, portal and widget all
render dark. Light pass re-captured at the same widths confirms
light rendering is unchanged by the sweep. Note: the widget page
opens its panel by default standalone, so "widget-open" is the open
panel with no launcher present, not a click failure.

## 14 December 2026 — PRD v1.0 review fixes (local folder, not committed, no push)

Reviewed the owner's PRD v1.0 (10 Dec 2026, baseline `dev@7f8662d9`) against this working folder. The folder is not a git clone, so equality with `dev` is unproven; copy these changes into a real `dev` clone on a short branch before committing. Full review notes and PRD corrections are in `CONTINUE.md` (14 December entry).

Fixes:
- R16: `StaticReports.tsx` and `analyticsHelpers.ts` called `/desk/capacity/workload`, which the bridge never served (404). Both now call `/desk/workforce/workload` (`capacity.py` router, response shape `{group_id, agents[]}` unchanged). New test in `inc24-analytics.test.mjs` checks every static-report and widget source against the bridge's real GET routes (all 11 resolve).
- `inc16-tickets.test.mjs` "due bands" was timezone-dependent: it passed in UTC (CI) and failed in Asia/Dhaka. `dueBandMatch` behaviour unchanged ("Due today" = the agent's local calendar day). The test now uses local-time dates and adds the 23:59 / 00:00 day-boundary cases; passed under UTC, Asia/Dhaka, America/Los_Angeles and Pacific/Kiritimati.
- `AGENTS.md`: schema revision 6, full normal-check list, push only with the owner's approval.
- `CONTINUE.md`: new top checkpoint; 8 and 9 December entries marked historical/superseded.

Observed after the fixes (Python 3.14 venv, Node 22, Asia/Dhaka): bridge pytest 772 passed / 11 skipped / 0 failed; frontend `npm test` 382 passed / 0 failed; `tsc --noEmit`, `npm run build` and `check:design` clean. Before the fixes: pytest 771 passed / 1 failed; frontend 380/381. Not run: Docker image build + `smoke_bridge.py`, `test_postgres.py`, `test_native.py`.

Follow-up (14 December 2026, owner decision): "Due today" now uses the agent's Zammad profile timezone instead of the browser's. `ticketCore.ts` gains `calendarDay(moment, timeZone?)` (Intl, YYYY-MM-DD; unknown zone → browser day) and `dueBandMatch` takes an optional `timeZone`; `TicketDesk.tsx` passes `user.timezone` from `/me`. Other bands are durations and unchanged. New tests in `inc16-tickets.test.mjs`: Dhaka 23:59/00:00 boundary, UTC and Los Angeles profiles, unknown-zone fallback, call-site wiring; 19/19 pass under UTC, Asia/Dhaka, America/Los_Angeles and Pacific/Kiritimati.

## 14 December 2026 (evening) — merge with the VM branch and production deploy

Owner asked to deploy to the prod VM, replacing `~/priyo_cx`. Inspection showed the VM ran `review-fixes-20261208` (16 commits on `dev@f7564d4`) with security, deploy and capacity fixes missing locally, and a navy/yellow rebrand conflicting with the approved evergreen design. Owner chose: merge, keep evergreen. Built `deploy-20261214`: `dev@7f8662d9` + this session's commit + cherry-picked VM functional commits + `-s ours` merge recording the dropped brand/polish commits (listed in the merge message). Checks on the merge: frontend 390/390; tsc, build, check:design clean; bridge pytest 790 passed / 11 skipped.

Deploy: backups (`~/backups/priyo_cx-20261214/` bridge + Zammad dumps, Zammad storage; `~/priyo_cx.bak-20261214`; image tag `priyo-cx/bridge:0.3.0-pre-20261214`), incremental git bundle with SHA-256 check (bulk SSH transfers stalled on this link; small checksummed streams worked), checkout, compose up with build. Migrate exit 0 (revision 6); bridge and worker healthy. Caddy kept the old brand routes (admin API off), so Zammad CSS/logo returned 404 until the edge container was restarted (~4 s); afterwards all checked routes 200 over public HTTPS and the served bundle contains the new code. Rollback steps are in CONTINUE.md. Not run on production: signed-in browser walkthrough, Postgres suite, Docker smoke, native probe, load.

## 14 December 2026 (late) — UI, UX and performance round

Screen audit of the synthetic preview (tickets, HQ, reports, customers, knowledge, setup, phone width), then: lazy section chunks (entry JS 930 kB → 46 kB, stylesheet unchanged), developer notes removed from user-facing copy, top bar reduced to six labelled modules + More, round avatars, calmer wait pill, flat sparklines hidden, two-row queue toolbar, Ctrl/Cmd+K command palette with arrow keys, J/K queue movement. New `src/commandPalette.ts`, `src/ui-polish.css`, `tests/ui-polish.test.mjs` (7 tests). Frontend 397/397; tsc, build, check:design clean. Not deployed.

Deployed the UI round (`bf3558d`) to cx.priyolab.net on owner approval: rollback image tag `priyo-cx/bridge:0.3.0-pre-ui-20261214`, rebuild with compose `up -d --build`, migrate exit 0, bridge/worker healthy, public site serves the new chunks. Not pushed.

## 14 December 2026 (night) — prod VM cleanup and hardening

Removed PostHog and Coolify leftovers, added swap, log caps, fail2ban, an input-only nftables firewall, key-only SSH, TLS 1.2+, sysctl hardening; left Docker Swarm (broke embedded DNS until a Docker restart, ~4 min outage); Docker update and reboot onto a patched kernel. Details and file locations in CONTINUE.md.
