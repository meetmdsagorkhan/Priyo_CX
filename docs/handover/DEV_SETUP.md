# Priyo Helpdesk — Developer Setup Guide

Updated 23 December 2026 for the local core.

Covers local development, running the application on a laptop without Docker, the checks, and the Docker smoke
test. Server installation, deploys, backups and rollback are in [`docs/DEPLOY_PLAN.md`](../DEPLOY_PLAN.md).

---

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.13 or later | The production image uses 3.13; `python3.14` works. Plain `python3` may be older — check |
| Node.js | 22 | npm comes with it |
| Docker Engine + Compose plugin | recent | Only for the image build, smoke test and PostgreSQL tests |
| Git | any recent | |

**OS:** Linux recommended; macOS works; on Windows use WSL2 (or the PowerShell notes below).

---

## 1. Get the code

The code lives in the private Bitbucket repository `priyoinc/priyo-helpdesk`; ask the owner for access.

```bash
git clone <bitbucket-url-of-priyoinc/priyo-helpdesk> priyo-helpdesk
cd priyo-helpdesk
git checkout main          # main = production
less AGENTS.md CONTINUE.md # owner rules, then the latest checkpoints
```

---

## 2. Python environment

```bash
# A fresh virtual environment — never copy one from another machine
python3.14 -m venv .venv   # any Python 3.13 or later; plain python3 may be older
.venv/bin/python -m pip install -r services/bridge/requirements-dev.txt
```

`requirements-dev.txt` includes `requirements.txt` plus pytest, websockets and PyYAML. `pytest.ini` sets
`pythonpath = services/bridge` and the test paths (`services/bridge/tests`, `tests`).

---

## 3. Frontend environment

```bash
npm --prefix apps/workspace ci     # exact versions from package-lock.json
```

---

## 4. Checks (run after every change)

```bash
# Python — always scoped: name test files or use -k
.venv/bin/python -m pytest -q services/bridge/tests/test_core_tickets.py
.venv/bin/python -m pytest -q -k "macro or label"

# The same tests on a throwaway PostgreSQL container (pinned image from deploy/images.lock.json).
# Pass test files: with no paths it runs the whole suite and hits its 15-minute limit.
.venv/bin/python scripts/test_postgres.py services/bridge/tests/test_core_tickets.py services/bridge/tests/test_core_mail.py

# Frontend
npm --prefix apps/workspace test            # node --test apps/workspace/tests/*.test.mjs
npm --prefix apps/workspace run build       # checks design-token drift, type-checks, builds dist/
npm --prefix apps/workspace run check:design
```

**Do not run the whole Python suite in parallel (`-n logical`) against PostgreSQL** — it exhausts PostgreSQL's lock
table. Run the files your change touches (the core has its own `test_core_*.py` files) plus anything that imports
the module you changed. The latest recorded results are at the top of `CONTINUE.md`.

---

## 5. Run the application locally (no Docker)

`scripts/run_local_core.py` runs the real bridge on the local core with a SQLite database — the same code as
production, with synthetic data.

```bash
npm --prefix apps/workspace run build                 # the runner serves apps/workspace/dist
.venv/bin/python scripts/run_local_core.py --sample --data ~/priyo-dev-data
```

| Flag | Meaning |
|---|---|
| `--data <folder>` | where `core.db` and `core-secret.key` are kept between runs; without it a temporary folder is used and lost on exit |
| `--admin <email>` | administrator to create (default `admin@priyo.example`) |
| `--port <n>` | default 8200 |
| `--sample` | adds a synthetic customer and tickets (`example.invalid` addresses) |

The runner migrates the database, creates the administrator (with the Agent role) and prints a one-time
set-password link. Open it, choose a password, then use `http://127.0.0.1:8200/priyo/workspace/`.
The customer portal is `#portal`. No email is sent (no mailbox is configured); links are printed or issued from
Setup › Helpdesk › Staff › New link.

After a frontend change, run `npm --prefix apps/workspace run build` again and reload the browser.

**Older synthetic preview.** `scripts/preview_workspace.py` (bridge on :8100 + a fake native service on :8111) with
`npm --prefix apps/workspace run dev` (Vite on :5173, proxied to those ports) still exists for hot-reload UI work.
It runs the Zammad-shaped preview mode, not the local core, so prefer `run_local_core.py` for anything involving
sign-in, Setup › Helpdesk/Channels/Import or core behaviour.

---

## 6. Docker image and smoke test

```bash
docker build -f services/bridge/Dockerfile -t priyo-cx/bridge:0.3.0 .
.venv/bin/python scripts/smoke_bridge.py
```

The image builds the workspace (Node 22), packages the exact source download (`source.tar.gz`) and runs the bridge
as an unprivileged user. `smoke_bridge.py` runs the built image without network access or production data.

Optional scanner checks: `scripts/test_clamd.py`, `scripts/test_scanner_profile.py` (the latter waits for ClamAV
signatures and can time out on a slow network).

