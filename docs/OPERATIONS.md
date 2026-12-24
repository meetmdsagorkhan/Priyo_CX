# Operations runbook

Updated 23 December 2026 for the local core (`BRIDGE_CORE_BACKEND=local`, schema revision 10).

How to run Priyo Helpdesk day to day: health checks, the operator API, files and the virus scanner, sends that need
a person, SLA and routing, approvals, and the operations features (AI, quality, surveys, workforce, admin security,
erasure, community).

Two documents come first:

- [DEPLOY_PLAN.md](DEPLOY_PLAN.md) — install, configuration (`.env`), deploy, rollback, backups and restore,
  monitoring and the go-live steps. It is authoritative; where this file and the deploy plan differ, the deploy plan
  wins.
- [APPLICATION_GUIDE.md](APPLICATION_GUIDE.md) — what each screen does, roles, integrations and what is not finished.

Placeholders: `<domain>` is the public host name, `<server>` the host. No addresses, accounts or secrets belong in
this file.

---

## 1. What runs

Priyo Helpdesk runs on Priyo's own Python core and PostgreSQL. Zammad was the backend until 15 December 2026; it is
no longer part of the stack (containers removed 22 December, Compose and bootstrap files removed 23 December).

`deploy/compose.priyo.yml` is the whole stack:

| Container | Job |
|---|---|
| `priyo-db` | PostgreSQL 17. Holds everything: tickets, messages, customers, files, settings, audit. |
| `priyo-migrate` | Runs once per start. Brings the schema forward to revision 10; refuses to go backwards. |
| `priyo-bridge` | The application (FastAPI, port 8100, internal only). Also runs the background loop (§6.4). |
| `priyo-worker` | Sends the outbox (email and messengers), reads mailboxes, files received messenger messages, sends outgoing webhooks, runs the Zendesk import. Writes a heartbeat file; the health check fails if it is older than 60 seconds. |
| `priyo-edge` | Caddy. Serves the workspace and forwards `/priyo/*` to the bridge. |
| `priyo-clamd` | ClamAV scanner, part of the default stack. Without it no file is accepted, so it is never opt-in. |

`deploy/compose.behind-proxy.yml` is added when the host's own nginx terminates HTTPS (`PRIYO_BEHIND_PROXY=true`).
`scripts/deploy_local_core.sh` picks the files and the scanner profile from `.env`. See DEPLOY_PLAN.md §1–§2.

## 2. Install, deploy, roll back, back up

All of this is in DEPLOY_PLAN.md:

- first installation: §3;
- routine deploy (`scripts/deploy_local_core.sh`: backup first, keeps the running image as
  `priyo-cx/bridge:rollback-<commit>`, builds, starts, waits for health): §4;
- rollback: §5 (there is no downgrade migration; rolling back past a migration means restoring the backup);
- backups (`scripts/backup_local_core.sh`, nightly timer `deploy/systemd/priyo-backup.timer`) and restore: §6;
- monitoring and upkeep: §9.

`scripts/verify_backup.py <file>.dump` checks a dump against its `.sha256` file. A matching checksum proves the file
is intact, not that it restores. Restore rehearsal: [UPGRADE-RESTORE-REHEARSAL.md](UPGRADE-RESTORE-REHEARSAL.md).
A disposable staging copy: [STAGING-RUNBOOK.md](STAGING-RUNBOOK.md).

Rules that hold everywhere:

- Never delete a data-bearing volume (`priyo-db-data`, `priyo-clamav-data`) to fix startup. Never run
  `docker compose down --volumes` on a live instance.
- On a shared server, stop only Priyo's own containers.
- `BRIDGE_CORE_SECRET_KEY` is not in the database backup. Without the same key, stored mailbox, channel and two-step
  secrets cannot be read after a restore.

## 3. Accounts and sign-in

Staff, roles and departments are managed in **Setup › Helpdesk** (staff and departments). Two built-in staff roles
exist: **Agent** (needed to open the workspace) and **Admin** (Setup and administration). Someone who administers and
works tickets needs both. Admins count as managers for manager-only actions; `BRIDGE_MANAGER_ROLE_IDS` adds extra
manager roles. Access to tickets is per department.

