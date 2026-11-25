# Implementation status — 25 November 2026

Priyo CX is being built for Priyo's own internal support operation. This is not a completed catalogue or a production acceptance certificate. The 568 original requirements remain preserved in REQUIREMENTS.json; its generated entries deliberately remain unverified until individual acceptance is recorded.

## Working extension workflows

The React/TypeScript operations workspace at `/priyo/workspace/` adds six workflow areas alongside Zammad's support workspace. Production uses the existing Zammad browser session and checks native roles, support-group rights and linked-ticket access on each request. There is no shared privileged token in the browser.

| Area | Implemented behavior | Remaining qualification / scope |
| --- | --- | --- |
| Incidents | Validated lifecycle, severity, coordinator, case linking, version conflict detection and activity history | Public status communications, automatic case correlation and catalogue-specific operational policies |
| Approvals | Ordered supervisor chain, author cannot approve their own request, designated approver checks, approve/reject and audit | Enforcing approval outcomes on native ticket transitions, delegation, expiry and escalation |
| Forms | Typed question builder, conditional visibility, server validation, published forms and immutable response schema snapshots | Customer-facing embedding, attachments, native ticket-create integration and the complete catalogue's form rules |
| Guides | Validated acyclic decision graphs, published versions, resumable case sessions and immutable session snapshots | Automatic native assignment on escalation, content authoring governance and full catalogue acceptance |
| Quality reviews | Weighted score calculation, draft/publish, published records frozen and agents limited to their own published reviews | Calibration, sampling policies, coaching follow-up and reporting |
| Coverage | Timezone-aware shifts, active-agent selection, overlap prevention and PostgreSQL serialized writes | Rosters, leave, native availability/routing enforcement and complete workforce management |

All six provide persisted records, scoped queues, search/filter/pagination, role-aware actions and activity history. These are substantive workflows, not completion of six entire catalogue modules. Native Zammad capabilities also require verification against the original acceptance requirements.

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
