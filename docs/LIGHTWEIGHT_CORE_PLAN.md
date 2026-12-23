# Priyo CX lightweight core — plan to replace Zammad

Status: **Phases 0–4 built; deployed to cx.priyolab.net in local mode for owner testing** (15 December 2026). Owner decision: build Priyo's own helpdesk core in Python and retire Zammad. Built: Phase 0 (core tables, call catalogue, in-process transport, backend and freeze switches) and Phase 1 (accounts: 17 of 39 Zammad calls answered locally; own sign-in, sessions, password reset, two-step sign-in, admin commands, workspace sign-in screen). Next: Phase 2, tickets.

## 1. Goal

One small, fast Python application that does what Priyo's support team actually uses, on hardware Priyo already has.

| Target | Today (Zammad + bridge) | Goal |
|---|---|---|
| Containers for the helpdesk | 14 | 4 (app, worker, Postgres, edge) + optional virus scanner |
| Memory at rest | ~4.6 GB measured 14 Dec 2026 (Elasticsearch 1.45 GB, ClamAV 1.0 GB, Rails 0.95 GB, scheduler 0.36 GB, websocket 0.29 GB, …) | ≤ 1 GB without ClamAV |
| API p95, 15 agents working | not measured (every request makes HTTP calls to Zammad) | ≤ 150 ms for reads, ≤ 300 ms for writes |
| Queue page, first visit | 46 kB entry JS + desk chunk | unchanged or smaller |
| Moving parts to patch | Ruby, Rails, Elasticsearch, Redis, memcached, Python, Postgres ×2 | Python, Postgres |

## 2. What we keep

Almost everything agents see is already Priyo's own code:

- **Workspace** (`apps/workspace`, React): unchanged. It talks only to the bridge's `/priyo/cx/*` API, never to Zammad.
- **Bridge** (`services/bridge/priyo_bridge`, FastAPI + SQLAlchemy 2 + Postgres, 106 modules, ~38k lines): becomes the application. Its own Postgres (schema revision 6), audit chain, receipts (`NativeAction`), worker, SLA rules, automation, live chat, portal, knowledge authoring, reports and the outbound reply guard all stay.
- **Edge** (Caddy) and the deploy layout in `deploy/`.
- **Tests**: about 800 bridge tests and about 400 workspace tests remain the safety net.

## 3. What Zammad does today, and what replaces it

The seam is `native.py`: every request builds an `Identity` from the agent's Zammad session cookie, and modules call Zammad through `user.client`. 33 modules make such calls (about 120 call sites):

| Module | Calls | Module | Calls |
|---|---|---|---|
| inbox | 18 | chat_ops | 6 |
| knowledge_publish | 12 | ticket_merge | 5 |
| portal_account | 10 | sla_routing, native, hq, contracts, community | 4 each |
| reports_analytics | 9 | saved_replies, portal_create, activities | 3 each |
| customer_directory | 9 | ticket_resolutions, ticket_queues, portal, bulk_actions | 2 each |
| automation | 9 | widget, sla_enforcement, setup_people, setup_custom, service_identity, portal_reply, portal_notifications, macros, capacity, auto_routing | 1 each |
| workspace | 8 | | |
| ticket_actions | 7 | | |
| customers | 6 | | |

| Zammad provides | Replacement in Priyo core |
|---|---|
| Sign-in, sessions, password reset, roles, groups | `core.auth` + `core.directory` (section 6) |
| Customers, organisations | `core.directory` |
| Tickets, articles, states, priorities, tags, history | `core.tickets` (section 5) |
| Attachments | `core_files`: file contents in Postgres, stored once per SHA-256 (one database to back up, no shared disk); metadata in `core_attachments`; the bridge's scan-before-release is kept |
| Search (Elasticsearch) | Postgres full-text (`tsvector` + GIN) and `pg_trgm` for names and emails |
| Email in (IMAP) and out (SMTP) | `core.mail` in the worker (section 7) |
| Triggers, scheduler, SLA escalation | already partly in the bridge (`automation`, `sla_scheduler`, `sla_enforcement`); finish them on a Postgres job table (section 8) |
| Realtime updates (websocket + Redis) | Server-Sent Events + Postgres `LISTEN/NOTIFY` (section 8) |
| Knowledge base storage (`/api/v1/knowledge_bases`) | own tables; the authoring UI already exists |
| Admin screens (`#manage`) | Setup pages that already exist in the workspace, backed by core tables |
| WhatsApp, Facebook, Telegram connectors | live provider connections on the existing channel framework (section 7a) |