Sign-in rules (`services/bridge/priyo_bridge/core/auth.py`, `core/sessions.py`):

- Email and password. 5 wrong passwords lock the account for 15 minutes; one network address may try 20 times a
  minute.
- Sessions end after 8 hours idle or 7 days, whichever comes first.
- Two-step sign-in (authenticator codes) is per person, in Setup › Helpdesk.
- A set-password link for new staff works once, for 48 hours. A password-reset link works once, for 30 minutes.
- "Forgot password" sends email only when a sending mailbox exists (Setup › Channels › Email). Until then an
  administrator issues a new link from Setup › Helpdesk › Staff.

Server commands (run on `<server>`):

```bash
docker exec priyo-cx-priyo-bridge-1 python -m priyo_bridge.core.admin create-admin --email <email> [--name "<name>"] [--agent]
docker exec priyo-cx-priyo-bridge-1 python -m priyo_bridge.core.admin invite --email <email>
docker exec priyo-cx-priyo-bridge-1 python -m priyo_bridge.core.admin unlock --email <email>
docker exec priyo-cx-priyo-bridge-1 python -m priyo_bridge.core.admin service-token --email <email> --name "<name>"
```

`create-admin` and `invite` print a one-time set-password link. `service-token` prints an API token for a service
account; it is shown once.

Do not create a shared staff login. Do not use a customer account as an administrator.

## 4. Health checks and the operator API

Public routes:

- `GET /priyo/health/live` → `{"status": "alive", "version": …}`.
- `GET /priyo/health/ready` → `{"status": "ready", "schema_revision": 10, "core_backend": "local"}`; 503 when the
  database is not at the expected revision. Ready means the application and its database answer. It does not mean
  mailboxes, channels or the scanner work.

Operator routes need `Authorization: Bearer <BRIDGE_OPERATOR_TOKEN>`. A session cookie does not work for them.
Keep the token out of browsers, URLs, shared screens and shell history; read it from `.env` on the server, for
example `TOKEN=$(grep ^BRIDGE_OPERATOR_TOKEN= ~/priyo_cx/.env | cut -d= -f2-)`. The token identifies an operations
credential, not a person.

| Route | What it returns |
|---|---|
| `GET /priyo/ops/scanner/status` | scanner freshness (§5.2) |
| `GET /priyo/ops/quarantine?channel=&status=&limit=` | quarantined-file metadata, never bytes (§5.3) |
| `GET /priyo/ops/quarantine/{record_id}` | one quarantine record |
| `POST /priyo/ops/quarantine/purge-expired` | deletes quarantine records past their 90-day retention |
| `GET /priyo/ops/queue`, `GET /priyo/ops/events`, `POST /priyo/ops/events/{id}/replay` | the old Zammad webhook event queue. Nothing feeds it on the local core, so it stays empty. |

Behind a host proxy, call these on the server against `http://127.0.0.1:8480` with `-H "Host: <domain>"` (see
DEPLOY_PLAN.md §9).

Sends, mail reading and messenger filing are not in the operator API. They are watched in Setup › Channels (§7).

## 5. Files and the virus scanner

### 5.1 Rules

- Desk uploads: up to 3 files, 5 MiB each, 8 MiB together. Accepted types: PDF, PNG, JPEG and UTF-8 text, and the
  content must match the extension. WhatsApp allows single files up to 16 MiB. Downloads are capped at 25 MiB.
- Every upload is scanned before it is saved. Every download (including files received by email or messenger) is
  scanned again before it is released.
- The scanner must confirm a loaded signature database no older than 7 days and no more than 5 minutes in the future.
  Missing, malformed or stale information blocks the file, even if the scanner would say "clean".
- Without a scanner (`BRIDGE_CLAMD_HOST` empty or unreachable) no file is accepted or released. Plain-text messages
  still work.
- A blocked file answers 422; an unavailable or stale scanner answers 424. Either way the bytes are not returned and
  a quarantine record is written.

### 5.2 The bundled scanner

