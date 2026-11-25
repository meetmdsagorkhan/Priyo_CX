# Resume Priyo CX from this checkpoint

Checkpoint date: 26 November 2026, Asia/Dhaka. Development version: **0.3.0**. Database schema: **3**. This is work in progress, not a completed catalogue or production release.

## Start here — instructions for the next coding session

> Continue the existing Priyo CX implementation. Read AGENTS.md, this file, PRODUCT.md, and docs/WORK_LOG.md first. Preserve the user's Zoho Desk reference and all 34 modules/568 requirements. Resume the unfinished ticket-first workspace work listed below; do not restart architecture research, revert to the old operations-first interface, claim the full product is ready, or stop at a plan. Inspect the current source and run the documented checks. Keep the user informed while implementing and testing.

The private repository is **https://github.com/meetmdsagorkhan/Priyo_CX** (verified private, account meetmdsagorkhan). The full source was published to `main` through the GitHub connector; its Git tree exactly matched the local checkpoint. Local `main` and `origin/main` were aligned to the published history, with earlier local commits preserved on `local-prepublication`. The initial full-source publication is `6c212a22362595116f35222fb26d4adec451832e`; subsequent commits update this handoff. GitHub connector access works; command-line Git credentials are not configured on this machine. Use the connector for further publication or authenticate Git normally before pushing. Never expose tokens in chat or files. The portable bundle remains a fallback.

## Product decisions already settled

- Internal Priyo System use, not selling workspaces to other businesses.
- All channels and all original catalogue features stay in scope.
- Zammad 7.3.0 core + Python/FastAPI extension API + React/TypeScript agent desk, on one public origin.
- **Zoho Desk is the principal UI/workflow reference.** Ticket/conversation work comes first; operations are supporting tools.
- User owns a domain and will arrange adequate hosting. Actual hostname and production/provider credentials are still unavailable. No real channel or production deployment has occurred.

## What currently exists

- Pinned official Zammad deployment foundation, Caddy HTTPS edge, separate extension PostgreSQL, schema migration, signed metadata ingress, leased retry worker and recovery tooling.
- Six persisted extension workflow areas: incidents, ordered approvals, conditional forms and schema snapshots, acyclic guided sessions, weighted quality reviews and timezone-safe shift coverage. These are partial catalogue implementations, not completion of six entire modules.
- New primary UI: **Tickets / Customers / Knowledge / Operations / Reports**. Compact product navigation, ticket views, split conversation and table layouts, customer panel, native status/priority/group/owner changes, private-note and configured-email composers. Operations reside inside the same shell.
- `services/bridge/priyo_bridge/inbox.py`: native scoped ticket search and detail, safe HTML-to-text conversation, customer search, native mutations with CSRF, durable message request receipts, count reports and permission-scoped knowledge asset readers.
- `NativeAction` stores only request fingerprint/status/article reference. Message bodies remain native in Zammad. Unknown outcomes block automatic retry.
- New draft handling keeps per-user/per-ticket body and mode in sessionStorage and preserves in-progress request IDs. Recent fixes prevent a private-note draft silently becoming an email and prevent cross-ticket async response confusion.
- Customer and operations case links were recently changed to remain within the app, with ticket/group context prefilled in supporting workflows. Customer-history filtering and the approval-to-ticket return link were verified in the synthetic browser preview on 26 November. Other workflow prefills still need verification.

## Current verification evidence

- Latest full local Python suite observed: **55 passed, 4 skipped**, including the added PostgreSQL-only dispatch-concurrency test (skipped in the local SQLite run).
- Latest PostgreSQL suite observed: **44 passed**, including the concurrent native dispatch test, migration preservation and prior workflow/worker tests.
- Latest frontend `npm run build`: **passed** after the case-context/deep-link changes.
- Real disposable Zammad test `scripts/test_native.py`: **passed** for setup/login, native roles, packaged session auth, repeated bootstrap, linked incidents, ticket search/detail, private note, repeat-request deduplication, priority update, reporting counts, knowledge initialization, anonymous/customer denial, signed events and worker projection.
- Docker image `priyo-cx/bridge:0.3.0` built and packaged smoke passed. **Some later frontend changes are newer than that image; rebuild it before treating the image as the exact latest source.**
- The ticket-first UI was visibly inspected in the browser and has the intended conversation-first structure. Full new desktop/mobile finish review is outstanding.
- `DESIGN.md`, `.impeccable/design.json`, `.impeccable/surfaces/operations.md` and existing review captures/verdict describe the **older operations UI**. They are historical evidence; their old `ship` verdict does not approve the new agent desk. Refresh them after the new UI is tested. Do not present the old screenshots as current.
- `docs/VERIFICATION.md` and the original implementation-status document predate some 0.3 work. This checkpoint log takes precedence for current development state; reconcile the documents after finishing the current validation.

## Immediate next work, in order

