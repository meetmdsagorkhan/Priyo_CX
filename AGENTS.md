# Priyo CX — project continuity

Read `CONTINUE.md` first when starting or resuming work, including on another computer. It records the current checkpoint and next unfinished steps. Read `PRODUCT.md` for product truth and `docs/FEATURE_CATALOGUE.md` for the original scope.

## User decisions

- Build one integrated internal Priyo System customer-support application, not a SaaS resale product.
- All 34 catalogue modules and 568 original requirements remain targets. Do not silently reduce scope to fit a development laptop.
- Zoho Desk is the primary interface/workflow reference. The user rejected an operations-first application and wants tickets, conversations, customers, knowledge, operations and reporting together.
- Continue implementation autonomously within this scope. Do not stop merely to ask whether to continue. Be honest about incomplete or unverified work.
- Server capacity will be supplied by the user. Actual hostname, provider credentials and production access are not supplied.

## Engineering boundaries

- Zammad 7.3.0 remains authoritative for identity, roles, groups, customers, tickets, articles and native delivery. Extensions use per-user native cookie sessions and live case/group checks; never put shared privileged tokens in the browser.
- Private notes and outbound customer messages are distinct. Queued/accepted is not delivered. Ambiguous sends must not automatically retry.
- Preserve AGPL and dependency notices and the exact extension source download in the production image.
- Native Compose in `deploy/upstream/` is checksum tracked; modify the Priyo override instead of upstream files.
- Explicit schema migration is mandatory; current revision is 5. Never delete data-bearing volumes to fix startup.
- Local preview data is synthetic and resets on restart. Its fake native service is development-only.
- Use disposable named projects for Docker integration tests. Never stop unrelated services. No production deployment or customer messaging is authorized by a local test.

## Validation

`python -m pytest -q`, `python scripts/test_postgres.py`, and `npm --prefix apps/workspace run build` are the normal checks after development dependencies are installed. Build the versioned Docker image before `scripts/smoke_bridge.py` or `scripts/test_native.py`. See `CONTINUE.md` for exact setup and the state of these checks.

Keep `CONTINUE.md` and `docs/WORK_LOG.md` current at meaningful checkpoints. Commit coherent changes; push to the configured private origin when cross-computer synchronization is available. A local commit or localhost URL alone is not an office-accessible backup. Never commit `.env`, runtime/customer databases, credentials, backup files or local connection state.

## Approved design system

Read `DESIGN.md` before frontend work. The user approved the reference-led evergreen inbox on 27 November 2026. `apps/workspace/src/design-system.css` owns shared tokens and appearance; use its semantic variables and existing shared control classes for every new screen. The prototype `.impeccable/mocks/decision/reference-inbox.html` records the approved composition, not implemented capability. Preserve queue-local search, central conversation and contextual inspector. Use Lucide utility icons and attributed recognizable channel brand icons. Public/private states, keyboard focus, reduced motion and responsive disclosure are mandatory. New screens must include loading, empty, error, disabled and uncertain-write states. Visual approval never proves live channel delivery or catalogue completion.

**Layout redesign round 2 (user decision, 9 December 2026 — supersedes the old rail rule):** the user asked for a top horizontal navigation bar with text labels, like Zoho Desk, replacing the left icon-only product rail; a small global search; and the ticket-views toggle removed. The "preserve one full-height product rail / do not restore the rejected top navigation" rule above no longer applies — the top bar IS the product navigation now (branch `top-nav-redesign`, PR into `dev`). The ticket-views sidebar stays as a left column inside the desk (docked at desktop, drawer below 1100px). The customer portal keeps its own rail; do not touch it.

Inbox folders and Channels are separate groups. Use `InboxNavigation.tsx` in the unified TicketDesk; Live chat belongs under Channels as a channel filter, and its selected state remains visible when that filter is on (the old separate #tickets/chat route redirects to the unified inbox with ?source=chat). `DESIGN.md` color tokens generate `design-tokens.css`; run `node scripts/design-tokens.mjs --write` after an approved token change. The production build rejects token drift.