The scanner is part of the default stack: `deploy/compose.priyo.yml` starts `priyo-clamd` with everything else
and defaults `BRIDGE_CLAMD_HOST=priyo-clamd`. Attachments fail closed while signatures load, so the helpdesk
stays up and files are refused — never accepted unscanned — until the scanner is ready. No scanner port is
published; keep it that way.
Signatures persist in the `priyo-clamav-data` volume.

`deploy/compose.priyo.yml` sets the scanner's limits: 25 MiB stream and file size, 100 MiB scan size, an alert when a
limit is exceeded (so skipped content cannot pass as clean), and startup refusal of signatures older than 7 days.
FreshClam inside the container checks for updates 12 times a day. Its download settings come from `.env`:
`FRESHCLAM_CONNECT_TIMEOUT` (default 60 s), `FRESHCLAM_RECEIVE_TIMEOUT` (default 600 s) and
`FRESHCLAM_MAX_ATTEMPTS` (default 5). The receive ceiling was raised because downloads timed out at the old 240 s.

Check freshness with `GET /priyo/ops/scanner/status`:

- `database_fresh` and `database_age_seconds` come from the daemon's loaded VERSION timestamp, nothing else. A
  running updater or a reply to PING is not freshness. An unreachable daemon reports `database_fresh: false`.
- `freshness_gate` is always `enforced`; `clamd_configured` shows whether a scanner host is set.
- `last_update` stays empty in production: nothing in the running stack records updater runs in the database.

Alert when signatures are older than 2 days (DEPLOY_PLAN.md §9). After 7 days every file is refused.

`scripts/freshclam_update.py` runs one bounded update and clamd `RELOAD` (retries with backoff from 30 s, doubling,
capped at 300 s) and writes `artifacts/scanner-update-status.json`; `--status` only probes the daemon. It needs a
`freshclam` binary and a reachable clamd port, so it is for test setups, not for the production server, where the
port is not published.

Qualification scripts (each uses its own disposable container or project and never starts the production stack):

- `python3 scripts/test_scanner_profile.py` — renders the scanner service from `deploy/compose.priyo.yml`, checks
  private startup, clean and EICAR verdicts, unprivileged processes, and waits for a FreshClam outcome. On 23
  December 2026 the configuration part passed and the run timed out waiting for signatures.
- `scripts/test_clamd.py` — the real scan protocol with baked signatures, no updater.

**Open:** a full FreshClam update followed by a daemon reload has not been observed end to end in a qualification
run.

### 5.3 Quarantine

A blocked or unconfirmed file is never delivered to an agent or customer. Each one leaves a metadata record (kind
`media_quarantine`) with channel, file name, size, reason, verdict, ticket, `storage_ref` and `retained_until`.

```bash
curl -H "Authorization: Bearer $TOKEN" "https://<domain>/priyo/ops/quarantine?channel=email"
curl -H "Authorization: Bearer $TOKEN" https://<domain>/priyo/ops/quarantine/<record_id>
```

- The quarantine record holds no bytes. A received file's bytes stay in the database with its message and are never
  released through the application. `storage_ref` (`quarantine/<record_id>/<filename>`) is a label; no separate
  quarantine store is set up.
- To analyse a file, copy it out of the database onto an isolated analysis machine. Never re-attach it to a ticket,
  send it to a customer, or open it on a machine that handles customer data.
- There is no "release from quarantine" button or route. Releasing a file needs a separate, approved decision.
- Retention is 90 days. Run `POST /priyo/ops/quarantine/purge-expired` as a scheduled operator task; it reports how
  many records it removed. It does not delete file bytes held with messages.

## 6. SLA, routing, approvals and the background loop

### 6.1 SLA policies

Operations › SLA policies. One policy carries three clocks — first response, update (next response) and resolution —
in **business minutes**. Defaults: timezone Asia/Dhaka, Sunday to Thursday, 09:00–18:00. Department holidays
(`POST /priyo/cx/desk/sla-holidays` with `group_id`, `date` as YYYY-MM-DD, `name`) are excluded from every clock.
The clocks pause while a ticket is `pending reminder`, `pending close` or `closed`.

The update clock has two modes:

- `between_agent_updates` — agents respond every interval, whether or not the customer replied.
- `for_agent_to_respond` — the clock only runs while a customer reply waits; otherwise the ticket shows
  `waiting_customer`.