## 4. Scope: everything stays

**Owner decision, 15 December 2026:** all necessary features stay; nothing is frozen at launch. The 34 catalogue modules and 568 requirements remain the target (AGENTS.md rule unchanged).

This costs far less than it sounds, because of the drop-in design (section 10): the modules are already Priyo's own code, and they work on the local core as soon as the Zammad calls they make are answered. Every one of those calls is in the catalogue (`core/calls.py`), so keeping a module adds no separate rebuild.

- **Core (built in the core):** sign-in, agents/roles/groups, customers/organisations, tickets/messages/notes, attachments, search, email, notifications, knowledge base storage.
- **Everything else (bridge-owned already):** queues and views, SLA, routing, macros, saved replies, live chat, portal, reports, automation, time tracking, merge/links, scheduled replies, reminders, surveys, outbound guard, privacy, workforce, marketplace, gamification, campaigns, community, coaching, custom objects, AI assistant, social, IM hub, HQ, contracts, activities. Each is checked on the local core in Phase 4.
- **New work:** live WhatsApp, Facebook Messenger and Telegram connections (section 7a, Phase 4b), which Zammad provided until now.

`BRIDGE_FROZEN_MODULES` stays available as an emergency switch (for example, to turn off a module that misbehaves in production) but the launch list is empty.

## 5. Data model (schema revision 7 onward)

Real tables for the core, not JSON blobs in `WorkspaceRecord`. Integer ids, `created_at`/`updated_at` everywhere, soft delete only where the audit needs it.

