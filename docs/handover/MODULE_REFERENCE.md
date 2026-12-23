# Priyo Helpdesk — Module Reference

Updated 23 December 2026 for the local core.

Backend modules in `services/bridge/priyo_bridge/` (bridge) and `services/bridge/priyo_bridge/core/` (Priyo's own
helpdesk core), with the main frontend files in `apps/workspace/src/` that use them, grouped by area. File names
were checked against the code on 23 December 2026 (123 bridge files, 24 core files, ~125 `.tsx` files).

**Reading the descriptions.** Many module docstrings still say "native" or "Zammad": the bridge modules were written
against a Zammad-shaped API, and on the local core those same calls are answered in-process by `core/`
(see `ARCHITECTURE_SUMMARY.md` › The local core). "Native" in the code now means "the core's records". Where a
module behaves differently on the local core, or is only a test/preview piece, that is noted.

---

## Core (`priyo_bridge/core/`)

| File | Description |
|---|---|
| `__init__.py`, `transport.py`, `calls.py` | The in-process transport that answers the bridge's API calls from Priyo's own tables; `calls.py` lists every call and which phase built it (listed-but-unbuilt → 501, unknown → 404 + log) |
| `models.py` | All `core_*` tables (revision 7, extended in 8–10) |
| `reference.py` | Fixed reference data (roles, states, priorities) and the first-run seed |
| `accounts.py` | Account calls: who is signed in, profile, roles |
| `directory.py` | People, roles, departments (groups), organisations |
| `auth.py` | `/cx/auth`: sign-in, sign-out, password reset, two-step sign-in |
| `sessions.py` | `priyo_session` cookie sessions (hash stored), service tokens; 8 h idle / 7 days |
| `security.py` | scrypt passwords, tokens, TOTP codes, secrets encrypted with `BRIDGE_CORE_SECRET_KEY` |
| `admin.py` | Server commands: `python -m priyo_bridge.core.admin create-admin / invite / unlock / service-token` |
| `service_account.py` | Built-in automation account used by background work (SLA, routing, rules, snooze, notifications) |
| `tickets.py` | Tickets, messages, attachments, queues, tags, saved replies, ticket events |
| `mail.py` | Email in (IMAP) and out (SMTP) through `core_outbox`; runs in the worker only |
| `mail_admin.py` | `/cx/core/mail`: Setup › Channels › Email — mailboxes, connection check, send log and operator decisions |
| `channels.py` | WhatsApp (Cloud API), Facebook Messenger, Instagram, Telegram, API channel — sending and filing |
| `channels_admin.py` | `/cx/core/channels` (Setup › Channels) and the public receiver `/cx/channels/hooks/<key>` |
| `inboxes.py` | Per-inbox settings (each mailbox or messenger connection is an inbox), all off by default |
| `website_chat.py` | Website chat as an inbox: greeting, hours, away message, filing, signed visitors |
| `config.py` | Tunable non-secret core settings (Setup › Channels › Advanced) |
| `contacts.py` | One customer across channels (phone matching) and customer merge |
| `knowledge.py` | Knowledge base storage and the public help centre (`/help`) |
| `setup_admin.py` | `/cx/core`: Setup › Helpdesk — staff, departments, saved replies, core switches |
| `zendesk.py`, `import_admin.py` | Read-only Zendesk import (`/cx/core/imports`, Setup › Import) |

Frontend: `LocalSignIn.tsx`, `SetupHelpdesk.tsx`, `SetupChannels.tsx`, `SetupInboxes.tsx`, `WebsiteChatInbox.tsx`,
`SetupImport.tsx`, `ApiTokens.tsx`.

---

## Application infrastructure