`GET /priyo/cx/desk/tickets/{id}/sla` returns elapsed business minutes, deadlines, the calendar used and an
`escalation` flag (`escalate_to_supervisor` when breached).

An escalation is a record, not an action: breaches and near-breaches appear in the escalation list
(`GET /priyo/cx/desk/sla-escalations`) and send the `sla.breached` webhook when webhooks are on. The ticket is not
moved or reassigned by the SLA itself. Automation (Operations › Automation) offers an "SLA breached" trigger for
rules that should act.

### 6.2 Routing

Operations › Routing rules (`POST /priyo/cx/desk/routing-rules`). Modes:

- `direct` — the rule's fixed assignee.
- `skill` / `least_busy` — agents in the department's capacity profiles (`PUT /priyo/cx/desk/workforce/capacity`:
  skills, `max_open_tickets`, `available_for_routing`) who have every required skill, are not on leave and are under
  their open-ticket limit; the least busy wins.
- `round_robin` — the same pool in agent order, with a version-guarded counter per department and rule.

`POST /priyo/cx/desk/tickets/{id}/route` applies the rules to one ticket. When nobody can take the ticket, the rule's
`fallback_owner_id` is used if set; otherwise the ticket stays unassigned (`fallback: true, queue: "unassigned"`),
rather than being forced onto an overloaded or absent agent.

Routing for one ticket is serialised, and an allocation is recorded once per ticket state: repeating the call for the
same ticket version returns the recorded allocation instead of assigning again. Every routing action writes a
`routing_allocations` record and an audit row (`routing.assigned`, `routing.fallback` or `routing.failed`). An
action without an audit row counts as not having happened; report it.

### 6.3 Approval-gated transitions

An approval (Operations › Approvals) can gate a ticket status: set `gated_state_id` (and `gated_state_name`) when
creating it. The server enforces the gate on the desk's single-ticket change, bulk change, macros and merge. Moving
a ticket to the gated status without an approved, unused approval is refused with 409
(`code: "approval_required"`), and the refusal is recorded (`transition_refusals` record, `transition.refused` audit
row). One approval allows exactly one transition; after a successful change it is `applied`. A rejected approval
never allows the transition.

**Limit:** the gate is checked only on those desk paths. Automation rules, the public API and status changes caused by
customer replies do not check it.

### 6.4 The background loop

The bridge runs one background loop in its own process. On the local core it is always on. Its interval is the
setting **Setup › Channels › Advanced › Background work** ("Check for new work every … seconds", default 20, range
5–600); a change applies on the next tick. Each tick, in order:

1. SLA sweep: records breach and near-breach escalations (`POST /priyo/cx/desk/sla-sweep` does the same on demand;
   runs at `GET /priyo/cx/desk/sla-sweeps`).
2. Routing sweep: routes every unassigned open ticket by the matching rule (`POST /priyo/cx/desk/routing-sweep` on
   demand). This is how tickets from email and messengers, which arrive without a user session, get routed.
3. Marks idle agents Away, follows the core's ticket history for automation and notifications, and wakes snoozed
   tickets.
4. Files ended website chats as tickets, queues `customer.created` webhooks, queues satisfaction emails (when switched
   on), and prunes old notifications.

The loop acts as the built-in automation account, with a short-lived token that never leaves the process.
`BRIDGE_SERVICE_API_TOKEN` and `PRIYO_SLA_SWEEP_INTERVAL_SECONDS` are not needed on the local core. Background actions
are never attributed to a person: the SLA sweep is recorded as `system:sla-sweep`, automated routing as
`system:webhook-router`. Each phase is caught separately; a failed phase is logged and retried on the next tick.
Both sweeps are idempotent (deterministic escalation ids; allocations keyed on ticket, rule and ticket version).

## 7. Channels and sends

Every channel (email, WhatsApp, Messenger, Instagram, Telegram, website chat, API) is configured in **Setup ›
Channels** and ships switched off. Nothing about a provider is in code or `.env`. Secret fields are stored encrypted
with `BRIDGE_CORE_SECRET_KEY` and never shown again. Go-live order and proof per channel: DEPLOY_PLAN.md §8. Live
status per channel: APPLICATION_GUIDE.md §6.

