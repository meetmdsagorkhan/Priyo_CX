# Priyo Helpdesk — application guide

Version 0.3.0 · database schema revision 10 · 22 December 2026 · live at https://helpdesk.priyospace.com/priyo/workspace/ (production since 22 December 2026)

This is the single guide to what Priyo Helpdesk is, how it is built, what each part does, how to administer it, and
what is not finished or not yet proven. The deployment procedure is in [DEPLOY_PLAN.md](DEPLOY_PLAN.md). Day-to-day
engineering state is in `CONTINUE.md` and `docs/WORK_LOG.md`.

---

## 1. What it is

Priyo Helpdesk (Priyo CX) is Priyo's own internal customer-support application: one place for tickets, conversations
from every channel, customers, knowledge, operations and reporting. It is for Priyo's support team only; it is not a
product sold to others.

It began as extensions on top of Zammad. On 15 December 2026 the owner decided to replace Zammad with Priyo's own
lightweight Python core. Production now runs that core ("local core" mode, `BRIDGE_CORE_BACKEND=local`). The Zammad
mode still exists in the code for the older branches, but it is not what runs in production (helpdesk.priyospace.com).

Three states are kept apart throughout this guide and the code:

- **Built** — the code exists and its automated tests pass.
- **Configured** — an administrator has set it up (for example a mailbox or a WhatsApp connection).
- **Verified live** — it has worked with real customers and real providers.

Most channels are built but not yet configured or verified live (see §6).

---

## 2. How it is built

```
 Browser (agents, admins)          Browser (customers)          Customer's website
   /priyo/workspace/  ─────┐     /priyo/workspace/#portal  ──┐   widget.js (chat)
                           ▼                                 ▼        │
                    ┌──────────────────── priyo-edge (Caddy) ─────────┘
                    │   serves the built workspace, forwards /priyo/cx/* to the bridge
                    ▼
            priyo-bridge (FastAPI, Python 3.13+)  ◄──── priyo-worker (same image: outbox, mail fetch,
              the application: API, core, auth          SLA, webhooks, chat follow-up, satisfaction mail)
                    │                       │
                    ▼                       ▼
            priyo-db (PostgreSQL 17)   priyo-clamd (ClamAV, optional profile: scans every uploaded file)
```

| Part | Where | What it does |
|---|---|---|
| Workspace | `apps/workspace` (React + TypeScript, Vite) | Every screen agents, admins and customers use. Talks only to `/priyo/cx/*`. |
| Bridge | `services/bridge/priyo_bridge` (FastAPI + SQLAlchemy 2) | The application server: about 120 modules for tickets, customers, channels, reports, operations, setup. |
| Core | `services/bridge/priyo_bridge/core` | Priyo's own helpdesk core (replaces Zammad): users and roles, sign-in, tickets and messages, mail (IMAP/SMTP), messenger channels, knowledge, Zendesk import. |
| Worker | same image, `python -m priyo_bridge.worker` | Background jobs: sending the outbox, fetching mail, SLA checks and escalations, webhooks, chat-to-ticket filing, satisfaction emails, new-customer events. |
| Database | PostgreSQL 17 | All data. `core_*` tables hold the helpdesk records; `workspace_records` holds extension records (teams, label styles, saved views…); an audit chain records changes. |
| Edge | Caddy 2.10 | HTTPS (or plain HTTP behind another proxy), static files, request routing, security headers. |
| Scanner | ClamAV 1.5 (profile `attachment-scan`) | Every uploaded or received file is scanned before anyone can download it. No scanner, no file. |

Design rules the code keeps:

- **One record of each ticket.** No second ticket database.
- **Private notes and customer replies are different things** with different permissions and different colours.
- **"Queued" is not "delivered".** A send whose outcome is unknown is reported as unknown and never retried
  automatically, so a customer is never messaged twice.
- **No shared admin tokens in the browser.** Each person signs in with their own session.
- **Every channel and provider setting is entered in Setup** and ships switched off. Nothing is hard-coded.
- **Database changes are explicit, numbered migrations** that only go forward. Rolling back means restoring a backup.

---

## 3. People and permissions

