# Implementation status — 27 November 2026

Priyo CX is being built for Priyo's own internal support operation. This is not a completed catalogue or a production acceptance certificate. The 568 original requirements remain preserved in REQUIREMENTS.json; its generated entries deliberately remain unverified until individual acceptance is recorded.


## 28 November — composer knowledge insertion

Added case-scoped native knowledge search/preview/insertion beside saved replies in the approved composer. Email mode exposes only currently published public articles; internal/draft/future-public content remains private-note-only, archived content is excluded. Native access and publication are checked again before insertion. Plain text preserves the current draft/selection. Inserting internal content marks the draft private, disables public mode and survives reload; explicitly clearing the draft or a confirmed send removes that conservative marker. This is a composer safeguard, not a general DLP implementation.

Validation: **113 local passed/6 skipped; 102 pinned PostgreSQL passed; 15 frontend tests passed; production build passed**. Disposable Zammad passed the new public/internal insertion assertions plus prior session/customer/ticket/attachment/saved-reply/knowledge checks; fixture scanner only; exact project cleanup confirmed. Browser verified private insertion, reload lock, explicit clear, public-only library, public insertion without sending and phone containment. Scoped review found public preview labels using private amber; fixed with separate info/public and amber/private treatment and fresh captures. Final image **c84b31021855** passed packaged smoke. Full knowledge authoring/multilingual qualification, live-provider delivery, scanner updater and full catalogue acceptance remain open.


## Approved design system and complete scope register

The user approved the reference-led evergreen inbox on 27 November. The app now uses one full-height product rail, queue-local search/tabs, a central conversation with public/private treatments and a customer inspector. Shared tokens/control styling and DESIGN.md govern subsequent screens; responsive behavior and packaged verification are recorded in VERIFICATION.md. This visual increment does not implement every action drawn in the static concept.

FEATURE_SCOPE.md lists all 568 original requirements in 34 modules. ZOHO_PARITY.json adds 44 source-linked functional families with candidate catalogue mapping and explicit acceptance gates, all target-unverified. It is an initial reconciliation layer, not a completed vendor-row equivalence audit or production certificate.

## Live chat and scanner follow-up — 27 November 2026

Tickets now includes a native WebSocket live-chat view with explicit availability, accept-next, active history, public text replies, acknowledgement/unknown states, no replay, close confirmation and phone layouts. Synthetic browser interactions and frontend tests pass. Actual disposable native agent/visitor exchange passed cookie authentication, queue/acceptance, Bengali messages both ways, acknowledgement/history, visitor reconnect and close/offline after recovering from a power cut; this channel is not production accepted. See LIVE_CHAT.md.

Actual pinned ClamAV checks and a disposable native private-attachment round trip with the real daemon passed. An opt-in private scanner profile passed actual startup/clean/EICAR/unprivileged-process checks. Every workspace file request now rejects unconfirmed or stale loaded signatures before sending bytes. FreshClam downloads timed out on this connection; update/reload qualification and monitoring, retention/quarantine, provider-ingress scanning and full-channel acceptance remain open.

## Customer intake — implemented, UI qualification unfinished

Schema revision 4 adds actor-private customer creation receipts. Native ordinary-agent creation with customer-only roles, duplicates and receipt privacy passed; synthetic directory creation passed. Synthetic inline new-ticket usage, interrupted customer/ticket response recovery after reload, record uniqueness and attachment bytes passed on 28 November. Comprehensive visual finish review and real deployment qualification remain open. The user has requested a modern redesign of the current interface; current contact UI is provisional. Highest-tier Zoho Desk software feature parity is now an additional benchmark alongside all original requirements. See MODERN_WORKSPACE_RESEARCH.md.

## Saved replies — 28 November

Native Text modules can be searched from the approved ticket composer with department filtering, plain-text preview and insertion at the current selection. Common customer/case scalar placeholders are supported; other placeholders block insertion and require the native composer. Ordinary-agent list/read permissions are used; bounded forward name/keyword search has explicit continuation through native pages. Native deactivation and access/content changes are checked again before inserting. Insertion never sends or changes private/public mode. Delayed refresh, draft edits, concurrent send and uncertain-send locks passed synthetic browser drills; ordinary-agent rendering/revocation passed real disposable Zammad. Shared/personal authoring, rich text, all native variables, analytics and translation are still unfinished. This is partial CX-01-010 / CX-04-004 implementation, not acceptance of either whole requirement.

## Working extension workflows

The React/TypeScript workspace at `/priyo/workspace/` is now ticket-first, with Tickets, Customers, Knowledge, Operations and Reports in one shell. It adds six supporting workflow areas over Zammad's authoritative support records. Production uses the existing Zammad browser session and checks native roles, support-group rights and linked-ticket access on each request. There is no shared privileged token in the browser.

