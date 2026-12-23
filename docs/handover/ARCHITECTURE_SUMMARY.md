# Priyo Helpdesk — Architecture Summary for the Software Team

Updated 23 December 2026 for the local core.

> A condensed reference for new developers. `docs/APPLICATION_GUIDE.md` §2 has the same picture from the user's
> side; `docs/DEPLOY_PLAN.md` §1–2 has the containers and configuration. `docs/ARCHITECTURE.md` and
> `docs/LIGHTWEIGHT_CORE_PLAN.md` are longer and partly historical (written while Zammad was the backend).

---

## System overview

```
 Agents / admins                 Customers                    Customer's website
 /priyo/workspace/               /priyo/workspace/#portal     widget.js (chat), /ws
        │                               │                            │
        ▼                               ▼                            ▼
 ┌──────────────────────────────────────────────────────────────────────────────┐
 │ (host nginx terminates HTTPS when compose.behind-proxy.yml is used)          │
 │ priyo-edge — Caddy 2.10: HTTPS or loopback :8480, security headers, 55 MB    │
 │ body limit; forwards /priyo/* (prefix stripped), /help and /ws to the bridge │
 └───────────────────────────────────┬──────────────────────────────────────────┘
                                     ▼
 ┌──────────────────────────────────────────────────────────────────────────────┐
 │ priyo-bridge — FastAPI, port 8100 (internal only)                            │
 │   serves the built workspace (/workspace, baked into the image)              │
 │   API under /cx/* (desk, portal, setup, core, chat, auth, public API)        │
 │   priyo_bridge/core/ — Priyo's own helpdesk core, answered in-process        │
 └──────────────┬─────────────────────────────────────────┬─────────────────────┘
                │                                         │
                ▼                                         ▼
 ┌──────────────────────────────┐         ┌──────────────────────────────────────┐
 │ priyo-db — PostgreSQL 17     │◄────────│ priyo-worker — same image             │
 │ volume priyo-db-data:        │         │ outbox (email + messengers), mail     │
 │ everything (tickets, files…) │         │ fetch, outgoing webhooks, SLA sweep,  │
 └──────────────────────────────┘         │ imports, chat follow-up, CSAT mail    │
                ▲                         └──────────────────────────────────────┘
                │ one-shot at start
 ┌──────────────────────────────┐         ┌──────────────────────────────────────┐
 │ priyo-migrate — forward-only │         │ priyo-clamd — ClamAV 1.5 (optional,   │
 │ schema to revision 10        │         │ profile attachment-scan): every file  │
 └──────────────────────────────┘         │ is scanned before anyone can fetch it │
                                          └──────────────────────────────────────┘
 Outbound (worker only): SMTP to the mailbox provider, WhatsApp Cloud API, Meta, Telegram, webhook receivers.
 Inbound: IMAP fetch (worker); provider webhooks to /priyo/cx/channels/hooks/<key> (bridge).
```

---

## The local core

`services/bridge/priyo_bridge/core/` is Priyo's own helpdesk engine. Production runs with
`BRIDGE_CORE_BACKEND=local` (set by `deploy/compose.priyo.yml`; health reports `"core_backend":"local"`).

How it fits in: the bridge's ~120 modules were written against a Zammad-shaped REST API. Rather than rewrite them,
each module still builds an `httpx.Client`, but its transport is `core/transport.py`, which answers those calls
**in-process** from Priyo's own `core_*` tables — no network hop, nothing else running. `native.py` is the historical
name of the layer that resolves the signed-in person and hands modules that client. `core/calls.py` lists every
call and the phase that implements it; a listed call that is not built answers 501, an unknown call 404 (logged).

| Core file | Owns |
|---|---|
| `accounts.py`, `directory.py`, `reference.py` | people, roles (Admin, Agent, Customer), departments (groups) and memberships, organisations, first-run seed |
| `auth.py`, `sessions.py`, `security.py` | sign-in, sign-out, password reset, two-step codes (`/cx/auth`), sessions, scrypt passwords, encrypted secrets |
| `tickets.py` | tickets, messages, attachments, tags, queues, saved replies, ticket events |
| `mail.py`, `mail_admin.py` | IMAP in / SMTP out via the outbox (worker only), Setup › Channels › Email and the send log |
| `channels.py`, `channels_admin.py`, `inboxes.py`, `website_chat.py`, `config.py` | WhatsApp, Messenger, Instagram, Telegram, API channel, website chat; per-inbox settings; public webhook receiver |
| `contacts.py` | one customer across channels (phone matching), customer merge |
| `knowledge.py` | knowledge base and the public help centre (`/help`) |
| `zendesk.py`, `import_admin.py` | read-only Zendesk import (Setup › Import) |
| `setup_admin.py`, `admin.py`, `service_account.py` | Setup › Helpdesk (staff, departments, switches); server commands (`create-admin`, `invite`, `unlock`, `service-token`); built-in automation account |
| `models.py` | the `core_*` tables |