| Role | Can do |
|---|---|
| **Agent** | Work tickets in the departments they belong to (read, reply, note, assign, close), see customers, use knowledge, see reports for their departments. **Required to open the workspace at all.** |
| **Admin** | Everything in Setup and Operations administration: staff, departments, channels, automation, SLA, webhooks, API tokens, imports. A person who should both administer and work tickets needs **Admin + Agent**. An Admin without Agent can sign in but the workspace tells them they need the Agent role. |
| **Customer** | Uses the customer portal (`#portal`): their own tickets, replies, ratings, knowledge. Never sees other customers' data. |
| Manager | Not a separate role: Admins count as managers for manager-only actions (customer merge, team setup, approvals). |

Access to tickets is also per **department** (group): an agent sees only departments they are a member of, with
`read`, `change` or `full` access.

**Signing in** (local core):

- Email and password. Passwords: 10 to a few hundred characters, not too repetitive, and not containing the part of the email address before @.
- 5 wrong passwords lock the account for 15 minutes. One network address may try 20 times a minute.
- Sessions end after 8 hours idle or 7 days at most.
- Two-step sign-in (authenticator app codes) is available per person in Setup › Helpdesk; administrators are reminded
  to turn it on.
- "Forgot password" emails a reset link **only when a sending mailbox exists** (Setup › Channels › Email). Without
  one, the screen says so and asks the person to get a link from an administrator.
- New staff get a one-time set-password link (valid 48 hours) from Setup › Helpdesk › Staff › New link, or on the
  server: `docker exec priyo-cx-priyo-bridge-1 python -m priyo_bridge.core.admin invite --email someone@priyo.com`.
  Other server commands: `create-admin --email … [--agent]`, `unlock --email …`, `service-token --email …`.

---

## 4. The workspace, screen by screen

The top bar has Tickets, Customers, Knowledge, Reports, Operations and Setup, plus **More** (Headquarters, Team
Feeds, Contracts, Social, Activities, Marketplace), global search, quick add, notifications and your status.

### 4.1 Tickets (the inbox)

- **Ticket views** (left column): All open, Pending, My open tickets, Unassigned, High priority, Closed, All, Agent
  queue, Team queue, Tags, Scheduled replies, and **My teams' tickets**. Saved custom views and filters.
- **Channels**: filter by where a ticket came from — email, WhatsApp, Messenger, Instagram, Telegram, website chat,
  phone, web form, API and others. Departments are listed separately.