**Receiving.** A live mailbox starts with mail that arrives after it is switched on; mail already in the folder is
left unread and untouched. An import-only mailbox files the whole folder and never sends. Mailboxes are read by the worker (interval: Setup › Channels › Advanced, default 30 s). Each
messenger connection has its own webhook address, `https://<domain>/priyo/cx/channels/hooks/<key>`. A request is
accepted only with a valid provider signature (Meta: `X-Hub-Signature-256` with the app secret; Telegram: the
registered secret token; API channel: `X-Priyo-Signature` with `X-Priyo-Timestamp`). Each message is stored first,
deduplicated by provider id, then filed into a ticket. A switched-off connection acknowledges and keeps nothing
(the API channel answers 409). If filing fails, fix the cause and use the connection's retry in Setup › Channels
to re-file failed messages.

**Sending.** Replies go into the outbox and the worker sends them (every 5 seconds). The states are kept apart:

- `queued` — waiting. Queued is not sent.
- `sent` — the provider or mail server accepted it. For WhatsApp and Messenger, `delivered` and `read` are recorded
  only when the provider's receipt arrives; a later failure receipt marks the message failed.
- `failed` — an explicit refusal.
- `uncertain` — a time-out or broken connection after the request went out, a 5xx answer, or a success answer
  without a message id. **An uncertain send is never resent automatically.**

A person settles each uncertain or failed send in Setup › Channels: check the mailbox's Sent folder or the provider
first, then choose **confirmed sent**, **resend** or **abandon** (`POST /priyo/cx/core/mail/outbox/{id}/decision`).
Do not resend before checking: the customer may already have the message.

Private notes and customer replies are different things with different permissions; a note is never sent to a
customer.

The older test-only adapter routes (`/priyo/cx/desk/channels/adapters`, `/priyo/cx/webhooks/channel/{adapter_id}`)
still exist in code. They use a fake transport and are not how channels work on the local core. Do not use them.

## 8. Knowledge publication

Knowledge articles are stored in the core and served on the public help centre at `/help`. Publication is draft →
approve → publish, as separate steps:

- An agent drafts in the workspace (English, optional Bengali translation, category, review and expiry dates,
  related articles, up to 3 scanned attachments).