| File | Description |
|---|---|
| `api.py` | App factory: middleware (security headers, body limit), routers, health (`/health/live`, `/health/ready`), operator endpoints (`/ops/*`), serving the built workspace at `/workspace`; selects the local transport when `core_backend == 'local'` |
| `settings.py` | pydantic-settings, prefix `BRIDGE_` (`BRIDGE_DATABASE_URL`, `BRIDGE_WEBHOOK_SECRET`, `BRIDGE_OPERATOR_TOKEN`, `BRIDGE_PUBLIC_ORIGIN`, `BRIDGE_CORE_BACKEND`, `BRIDGE_CORE_SECRET_KEY`, `BRIDGE_CLAMD_HOST`, `BRIDGE_FROZEN_MODULES`, …) |
| `db.py` | SQLAlchemy models of the bridge tables (`workspace_records`, `workspace_audit`, `native_actions`, …) and `connect()` |
| `migrate.py` | Explicit forward-only migration, `REVISION = 10`; `python -m priyo_bridge.migrate` |
| `native.py` | Historical name: resolves the signed-in person (identity, departments, permissions), the write guard `mutation` (Origin + `X-Priyo-Request` + JSON) and the client that reaches the core |
| `worker.py` | `python -m priyo_bridge.worker`: leased job loop; on the local core also the mail round, messengers, outgoing webhooks, imports |
| `sla_scheduler.py` | In-process periodic background work (SLA sweep, routing, rules) |
| `core_events.py` | What happens after a ticket event on the local core (routing, rules, notifications) |
| `desk_stream.py` | `GET /cx/desk/stream`: live desk updates (server-sent events, hints only) |
| `domain.py` | Validated extension records and shared business rules |
| `audit_chain.py` | Tamper-evident hash chain for the audit log |
| `body_limit.py` | ASGI middleware rejecting oversized bodies |
| `workspace.py` | `/cx/status`, `/cx/me`, `/cx/groups`, `/cx/people` for the workspace |
| `service_identity.py` | Background-automation identity; on the local core it uses the core's service account |
| `events.py` | Legacy: normalises the old signed Zammad webhook (`/webhooks/zammad` in `api.py`); unused on the local core |
| `preview.py` | Preview-only sample backend and fake native service (used by `scripts/preview_workspace.py` and tests) |

---

## Tickets and inbox

| File | Frontend | Description |
|---|---|---|
| `inbox.py` | `TicketDesk.tsx`, `InboxNavigation.tsx` | Scoped ticket search, detail, conversation, new ticket, replies/notes (`POST /cx/desk/tickets/{id}/messages` with `NativeAction` receipts), status/priority/department/owner changes |
| `ticket_views.py` | `TicketViews.tsx` | Custom views and saved filters |
| `ticket_queues.py` | `TicketQueues.tsx` | Agent queue, team queue, Tags view |
| `ticket_fields.py`, `ticket_attributes.py` | `TicketAttributes.tsx`, `AttributeInput.tsx` | Due date, classification, product and custom attributes |
| `ticket_actions.py` | `TicketActions.tsx` | Per-ticket actions: read/unread, spam, delete, clone, send feedback |
| `ticket_merge.py` | `TicketActions.tsx` | Merge and split tickets |
| `case_links.py` | `CaseLinks.tsx` | Typed links and parent/child dependencies |
| `ticket_collaboration.py` | `TicketCollaboration.tsx` | Side chats, followers, skills |
| `ticket_conflicts.py` | `TicketConflict.tsx` | Warns when someone else changed the ticket |
| `presence.py` | `TicketPresence.tsx` | Who else has the ticket open |
| `ticket_resolutions.py` | — | Resolution notes, notify contact, save as article |
| `scheduled_replies.py` | `ScheduledReplies.tsx` | Write now, send later |
| `composer_extras.py` | `MySignature.tsx`, `Editor.tsx` | Agent signature, quoting the last customer message |
| `saved_replies.py` | `SavedReplies.tsx`, `SlashReplies.tsx` | Department-scoped saved replies with placeholders |
| `knowledge_insert.py` | `Editor.tsx` | Insert articles; public articles only into public replies |
| `macros.py` | `QuickMacros.tsx`, `MacrosAdmin.tsx`, `MacroEditor.tsx` | One-click sets of ticket changes |
| `bulk_actions.py` | `TicketDesk.tsx` | Bounded bulk updates, authorised per ticket |
| `labels.py` | `CustomerLabels.tsx`, `LabelReport.tsx` | Labels and label colours |
| `reminders.py` | `TicketReminders.tsx` | Follow-up reminders |
| `time_tracking.py` | `TimeEntries.tsx` | Time entries and effort |
| `attachments.py`, `ingress_scan.py` | `AttachmentPicker.tsx`, `AttachmentDownload.tsx` | Validation and fail-closed ClamAV scanning (no scanner → no file) |
| `delivery.py` | `EmailDelivery.tsx` | Shows send state without claiming recipient delivery |
| `outbound_guard.py` | `OutboundGuardNotice.tsx`, `OutboundGuardTerms.tsx` | Outbound reply safety checks |
| `approval_gates.py` | — | Server-side enforcement of approval outcomes on ticket transitions |
| `inbox_assignment.py` | `TeamMembers.tsx`, `TicketTeam.tsx` | Inbox settings and teams as assignees |
| `agent_status.py` | `AgentStatusMenu.tsx`, `AgentBoard.tsx` | One agent status, automatic Away, status-aware assignment |

---

## Routing, SLA and automation

