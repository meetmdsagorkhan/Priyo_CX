# Priyo CX — Backend Module Reference

Every Python module in `services/bridge/priyo_bridge/` and its corresponding frontend component, organized by functional area.

---

## Core Infrastructure

| Module | File | Description |
|---|---|---|
| App factory | `api.py` | FastAPI app creation, security headers, CSRF, body limit middleware, webhook ingress, health checks (`/health/live`, `/health/ready`) |
| Database | `db.py` | SQLAlchemy models: `InboxEvent`, `Operation`, `NativeAction`, `SchemaRevision`, all extension tables |
| Settings | `settings.py` | Pydantic-settings config: DATABASE_URL, ZAMMAD_URL, ZAMMAD_TOKEN, WEBHOOK_SECRET, OPERATOR_TOKEN |
| Migration | `migrate.py` | Explicit schema migration. Current revision: **5**. Never runs automatically. |
| Native client | `native.py` | Authenticated Zammad API calls using per-user cookie sessions. Handles CSRF, session scope, ticket mutations |
| Worker | `worker.py` | Leased retry worker: picks up durable `Operation` records, retries with backoff, marks dead jobs |
| Events | `events.py` | Normalize incoming signed Zammad webhook events into canonical `InboxEvent` snapshots |
| Domain | `domain.py` | Shared domain helpers, ticket/group ownership resolution |
| Body limit | `body_limit.py` | ASGI middleware: rejects oversized request bodies before parsing |

---

## Ticket & Inbox

| Module | File | Frontend | Description |
|---|---|---|---|
| Inbox | `inbox.py` | `TicketDesk.tsx` | Native scoped ticket search, detail, conversation history (safe HTML→text), customer search, native status/priority/group/owner mutations, permission-scoped knowledge readers |
| Attachments | `attachments.py` | `AttachmentPicker.tsx`, `AttachmentDownload.tsx` | Scan-gated file uploads/downloads. ClamAV integration. Signed download URLs. Rejects unconfirmed/stale scanner signatures |
| Saved replies | `saved_replies.py` | `SavedReplies.tsx` | Native Text module search with department filtering, placeholder substitution, composer insertion |
| Knowledge insert | `knowledge_insert.py` | `Editor.tsx` | Knowledge article search + insertion into composer. Public-only in email mode. Private articles lock draft to private |
| Bulk actions | `bulk_actions.py` | `TicketDesk.tsx` | Batch ticket status/priority/assignment updates |
| Reminders | `reminders.py` | `TicketReminders.tsx` | Per-ticket follow-up reminders with in-product notification projection. Live native access check on read |
| Email delivery | `delivery.py` | `EmailDelivery.tsx` | Native outgoing email attempt metadata (attempt count, timestamp, status). Read-only display; no Priyo resend |
| Macros | `macros.py` | `QuickMacros.tsx`, `MacrosAdmin.tsx` | Atomic ticket metadata + private note in one native write. Actor-bound receipt. Exactly-one replay |
| SLA / routing | `sla_routing.py` | `SlaPoliciesAdmin.tsx`, `RoutingRulesAdmin.tsx` | SLA policy storage. Routing rules admin. Partial — enforcement and round-robin not yet complete |
| Case links | `case_links.py` | `CaseLinks.tsx` | In-app links between tickets and operations cases with group/ticket context prefill |

---

## Customer Management

| Module | File | Frontend | Description |
|---|---|---|---|
| Customers | `customers.py` | `Customers.tsx`, `NewCustomer.tsx`, `PersonPicker.tsx` | Customer directory, search, intake, creation receipts (actor-private, no replay), duplicate detection |
| New ticket | — | `NewTicket.tsx` | New ticket creation: existing customer, priority, group, private-note first entry, outgoing email first entry, incoming phone record |

---

## Knowledge Base