- `users` (agents and customers; `kind`, `email` unique per kind, `name`, `timezone`, `active`, `organization_id`)
- `credentials` (`user_id`, `password_hash` scrypt, `mfa_secret` encrypted, `failed_logins`, `locked_until`)
- `sessions` (`token_hash`, `user_id`, `created_at`, `last_seen`, `expires_at`, `ip`, `user_agent`)
- `roles`, `user_roles`, `groups`, `group_members` (`access`: read / change / full)
- `organizations`
- `tickets` (`number` keeps Zammad's numbering, `title`, `group_id`, `owner_id`, `customer_id`, `state`, `priority`, `channel`, `due_at`, `first_response_at`, `closed_at`, `search` tsvector)
- `ticket_messages` (`ticket_id`, `kind`: customer / public_reply / private_note / system, `channel`, `body_text`, `body_html` sanitised, `author_id`, `message_id`, `in_reply_to`, `delivery_state`)
- `attachments` (`message_id`, `sha256`, `filename`, `content_type`, `size`, `scan_state`)
- `ticket_events` (field changes and actions for history and reports)
- `tags`, `ticket_tags`
- `mail_accounts` (IMAP/SMTP settings; secret encrypted with a key from the environment, never returned by the API)
- `inbound_mail` (raw MIME on disk, `message_id` unique, parse state)
- `outbox` (`request_id` unique, recipient, payload, `state`: queued / sending / sent / failed / uncertain, attempts, last error)
- `jobs` (`kind`, `run_at`, `payload`, `locked_by`, `locked_until`, `attempts`)
- `kb_categories`, `kb_articles`, `kb_article_versions`

Indexes are part of each migration: queue filters (`group_id, state, updated_at`), owner, customer, `search` (GIN), trigram on names and emails. Pagination is keyset (`updated_at, id`), never `OFFSET`.

Migrations stay explicit and forward-only, as the project requires (`migrate.py`, revision 7 onward); rollback is a tested database restore.

## 6. Sign-in and access

- Passwords: scrypt from Python's standard library (memory-hard like argon2id, no extra dependency; cost stored with each hash so it can be raised), per-user lockout after 5 failures for 15 minutes, plus a per-IP rate limit on the sign-in route.
- Sessions: random 32-byte token in an httpOnly, Secure, SameSite=Lax cookie; only its SHA-256 is stored. Idle timeout 8 hours, absolute 7 days; sign out everywhere on password change.
- CSRF: keep the bridge's existing check on every write.
- Password reset: single-use token, stored hashed, valid 30 minutes, sent through the outbox; the "password changed" notice must never block the change itself (Zammad's behaviour did, on 14 Dec 2026).
- Two-step sign-in (TOTP, standard-library implementation; secrets encrypted with AES-GCM via `cryptography` and `BRIDGE_CORE_SECRET_KEY`), offered to admins at sign-in; `admin_security.require_mfa` already has the hook.
- Access: the same group rules as today (`read` / `change` / `full`) checked in one place, `core.access`, so every module asks the same question. Customers see only their own tickets (and their organisation's, if allowed).
- First admin is created by a one-off command on the server, not by a public sign-up page. Customer self-registration is a setting, off by default.

## 7. Email

Runs in the worker, not in web requests.

- **Inbound:** poll IMAP every 30 s (IDLE later). Store raw MIME first, then parse. Deduplicate on `Message-ID`. Thread by `In-Reply-To`/`References`, then by the ticket number in the subject (`[#10433]`), else open a new ticket. Ignore loops and auto-replies (`Auto-Submitted`, `Precedence: bulk`, `List-Id`, our own `Message-ID`s). Size limit and ClamAV scan on attachments. "Keep messages on server" by default; mark as read instead of deleting.
- **Outbound:** every email (replies, notifications, password resets) goes through the `outbox`. The worker sends with `smtplib` over STARTTLS on 587. A failure before the server accepts the message is retried with back-off; a timeout after the message body was sent is **uncertain** and is never retried automatically (project rule: queued is not delivered, ambiguous sends do not retry).
- **support@priyo.com is live on Zendesk today** (owner, 15 Dec 2026). So Priyo CX must not take that mailbox over before cut-over:
  - **Until cut-over:** Priyo CX uses its own test address (for example `cx@priyo.com`, a Google Workspace mailbox with an app password) for all sending and receiving. support@ stays with Zendesk, untouched.
  - **Parallel run (optional):** Priyo CX may read support@ with "keep messages on server", import only, never reply and never send automatic notices, so agents can compare both systems.
  - **Cut-over:** in Google Workspace, change where support@ is delivered (today forwarded to Zendesk) to the mailbox Priyo CX reads; switch Priyo CX's sender to support@; turn off Zendesk's email channel and its automatic replies the same hour so customers never get two answers.
  - **History:** built 17 Dec 2026 as Setup › Import (`core/zendesk.py`): reads Zendesk's API with an API token, writes into the core tables, and can keep catching up until cut-over. The start date setting answers "which history". (The older export-file validation in `migrations.py` is still there for offline checks.)
- **Provider:** Google Workspace with app passwords at launch; XOAUTH2 later. Passwords are entered once by an admin in Setup and stored encrypted.
- **Deliverability:** send through Google as a priyo.com address, so priyo.com's SPF (which includes Google) covers it; add DKIM in Google Admin if it is not on. Remove Zendesk from the SPF record only after Zendesk stops sending.

## 7a. WhatsApp, Facebook and Telegram

The bridge already has the channel framework (`channel_adapter.py`, `channel_adapters.py`, `channel_registry.py`) with Priyo's rules built in and tested on a fake transport: private notes are never sent, repeated provider messages are dropped, media is released only after scanning, an ambiguous send becomes "unknown" and is never retried automatically, and delivery state changes only from a provider receipt. What is missing is the live connection to each provider:

| Channel | Provider API | Priyo must supply |
|---|---|---|
| WhatsApp | WhatsApp Business Cloud API (Meta). Free API; Meta charges per conversation for business-started messages | Meta Business account (verified), a phone number not used in the WhatsApp app, a permanent access token |
| Facebook Messenger | Messenger Platform / Graph API (Meta), free | the Priyo Facebook page, a Meta app with page messaging permission (needs Meta app review) |
| Telegram | Telegram Bot API, free | a bot created with @BotFather and its token |

Each gets: a webhook endpoint on the production domain (helpdesk.priyospace.com) with the provider's signature check, an outbound sender through the existing outbox rules, media download through the scan gate, and the 24-hour customer-care window for WhatsApp and Messenger (outside it, only approved WhatsApp templates). Tokens are entered once in Setup and stored encrypted, never sent to the browser. Each channel is tested on the fake transport first and then qualified live with a Priyo test number, page or bot before customers use it.

Meta business verification and app review can take one to several weeks, so start them in parallel with Phase 1.

## 8. Background work and live updates

- One `jobs` table, claimed with `SELECT … FOR UPDATE SKIP LOCKED`; the existing worker becomes its runner. Jobs: mail fetch, outbox send, SLA clock ticks and escalations, scheduled replies, reminders, report snapshots, cleanup.
- Live updates: an SSE endpoint per agent; writes issue `NOTIFY ticket_changed` with the ticket id and group; the app forwards it to agents who can see that group. No Redis.

## 9. Performance rules

1. **No network call to another service inside a normal request.** Today every request checks the Zammad session over HTTP and fetches tickets over HTTP; that round trip is the largest cost and disappears.
2. One query per list screen: join what the card shows, keyset pagination, indexed filters. Queue counts come from one `GROUP BY`, cached for a few seconds.
3. Connection pool (psycopg) sized to workers; uvicorn with 2–3 workers on this VM.
4. Bodies stored as both sanitised HTML and plain text, so lists and search never parse HTML.
5. Static assets cached forever by hash at the edge; API responses compressed.
6. A load test (`scripts/load_test.py`: the real bridge against a slowed fake helpdesk, 15 simulated agents; it also counts helpdesk calls per agent action) runs before every release with the targets in section 1; results recorded in `docs/WORK_LOG.md`.

## 10. How the switch happens without breaking anything

Revised in Phase 0 (15 Dec 2026): instead of rewriting 33 modules against new interfaces first, the local core is a **drop-in for Zammad's API**. Every module already reaches Zammad through one injection point (`app.state.native_transport`, the same hook the tests and the preview use), so the core answers those same calls in-process. Modules change only where it buys speed, after cut-over.

1. `priyo_bridge/core/calls.py` lists every Zammad call the bridge makes (40 call shapes; ids built into paths, such as `'/api/v1/groups/' + id`, are listed as `{id}`) and the phase that builds each. `tests/test_core_contract.py` scans the source and fails if a module adds a call that is not listed.
2. `priyo_bridge/core/transport.py` answers listed calls from the core tables. A listed call that is not built yet answers 501; an unknown call answers 404. Nothing reaches the network.
3. Each phase registers handlers for its calls, with tests that run the same module behaviour against the fake Zammad (`preview.py`) and against the local core.
4. `BRIDGE_CORE_BACKEND=zammad|local` switches the whole app; there is no mixed mode in production. `/health/ready` reports which one is running.
5. After cut-over, the busiest paths (queue list, ticket view) are rewritten to query the tables directly instead of going through the Zammad-shaped calls; that is where the remaining speed comes from.
6. **Data import:** a repeatable script exports users, groups, organisations, tickets, articles, attachments and the knowledge base from Zammad and imports them with an id map (`zammad_id → local id`), keeping ticket numbers. Production holds 3 users and no tickets today, so the first cut-over is small; the longer we wait, the bigger it gets.
7. **Cut-over:** freeze writes, final import, switch `CORE_BACKEND`, agents set passwords through reset links (Zammad password hashes are not reused), smoke tests, then stop the Zammad containers. Keep Zammad's volumes and a database dump for 30 days, then remove them.

## 11. Phases

| Phase | Weeks | Work | Done when |
|---|---|---|---|
| 0. Groundwork | 1 | Scope decision (section 4), call catalogue and in-process transport, revision 7 skeleton, load-test baseline on today's stack | interfaces merged; baseline numbers recorded |
| 1. Accounts (**built**) | 1–2 | users, roles, groups, organisations, scrypt sign-in, sessions, reset, TOTP for admins, Setup › People backed locally | an agent signs in, resets a password, sees only permitted groups — with no Zammad running |
| 2. Tickets | 2–3 | tickets, messages, notes, attachments, tags, history, search; inbox, ticket_actions, ticket_queues, workspace, customers moved to `core` | full desk flow on `LocalBackend`; contract tests pass on both backends |
| 3. Email | 3–5 | IMAP fetch, threading, outbox and SMTP, notifications, portal emails | a customer email becomes a ticket; an agent reply arrives in the customer's inbox; a timed-out send shows "uncertain" and is not resent |
| 4. The rest | 5–6 | knowledge base storage; every remaining module checked on the local core | no code path calls `/api/v1` with `CORE_BACKEND=local` (enforced by a test); every module's tests pass on the local core |
| 4b. Social channels | 6–8 | WhatsApp, Messenger and Telegram live connections (section 7a) | a message from a Priyo test number, page and bot becomes a ticket, and the agent's reply arrives; private notes never leave |
| 5. Cut-over | 8–9 | import tooling, rehearsal on a copy, production cut-over, Zammad stopped | load-test targets met in production; rollback rehearsed |

About 8–9 weeks for one experienced developer working on it full time; longer if the team also handles support work.

## 12. Testing

- Existing pytest and node suites stay green at every step.
- Contract tests per interface run against both backends.
- Email tests use a disposable local IMAP/SMTP test server in a named Docker project (project rule).
- Security tests: sign-in lockout, session expiry, CSRF on every write, group access on every ticket route (one test per route), customer isolation, reset-token reuse.
- `scripts/test_postgres.py` covers the new tables; the load test (section 9) gates releases.

## 13. Risks

- **Email edge cases** (threading, auto-replies, encodings, large attachments): the largest source of bugs. Mitigation: raw MIME is kept, parsing can be re-run, real Priyo mail samples (redacted) become test fixtures.
- **Security of sign-in** now ours: mitigation is section 6 plus an independent review before cut-over.
- **Scope creep:** the frozen list is the defence; unfreezing a module is a separate decision.
- **One-developer knowledge:** keep `CONTINUE.md` and this plan current at every phase.
- **Licensing:** removing Zammad removes its AGPL component; keep notices for everything still shipped and update the source-download page.

## 14. Decisions

Made on 15 December 2026:
- **Scope:** all necessary features; nothing frozen at launch (section 4).
- **Social channels:** WhatsApp, Facebook Messenger and Telegram are part of the launch (section 7a, Phase 4b).
- **Name:** "Priyo Helpdesk".

Still open:
1. A test mailbox for Priyo CX until cut-over (for example `cx@priyo.com`) with an app password, after the build. support@priyo.com is live on Zendesk (confirmed 15 Dec 2026) and moves only at cut-over.
2. Which Zendesk history to import (all tickets, or the last N months), and when Zendesk is switched off.
3. Who at Priyo owns the Meta Business account and the Facebook page, to start Meta verification and app review.

## Progress log

- **Phase 2 built (15 December 2026).** `core/tickets.py` answers ticket search and lists (the query syntax the bridge uses: free text over title, number, customer and message text; `created_at:[A TO B]`; `condition[ticket.x]` filters; sort, paging and `only_total_count`), ticket read/create/update/delete, messages by ticket, new messages, attachment download, states, priorities, owners per department (`ticket_overview`) and saved replies (`text_modules`, read only until an admin screen exists). Decisions in the code:
  - id 1 is the system user `-`, so `owner_id` 1 still means "unassigned" as in Zammad; the first administrator is id 2;
  - ticket number = 10000 + id;
  - updates lock the ticket row (`SELECT … FOR UPDATE` on Postgres), so the PRD's open "ticket-update race" is closed in the local core;
  - a customer can only write public web messages as themselves, whatever the request says; private notes never reach a customer and never enter the outbox;
  - an outgoing email message is stored as `queued` with an outbox row, never as sent; Phase 3's worker moves it on;
  - a customer's words logged by an agent (phone, walk-in) are recorded with the customer as author;
  - a handler bug answers 500 and rolls back, so the bridge records the write as uncertain and does not retry it.
  - `GET /api/v1/search` and `/search/chat_session` moved to Phase 4: only the live-chat report uses them, and the core has no chat yet (the report says "unavailable", never "0 chats").
  Coverage: 31 of 40 calls; the other 9 are knowledge base, help pages and chat search (Phase 4). Try it: `scripts/run_local_core.py --sample` adds two synthetic customers and three tickets.
- **Phase 3 built (15 December 2026): email.** `core/mail.py`, run by the worker every 5 s in local mode (mailboxes read every 30 s). Outbox: a row is committed as `sending` before the connection opens; failures before the message body is handed over retry with back-off (1, 5, 15, 60, 180 minutes; 5 tries); an explicit refusal of the body is final (5xx) or retried (4xx); a time-out or disconnect while the body is sent is `uncertain` and never resent without an operator; a row left in `sending` by a stopped worker becomes `uncertain`. "Sent" means accepted by the mail server (`delivery_status: success`), and a later bounce marks it failed. IMAP: mail stays on the server (marked read), raw mail is stored first and deduplicated by Message-ID, then filed: threading by In-Reply-To/References, or by `[#number]` in the subject only when the sender is already on that ticket; automatic mail, our own messages and our own addresses never open tickets; HTML is sanitised with the desk's allow-list. Two automatic emails (switchable): an acknowledgement for new email tickets and an assignment notice to agents; none from an import-only mailbox. Setup › Helpdesk › Email manages mailboxes (password encrypted with `BRIDGE_CORE_SECRET_KEY`, never returned), checks the connection, and shows the send log with operator decisions. Not yet done: a live round trip with a real mailbox (needs the cx@ test mailbox) and a Docker IMAP/SMTP test server; ClamAV scanning of inbound attachments still happens at download through the bridge.
- **Phase 4 built (15 December 2026): knowledge base, help centre, chat report.** `core/knowledge.py`: articles with visibility by timestamp (public / staff-only / archived / draft), English and Bangla, the bridge's own publish flow (`knowledge_publish`) unchanged, search, and the public help centre at `/help` (public articles only). The chat report reads the bridge's own chat records. Every Zammad call the bridge makes is answered by the local core (catalogue fully built); `tests/test_core_sweep.py` runs every read route as staff and as a customer with no server error (216 of 229 staff routes return 200; the rest are expected 403/404/422).
- **Setup › Helpdesk (15 December 2026).** Staff invitations with one-time links, department access, switching people off, departments, saved replies, helpdesk switches, and each person's two-step sign-in (setup key; no QR code yet).
- **Not built yet:** Phase 4b (live WhatsApp, Messenger and Telegram connections), the live-chat visitor transport (the visitor widget was Zammad's), Zammad/Zendesk history import beyond the three accounts carried over by hand, and Phase 5 hardening (load test against the targets, restore rehearsal).
- **Zendesk import built (17 December 2026), schema revision 9, not yet run against the real Zendesk.** Setup › Import; see `CONTINUE.md`.
- **Phase 4b connectors built (16 December 2026), not yet live-tested.** WhatsApp Cloud API, Messenger, Instagram and Telegram in `core/channels.py`, configured in Setup › Channels (no channel value in code or the environment), plus `core/config.py` for tunables. Schema revision 8. Waiting for the owner's provider settings; still to build: files on messengers, WhatsApp templates, other providers.
- **Live-chat visitor transport built and deployed (16 December 2026).** `chat_socket.py` serves the widget and agent screen on `/ws` from the bridge's own chat records; Setup › Channels › Website chat (off by default). Not yet: attachments, typing indicators, department routing, transcript email; production chat with real visitors not yet tried.
