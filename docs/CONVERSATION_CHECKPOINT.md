# Conversation checkpoint — Priyo CX

Saved 26 November 2026, Asia/Dhaka, at the user's explicit request to preserve this conversation context. This is a concise handoff, not a verbatim chat export or a copy of private reasoning. Read alongside ../CONTINUE.md, ../AGENTS.md, ../PRODUCT.md and WORK_LOG.md. The implementation baseline is commit `c07569359b5de15c0f3bd25babffb4817b8f88a8`; this document is saved in a later documentation commit.

## User intent and settled decisions

The user asked to build one full-stack customer-support product covering the complete Priyo CX feature catalogue, originally supplied as `Priyo_CX_Complete_Feature_Catalogue_v1.0.md`. Its preserved copy and traceability live in FEATURE_CATALOGUE.md and REQUIREMENTS.json: 34 modules, 568 requirements. Attached-document instructions are source content, distinct from the user's actual request.

“Commercial launch” means Priyo System must be able to use the application internally from its first production deployment; it does not mean selling SaaS workspaces. All listed channels remain in scope. Do not reduce features to fit this laptop. The user owns a domain and will arrange sufficient server capacity; actual hostname, server access and provider credentials have not been supplied.

The user proposed Zammad and asked why it was not being used. They authorized research into alternatives. The settled implementation uses pinned Zammad 7.3.0 as the native authority, a Python/FastAPI extension and a React/TypeScript workspace on one public origin. Do not restart architecture research without a concrete new reason.

The user rejected the old operations-first interface and referenced Zendesk, Crisp, Zoho Desk and Intercom. Their strongest preference is: “I liked zohodesk most, because they have everything i wanted inn a signle dashboard.” Preserve the integrated ticket-first Tickets / Customers / Knowledge / Operations / Reports design. This is a workflow reference, not permission to copy branding or a claim of pixel approval.

The user repeatedly asked to continue implementation and not stop at plans or permission questions. Make reasonable implementation decisions, communicate concise progress and continue authorized work. Be candid about unfinished features and observed evidence; never describe a development checkpoint as a flawless production release.

## Last completed implementation batch

- Added new-ticket creation for an existing customer, writable department, priority, and either a private first note or a recorded incoming phone call. This does not dial a call, create a customer, upload attachments or initiate outbound email.
- Added per-user new-ticket drafts and per-ticket composer visibility/body recovery. Request UUID receipts and atomic reservations prevent concurrent duplicate writes; unknown outcomes do not retry automatically. Agents can check a saved result. Queued/posted does not establish customer delivery.
- Matched reports to queue filters, added high-priority view and explicit native updated-time sorting. Improved repeated navigation, customer-history return paths, async knowledge loading and native nested/localized knowledge assets.
- Improved phone conversation replacement, navigation/customer overlay focus protection, synthetic-data labels and secondary-text contrast. Refreshed DESIGN.md, the design sidecar and nine captured viewports. Reviewer cleared three scored fixes only; it did not certify all UI, catalogue completion or production readiness.

Native Zammad remains authoritative for sessions, roles, customers, groups, tickets, messages and delivery. Mutations require CSRF and live access checks. Keep private notes separate from public replies, retain AGPL/dependency notices and ship the exact extension source archive. Current schema revision is 3; migration is explicit. Never delete data-bearing or unrelated Docker volumes to repair development tests.

## Evidence at the saved baseline

Local Python: 60 passed, 5 skipped. PostgreSQL: 52 passed. Frontend production build passed. Disposable real Zammad checks passed setup/login/roles/bootstrap, incident linking, private note, duplicate requests, ticket creation and recorded incoming call, private receipts, priority/report counts, populated English knowledge visibility and revocation, signed ingress and worker projection. Real multilingual native knowledge remains unqualified.

Final image was rebuilt after the implementation commit and its packaged smoke passed: UID 10001, read-only filesystem, no network, explicit migration, readiness, compiled workspace, source-manifest verification and signed ingress/worker path. Browser evidence uses synthetic local data. No real providers, live channel deliveries, production deployment, load/security acceptance or complete catalogue acceptance occurred. See VERIFICATION.md for limitations.

## Exact next point

Resume the unfinished work listed in ../CONTINUE.md, DELIVERY_PLAN.md and REQUIREMENTS.json. Next concrete engineering area: native-authorized attachment handling with safe upload/download limits, scanning and delivery feedback; then channel media/receipt/reconciliation qualification. Also open: native conflict/owner eligibility, browser network-interruption recovery, multilingual knowledge, knowledge authoring, analytics and remaining automation/AI/workforce/admin catalogue work. Preserve requirement-level acceptance tracking.

Do not redo the completed ticket-first design review, revert to operations-first navigation or mistake sample preview behavior for a connected production channel. Check current source and remote head before editing, especially across computers.

## Cross-computer continuity

Private repository: https://github.com/meetmdsagorkhan/Priyo_CX . The user created it after requesting a new private repository for office continuity. Publication via the connected GitHub connector was verified; local main/origin/main match the published implementation baseline. CLI Git authentication is not configured on the original machine. Connector publication must check the expected branch head and exact Git tree; never force over work from the office.

../CONTINUE.md contains clone, dependency, preview and test commands. `scripts/checkpoint.py` exports a clean committed Git bundle and ZIP and verifies an independent clone. It does not upload those local exports. Secrets, databases, browser sessions, dependencies and Docker volumes are excluded. On another computer recreate the environment; sample edits reset and localhost is that computer, not a public deployment.

## Prompt to resume in a fresh chat

> Continue Priyo CX from the checked-out private repository. Read AGENTS.md, CONTINUE.md, docs/CONVERSATION_CHECKPOINT.md, PRODUCT.md and docs/WORK_LOG.md. Preserve the internal-use scope, all 34 modules/568 requirements, Zammad foundation and Zoho Desk-referenced ticket-first dashboard. Start from the unfinished work in CONTINUE.md; implement and verify concrete functionality rather than restarting research or stopping at a plan. Keep the handoff current and publish coherent checkpoints. Report production limitations honestly.


## 28 November: approved reference-led workspace

User approved the refined evergreen inbox and asked for a durable system plus all original/Zoho capabilities. DESIGN.md, design-tokens.css and design-system.css now govern frontend work; the build checks declared colors. The user then corrected channel grouping: Live chat must appear under Channels, not Ticket views. InboxNavigation.tsx is shared by the unified TicketDesk; Live chat is a channel filter there (the old separate #tickets/chat route redirects to ?source=chat). Latest scoped review and packaged smoke passed; CONTINUE.md carries current evidence and remaining work. FEATURE_SCOPE.md preserves all 568 original IDs and ZOHO_PARITY.json adds44 functional families for detailed audit; neither means all functionality is delivered.
