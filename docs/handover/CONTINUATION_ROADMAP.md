# Priyo CX — Continuation Roadmap

**Starting point:** Version 0.3.0, Schema revision 5, 1 December 2026.

The full delivery plan is in [`docs/DELIVERY_PLAN.md`](../DELIVERY_PLAN.md) (Packages A–G). This roadmap translates it into an actionable team backlog, ordered by dependency and business impact.

---

## Phase 1 — Foundation & Visual Sign-Off (Do First)

> These are prerequisites. Nothing further should be released until these are done.

### 1.1 — Browser Visual Acceptance Pass
**Who:** Frontend developer  
**Effort:** 1–2 days  
**What:**
- Restore synthetic preview at `http://127.0.0.1:5173/priyo/workspace/#tickets`
- Review all five navigation sections: Tickets, Customers, Knowledge, Operations, Reports
- Review portal at `#portal`
- Test on a 390 px phone viewport
- Fix any layout/overflow issues found
- Record screenshot evidence in `.impeccable/review/`

**Done when:** Every screen passes visual review with no broken layouts, all states (loading/empty/error/disabled) render correctly, and evidence is recorded.

---

### 1.2 — Requirement-Level Acceptance Audit (Ongoing)
**Who:** Tech lead + PM  
**Effort:** Ongoing  
**What:**
- For each of the 568 IDs in `docs/REQUIREMENTS.json`, record: implementation file, test, observed result, evidence
- Use statuses: `unverified` → `planned` → `implemented` → `accepted` or `blocked`
- Compound requirements need all clauses satisfied

**Done when:** Every ID has a non-`unverified` status with linked evidence.

---

## Phase 2 — Email & Core Channel Delivery

> Agents need to actually send messages to customers.

### 2.1 — Zammad Email Channel Configuration
**Effort:** 2–4 days  
**What:**
- Configure a production SMTP/IMAP account in Zammad admin
- Test: inbound email creates ticket, outbound reply delivers to real recipient
- Qualify: attachment bytes, duplicate receipt, bounced mail handling
- Record evidence per `docs/CHANNEL_MATRIX.md` acceptance template

**Files touched:** Zammad admin (UI config, no code changes needed in the bridge for native email)

---

### 2.2 — WhatsApp Channel
**Effort:** 1–2 weeks  
**What:**
- Apply for WhatsApp Business API access (Meta for Developers)
- Configure in Zammad native WhatsApp channel (Zammad 7 supports it natively)
- Test: inbound message → ticket, outbound reply → WhatsApp delivery
- Qualify: media types, template messages, delivery receipts, rate limits

**Reference:** `docs/CHANNEL_MATRIX.md` → WhatsApp section

---

### 2.3 — Telegram Channel
**Effort:** 1 week  
**What:**
- Create Telegram Bot via BotFather
- Configure in Zammad native Telegram channel
- Test two-way messaging

---

### 2.4 — Facebook / Instagram Channels
**Effort:** 1–2 weeks  
**What:**
- Facebook App with page messaging permissions
- Configure Zammad Facebook feed and Messenger channels
- Test inbound/outbound, media, permissions

---

## Phase 3 — Production Deployment

### 3.1 — Server Provisioning
**Effort:** 2–3 days  
**What:**
- Provision Linux server (Ubuntu 22.04+ recommended, minimum 8 GB RAM for Zammad + bridge)
- Install Docker Engine 24+ and Docker Compose 2.24.4+
- Run:
  ```bash
  scripts/priyo init --domain support.your-company.com --email ops@your-company.com
  scripts/priyo validate
  scripts/priyo preflight
  scripts/priyo up
  ```
- Complete Zammad first-run wizard
- Run bootstrap script:
  ```bash
  python3 scripts/bootstrap_zammad.py --url https://support.your-company.com --organization 'Priyo'
  ```

**Reference:** `docs/OPERATIONS.md`

---

### 3.2 — Backup & Restore Drill
**Effort:** 1 day  
**What:**
- Run `scripts/backup.py` and verify output
- Restore to an isolated test instance (not production volumes)
- Measure and record recovery time
- Run `scripts/verify_backup.py`

**Done when:** Signed acceptance record exists with recovery time measured.

---

### 3.3 — ClamAV Qualification
**Effort:** 1 day  
**What:**
- Verify `freshclam` runs and downloads signatures successfully on the production server
- Test: upload EICAR test file → scan rejects it
- Set up monitoring/alerting for signature update failures

---

## Phase 4 — Advanced Ticket Features

### 4.1 — Merge / Split / Link Tickets
**Effort:** 3–5 days  
**Files:** `inbox.py`, `TicketDesk.tsx`  
**What:**
- Implement native Zammad merge API call
- Add merge/split/link UI in `TicketDesk.tsx`
- Handle receipt/unknown outcome recovery

---

### 4.2 — Collision Detection
**Effort:** 2–3 days  
**What:**
- Detect when two agents have the same ticket open simultaneously
- Show a non-blocking warning in the conversation pane
- Options: Zammad native presence API or extension presence via WebSocket

---

### 4.3 — Full SLA Timer UI + Escalation
**Effort:** 1 week  
**Files:** `sla_routing.py`, `SlaPoliciesAdmin.tsx`, worker  
**What:**
- SLA timer display on each ticket (first response, resolution countdown)
- Worker that checks deadlines and creates escalation events
- Breach warning in the UI