---

## Ownership rules

- **One record of each ticket.** Tickets, messages, customers, staff, departments and knowledge live only in the
  `core_*` tables. Extension records (teams, label styles, saved views, operations workflows) live in
  `workspace_records`; there is no second ticket store.
- **Private notes and customer replies are different things** with different permissions and appearance.
- **Queued is not delivered.** Outgoing email and messenger replies go through `core_outbox`
  (`queued → sending → sent | failed | uncertain`). An uncertain send is shown as such and is never retried
  automatically; a person decides in the send log.
- **No shared privileged token in the browser.** Each person has their own session.
- **All channel/provider settings are entered in Setup** and stored encrypted with `BRIDGE_CORE_SECRET_KEY`; all
  ship switched off.
- **Migrations are explicit and forward-only.**

---

## Request flow — an agent sends a reply

```
1. Agent writes a reply in the composer (TicketDesk.tsx / Editor.tsx / RichEditor.tsx)
2. Browser: POST /priyo/cx/desk/tickets/{id}/messages
   cookie priyo_session, Origin = the configured public origin, header X-Priyo-Request: 1, JSON body with request_id
3. Edge strips /priyo and forwards to the bridge
4. Bridge (native.py `mutation` + identity): checks origin/header, resolves the session, checks the agent's
   department access to this ticket
5. Bridge (inbox.py) writes a NativeAction receipt (request_id + fingerprint, not the body); a repeat with the same
   request_id is answered from the receipt, never sent twice
6. The core (core/tickets.py, in-process) stores the message; a customer-visible reply also gets a core_outbox row
7. Receipt marked confirmed / rejected / unknown; the browser shows the real state
8. The worker sends the outbox row (SMTP or the messenger API) and records sent / failed / uncertain
```

---

## Security boundaries

| Boundary | Rule |
|---|---|
| Browser ↔ bridge | `priyo_session` cookie (httpOnly, SameSite=Lax, Secure on HTTPS; only its SHA-256 is stored) + exact Origin + `X-Priyo-Request: 1` + JSON on every write |
| Sessions | end after 8 idle hours or 7 days; all end on password change; 5 wrong passwords lock for 15 minutes |
| Two-step sign-in | authenticator codes per person; sensitive admin actions require it (`admin_security.require_mfa`) |
| Secrets at rest | mailbox/channel passwords and two-step secrets encrypted with `BRIDGE_CORE_SECRET_KEY` (not in the DB backup — keep a separate copy) |
| Provider webhooks | `/priyo/cx/channels/hooks/<key>`, verified per provider before filing; raw events kept in `core_channel_events` |
| Outgoing webhooks | HTTPS only, HMAC-SHA256 signed, private addresses refused, master switch off by default |
| Public API | `/priyo/cx/api/v1/…` with personal bearer tokens (stored hashed), rate limited |
| Files | scanned by ClamAV before storage/download; no scanner configured → no file accepted |
| Operator endpoints | `/priyo/ops/*` with `BRIDGE_OPERATOR_TOKEN` (machine only, never in a browser bundle) |
| Audit | audit rows are hash-chained (`audit_chain.py`) so tampering is detectable |

---

## Database (schema revision 10)

One PostgreSQL database, `priyo_bridge`. `python -m priyo_bridge.migrate` (the `priyo-migrate` container) brings it
to `REVISION = 10` and refuses to go backwards. Revision 7 added the core tables, 8 messenger channels and SMTP
sign-in, 9 the Zendesk import tables, 10 the API channel kind.