| Module | File | Frontend | Description |
|---|---|---|---|
| Knowledge visibility | `knowledge_visibility.py` | `Knowledge.tsx` | Permission-scoped article readers. Checks native publication state before each read |
| Knowledge author | `knowledge_author.py` | `Knowledge.tsx` (Drafts/Publish tabs) | Draft create/edit, editorial approval (supervisor-only), department selection from actual writable groups. `/publish` returns 501 — full native write still open |

---

## Customer Self-Service Portal

| Module | File | Frontend | Description |
|---|---|---|---|
| Portal | `portal.py` | `CustomerPortal.tsx` | Customer-session API. Personal ticket history, search. Excludes private articles and staff metadata |
| Portal create | `portal_create.py` | `NewPortalRequest.tsx` | Customer new request creation. Bounded scanned files. Namespaced duplicate receipts |
| Portal reply | `portal_reply.py` | `CustomerPortal.tsx` | Customer public reply to own tickets. Scanned attachments. Duplicate protection |
| Portal CSAT | `portal_csat.py` | `CustomerPortal.tsx` | CSAT survey response collection after ticket resolution |
| Portal notifications | `portal_notifications.py` | `CustomerPortal.tsx` | Customer notification preferences store. Does not establish email/digest delivery |
| Portal community | `community.py` | `PortalCommunity.tsx`, `StaffCommunity.tsx` | Authenticated Q&A topics, replies, votes, accepted solutions. Community escalation reuses native creation receipts |

---

## Live Chat

| Module | File | Frontend | Description |
|---|---|---|---|
| Live chat | (native WebSocket) | `LiveChatPanel.tsx`, `LiveChatClient.ts` | Native WebSocket live chat inside the unified TicketDesk (Live chat channel filter). Agent availability, accept-next, Bengali two-way messaging, acknowledgement, history, reconnect, close. Qualified in disposable Zammad |

---

## Operations & Workflow Extensions

| Module | File | Frontend | Description |
|---|---|---|---|
| Operations | (workspace.py) | `Operations.tsx` | Six workflow areas: incidents, ordered approvals, conditional forms + schema snapshots, guided sessions (acyclic), weighted quality reviews (QA), timezone-safe shift coverage |
| Time tracking | `time_tracking.py` | `TimeEntries.tsx` | Ticket time entries, effort reports |
| Coaching | `coaching.py` | `Operations.tsx` | Coaching sessions with agent acknowledgement |
| Capacity | `capacity.py` | `Operations.tsx` | Agent capacity, leave, workload checks |
| Custom objects | `custom_objects.py` | — | Custom object definitions, records, lifecycle |
| Gamification | `gamification.py` | — | Scoring/recognition framework. Immutable award sources |

---

## Routing & Automation

| Module | File | Frontend | Description |
|---|---|---|---|
| SLA / Routing | `sla_routing.py` | `SlaPoliciesAdmin.tsx`, `RoutingRulesAdmin.tsx` | Foundation only. Round-robin, skill-based assignment not implemented |
| Workspace | `workspace.py` | — | Extension workspace config |

---

## Campaigns, Migrations & Integration

| Module | File | Description |
|---|---|---|
| Campaigns | `campaigns.py` | Consent-gated campaigns with dual-supervisor approval. Delivery not implemented |
| Consent | `consent.py` | Customer consent preferences ledger. Suppression. Does not drive delivery |
| Migrations | `migrations.py` | Zendesk/Crisp/CSV dry-run reconciliation. `dry_run: false` returns 501 (import execution not implemented) |
| Channel adapter | `channel_adapter.py` | Signed external channel webhook ingress contract. Registration/enable returns 501. No live adapter |

---

## AI & Evaluation

| Module | File | Description |
|---|---|---|
| Copilot | `copilot.py` | `/cx/desk/tickets/{id}/copilot-suggest` — knowledge-matching excerpt. Human review required. Not an LLM integration |
| AI eval | `ai_eval.py` | Three fixed guardrail checks. Not a production evaluation programme |

---

## Admin & Governance