| Area | Implemented behavior | Remaining qualification / scope |
| --- | --- | --- |
| Incidents | Validated lifecycle, severity, coordinator, case linking, version conflict detection and activity history | Public status communications, automatic case correlation and catalogue-specific operational policies |
| Approvals | Ordered supervisor chain, author cannot approve their own request, designated approver checks, approve/reject and audit | Enforcing approval outcomes on native ticket transitions, delegation, expiry and escalation |
| Forms | Typed question builder, conditional visibility, server validation, published forms and immutable response schema snapshots | Customer-facing embedding, attachments, native ticket-create integration and the complete catalogue's form rules |
| Guides | Validated acyclic decision graphs, published versions, resumable case sessions and immutable session snapshots | Automatic native assignment on escalation, content authoring governance and full catalogue acceptance |
| Quality reviews | Weighted score calculation, draft/publish, published records frozen and agents limited to their own published reviews | Calibration, sampling policies, coaching follow-up and reporting |
| Coverage | Timezone-aware shifts, active-agent selection, overlap prevention and PostgreSQL serialized writes | Rosters, leave, native availability/routing enforcement and complete workforce management |

All six provide persisted records, scoped queues, search/filter/pagination, role-aware actions and activity history. These are substantive workflows, not completion of six entire catalogue modules. Native Zammad capabilities also require verification against the original acceptance requirements.

## Agent desk and native records

| Area | Implemented behavior | Remaining scope |
| --- | --- | --- |
| Tickets | Permission-scoped native queues, recent-update sorting, search, split/table reading, conversation text and native-authorized, scan-gated attachment downloads, status/priority/department/owner changes (explicit owners checked against native full-department eligibility), high-priority and unassigned views matching report definitions | Full native field/transition coverage, collision warnings, robust optimistic locking, bulk operations, complete live channel parity |
| Ticket creation | Existing-customer lookup, provisional inline customer creation, writable department selection, priority, private first note or outgoing email with scan-gated attachments, or recorded incoming call; native ticket creation; durable UUID reservation and atomic dispatch; duplicate replay returns existing case; interrupted creation is not automatically retried; private result lookup | Comprehensive customer-intake visual qualification, live first-email delivery/media acceptance and catalogue-specific creation policies |
| Composer | Distinct private-note/configured-email modes, per-user/case drafts and visibility saved in the tab, native CSRF, bounded scan-gated uploads on existing tickets, duplicate-submit prevention, explicit unknown outcome, private saved-result lookup, 60-second response/body deadline with no automatic retry | Production scanner updates/retention, full channel/media dispatch, real provider delivery/read reconciliation (native email attempt status is exposed), browser interruption qualification across real network failures |
| Customers | Native customer directory search and in-app support history | Customer/profile editing, full organization timeline and import reconciliation |
| Knowledge | Scoped native article assets/body reading, multilingual category association, safe text rendering, search and copying; real editor/reader/draft/revocation qualification | Authoring/publishing governance, real multilingual native qualification, attachments and related-article features |
| Reports | Current native open/unassigned/high-priority/closed counts with matching view links; overlapping/sequential read limitations disclosed | Historical trends, SLA/productivity/resolution metrics, exports and full catalogue analytics |
| Responsive navigation | Phone queue/conversation replacement, customer and ticket-view focus traps, Escape/return focus, persistent draft checks and readable metadata colors | Full device/browser/accessibility audit and assistive-technology qualification |

Private-note and incoming-call creation record a case without composing an outbound reply or placing a call; explicit outgoing-email creation queues the customer-visible first message. Configured native ticket automations may still send notifications. Native content stays in Zammad. Extension receipts store actor, case ID (0 while a new case is unconfirmed), request fingerprint/status and article reference, never title/body/customer contact data. Schema revision is 4; no existing data is discarded.

## Local review

Run the explicitly synthetic preview in two terminals:

```bash
.venv/bin/python scripts/preview_workspace.py
cd apps/workspace && npm ci && npm run dev
```

Open `http://127.0.0.1:5173/priyo/workspace/` and choose **Open sample workspace**. The preview uses disposable SQLite data, a local fake native identity service and clearly labelled sample records. It never connects to customer channels and its fake service is not installed as a production route or running service (the downloadable source bundle includes development tools). Stopping/restarting the preview resets sample data.

For production the bridge serves the compiled workspace from its container. Caddy exposes the app at the same origin as Zammad; the server-only `BRIDGE_ZAMMAD_URL` points to Zammad's internal HTTP service. `BRIDGE_PUBLIC_ORIGIN` must exactly match the public HTTPS origin for CSRF checks. Administrators with native `admin.role` qualify as supervisors; explicitly configure additional supervisor role IDs through `BRIDGE_MANAGER_ROLE_IDS` when needed. Every supervisor must also hold `ticket.agent` and appropriate group permissions.

## Release gate

Do not import real customer data or declare the whole system ready based on the preview. Still required: every catalogue requirement's implementation/acceptance, real two-way provider channel qualification, secure production configuration, native and extension recovery drills, retention/privacy controls, attachment safety, accessibility and load/security qualification. Provider credentials, account approvals, DNS and a production host are external dependencies; no provider connection or public deployment has been performed.