- **Queue**: search within the view, sort (updated, created, due date, waiting time), classic/compact/table layouts,
  unread markers, label chips (with the label's colour), due-date chips, bulk actions, live updates.
- **Conversation**: the full history with public replies and private notes clearly different. Composer modes:
  email reply (with Cc/Bcc, reply-all, quoting, signature), channel reply (WhatsApp etc.), private note (with
  @mentions), forward. Rich text, emoji, "/" for saved replies, knowledge insertion (public articles only into
  public replies), attachments (scanned), scheduled replies. A send shows its real state: queued, sent, failed or
  unknown.
- **Details panel**: status, priority, department, owner, team, due date, product, language, tags, custom
  attributes, SLA timers, linked tickets, contracts, activities, **the customer's rating and comment**, contact
  details, customer history.
- **Actions**: merge tickets, link tickets, split, snooze, spam, macros (assign, label, reply in one click), give to
  a team, conflict warning when someone else changed the ticket.

### 4.2 Customers

Directory with search, A–Z, saved views (My contacts, Favourites, Recently updated, Flagged as spam), labels, CSV
import (previewed before anything is created) and export. Profile: tickets, happiness, channels, handling times,
labels, notes, followers, consent choices. **Merge** (managers) moves tickets and messenger identities to the kept
customer, keeps the stricter privacy choices and cannot be undone; the merge panel suggests **possible duplicates**
(same phone, same email apart from dots/+tags, or same full name). Accounts (organisations) have their own pages.

### 4.3 Knowledge

Articles in categories and languages, drafts and publishing, internal and public audiences, attachments. Agents can
insert articles into replies. Customers see published public articles in the portal. Publishing sends the
`article.published` webhook.

### 4.4 Reports

Tabs: **Overview**, **Dashboards**, **Reports** (ready-made reports with CSV), **Live pulse** (live board of tickets
and agent statuses), **Deep dive**, **Labels**, **Inboxes** (per connection/channel: tickets, open, first response,
resolution, satisfaction), **Teams** and **Satisfaction** (ratings, distribution, comments). Periods 7/30/90 days.
Agents see only their departments.

### 4.5 Operations

Incidents, Approvals, Forms, Guides, Quality reviews, Coverage (shifts), **SLA policies**, **Routing rules**,
**Macros**, **Automation** (rules that run on ticket events and on a schedule), **Community Q&A**, and notification
settings. SLA breaches create escalations and the `sla.breached` webhook. Routing takes agent availability, team
membership and limits into account.

### 4.6 Setup

Searchable index of pages: Organisation (company, branding, business hours, holidays, products, happiness),
People & access (agents, teams, roles, profiles), Customisation (fields, layouts, languages, templates), Data
(backups view, exports, bulk-action log, recycle bin), Developer (connections, webhooks, API tokens, mobile,
extensions), Privacy & security (data requests, audit log, attachments, trusted domains, anonymisation, allow/block
lists), Personal (profile, notification preferences, signature), and in local-core mode **Helpdesk** (staff and
departments, saved replies, helpdesk switches, two-step sign-in), **Channels** and **Import** (Zendesk).

### 4.7 Customer portal and website chat

- **Portal** (`/priyo/workspace/#portal`): customers sign in, see and reply to their tickets, open new ones, rate
  resolved tickets, read public knowledge, ask in the community.
- **Website chat widget** (`widget.js`): add one script tag to a website. Away hours and greeting, typing indicator,
  files (scanned), signed visitors (HMAC) so a logged-in website user is recognised, transcript by email on request.
  Ended chats are filed as tickets automatically; a missed agent reply goes to the visitor by email.

### 4.8 More

Headquarters (manager overview across departments), Team Feeds (internal posts), Contracts (customer contracts
linked to tickets, expiry), Social, Activities (tasks, calls, events linked to tickets), Marketplace (extensions).
These are working screens over the bridge's own records; several are lightly used and have not had live acceptance.

---

## 5. Integrations

| Integration | How | Notes |
|---|---|---|
| **Outgoing webhooks** | Setup › Developer › Webhooks. Events: `ticket.created`, `ticket.updated`, `ticket.resolved`, `ticket.closed`, `comment.added`, `customer.created`, `sla.breached`, `article.published`. | Master switch `webhooks_enabled` is off by default. HTTPS only. Signed (HMAC-SHA256 over timestamp and body) with a per-webhook secret, retried by the worker, delivery log kept 14 days. Private notes are never sent. Message text and customer contact details are only included when the subscription asks for them. Private network addresses are refused. |
| **API tokens / public API** | Setup › Developer. `/priyo/cx/api/v1/…` with `Authorization: Bearer …`. | Rate limit `api_requests_per_minute` (default 120) with `X-RateLimit-*` headers and 429 + `Retry-After`. Tokens are shown once and stored hashed. |
| **API channel** | Setup › Channels › API. Another system posts signed messages; each opens or continues a ticket. | Secret shown once; signature must be within 5 minutes. See [API_CHANNEL.md](API_CHANNEL.md). |
| **Zendesk import** | Setup › Import. | Reads Zendesk only (never writes to it); copies customers, organisations, tickets, conversations, files. Nobody is contacted. |

---

## 6. Channels — status

All are configured in **Setup › Channels**, switched off until an administrator enables them.

| Channel | Built | Configured in production | Verified live |
|---|---|---|---|
| Email (IMAP in, SMTP out) | Yes | **No mailbox yet** (so no system emails: resets, notifications, satisfaction) | No |
| Website chat | Yes | Check Setup | Not with real visitors |
| WhatsApp (Cloud API) | Yes | No | No |
| Facebook Messenger | Yes | No | No |
| Instagram | Yes | No | No |
| Telegram | Yes | No | No |
| API channel | Yes | Test connection only | No |
| Phone (recorded calls) | Logging only, no telephony | — | — |
| SMS, LINE, WeChat | Not built (provider accounts needed) | — | — |

**support@priyo.com stays on Zendesk until the cut-over.** Do not connect it before then; use a test mailbox first.

---

## 7. Data, backups and audit

- One PostgreSQL database `priyo_bridge`. Schema revision 10; `migrate` runs on every start and refuses to go
  backwards. Revisions 7–10 added the core tables, messenger channels and SMTP sign-in, Zendesk import tables, and
  the API channel kind.
- Every change of note writes an audit row; audit rows are chained (each holds the hash of the previous one) so
  tampering is detectable. Audit log: Setup › Privacy & security.
- Files are stored only after a clean scan.
- Backups: see [DEPLOY_PLAN.md §6](DEPLOY_PLAN.md#6-backups-and-restore).

---

## 8. What is not finished or not proven

Being plain about this is a project rule.

**Needs the owner's decision or accounts**

- Campaign sending (decision D8), an AI provider, SMS/LINE/WeChat providers, mobile apps.
- A sending mailbox for system email; channel provider accounts (WhatsApp, Meta, Telegram).

**Built but never verified with real customers**

- Delivery on every channel, including email; satisfaction, transcript, missed-reply and notification emails.
- The Zendesk cut-over itself (import has been tested; moving support@priyo.com has not happened).

**Known gaps** (from the round notes in `UNIFIED_INBOX_PLAN.md`)

- Customer merge cannot be undone; organisations cannot be merged; staff accounts cannot be merged.
- Labels cannot be used in automation conditions on the core; no label trends over time.
- Phone matching between a number written with and without the country code needs the country code set in Setup.
- A team's own open-ticket limit; shared/department signatures; files on the satisfaction page; proactive chat
  triggers on the core.
- Routing in the scheduler loop has been tested on PostgreSQL only.

**Screens that say themselves they are incomplete** (found in the 21 Dec 2026 full review)

- Headquarters: some dashboard panels show "Not built yet" (they wait for daily-count and SLA aggregate data).
- Scheduled reports are not emailed; a schedule runs the report as a CSV download.
- Data › bulk export jobs produce manifests only; Data › migration jobs only preview reconciliation (the real
  import is Setup › Import).
- Customisation › time billing is not built.
- Social, IM hub and the knowledge gallery's sharing use a test transport (nothing is posted to a real network);
  several provider adapters and Developer › Functions answer "not available" until a provider is chosen.
- Customer self-registration in the portal does not send its confirmation email and does not require it; keep
  self-registration switched off until that is finished.
- Outgoing webhooks may be delivered twice after a worker crash or a 5xx answer; receivers should ignore repeats of
  the same `X-Priyo-Delivery` id.
- The 34-module catalogue (`FEATURE_CATALOGUE.md`, 568 requirements) remains the target; requirements are not marked
  accepted until verified individually (`REQUIREMENTS.json`).

---

## 9. For developers

- Layout: `apps/workspace` (frontend), `services/bridge` (backend and tests), `deploy/` (Compose files: `compose.priyo.yml`
  is the whole stack), `scripts/` (local core runner, backups, checks), `docs/`.
- Read first: `AGENTS.md`, `CONTINUE.md`, `DESIGN.md`, this guide.
- Run locally without Docker: `npm --prefix apps/workspace run build`, then
  `.venv/bin/python scripts/run_local_core.py --data /some/folder --admin you@priyo.com` and open
  http://127.0.0.1:8200/priyo/workspace/ (SQLite, synthetic data, prints a set-password link).
- Checks (Python 3.13+, Node.js 22):
  - `python -m pytest -q` (about 960 tests)
  - `python scripts/test_postgres.py` (same suite on a throwaway PostgreSQL; takes about 15 minutes)
  - `npm --prefix apps/workspace test`, `npm --prefix apps/workspace run build`, `npm --prefix apps/workspace run check:design`
- Frontend styling: `design-system.css` and `design-tokens.css` are the approved tokens and must not be changed; new
  styles go in `apps/workspace/src/zoho-inc26.css`. Every screen needs loading, empty, error, disabled and
  uncertain-write states.
- Pitfall: an unexpected `ValueError`/`KeyError`/`TypeError` inside an endpoint is reported as a 503 "invalid
  authorization response" by the identity wrapper; call the function directly to see the real error.
- Commits end with the `Co-Authored-By` line; every push to GitHub needs the owner's approval first.