| Table group | Tables |
|---|---|
| Identity and access | `core_users`, `core_credentials`, `core_sessions`, `core_reset_tokens`, `core_api_tokens`, `core_roles`, `core_user_roles`, `core_groups`, `core_group_members`, `core_organizations`, `core_settings` |
| Tickets | `core_tickets`, `core_messages`, `core_attachments`, `core_files`, `core_ticket_events`, `core_tags`, `core_ticket_tags`, `core_text_modules` |
| Delivery and channels | `core_outbox`, `core_mail_accounts`, `core_inbound_mail`, `core_channel_accounts`, `core_channel_contacts`, `core_channel_events`, `core_jobs` |
| Knowledge | `core_kb_locales`, `core_kb_categories`, `core_kb_answers`, `core_kb_translations` |
| Import | `core_import_sources`, `core_import_links` |
| Bridge (older extension tables) | `schema_revision`, `workspace_records`, `workspace_audit`, `native_actions`, `operations`, `inbox_events`, `ticket_projections`, `ticket_conflict_audits`, `customer_creations`, `customer_ticket_reads`, `customer_notification_prefs`, `customer_satisfaction` |

Never alter tables from application start-up code; never delete the `priyo-db-data` volume.

---

## Frontend architecture

```
main.tsx → App.tsx                    routing (#tickets, #customers, …, #portal), sign-in guard (LocalSignIn.tsx)
├── TopBar.tsx                        top navigation bar: Tickets, Customers, Knowledge, Reports, Operations, Setup, More;
│                                     GlobalSearch, quick add, NotificationsCentre, AgentStatusMenu
├── TicketDesk.tsx                    unified ticket desk
│   ├── InboxNavigation.tsx / TicketViews.tsx   left column: views, Channels (incl. Live chat filter), departments
│   ├── conversation + Editor.tsx / RichEditor.tsx (reply, private note, forward), AttachmentPicker, SavedReplies,
│   │   SlashReplies, ScheduledReplies, QuickMacros, MentionPicker
│   ├── TicketDetailTabs.tsx                    inspector: fields, SLA, links, customer, history
│   └── LiveChatPanel.tsx                       live chat inside the desk (Channels › Live chat filter)
├── Customers.tsx, CustomerMerge.tsx, CustomerAccounts.tsx
├── Knowledge.tsx (+ Kb*.tsx)
├── Reports.tsx (+ Dashboards, Pulse, DeepDive, SatisfactionReport, …)
├── Operations.tsx (+ Detail.tsx, SlaPoliciesAdmin, RoutingRulesAdmin, MacrosAdmin, Automation)
├── SetupHome.tsx → Setup*.tsx        incl. SetupHelpdesk, SetupChannels (+ WebsiteChatInbox), SetupInboxes, SetupImport
├── CustomerPortal.tsx                customer portal (own rail; PortalRegister, PortalRecovery, PortalCommunity)
└── widget-entry.tsx → SupportWidget / VisitorChat.tsx  website chat widget (widget.html / widget.js)
```

**Design system:** `design-system.css` owns tokens and shared classes (do not change it or `design-tokens.css`).
Token colours come from `DESIGN.md` via `node scripts/design-tokens.mjs --write` (owner-approved token changes only);
the build rejects drift. New CSS goes in `apps/workspace/src/zoho-inc26.css` (file name only).

---

## Deployment stack

```
scripts/deploy_local_core.sh
  → docker compose -f deploy/compose.priyo.yml [-f deploy/compose.behind-proxy.yml] [--profile attachment-scan] up

  priyo-db        PostgreSQL 17 (pinned): all data, volume priyo-db-data
  priyo-migrate   one-shot schema migration (forward only)
  priyo-bridge    the application: FastAPI, port 8100 internal, health /health/ready
  priyo-worker    background jobs (outbox, mail fetch, messengers, webhooks, imports); the SLA/automation loop runs in priyo-bridge
  priyo-edge      Caddy 2.10: TLS (or loopback 127.0.0.1:8480 behind the host proxy), forwards to the bridge
  priyo-clamd     optional ClamAV scanner (profile attachment-scan), volume priyo-clamav-data
```

`third_party/zammad/` keeps the Zammad licence and origin record for code derived from it; do not delete it.

---

## Upgrade and rollback path

1. Follow `docs/DEPLOY_PLAN.md` §4 (routine deploy): the script backs up first and keeps the running image as
   `priyo-cx/bridge:rollback-<old commit>`.
2. Run the checks (`DEV_SETUP.md` §4) and get the owner's approval before every deploy.
3. Migrations only go forward: a rollback past one means restoring the pre-deploy backup (`DEPLOY_PLAN.md` §5–6).
4. Pinned base images are listed in `deploy/images.lock.json` (`scripts/lock_images.py`); upgrading PostgreSQL,
   Caddy, ClamAV or Python is a normal reviewed change with a backup and a rollback image — there is no
   third-party helpdesk to upgrade any more.