The compiled image also serves its exact development source bundle at `/priyo/workspace/source.tar.gz`. The notices file links to it. The archive contains only explicit source roots, a SHA256 manifest and development status; it excludes `.env`, customer databases, local checkouts and dependencies downloaded during the build. Native Zammad source provenance remains in `deploy/upstream/PROVENANCE.json`.

## Channel navigation —28 November

The shared inbox sidebar includes native creation-source filters (Email, WhatsApp, Facebook, Messenger, Telegram, SMS, Phone, Web forms, X), an all-source reset and dedicated Live chat. Typed source filtering uses current native metadata and structured native conditions, preserving status/department/customer constraints without filtering only the current page. Real disposable SQL search qualified phone/note isolation and open/closed status composition. Actual provider connections, all-channel outbound coverage and the full source/channel acceptance matrix remain unfinished. See CHANNEL_MATRIX.md and VERIFICATION.md.

Native queue/report filters now use shared structured selectors for preset state/owner/priority/customer/department/source constraints and exact ticket-ID lookup. Real SQL fallback qualified count/queue parity and exact-case results; general advanced Lucene text search still requires native indexed support. No new frontend, schema or customer dispatch behavior in this follow-up.


## Customer self-service —28 November

A separate native customer-session read API now supplies personal request search/history and scanned public-file downloads. It excludes shared-organization cases, private/unknown-visibility articles and staff metadata; current native ownership/access is checked on each request. Real disposable customer/organization/revocation/file-byte checks passed with a fixture scanner. Native customer-scoped permission IDs resolve through the matching live session's active Permission assets. This is an access foundation: custom customer UI, creation/public replies/recovery, registration, knowledge, milestones and all remaining portal features are unfinished. See CUSTOMER_PORTAL.md and VERIFICATION.md. Staff workspace navigation/design and schema4 are unchanged.


Public reply API follow-up: native customer web follow-ups and an explicit agent web reply API now support scanned files, duplicate protection and actor-private customer recovery with unknown outcomes blocked from replay. Real disposable two-way article/file/receipt and revocation checks passed. Customer and agent web composers are not exposed yet; current frontend still offers private note and eligible email. Recorded means stored, not notified/delivered. No schema change. Full portal/site and remaining catalogue acceptance are unfinished.


Agent web composer: explicit public web mode is enabled for eligible native web conversations. It preserves private/file/knowledge locks, public-channel draft identity and uncertain-result recovery. Synthetic browser file/recovery and scoped finish review passed. Customer-facing website and request creation remain unfinished. Approved shared design unchanged.


Customer website UI review returned **ship** at personal list/history/public-reply scope. All seven captures valid; no material fixes. No palette or layout-system changes. Approved system files and generated tokens remain unchanged. This does not close customer creation, production registration/sign-in, notifications, knowledge, forms or the remaining catalogue.


### Customer website native qualification completed —28 November

The fresh full disposable Zammad7.3.0 run passed, including expanded customer request state/scanner-capability metadata, own-request history/search/public-file bytes, private exclusion, shared-organization isolation, ownership revocation, customer reply/file/duplicate/receipt and paired ordinary-agent public web response. All preceding staff/bootstrap/knowledge/report/event/worker checks passed. Exact projectpriyo-native-test-71b2b5f5d4 and its disposable volumes were removed; unrelated Immich services stayed running. Initial process143 was an interrupted validation run, not a completed pass; its47e2aff325 project cleanup was separately confirmed.

Final checks:191 local passed/8 skipped;182 pinned PostgreSQL passed;17 frontend passed/build passed. Browser synthetic creation of one public follow-up with file, interrupted-response recovery without resending and identical49-byte download passed. Independent scoped UI review:ship, seven valid captures, no material fixes, detector[]. Runtime4581ee8dee80 passed packaged smoke; the final documentation/source-package rebuild and smoke result are in the checkpoint commit message. No schema, token, native upstream Compose, production/customer-provider delivery or live malware-readiness claim.

Active next implementation: customer request creation over the current native customer policy, bounded scanned files and namespaced duplicate/uncertain-result receipts, then the matching approved-system UI. The personal history/reply website is available at /priyo/workspace/#portal. Native sign-in is reused; production registration/sign-in/recovery acceptance, request creation, public knowledge, forms, milestones, notifications and remaining catalogue/channel work remain unfinished. Keep implementing after this checkpoint.

## 30 November — reviewed catalogue additions

Current schema revision is **5**, adding customer read cursors, notification preferences and CSAT through the explicit additive migration. Historical schema-4 evidence above remains historical. Antigravity added partial catalogue services and UI in seven commits; see ANTIGRAVITY_REVIEW.md for identified defects, corrections and unfinished behavior. Local flags, editorial approval, dry-run reconciliation and adapter registration do not establish native publication, imports, privacy erasure or channel delivery. No requirement-level completion percentage or blanket production acceptance is claimed.
