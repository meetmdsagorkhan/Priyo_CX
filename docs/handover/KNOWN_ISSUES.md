# Priyo CX — Known Issues & Technical Debt

As of 1 December 2026 (version 0.3.0). These are honest, documented gaps — not bugs hidden from the team.

---

## 🔴 Blockers (Must Resolve Before Go-Live)

### 1. No Live Channel Delivery
**Impact:** Agents can compose and queue outgoing emails, but no message is actually sent to any customer.
- Email is stored in Zammad and marked "queued" — it requires a real SMTP provider configured in Zammad
- WhatsApp, Telegram, Facebook, Instagram, SMS: adapter contract is defined (`channel_adapter.py`), returns 501. No live credentials or API integrations
- Live chat works in a development Zammad instance; not tested against a production installation with a real website widget

**What needs doing:** Configure Zammad native email channel with a real SMTP provider. For each social channel: register official API app, obtain credentials, implement the adapter, run the full acceptance matrix in `docs/CHANNEL_MATRIX.md`.

---

### 2. No Production Server or Domain
**Impact:** The app has never been deployed to a real server. Only runs on a development laptop.
- No hostname, SSL certificate, or server provisioned yet
- No real customer data or channel credentials
- Backup/restore, failover, and load capacity are untested in production conditions

**What needs doing:** Provision a Linux server, run `scripts/priyo init --domain support.your-company.com --email ops@your-company.com`, follow `docs/OPERATIONS.md`.

---

### 3. ClamAV Signature Updates Untested
**Impact:** File scanning works in tests, but `freshclam` signature downloads timed out during development. Production malware detection relies on up-to-date signatures.

**What needs doing:** Qualify ClamAV signature update/reload cycle in a production environment. Set up monitoring for update failures.

---

### 4. Browser Visual Acceptance Blocked
**Impact:** The UI was never fully reviewed in a live browser during the last development session. Visual finish, responsive behavior, and interaction states are unverified for the most recent additions.

**What needs doing:** Open `http://127.0.0.1:5173/priyo/workspace/#tickets`, manually review all five navigation sections, and conduct a visual acceptance pass on a phone-width viewport.

---

## 🟡 Significant Gaps (Required for Full Catalogue)

### 5. Privacy Erasure Returns 501
**File:** `privacy.py`  
Only CSAT comment redaction is implemented. Full customer erasure (native records, extension DB, backups, integrations) returns HTTP 501 and leaves the request pending.

**What's needed:** Native Zammad erasure API + extension DB cascading delete + backup reconciliation + audit trail.

---

### 6. Knowledge Native Publication Returns 501
**File:** `knowledge_author.py`  
Editorial approval is implemented locally (flag in extension DB). The final step — creating a published Zammad native knowledge article — returns 501.

**What's needed:** Implement the native Zammad knowledge article create/publish API call with proper authorization.

---

### 7. Migration Import Execution Returns 501
**File:** `migrations.py`  
Dry-run reconciliation (Zendesk/Crisp/CSV) works. Actual import execution (`dry_run: false`) returns 501.

**What's needed:** Implement the import job queue + native ticket/customer creation with idempotency.

---

### 8. SLA Enforcement Not Complete
**File:** `sla_routing.py`  
SLA policies can be stored and displayed. Automatic breach escalation and timer enforcement are not running.

**What's needed:** A periodic worker that checks SLA deadlines and triggers escalation actions.

---

### 9. Routing Logic Not Implemented
**File:** `sla_routing.py`, `RoutingRulesAdmin.tsx`  
Routing rules can be stored. Round-robin, skill-based, least-busy, and availability-aware assignment are not implemented.

**What's needed:** Assignment engine that runs on new ticket creation and unassigned ticket events.

---

### 10. AI Copilot Is a Keyword Stub
**File:** `copilot.py`  
Returns knowledge-article excerpts based on keyword matching. Not connected to any LLM. Human review is mandatory and enforced.

**What's needed:** Integrate with an approved AI provider (Gemini, etc.), implement retrieval-augmented generation with explicit source scoping, guardrails, and cost accounting.

---

### 11. Campaign Delivery Not Implemented
**File:** `campaigns.py`  
Campaigns can be created and dual-approved. Actual delivery (email send, channel dispatch) is not implemented.

**What's needed:** Consent-aware outbound delivery pipeline respecting suppression lists and frequency caps.

---

### 12. Channel Adapter Registration Returns 501
**File:** `channel_adapter.py`  
The external channel adapter contract (signed webhook ingress) is defined but adapter registration/enabling returns 501. No external channel is integrated.

---

### 13. Customer Self-Registration UI Incomplete
**File:** `CustomerPortal.tsx`  
The portal reuses native Zammad sign-in. Custom registration, email verification, and password reset UI are not built.

---

### 14. 0/568 Requirements Formally Accepted
**File:** `docs/REQUIREMENTS.json`  
All 568 requirement IDs exist in the register with status `unverified`. No requirement has been individually audited against evidence and formally accepted.

**What's needed:** Conduct the full acceptance audit — for each requirement, link it to: implementation file + test + observed result + evidence artifact.

---

## 🟢 Known Technical Decisions (Not Bugs, But Team Should Know)

### A. No Compare-and-Swap in Zammad Updates
Zammad's REST `PUT /api/v1/tickets/{id}` has no server-side compare-and-swap. The bridge timestamps a precheck before writing, but this does not eliminate a narrow read/write race. Concurrent edits by two agents on the same ticket can silently overwrite each other. This is a Zammad limitation, not a bridge bug. The team should not claim atomic conflict protection.

### B. Unknown Outcomes Never Auto-Retry
When a native write times out or returns an ambiguous response, the system marks it `unknown` and blocks replay. This is intentional to prevent duplicate sends. An operator must manually inspect and replay if appropriate. Do not add automatic retry logic for uncertain outcomes.

### C. NativeAction Bodies Not Stored
`NativeAction` stores only a request fingerprint, status, and article reference. Message bodies remain in Zammad. This is an intentional privacy/storage boundary — do not add body storage to the extension DB.

### D. Synthetic Preview Resets on Restart
The `scripts/preview_workspace.py` stub serves fixture data only. It does not persist changes between restarts. Use Docker integration tests for real persistence testing.

### E. Widget Concepts Are Unapproved
Three widget design concepts exist at `.impeccable/mocks/decision/widget-modern/concepts.html`. These are design studies only. None are promoted to production. Do not import them without user review and selection.

### F. Zammad AGPL Obligations
Zammad is licensed AGPL-3.0. The production Docker image must preserve AGPL and dependency notices **and** make the exact extension source available for download. The bridge Dockerfile already includes a source download endpoint. Do not remove it.

### G. Extension DB ≠ Zammad DB
The bridge Python code must never write directly to Zammad's PostgreSQL tables. All Zammad mutations must go through Zammad's official REST API using native user sessions.

---

## Open Quality Items

| Item | Severity | Notes |
|---|---|---|
| Collision detection (two agents on same ticket) | High | Not implemented |
| Advanced full-text search (Lucene) | Medium | Requires Elasticsearch properly configured in Zammad |
| Comprehensive pagination in all list endpoints | Medium | Some endpoints page, others don't |
| Live ticket-access revocation during active session | Medium | Recheck on API calls exists; WebSocket push not implemented |
| Accessibility (keyboard nav, ARIA, reduced motion) | Medium | Mandatory per DESIGN.md; not fully audited |
| Load / performance testing | High | Never done; required before go-live |
| Security penetration testing | High | Never done; required before go-live |
| Backup restore drill | High | Procedure documented in OPERATIONS.md; never tested end-to-end |