| File | Frontend | Description |
|---|---|---|
| `sla_routing.py`, `sla_clocks.py` | `SlaPoliciesAdmin.tsx` | SLA policies, business hours, holidays, business-hours clocks |
| `sla_enforcement.py` | — | Background SLA enforcement: breaches create escalations and the `sla.breached` webhook |
| `auto_routing.py` | `RoutingRulesAdmin.tsx` | Automatic routing on ticket events (availability, team membership, limits) |
| `automation.py`, `automation_catalogue.py` | `Automation.tsx` | Rules on ticket events and schedules; trigger/action catalogue |
| `capacity.py`, `workforce.py` | `Operations.tsx` | Capacity limits, leave, shifts and coverage |

---

## Customers

| File | Frontend | Description |
|---|---|---|
| `customers.py` | `NewCustomer.tsx`, `PersonPicker.tsx` | Customer intake with non-replaying creation receipts |
| `customer_directory.py` | `Customers.tsx`, `CustomerProfileTabs.tsx`, `CustomerStats.tsx`, `CustomerOtherTickets.tsx` | Directory, views, profile, CSV import/export |
| `customer_merge.py` | `CustomerMerge.tsx` | Merge two customers (local core only; cannot be undone) |
| `contracts.py` | `Contracts.tsx` | Contracts and support plans linked to tickets |
| `activities.py` | `Activities.tsx` | Calls, tasks, events and reminders |
| `consent.py`, `privacy.py` | `CustomerDataAdmin.tsx`, `SetupPrivacy.tsx` | Consent ledger; data export, retention, dual-approved erasure (bridge-held data only — see `KNOWN_ISSUES.md`) |
| — | `CustomerAccounts.tsx` | Organisations (accounts) |

---

## Knowledge

| File | Frontend | Description |
|---|---|---|
| `knowledge_author.py`, `knowledge_publish.py` | `Knowledge.tsx`, `RichEditor.tsx` | Draft → approve → publish → revoke; publishing writes to the core knowledge base and sends `article.published` |
| `knowledge_visibility.py` | `Knowledge.tsx` | Fail-closed audience classification (draft / internal / public) |
| `knowledge_manage.py` | `KbManage.tsx`, `KbTemplates.tsx`, `KbModeration.tsx`, `KbRecycleBin.tsx` | Categories, templates, moderation, recycle bin |
| `kb_insights.py`, `kb_gallery.py` | `KbInsights.tsx`, `KbDashboard.tsx`, `KbGallery.tsx` | Usage insights; gallery (sharing uses a test transport) |
| `knowledge_guided.py` | `GuidedFlows.tsx` | Guided self-service flows |

---

## Customer portal and website chat

| File | Frontend | Description |
|---|---|---|
| `portal.py` | `CustomerPortal.tsx` | Customer's own tickets and search; no private notes or staff metadata |
| `portal_create.py`, `portal_reply.py` | `NewPortalRequest.tsx`, `CustomerPortal.tsx` | New requests and public replies with scanned files and duplicate protection |
| `portal_account.py` | `PortalRegister.tsx`, `PortalRecovery.tsx` | Self-registration and recovery (confirmation email not finished — keep off) |
| `portal_csat.py`, `csat_email.py`, `surveys.py` | `SatisfactionReport.tsx` | Ratings in the portal and by email; NPS/CES survey records |
| `portal_notifications.py` | `CustomerPortal.tsx` | In-portal notification preferences |
| `community.py` | `PortalCommunity.tsx`, `StaffCommunity.tsx` | Q&A topics, replies, votes, accepted answers |
| `widget.py` | `SupportWidget.tsx`, `SelfServiceWidget.tsx`, `WidgetAdmin.tsx` | Widget settings, public knowledge search, per-origin CSP |
| `chat_socket.py` | `VisitorChat.tsx`, `LiveChatClient.ts`, `LiveChatPanel.tsx` | Website live chat over `/ws` on the local core |
| `live_chat.py`, `chat_extras.py`, `chat_ops.py`, `chat_followup.py` | `ChatOperatorConsole.tsx`, `ChatOpsAdmin.tsx`, `ChatCannedPicker.tsx`, `ChatConvertButton.tsx` | `/cx/chat`: chat sessions, files, transcripts, operator tools; ended chats filed as tickets, missed replies emailed |

---

## Reports, headquarters and notifications

