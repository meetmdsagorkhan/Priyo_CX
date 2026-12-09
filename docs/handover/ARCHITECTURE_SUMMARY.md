# Priyo CX — Architecture Summary for Software Team

> This is a condensed architecture reference for the incoming team. The full architecture detail is in [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md).

---

## System Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    Public Internet                           │
│                                                             │
│   Agents / Managers           Customers                     │
│         │                         │                         │
└─────────┼─────────────────────────┼─────────────────────────┘
          │                         │
          ▼                         ▼
┌──────────────────────────────────────────────────────────────┐
│                  Caddy HTTPS Edge (:443)                      │
│        TLS termination, reverse proxy, WebSocket forward     │
└───────────────────┬──────────────────────┬───────────────────┘
                    │                      │
          ┌─────────▼──────┐    ┌──────────▼──────────┐
          │  Zammad 7.3.0  │    │  Priyo CX Bridge    │
          │  (Rails + WS)  │    │  (FastAPI/Python)   │
          │                │    │                     │
          │  Owns:         │    │  Extends:           │
          │  • Tickets     │    │  • Operations       │
          │  • Customers   │    │  • Portal           │
          │  • Identity    │    │  • Campaigns        │
          │  • Knowledge   │    │  • AI copilot       │
          │  • Channels    │    │  • Privacy          │
          │  • Articles    │    │  • Analytics        │
          └────────┬───────┘    └──────────┬──────────┘
                   │                       │
          ┌────────▼───────┐    ┌──────────▼──────────┐
          │ Zammad Postgres │    │ Extension Postgres   │
          │ Elasticsearch  │    │ (schema revision 5)  │
          │ Redis/Memcache  │    └─────────────────────┘
          └────────────────┘
                   │
          Signed webhook ──────▶ Bridge (durable event log)
```

---

## The Golden Rule

**Zammad is the single source of truth for:**
- Tickets and their full history (articles, notes)
- Customers and identities
- Agents, roles, groups, permissions
- Native channels (email, live chat, etc.)
- Knowledge articles

**The bridge extension DB owns only:**
- Additional workflow records (incidents, approvals, QA, shifts, etc.)
- Request receipts and idempotency keys (not message bodies)
- Campaign/consent ledger
- Portal notifications
- Feature flags and audit log entries

**The bridge must never:**
- Write directly to Zammad's database tables
- Store message bodies in extension DB
- Use a shared service token in a browser request
- Silently retry an ambiguous outbound send

---

## Request Flow — Agent Composing a Reply

```
1. Agent types reply in React composer (TicketDesk.tsx)
2. Browser sends POST to /cx/desk/tickets/{id}/reply
   with: session cookie (Zammad native), custom CSRF header
3. Bridge (inbox.py) verifies:
   - Zammad session is valid and belongs to this user
   - User has access to this ticket's group
4. Bridge writes NativeAction receipt (request fingerprint)
5. Bridge calls Zammad REST API with user's session cookie
6. Zammad creates the article
7. Bridge updates NativeAction to confirmed/failed/unknown
8. Bridge returns result to browser
9. If result is unknown → browser shows "uncertain" state
   → NO auto-retry (operator must manually replay)
```

---

## Security Boundaries

| Boundary | Rule |
|---|---|
| Browser ↔ Bridge | Native Zammad session cookie + exact-origin CSRF header |
| Bridge ↔ Zammad | Per-user session cookie (not a shared service token) |
| Webhook ingress | HMAC-SHA256 signature verified before parsing |
| Extension DB | Separate non-superuser role; no Zammad tables touched |
| File downloads | Signed, scanner-cleared, ownership-checked on each request |
| Operator endpoints | Bearer token (machine only, never in browser bundle) |
| Widget embeds | Per-origin CSP, cross-origin resource policy |

---

## Data Flow — Incoming Zammad Event (Webhook)

```
Zammad ──signed POST──▶ /webhooks/zammad (bridge)
                               │
                    Verify HMAC-SHA256 signature
                               │
                    Parse: ticket_id, timestamp,
                           state_id, owner_id, group_id
                    (NO bodies, emails, article text)
                               │
                    Write InboxEvent (deduped by key)
                               │
                    HTTP 202 to Zammad
                               │
                    Worker picks up event
                    (leased, retries on failure)
```

---

## Extension Database Schema (Revision 5)

| Table group | Purpose |
|---|---|
| `inbox_events` | Deduplicated Zammad webhook snapshots |
| `operations` | Durable worker operation records |
| `native_actions` | Request receipts (fingerprint + status, not bodies) |
| `schema_revisions` | Migration version tracking |
| Operations tables | Incidents, approvals, forms, guides, QA, shifts, coaching, capacity |
| Portal tables | Customer read cursors, notification prefs, CSAT responses |
| Engagement tables | Consent ledger, campaign versions, community posts |
| Governance tables | Feature flags, audit log entries, reminders |
| AI tables | Eval runs, guardrail results |

**Migration:** Always explicit. Never automatic. Run `python -m priyo_bridge.migrate`.

---

## Frontend Architecture

```
App.tsx
├── InboxNavigation.tsx      (shared left rail)
│   ├── Inbox folders        (All, Unassigned, Mine, etc.)
│   └── Channels             (Email, WhatsApp, Live Chat, etc.)
│
├── TicketDesk.tsx           (central pane — conversation)
│   ├── Detail.tsx           (right inspector panel)
│   ├── Editor.tsx           (composer: private/email/web)
│   ├── AttachmentPicker.tsx
│   ├── SavedReplies.tsx
│   ├── QuickMacros.tsx
│   └── TicketReminders.tsx
│
├── LiveChatPanel.tsx        (live chat panel inside TicketDesk)
├── Customers.tsx            (customer directory)
├── Knowledge.tsx            (KB search + authoring)
├── Operations.tsx           (6 workflow areas)
├── Reports.tsx              (ticket counts)
└── CustomerPortal.tsx       (customer self-service)
    ├── NewPortalRequest.tsx
    └── PortalCommunity.tsx
```

**Design system:** All styling goes through `design-system.css` CSS variables. Never hardcode colors or spacing. Run `node scripts/design-tokens.mjs --write` after any `DESIGN.md` token change.

---

## Deployment Stack

```
docker compose -f deploy/upstream/docker-compose.yml \
               -f deploy/compose.priyo.yml up

Services:
  zammad-web          Rails app (port 3000 internal)
  zammad-websocket    Action Cable WS (port 6042 internal)
  zammad-worker       Background jobs
  zammad-scheduler    Periodic tasks
  zammad-elasticsearch
  zammad-postgresql   Zammad's DB
  zammad-redis
  zammad-memcached
  priyo-bridge        Python FastAPI (port 8080 internal)
  priyo-migrate       One-shot migration job
  priyo-worker        Extension background worker
  caddy               HTTPS edge (ports 80/443 exposed)
```

**Never edit `deploy/upstream/`** — it is checksum-tracked. Only edit `deploy/compose.priyo.yml`.

---

## Upgrade Path

1. Check `deploy/upstream/PROVENANCE.json` for pinned Zammad version
2. Test the new Zammad version in an isolated staging instance
3. Run the full native test suite: `scripts/test_native.py --with-chat`
4. If all pass, update the pinned version in `deploy/upstream/`
5. Run backup + restore drill before upgrading production
6. Never upgrade production without a tested rollback plan