1. Complete private GitHub publication if still pending, verify private visibility and the remote commit, then use commits/pushes for future handoffs. Keep the portable bundle as a fallback.
2. The synthetic preview backend was restarted on 26 November after filter changes. On a fresh computer start it normally; if already running, restart only that process when backend changes require it. Preview data resets on restart.
3. Test all new navigation and actions in a real browser: views/search/department/customer filters, full customer history, case deep links, ticket status/priority/owner edits, private-note and email sample dispatch, drafts across ticket switches/reload, unknown-send recovery, and operations ticket/group prefills.
4. Exercise knowledge list/article reading and reports with the restarted preview. Add tests for these readers and permission failures. Real native **empty knowledge initialization** passed; populated/multilingual native knowledge assets and their actual serialization still require qualification.
5. Check narrow-screen customer panel overlay (new focus trap/inert background/Escape/restore hook), phone conversation back navigation, menu behavior, long text, keyboard states and text contrast. Ensure hidden panels cannot receive focus and controls do not claim behavior they lack.
6. Static header/sort chevrons and customer online indicator were removed; inspect remaining availability implications. Review native conflict behavior and group/owner eligibility before relying on it for multi-agent operation.
7. Capture fresh desktop and phone evidence for the Zoho-referenced desk; complete a fresh reviewer pass and update the design system. The previous operations-only approval cannot be reused.
8. Re-run appropriate local/PostgreSQL/frontend/native tests after fixes, rebuild 0.3.0, smoke it, regenerate the source bundle, update evidence/status documents, and commit/push the checkpoint.
9. Continue remaining catalogue implementations and channel qualification from docs/DELIVERY_PLAN.md and docs/REQUIREMENTS.json. Do not substitute frontend navigation for actual functionality.

## Important remaining gaps

The complete product is unfinished. Among the open work: full channel composer/dispatch coverage (current custom composer supports private notes and configured email; other native channels still need qualification), media/receipts/reconciliation, advanced automation/routing, AI, campaign/consent, surveys, coaching, workforce, complete analytics/admin integration, populated native knowledge editing, retention/privacy, attachment safety, recovery drills, load/security/accessibility qualification and individual acceptance of all catalogue requirements. Production/provider configuration is also outstanding.

## Office setup

Install Git, Python 3.13+ with venv, Node.js 22 with npm, and Docker Engine/Compose for container tests. Dependency versions are locked. Skills folders and optional upstream source checkouts from the original computer are not required to run the application.

From a private remote:

```bash
git clone https://github.com/meetmdsagorkhan/Priyo_CX.git Priyo_CX
cd Priyo_CX
git status
cat CONTINUE.md
```

From the portable Git bundle instead:

```bash
git clone /path/to/priyo-cx-office-checkpoint.bundle Priyo_CX
cd Priyo_CX
```

Create a fresh local environment (do not copy the old machine's venv):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r services/bridge/requirements-dev.txt
npm --prefix apps/workspace ci
.venv/bin/python -m pytest -q
npm --prefix apps/workspace run build
```

Windows PowerShell uses `.venv\Scripts\python.exe` instead of `.venv/bin/python` and `py -3.13 -m venv .venv` if needed. Docker test scripts use Python subprocess APIs; production instructions assume a Linux host.

Start the synthetic preview in two terminals:

```bash
.venv/bin/python scripts/preview_workspace.py
```

```bash
npm --prefix apps/workspace run dev
```

Open `http://127.0.0.1:5173/priyo/workspace/#tickets`. If signed out, choose **Open sample workspace**. This localhost address refers to the computer running the servers; it is not a remotely hosted deployment. The preview is disposable and will not carry sample edits between computers.

For real integration checks:

```bash
docker build -f services/bridge/Dockerfile -t priyo-cx/bridge:0.3.0 .
.venv/bin/python scripts/smoke_bridge.py
.venv/bin/python scripts/test_postgres.py
.venv/bin/python scripts/test_native.py
```

On the original laptop Docker build DNS needed `--network=host` **at build time only**. Use the normal build first on a new machine. The native test can take several minutes and creates/removes only its random disposable Docker project. Do not interrupt it by deleting unrelated containers or volumes.

## Source map

- `apps/workspace/src/App.tsx`: shared shell and primary navigation.
- `TicketDesk.tsx`, `deskTypes.ts`, `desk.css`, `useModalPanel.ts`: primary desk and responsive customer panel.
- `Customers.tsx`, `Knowledge.tsx`, `Reports.tsx`: integrated supporting screens.
- `Operations.tsx`, `Editor.tsx`, `Detail.tsx`, `styles.css`: preserved operations workflows.
- `services/bridge/priyo_bridge/inbox.py`, `native.py`: native desk API/session authorization.
- `db.py`, `migrate.py`: additive schema and request receipts.
- `services/bridge/tests/test_inbox.py`: new desk boundary/dispatch tests.
- `scripts/test_native.py`: real upstream qualification, synthetic data only.
- `scripts/preview_workspace.py`: fake native service plus ephemeral preview database.
- `deploy/upstream/PROVENANCE.json`: exact upstream origin/commit; optional `vendor/` checkouts are not portable dependencies.

No `.env`, real credentials, customer databases, backups, node_modules, venv, Docker volumes or browser sessions are part of the checkpoint. Recreate local environments; supply production secrets separately when production onboarding is authorized.

Latest follow-up: multilingual knowledge categories now match the answer locale. Mock-backed tests cover safe article rendering, missing/private content, anonymous/customer denial, native counts and invalid count responses. The full local suite is 55 passed / 4 skipped; the PostgreSQL and real native counts above predate these two tests.