- A manager who did **not** write the draft approves it (the author's own approval is refused with 403).
- A manager with the editor permission (Admins have it) publishes it, to a public or internal audience. The
  application re-reads the article and records `published` only when its visibility is confirmed; a failure leaves
  the draft `approved`.
- Revoking archives the article. It is recorded only after the re-read shows it archived. A revoked article leaves
  the agent library and the public help centre and widget search.

English (`en-us`, primary) and Bengali (`bn`) are the two help-centre languages created with the database.
Publishing sends the `article.published` webhook when webhooks are on.

## 9. AI assistance

**Open decision: no AI provider is chosen.** There is no live model, no API key and no data-handling policy. The
copilot runs on the `deterministic` provider: grounded matching inside the application, zero cost, no ticket data
leaves the server. `fake` is for tests only. `BRIDGE_AI_PROVIDER` accepts only these two values.

Before a live provider can be added, the owner must decide: the provider and model; how its key is stored and
rotated (server secret, never in chat or the repository); and what ticket data may leave Priyo, with residency,
retention and logging. Adding one means a new `AIProvider` class in `services/bridge/priyo_bridge/ai_provider.py`,
allowing its name in the settings validator, and a run through the evaluation corpus before any agent sees its
output.

**Copilot.** `POST /priyo/cx/desk/tickets/{id}/copilot-suggest` (`mode`: `email`, `web` or `note`) returns a draft
with cited sources, labelled `model_output`, with `requires_human_review: true` and `auto_send: false`. An ungrounded
draft comes back `grounded: false` and the workspace refuses to insert it. Agents give feedback
(`accepted`/`edited`/`rejected`) and accept a suggestion (`.../accept`, one time, audited as `copilot.accepted`).
Accepting returns the text; it sends nothing. The agent sends it through the normal reply, so the normal send and
audit path applies.

**Evaluation programme** (`/priyo/cx/desk/ai/programme/…`): prompt versions (draft, release, rollback, all audited),
a fixed corpus of six English and Bengali cases (`corpus/seed`), runs against a released prompt version, a human
review queue for failed cases, and a dashboard. Checks per case: expected sources cited, no forbidden strings, card
numbers redacted, no unauthorised source, no answer to an out-of-scope question. The deterministic provider passes
5 of 6: it answers the out-of-scope flight question from an unrelated source, and the check catches it. That is the
programme working. The dashboard reports `live_provider_evaluation: "deferred_no_provider_chosen"`.

**Autonomous agent:** not built (decision D5). `GET /priyo/cx/desk/ai/programme/autonomous-agent` returns the
deferral record; `POST` returns 501.

## 10. Quality and coaching

**QA reviews** (`/priyo/cx/desk/qa/…`) are scored by people only. A review scores six criteria (accuracy, empathy,
communication, process, compliance, resolution) from 1 to 5; `overall` is the mean. A payload with `ai_score` is
refused with 422. Sampling policies (`random`, `risk_based`, `targeted`) are recorded; picking tickets from them is
manual. The reviewed agent or a manager can dispute a review; a manager resolves it (`upheld` or `corrected`, which
recomputes the overall). Calibration sessions complete with agreed scores for every session ticket and criterion.
`GET .../qa/trends` reports `ai_scoring: "not_enabled"`.

**Coaching** (`/priyo/cx/desk/coaching/…`): a session may link a QA review of the same department and agent (422
otherwise). Trends show sessions, acknowledgement rate and current QA averages; they report
`effectiveness: not_measured`, because they do not show that coaching changed a score. Coaching never scores.

The quality leaderboard counts final QA reviews and leaves out disputed ones until resolved. No badges or challenges
(decision D7).

## 11. Surveys

- **Suppressions** (`/priyo/cx/desk/surveys/suppressions`, managers): per customer and channel (`all`, `email`,
  `whatsapp`, `sms`, `portal`). Removing one keeps the record as `removed`; only `active` suppressions block.
- **Frequency cap** (`PUT .../surveys/frequency-policy`): default 1 survey per customer per 30 days.
- **Invitations** (`POST .../surveys/invitations`) pass four gates in order: suppressed, unsubscribed (consent),
  frequency cap, ticket-closed trigger. A failed gate is a 409 with the reason, and no invitation is created.
  An invitation that passes is recorded as `invited` with `delivery: pending_provider`. **It is not sent**: no survey
  delivery provider is configured. Never tell a customer a survey was sent because an invitation exists.
- **Responses** (`POST /priyo/cx/portal/surveys/invitations/{id}/respond`): NPS 0–10 or CES 1–7, one per invitation.
  NPS ≤ 6 or CES ≤ 2 opens a follow-up for managers (`GET .../surveys/followups`).
- Satisfaction ratings by email after a ticket is resolved are a separate feature: Setup › Channels › Advanced ›
  Satisfaction, off by default. They need a live sending mailbox and respect the email suppression list.
- Campaigns are approval-only (decision D8); the audience preview excludes suppressed customers. Nothing is sent.

## 12. Workforce

(`/priyo/cx/desk/workforce/…`)

- **Rosters:** agent, weekday (0 = Monday … 6 = Sunday), start and end time, timezone (default Asia/Dhaka),
  `rotation_weeks` (1–12; `rotation_start` required above 1). Overlapping shifts for one agent on one weekday are
  refused with 409.
- **Coverage** (`GET .../coverage?group_id=&on=YYYY-MM-DD`): agents on shift, minimum staffing for the weekday
  (`PUT .../coverage-requirements`, default 1), agents on leave removed, `shortfall` and `understaffed` flags.
- **Forecast** (`POST .../forecast`): 7-day moving average of daily ticket volume (all days if fewer than 7, at least
  3), adjusted by `growth_percent`, divided by `tickets_per_agent_per_day` (default 8). No seasonality, no
  per-channel split.
- **Handovers:** a named outgoing and incoming owner (must differ), tickets and notes; the incoming owner
  acknowledges, a manager completes. Every step is audited.
- **Leave:** only as a capacity input (`POST .../leave`) that removes an agent from coverage and routing. There are
  no leave balances, holiday calendars or leave approvals; that would be a separate HR decision.

## 13. Admin security

(`/priyo/cx/desk/admin/…`)

- **Sign-in and two-step** are enforced by the core (§3).
- **MFA policy** (`mfa-policy`, `require_mfa_for_roles`: `manager` and/or `agent`, default none): when on, sensitive
  admin actions (erasure execution, retention changes, SSO and MFA policy changes) are refused with 403 for a session
  that did not pass two-step sign-in.
- **Session policy** (`session-policy`): the idle and absolute timeouts are recorded only; the core's fixed 8 hours
  idle / 7 days applies. The enforced part is `sensitive_reauth`: when on, erasure execution needs
  `reauth_confirmed: true`.
- **SSO** (`sso-config`): a record of the intended provider only. The core has no SSO sign-in. Fields that look like
  secrets are refused with 422; `verified` stays false.
- **Masking** (`masking-policy`, default `email` and `phone`): non-managers see masked values in customer detail;
  managers see the full profile.
- **Audit chain:** each audit row holds a hash link to the previous one. `GET .../audit-log/verify` reports `valid`,
  `valid_with_erasure_gaps` (a break explained by a recorded erasure), `broken` or `empty`; older rows without a
  link count as `legacy`. The chain detects changes to surviving rows. It does not protect against someone who can
  rewrite the whole log; backups and access control do that.
- `GET .../security-status` summarises all of the above.

## 14. Erasure

`POST /priyo/cx/desk/privacy/erasure-requests` (a manager), then `POST .../erasure-requests/{id}/execute` by a
**second** manager (the same person gets 403; already executed gets 409). Execution deletes the application's
extension records for the customer — consent, satisfaction rows, community topics and replies they wrote, survey
records, custom-object records naming them, and their audit rows for those records — then re-reads every store and
marks the request `executed` only when all counts are zero.

**Open:** execution does not delete or anonymise the customer's core account, tickets or messages. The response says
so (`native_erasure_required: true`, `native_erasure: "pending_native_admin"`). There is no tested procedure yet to
erase those core records. Never describe an executed request as full erasure. Setup › Privacy › anonymisation jobs
are work lists only; they do not erase anything themselves.

## 15. Community moderation

- Anyone can report a topic or reply (`POST /priyo/cx/portal/community/reports` or `/priyo/cx/desk/community/reports`);
  one open report per reporter and target.
- Managers suppress or restore topics and replies (`/priyo/cx/desk/community/topics/{id}/suppress`, `/restore`; the
  same under `/replies/{id}/`). Suppressed items leave the portal; staff still see them, flagged. A suppressed topic
  takes no new replies.
- Managers block and unblock users (`/priyo/cx/desk/community/users/{id}/block`, `/unblock`). A blocked user cannot
  post and their topics leave the portal.
- `GET /priyo/cx/desk/community/moderation` is the queue; reports are resolved with `dismiss`, `suppress_topic`,
  `suppress_reply` or `block_author`. Every moderation action is audited.

## 16. Go-live and open items

The go-live steps (test mailbox, channels one by one, final Zendesk import, training, cut-over of the support
mailbox, a week of watching) are in DEPLOY_PLAN.md §8. Open owner decisions and unfinished items are in
DEPLOY_PLAN.md §10 and APPLICATION_GUIDE.md §8.

Open items that touch operations:

- No sending mailbox is connected yet, so password resets, notifications and satisfaction emails cannot go out.
- No channel has been verified with real customers.
- Off-server backup destination and external uptime monitoring are not set up.
- Restore has not been rehearsed on the production server or with production-size data.
- The full FreshClam update-and-reload cycle has not been observed in a qualification run (§5.2).
- Erasure does not cover core records (§14).
- No AI provider, survey delivery provider or campaign sending (§9, §11).

`python3 scripts/golive_check.py` runs static checks without Docker or network and prints one JSON report. It never
claims a deployment, a restore drill or production readiness.