| Module | File | Frontend | Description |
|---|---|---|---|
| Admin governance | `admin_governance.py` | — | Department-level feature flags. Read-only audit log |
| Staff notifications | `staff_notifications.py` | — | In-product staff notification aggregation. No external push/email delivery |
| Privacy | `privacy.py` | — | Customer data export (readable departments), audited dual-approved erasure. Erasure execution returns 501 — full native/backup erasure not implemented |

---

## Reports

| Module | File | Frontend | Description |
|---|---|---|---|
| Inbox / Reports | `inbox.py` | `Reports.tsx` | Basic counts: open, unassigned, high-priority, closed. Structured SQL selector. Native Lucene advanced search still required for full-text |

---

## Support Widget

| Module | File | Frontend | Description |
|---|---|---|---|
| Widget | `widget.py` | `SupportWidget.tsx` | Embeddable support widget settings, public knowledge search, CSP per-origin |

---

## Frontend Component Map

```
apps/workspace/src/
├── App.tsx                   ← Router, auth guard, top-level layout
├── InboxNavigation.tsx        ← Shared left-rail: Inbox folders + Channels
├── TicketDesk.tsx             ← Central ticket conversation + composer
├── Detail.tsx                 ← Ticket inspector panel (right)
├── Editor.tsx                 ← Rich composer (private note / email / web)
├── NewTicket.tsx              ← New ticket creation form
├── LiveChatPanel.tsx          ← Live chat panel inside TicketDesk
├── LiveChatClient.ts          ← Native WebSocket client
├── Customers.tsx              ← Customer directory
├── NewCustomer.tsx            ← Customer intake form
├── PersonPicker.tsx           ← Agent/customer selector component
├── Knowledge.tsx              ← Knowledge base (search + authoring)
├── Operations.tsx             ← Six ops workflow areas
├── Reports.tsx                ← Ticket count reports
├── AttachmentPicker.tsx       ← File upload with scan gate
├── AttachmentDownload.tsx     ← Signed file download
├── SavedReplies.tsx           ← Saved reply browser/inserter
├── QuickMacros.tsx            ← Macro runner in desk
├── MacrosAdmin.tsx            ← Macro management admin
├── SlaPoliciesAdmin.tsx       ← SLA policy admin (partial)
├── RoutingRulesAdmin.tsx      ← Routing rules admin (partial)
├── EmailDelivery.tsx          ← Email attempt status display
├── CaseLinks.tsx              ← Ticket ↔ operations case links
├── TicketReminders.tsx        ← Follow-up reminder UI
├── TimeEntries.tsx            ← Time tracking entry UI
├── ChannelIcon.tsx            ← Channel brand icon component
├── CustomerPortal.tsx         ← Customer self-service portal
├── NewPortalRequest.tsx       ← Customer new request form
├── PortalCommunity.tsx        ← Customer Q&A forum
├── StaffCommunity.tsx         ← Staff internal Q&A
├── SupportWidget.tsx          ← Embeddable widget admin
└── design-system.css          ← Shared tokens and control classes (DO NOT break)
```

---

## API Endpoint Conventions

All extension API endpoints are under `/cx/` prefix. They require the caller to have a valid Zammad session (cookie-authenticated). The bridge verifies native session identity and case/group permissions on every request.

| Prefix | Scope |
|---|---|
| `GET /cx/desk/tickets/…` | Ticket read (scoped to agent's groups) |
| `POST /cx/desk/tickets/…` | Ticket mutations (native CSRF protected) |
| `GET /cx/desk/customers/…` | Customer data |
| `GET /cx/knowledge/…` | Knowledge articles (permission-scoped) |
| `GET/POST /cx/portal/…` | Customer portal (customer session gate) |
| `GET/POST /cx/operations/…` | Extension workflow areas |
| `POST /webhooks/zammad` | Signed incoming webhook (HMAC verified) |
| `GET /health/live` | Liveness probe |
| `GET /health/ready` | Readiness probe (checks schema revision) |
| `GET /workspace/widget.js` | Public widget embed script |
| `GET /workspace/widget.html` | Public widget page |
