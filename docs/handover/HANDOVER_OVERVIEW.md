# Priyo Helpdesk — Software Team Handover

Updated 23 December 2026 for the local core.

**Version:** 0.3.0 (schema revision 10)
**Repository:** private Bitbucket `priyoinc/priyo-helpdesk` — branch `main` = production
**Production:** `https://<domain>/priyo/workspace/` (live since 22 December 2026)

---

## What this project is

**Priyo Helpdesk** (also called Priyo CX in older documents and in code names) is Priyo's own internal
customer-support application. It is **not** a SaaS product for other businesses.

One integrated application covers tickets, conversations from every channel, customers, knowledge, operations and
reporting, plus a customer portal and an embeddable website chat widget. The target scope is the full catalogue of
34 modules and 568 requirements (`docs/FEATURE_CATALOGUE.md`, `docs/REQUIREMENTS.json`); the owner has decided not
to reduce it.

It is built from:

- **Priyo's own helpdesk core** (`services/bridge/priyo_bridge/core/`) — users, roles, departments (groups),
  customers and organisations, tickets and messages, attachments, mail (IMAP in, SMTP out), messenger channels
  (WhatsApp, Facebook Messenger, Instagram, Telegram), website chat, API channel, sign-in (sessions, two-step
  codes, password reset), knowledge base and the Zendesk import.
- **The bridge application** (`services/bridge/priyo_bridge/`) — a FastAPI server with about 120 modules for the
  desk, Setup, Operations, reports, portal, automation, SLA and integrations. It runs the core in-process.
- **The workspace** (`apps/workspace/`) — React 19 / TypeScript / Vite 7: top navigation bar, unified ticket desk,
  Setup screens, the customer portal and the chat widget.

### History in one paragraph

The project began as extensions on top of Zammad 7.3. On 15 December 2026 the owner decided to replace Zammad with
the lightweight Python core (`docs/LIGHTWEIGHT_CORE_PLAN.md`); production switched to it (`BRIDGE_CORE_BACKEND=local`)
the same week. The Zammad containers were archived and removed from the server on 22 December 2026, and the Zammad
Compose files, bootstrap and native-test scripts were removed from the repository on 23 December 2026. Zammad no
longer runs anywhere and is not the authority for anything. Only `third_party/zammad/` (AGPL licence and origin
record) remains, and must stay.

---

## Handover document index

| Document | Purpose |
|---|---|
| `HANDOVER_OVERVIEW.md` ← *you are here* | Summary, ground rules, layout, first-day checklist |
| `ARCHITECTURE_SUMMARY.md` | Containers, request flow, security model, tables |
| `DEV_SETUP.md` | Local development setup and checks |
| `MODULE_REFERENCE.md` | Backend modules and frontend screens |
| `KNOWN_ISSUES.md` | Blockers, gaps, legacy code, deliberate decisions |
| `CONTINUATION_ROADMAP.md` | What to do next, in priority order |

Authoritative project documents: `AGENTS.md` (owner decisions), `CONTINUE.md` (checkpoints),
`docs/DEPLOY_PLAN.md` (deploy, backup, rollback, cut-over), `docs/APPLICATION_GUIDE.md` (screens and status),
`DESIGN.md` (design system), `PRODUCT.md`.

---

## Current state at a glance

| Area | State |
|---|---|
| Production | Live on the local core, schema revision 10; nightly backup timer installed on the server, plus a backup on every deploy |
| Channels | All built; **all ship switched off**. No sending mailbox connected yet, so password-reset and notification emails cannot go out |
| support@ mail | Still on Zendesk until the cut-over (`docs/DEPLOY_PLAN.md` §8) |
| Zendesk import | Built (Setup › Import); tested, final import and cut-over not done |
| Requirements | 568 in `docs/REQUIREMENTS.json`: 208 `partial`, 360 `unverified`, none formally accepted |
| Off-server backups | Not set up (destination chosen, waiting for the owner) |
| External uptime monitoring | Not set up (needs a choice of service) |

The application guide (`docs/APPLICATION_GUIDE.md` §1) keeps three states apart: **built** (code and tests),
**configured** (set up by an administrator) and **verified live** (worked with real customers and providers). Most
channels are built but neither configured nor verified live.

---

## Critical rules for the incoming team

### Must do
1. **Read `AGENTS.md` and `CONTINUE.md` first** every time you pick up the project.
2. **Read `DESIGN.md` before any frontend work.** Use the semantic variables and shared classes of
   `apps/workspace/src/design-system.css`; do not change that file or `design-tokens.css`. New styles go in
   `apps/workspace/src/zoho-inc26.css` (a file name only — keep that product name out of prose and UI copy).