---

## Phase 5 — Routing & Automation

### 5.1 — Round-Robin Assignment
**Effort:** 3–5 days  
**Files:** `sla_routing.py`, worker  
**What:**
- Worker checks new/unassigned tickets
- Assigns to next available agent in group using round-robin
- Respects availability status

---

### 5.2 — Skill-Based Routing
**Effort:** 1 week  
**What:**
- Agent skill tags (language, product area)
- Ticket routing rules match skills
- Fallback to round-robin when no skill match

---

### 5.3 — Visual Workflow Builder
**Effort:** 2–4 weeks  
**What:**
- Drag-and-drop rule builder UI
- Event triggers: ticket created, replied, assigned, status changed
- Actions: assign, tag, escalate, notify, call webhook
- Test/simulation mode

---

## Phase 6 — Knowledge, Portal & Self-Service

### 6.1 — Native Knowledge Publication
**Effort:** 3–5 days  
**Files:** `knowledge_author.py`, `Knowledge.tsx`  
**What:**
- Implement native Zammad knowledge article create/publish API call
- Remove the 501 response from `/publish`
- Test: article appears in native Zammad knowledge base after publication

---

### 6.2 — WYSIWYG Knowledge Editor
**Effort:** 1 week  
**What:**
- Rich text editor in `Knowledge.tsx` (TipTap or Quill recommended)
- Support images, tables, code blocks
- Preserve approved design system styling

---

### 6.3 — Customer Registration & Sign-In UI
**Effort:** 1 week  
**Files:** `CustomerPortal.tsx`  
**What:**
- Custom registration form (creates Zammad customer account)
- Email verification flow
- Password reset flow
- Onboarding welcome

---

### 6.4 — Portal Knowledge Browse
**Effort:** 3–5 days  
**What:**
- Browse/search published public articles from portal
- Category/topic navigation
- Article view with read confirmation

---

## Phase 7 — AI Features

### 7.1 — Real LLM Copilot Integration
**Effort:** 2–3 weeks  
**Files:** `copilot.py`, `TicketDesk.tsx`  
**What:**
- Replace keyword stub with actual LLM API (Gemini recommended)
- Retrieval-augmented: only retrieve from approved knowledge sources scoped to agent's groups
- Human review remains mandatory — no auto-send
- Cost accounting, prompt versioning, guardrail tests

---

### 7.2 — AI Auto-Classification
**Effort:** 1–2 weeks  
**What:**
- Classify incoming tickets by type/category
- Suggest tags and priority
- Human confirmation before applying
- Evaluation lab (`ai_eval.py`) extended with real test corpus

---

## Phase 8 — Reporting & Analytics

### 8.1 — SLA Breach Reports
**Effort:** 3–5 days  
**Files:** `Reports.tsx`, `inbox.py`

### 8.2 — Agent Performance Dashboard
**Effort:** 1 week  
**What:** First-response time, resolution time, CSAT scores, ticket volume per agent

### 8.3 — Advanced Analytics
**Effort:** 2–4 weeks  
**What:** Channel breakdown, trend charts, export to CSV/Excel, scheduled reports

---

## Phase 9 — Privacy & Compliance Completion

### 9.1 — Full Customer Erasure
**Effort:** 1–2 weeks  
**Files:** `privacy.py`  
**What:**
- Remove 501 response
- Native Zammad customer erasure API + extension DB cascading delete
- Backup reconciliation workflow
- Audit trail with dual approval

---

## Phase 10 — Production Hardening

| Task | Effort |
|---|---|
| Load / performance testing | 1 week |
| Security penetration testing | 1–2 weeks |
| Accessibility audit (WCAG 2.1 AA) | 1 week |
| Logging & observability (structured logs, metrics, alerts) | 1 week |
| Upgrade rehearsal (Zammad minor version) | 2 days |
| Disaster recovery drill | 1 day |
| Go-live checklist review | 1 day |

---

## Delivery Package Summary (from `docs/DELIVERY_PLAN.md`)

| Package | Description | Status |
|---|---|---|
| A. Foundation | Deployment, identity, core case lifecycle, knowledge, backups | ~70% |
| B. All-channel continuity | Every listed channel, media pipeline | ~15% |
| C. Advanced case operations | Forms, incidents, approvals, custom objects | ~40% |
| D. AI and quality | Copilot, QA, coaching, vision | ~15% |
| E. Engagement & workforce | Campaigns, surveys, shifts, recognition | ~20% |
| F. Extension platform & migration | Embedded apps, import, full reporting | ~15% |
| G. Production qualification | Capacity, security, privacy, go-live | ~5% |

---

## Team Allocation Suggestion

| Role | Focus |
|---|---|
| Backend developer (1–2) | Channel adapters, SLA engine, routing, AI integration, erasure |
| Frontend developer (1) | Visual acceptance, portal UI, workflow builder, analytics |
| DevOps / infra (1) | Production server, Docker, monitoring, backup drills |
| QA engineer (1) | Requirement acceptance audit, channel acceptance matrix, security |
| Product / tech lead (1) | Requirement prioritization, Zammad admin config, go-live planning |