| File | Frontend | Description |
|---|---|---|
| `reports_analytics.py` | `Reports.tsx`, `Dashboards.tsx`, `DeepDive.tsx`, `StaticReports.tsx`, `Pulse.tsx` | Aggregates, dashboards, ready-made reports with CSV |
| `reports_inbox.py` | `Reports.tsx`, `GroupReport.tsx`, `SatisfactionReport.tsx` | Inbox, team and satisfaction reports (local core) |
| `hq.py` | `HqDashboard.tsx`, `TeamFeeds.tsx`, `GlobalSearch.tsx`, `NotificationsCentre.tsx` | Headquarters, team feeds, global search, notification centre |
| `staff_notifications.py`, `notification_prefs.py` | `NotificationSettings.tsx`, `BrowserNotifier.tsx` | Bell notifications and per-agent choices (bell / email / browser) |
| `gamification.py` | — | Quality-based recognition (never raw volume) |

---

## Operations and quality

| File | Frontend | Description |
|---|---|---|
| `workspace.py`, `domain.py` (records) | `Operations.tsx`, `Detail.tsx` | Incidents, ordered approvals, forms, guides, shift coverage |
| `qa_calibration.py`, `coaching.py` | `Operations.tsx` | Quality reviews, calibration, coaching with acknowledgement |
| `custom_objects.py` | — | Custom object schemas and records |

---

## Setup and administration

| File | Frontend | Description |
|---|---|---|
| `setup_org.py`, `setup_people.py`, `setup_custom.py`, `setup_data.py`, `setup_dev.py`, `setup_privacy.py`, `setup_personal.py`, `setup_common.py` | `SetupOrg.tsx`, `SetupPeople.tsx`, `SetupCustom.tsx`, `SetupData.tsx`, `SetupDev.tsx`, `SetupPrivacy.tsx`, `SetupPersonal.tsx`, `SetupShared.tsx`, `SetupHome.tsx` | Setup pages (organisation, people, customisation, data, developer, privacy, personal) |
| `admin_governance.py`, `admin_security.py` | `SetupPrivacy.tsx` | Department feature flags, audit log, MFA enforcement points |
| `api_tokens.py` | `ApiTokens.tsx` | Personal API tokens and the public API `/cx/api/v1/…` (local core only) |
| `webhooks_out.py` | `WebhooksAdmin.tsx` | Outgoing webhooks, sent by the worker from `core_jobs` |
| `settings.py` (`frozen_modules`) | — | Modules can be switched off by name; core modules cannot |

---

## Integrations, AI and test-transport modules

| File | Description |
|---|---|
| `copilot.py`, `ai_provider.py` | Grounded copilot; providers `deterministic` (default) and `fake` (tests). No live AI provider |
| `ai_eval.py`, `ai_eval_programme.py` | Guardrail and evaluation lab |
| `zia.py` | AI assistant screens on the same deterministic provider |
| `campaigns.py` | Consent-gated campaigns with approval; delivery not built (owner decision D8) |
| `migrations.py` | Older export validation / reconciliation preview; live import refused (501). The real import is `core/zendesk.py` |
| `channel_adapter.py`, `channel_adapters.py`, `channel_registry.py`, `connections.py`, `webhooks.py` | Older generic channel-adapter registry and test transport; live adapters answer 501. The real messenger channels are `core/channels.py` |
| `ecosystem.py`, `extension_registry.py`, `integration_adapters.py` | Marketplace / connectors on test fakes (`Marketplace.tsx`) |
| `social.py`, `im_hub.py` | Social and IM hub on a test transport (`Social.tsx`, `IMHub.tsx`); nothing is posted |
| `scanner_updater.py` | FreshClam signature updater logic |
| `golive.py` | Go-live gate helpers (`scripts/golive_check.py`) |

---

## API conventions

All routes below are reached through the edge with the `/priyo` prefix (for example `/priyo/cx/desk/...`). Writes
need the session cookie, the exact Origin, `X-Priyo-Request: 1` and a JSON body.

| Path | Scope |
|---|---|
| `/cx/auth/…` | Sign-in, sign-out, reset, two-step |
| `/cx/status`, `/cx/me`, `/cx/groups`, `/cx/people` | Workspace session data |
| `/cx/desk/…` | Agent desk: tickets, customers, reports, setup (`/cx/desk/setup/*`), knowledge, stream |
| `/cx/core/…` | Local-core administration: helpdesk, channels, mail, imports |
| `/cx/portal/…` | Customer portal (customer session) |
| `/cx/chat/…`, `/ws` | Website chat (HTTP and WebSocket) |
| `/cx/channels/hooks/<key>` | Provider webhooks (signature checked) |
| `/cx/api/v1/…` | Public API with bearer tokens |
| `/help` | Public help centre |
| `/workspace/…`, `/workspace/widget.js` | Built workspace and the embeddable widget |
| `/health/live`, `/health/ready` | Probes (`ready` reports schema revision and core backend) |
| `/ops/…` | Operator endpoints (bearer `BRIDGE_OPERATOR_TOKEN`) |