3. **Run the checks** (`DEV_SETUP.md` §4) after every change. Run Python tests scoped (`-k` or named files); never
   run the whole suite in parallel (`-n logical`) on PostgreSQL — it exhausts the lock table.
4. **Keep `CONTINUE.md` and `docs/WORK_LOG.md` current** at meaningful checkpoints; commit coherent changes.
5. **Use explicit, numbered, forward-only migrations** (`services/bridge/priyo_bridge/migrate.py`, current
   `REVISION = 10`). There is no downgrade; a rollback past a migration means restoring a backup.
6. **Get the owner's approval** before every push to Bitbucket and every production deploy.
7. **Every channel/provider setting is entered in Setup › Channels** and ships switched off. Nothing is hard-coded.

### Never do
- Never put a shared privileged token (operator token, service token) in a browser bundle; each person signs in
  with their own session.
- Never auto-retry an ambiguous (timeout/unknown) customer send — it can message a customer twice. Queued is not
  delivered.
- Never mix up private notes and customer-visible replies.
- Never delete `third_party/zammad/` (licence and origin record for Zammad-derived code).
- Never delete a data-bearing Docker volume to fix a startup problem; on the shared server stop only Priyo's own
  containers.
- Never commit `.env`, credentials, customer/runtime databases, backup files or local connection state.
- Never claim a feature complete because a screen exists or a test passes — live use and acceptance evidence are
  required.
- Never connect support@ before the planned cut-over; use a test mailbox first.

---

## Repository layout

```
priyo-helpdesk/
├── AGENTS.md                 ← owner decisions and engineering rules
├── CONTINUE.md               ← dated checkpoints (read first)
├── DESIGN.md, PRODUCT.md     ← design system, product purpose
├── .env.example              ← template for the server's .env (never commit .env)
├── apps/workspace/           ← React 19 / TypeScript / Vite 7 workspace, portal and widget
│   ├── src/                  ← ~125 .tsx screens/components plus helpers and CSS
│   └── tests/                ← node --test suites (*.test.mjs)
├── services/bridge/          ← the application
│   ├── priyo_bridge/         ← ~120 bridge modules
│   │   └── core/             ← Priyo's own helpdesk core (tickets, users, mail, channels, auth, knowledge, import)
│   ├── tests/                ← Python tests (test_core_*.py cover the core)
│   ├── Dockerfile
│   └── requirements*.txt
├── deploy/
│   ├── compose.priyo.yml     ← the whole stack
│   ├── compose.behind-proxy.yml ← when the host's nginx terminates HTTPS
│   ├── Caddyfile, images.lock.json, systemd/ (nightly backup timer)
├── scripts/                  ← deploy, backup, local runner, checks
├── config/modules.json       ← module catalogue metadata
├── tests/                    ← foundation and end-to-end harness tests
├── third_party/zammad/       ← Zammad AGPL licence + PROVENANCE.json (do not delete)
└── docs/                     ← documentation (this package in docs/handover/)
```

---

## Tech stack quick reference

| Layer | Technology | Version |
|---|---|---|
| Application server | FastAPI + Uvicorn | 0.165.0 / 0.54.0 |
| ORM | SQLAlchemy | 2.1.9 |
| Settings | pydantic-settings (`BRIDGE_` prefix) | 2.16.3 |
| HTTP client | httpx (also used in-process by the core transport) | 0.28.1 |
| Database | PostgreSQL | 17 (pinned in `deploy/images.lock.json`) |
| Frontend | React + React DOM / TypeScript / Vite | 19.2 / 5.9 / 7.2 |
| Icons | Lucide React | 0.468 |
| Fonts | Manrope Variable | fontsource |
| Edge / TLS | Caddy | 2.10.2 |
| Scanner | ClamAV | 1.5 |
| Python | CPython | 3.13+ (image: 3.13-slim) |
| Node | Node.js | 22 |

---

## First-day checklist

- [ ] Get access to the Bitbucket repository `priyoinc/priyo-helpdesk` from the owner and clone it
- [ ] Read `AGENTS.md`, then the top four sections of `CONTINUE.md`
- [ ] Read `docs/APPLICATION_GUIDE.md` and `docs/DEPLOY_PLAN.md`
- [ ] Read `DESIGN.md`
- [ ] Follow `DEV_SETUP.md`: venv, `pip install`, `npm ci`
- [ ] `npm --prefix apps/workspace test` and `npm --prefix apps/workspace run build` pass
- [ ] Run a scoped pytest, e.g. `.venv/bin/python -m pytest -q services/bridge/tests/test_core_tickets.py`
- [ ] Start `scripts/run_local_core.py --sample --data <folder>` and open `http://127.0.0.1:8200/priyo/workspace/`
- [ ] Read `KNOWN_ISSUES.md` and `CONTINUATION_ROADMAP.md`