To try the whole stack locally, `scripts/priyo init --domain <domain> --email <email>`, `scripts/priyo validate`,
`scripts/priyo preflight`, `scripts/priyo up` drive `deploy/compose.priyo.yml` — use a disposable project and never
production data. Docker tests use their own named projects and must never stop unrelated containers.

---

## 7. Design tokens

If an owner-approved change to `DESIGN.md` colour tokens is made, regenerate the CSS and rebuild:

```bash
node scripts/design-tokens.mjs --write
npm --prefix apps/workspace run build
```

The build fails on token drift. Do not edit `design-system.css` or `design-tokens.css` by hand; new styles go in
`apps/workspace/src/zoho-inc26.css` (file name only).

---

## 8. Configuration

The bridge reads environment variables with the prefix `BRIDGE_` (`services/bridge/priyo_bridge/settings.py`). The
laptop runner sets them itself. On a server they come from `.env` (template `.env.example`; see
`docs/DEPLOY_PLAN.md` §2).

| Variable | Description |
|---|---|
| `BRIDGE_DATABASE_URL` | Database DSN (Compose builds it from `BRIDGE_DB_USER` / `BRIDGE_DB_PASS` / `BRIDGE_DB_NAME`) |
| `BRIDGE_CORE_BACKEND` | `local` (the code default is still `zammad` — legacy; always set `local`) |
| `BRIDGE_CORE_SECRET_KEY` | encrypts mailbox, channel and two-step secrets; not in the backup — keep a copy |
| `BRIDGE_WEBHOOK_SECRET` | 32+ characters |
| `BRIDGE_OPERATOR_TOKEN` | bearer token for `/priyo/ops/*` (machine only) |
| `BRIDGE_PUBLIC_ORIGIN` | the exact public origin; writes from any other Origin are refused |
| `BRIDGE_CLAMD_HOST` / `BRIDGE_CLAMD_PORT` | ClamAV scanner; without it no file is accepted |
| `BRIDGE_ORGANIZATION_TIMEZONE` | default `Asia/Dhaka` |

Channel and provider settings are **not** environment variables: they are entered in Setup › Channels and stored
encrypted. **Never commit `.env`**, credentials, databases or backups.

---

## 9. Schema migration

Migrations are explicit and forward-only (`services/bridge/priyo_bridge/migrate.py`, `REVISION = 10`). The API never
creates tables on start-up.

```bash
# with BRIDGE_DATABASE_URL etc. set, from the repository root
PYTHONPATH=services/bridge .venv/bin/python -m priyo_bridge.migrate
# in Compose this is the priyo-migrate container; it prints "Bridge schema revision 10 is ready."
```

A new schema change means a new revision number, an upgrade test from the previous revision on SQLite and on
PostgreSQL, and a note in `CONTINUE.md` / `AGENTS.md`. There is no downgrade; rollback is a restore.

---

## 10. Git workflow

- `main` is production; branch from it for new work.
- Keep commits coherent; end commit messages with the project's `Co-Authored-By` line when an AI assistant helped.
- **Every push to Bitbucket needs the owner's approval first.** A local commit is not a backup.
- Never force-push `main`.
- Update `CONTINUE.md` and `docs/WORK_LOG.md` at meaningful checkpoints.
- Deploys are done from `main` as a git bundle (`docs/DEPLOY_PLAN.md` §4), only with the owner's approval.

```bash
git fetch origin
git status
git log --oneline origin/main..HEAD
```

Never paste tokens or passwords into chat, files or commit messages.

---

## 11. Windows notes

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r services/bridge/requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q services/bridge/tests/test_core_tickets.py
npm --prefix apps/workspace ci
npm --prefix apps/workspace run build
```

If the machine has Python environment variables for another app: `py -3.13 -I -m venv .venv` and
`.venv\Scripts\python.exe -E -m pytest -q <test files>`.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `pytest` import errors | stale venv or Python older than 3.13 | delete `.venv`, recreate with 3.13+ |
| Build fails with token drift | `DESIGN.md` tokens changed without regenerating | `node scripts/design-tokens.mjs --write` (owner-approved changes only) |
| `Database migration is required` / revision mismatch | database not migrated | run the migration (§9) |
| Workspace shows a blank page on :8200 | `apps/workspace/dist` missing | `npm --prefix apps/workspace run build`, restart the runner |
| A write fails with 403 "Refresh the workspace…" | Origin is not `BRIDGE_PUBLIC_ORIGIN`, or `X-Priyo-Request` missing | use the exact origin the runner printed |
| An endpoint returns 503 "invalid authorization response" | an unexpected `ValueError`/`KeyError`/`TypeError` inside it, wrapped by the identity layer | call the function directly in a test to see the real error |
| A screen shows "Not built yet in the Priyo core" | that call is listed in `core/calls.py` but not implemented | implement it in the core or avoid the screen |
| `scripts/test_postgres.py` stops after 15 minutes | run without test paths | pass the test files |
| Docker test cannot find containers | Docker not running | start Docker; tests use their own named projects |
