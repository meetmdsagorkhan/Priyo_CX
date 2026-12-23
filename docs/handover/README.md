# Priyo Helpdesk — Software Team Handover Package

Updated 23 December 2026 for the local core.

**Version:** 0.3.0 | **Schema:** revision 10 | **Backend:** Priyo's own Python core + PostgreSQL (`BRIDGE_CORE_BACKEND=local`)

This folder is the starting point for a developer joining the project. It describes the application as it runs in
production today, how to run it on a laptop, and what is still open.

---

## Read in this order

| # | Document | Purpose | Time |
|---|---|---|---|
| 1 | [HANDOVER_OVERVIEW.md](HANDOVER_OVERVIEW.md) | What the product is, ground rules, repository layout, first-day checklist | 15 min |
| 2 | [ARCHITECTURE_SUMMARY.md](ARCHITECTURE_SUMMARY.md) | Containers, request flow, the local core, security model, database tables | 20 min |
| 3 | [DEV_SETUP.md](DEV_SETUP.md) | Local setup, running the app without Docker, checks, Docker smoke test | 30 min (+ install time) |
| 4 | [MODULE_REFERENCE.md](MODULE_REFERENCE.md) | Backend modules (bridge and core) and the frontend screens that use them | Reference |
| 5 | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) | Go-live blockers, open gaps, legacy code, decisions the team must respect | 20 min |
| 6 | [CONTINUATION_ROADMAP.md](CONTINUATION_ROADMAP.md) | Open work in priority order | 20 min |

---

## Project documents to read as well

| Document | Purpose |
|---|---|
| [`../../AGENTS.md`](../../AGENTS.md) | Owner decisions and engineering boundaries (binding) |
| [`../../CONTINUE.md`](../../CONTINUE.md) | Dated checkpoints; read the top four sections when resuming |
| [`../DEPLOY_PLAN.md`](../DEPLOY_PLAN.md) | Install, routine deploy, rollback, backups, go-live cut-over |
| [`../APPLICATION_GUIDE.md`](../APPLICATION_GUIDE.md) | What each screen does; built vs configured vs verified live |
| [`../../DESIGN.md`](../../DESIGN.md) | Approved design system — governs all UI work |
| [`../../PRODUCT.md`](../../PRODUCT.md) | Product purpose and constraints |
| [`../FEATURE_CATALOGUE.md`](../FEATURE_CATALOGUE.md) | The original 34-module scope |
| [`../REQUIREMENTS.json`](../REQUIREMENTS.json) | 568 requirement IDs for acceptance tracking |
| [`../IMPLEMENTATION_STATUS.md`](../IMPLEMENTATION_STATUS.md) | Implemented workflows (older; check dates) |
| [`../LIGHTWEIGHT_CORE_PLAN.md`](../LIGHTWEIGHT_CORE_PLAN.md) | Why and how Zammad was replaced by the local core |
| [`../WORK_LOG.md`](../WORK_LOG.md) | Chronological development log |

`docs/ARCHITECTURE.md`, `docs/CHANNEL_MATRIX.md` and `docs/VERIFICATION.md` were written while
Zammad was the backend and may still describe it in places. Where they disagree with this package or `DEPLOY_PLAN.md`,
the latter are current.

---

## TL;DR for the team

**What it is:** Priyo's own internal customer-support application — tickets, conversations, customers, knowledge,
operations and reporting, plus a customer portal and a website chat widget. It is not a product for sale.

**Where it runs:** live in production at `https://<domain>/priyo/workspace/` since 22 December 2026, on Priyo's own
Python core and PostgreSQL ("local core"). Zammad was the backend until 15 December 2026 and was removed from the
server and the repository on 22–23 December 2026. Zammad is no longer the authority for anything.

**Open before full go-live:**
1. Channels ship switched off; no sending mailbox is connected yet, so no email (resets, notifications) goes out.
2. support@ mail stays on Zendesk until the planned cut-over (`docs/DEPLOY_PLAN.md` §8).
3. Formal acceptance of the 568 requirements is still open.
4. Off-server backups and external uptime monitoring are not set up yet.

**How to start:**
```bash
git clone <bitbucket-url-of-priyoinc/priyo-helpdesk> priyo-helpdesk   # private; ask the owner for access
cd priyo-helpdesk
cat AGENTS.md CONTINUE.md | less
python3.14 -m venv .venv                                              # any Python 3.13+
.venv/bin/python -m pip install -r services/bridge/requirements-dev.txt
npm --prefix apps/workspace ci
npm --prefix apps/workspace run build
.venv/bin/python scripts/run_local_core.py --sample --data /tmp/priyo-dev
# open http://127.0.0.1:8200/priyo/workspace/ and use the printed set-password link
```

---

## Stack at a glance

| Component | Technology |
|---|---|
| Application server ("bridge") | Python 3.13+ (image: python 3.13-slim), FastAPI 0.165, SQLAlchemy 2.1, Uvicorn |
| Helpdesk core | `services/bridge/priyo_bridge/core/` — users, roles, departments, tickets, messages, mail, channels, sign-in, knowledge, Zendesk import |
| Database | PostgreSQL 17 (SQLite for the laptop runner and most tests) |
| Workspace UI | React 19 + TypeScript + Vite 7 (`apps/workspace`) |
| Edge | Caddy 2.10 |
| Attachment scanning | ClamAV 1.5 (optional Compose profile `attachment-scan`) |
| Containers | Docker Compose: `deploy/compose.priyo.yml` (+ `deploy/compose.behind-proxy.yml`) |
| Icons / fonts | Lucide React / Manrope Variable |
| Design system | `DESIGN.md` → `design-tokens.css`, `design-system.css` |

---

## Code repository

Private Bitbucket repository `priyoinc/priyo-helpdesk`; branch `main` is production. Every push needs the owner's
approval. Deploys go to the server as a git bundle made from `main`, then `scripts/deploy_local_core.sh`
(`docs/DEPLOY_PLAN.md` §4).

---

## Last recorded checks (23 December 2026, from `CONTINUE.md`)

| Check | Result |
|---|---|
| `npm --prefix apps/workspace test` | 450 passed |
| `npm --prefix apps/workspace run build` | OK |
| Scoped `pytest` runs | passed (60 and 290 tests in the two latest runs) |
| `scripts/test_postgres.py <5 test files>` | 58 passed |
| Image build + `scripts/smoke_bridge.py` | PASS |
| `scripts/test_scanner_profile.py` | timed out waiting for ClamAV signatures (configuration part OK) |
| Production after deploy | health ready, schema revision 10, no log errors |

Numbers change with every round; `CONTINUE.md` has the current ones.
