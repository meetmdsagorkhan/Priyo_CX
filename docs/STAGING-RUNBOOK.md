# Staging runbook

Updated 23 December 2026 for the local core (`BRIDGE_CORE_BACKEND=local`, schema revision 10).

How to bring up a disposable staging copy of the current stack, what to test on it, how to remove it, and the
checklist before a production deploy. [DEPLOY_PLAN.md](DEPLOY_PLAN.md) is authoritative for production; where this
file and the deploy plan differ, the deploy plan wins.

**There is no standing staging server.** The earlier staging host was switched off on 22 December 2026. A staging
run is a disposable Compose project on any Docker host, with its own folder, its own `.env` and its own project name.

**Rules**

- Use a host that does **not** run production. The application image is always tagged `priyo-cx/bridge:0.3.0`
  (fixed in `deploy/compose.priyo.yml`, whatever the project name), so building staging on the production host
  replaces the image production restarts from.
- On a shared host, touch only the staging project: always pass `-p <project>`, never stop or remove other
  projects' containers, images or volumes.
- Staging starts empty. Never copy production `.env` or secrets to it. Do not connect real customer mailboxes or
  channel accounts; use test accounts only.
- A staging pass is not production approval. Nothing goes to production without the owner's approval.

---

## 1. What you need

- A Docker host with the Compose plugin and git; 2 vCPU, 4 GB RAM (about 1 GB without the virus scanner), 20 GB
  free disk (`scripts/priyo preflight` refuses less than 3 GiB available RAM or 20 GiB free disk).
- A staging host name `<staging-domain>` whose DNS points at the host. It must be served over HTTPS: the
  application's public origin is always `https://<staging-domain>` and its sign-in cookie is `Secure`, so plain
  HTTP or a bare IP address does not work.
- Either free ports 80/443 (the edge gets its own certificate), or a host nginx that terminates HTTPS and forwards
  to a loopback port (as in production, [DEPLOY_PLAN.md](DEPLOY_PLAN.md) §3 step 3).

## 2. Get the code

Into a folder of its own, not the production folder:

```bash
git clone <bitbucket-url-of-priyoinc/priyo-helpdesk> ~/priyo_staging   # or: git clone priyo.bundle ~/priyo_staging
cd ~/priyo_staging
git checkout <commit to test>
git rev-parse --short HEAD        # record it
git status --short                # must be empty
```

## 3. Configure `.env`

```bash
python3 scripts/priyo init --domain <staging-domain> --email <ops-email>
```

`init` copies `.env.example`, fills in the host name and e-mail, generates every secret (including
`BRIDGE_CORE_SECRET_KEY`), writes `.env` with mode 0600 and refuses to overwrite an existing `.env`. Then edit `.env`:

| Variable | Staging value |
|---|---|
| `COMPOSE_PROJECT_NAME` | `priyo-staging` (any name not used on the host; the example's `priyo-cx` is production's) |
| `BRIDGE_CLAMD_HOST` | `priyo-clamd` to test attachments (without a scanner no file is accepted) |
| `PRIYO_BEHIND_PROXY` | `true` only if a host nginx terminates HTTPS |
| `PRIYO_PROXY_PORT` | behind a proxy: a loopback port nothing else on the host uses (production uses 8480) |
| `PRIYO_HTTP_PORT`, `PRIYO_HTTPS_PORT` | direct HTTPS: 80 and 443 |

Check the result:

```bash
python3 scripts/priyo validate                       # Compose configuration is valid
docker compose --project-directory . --env-file .env -f deploy/compose.priyo.yml config | head -1
                                                     # must print: name: priyo-staging
python3 scripts/priyo preflight                      # secrets, host name, .env mode, memory, disk
```

A preflight problem is a stop, not a warning to waive.

## 4. Start it

```bash
python3 scripts/priyo up        # preflight, then: docker compose up --detach --build --wait --wait-timeout 900
python3 scripts/priyo status    # every service running; priyo-migrate exited (0)
docker logs priyo-staging-priyo-migrate-1 | tail -1    # "Bridge schema revision 10 is ready."
```

`scripts/priyo` adds `deploy/compose.behind-proxy.yml` when `PRIYO_BEHIND_PROXY=true` and the scanner profile when
`BRIDGE_CLAMD_HOST=priyo-clamd`. A `--wait` timeout is a failed start: read `python3 scripts/priyo logs` first.

Do not use `scripts/deploy_local_core.sh` or `scripts/backup_local_core.sh` without settings here: both assume the
production project name (`priyo-cx-priyo-db-1`, `priyo-cx-priyo-bridge-1`). For a staging backup set the container
and folder: `DB_CONTAINER=priyo-staging-priyo-db-1 BACKUP_DIR=~/backups/priyo_staging scripts/backup_local_core.sh`.
`python3 scripts/priyo backup` does this for you (it takes the project name from `.env`), but still writes to the
default folder unless `BACKUP_DIR` is set.

## 5. First administrator

```bash
docker exec priyo-staging-priyo-bridge-1 python -m priyo_bridge.core.admin create-admin \
  --email <admin-email> --name "<name>" --agent
```

It prints a set-password link (valid 48 hours, works once). The same module has `invite` (new link), `unlock`
(after too many wrong passwords) and `service-token`.

## 6. What to test

Record each result with the commit.

- [ ] `curl -s https://<staging-domain>/priyo/health/ready` →
      `{"status":"ready","schema_revision":10,"core_backend":"local"}`.
- [ ] `docker ps --filter label=com.docker.compose.project=priyo-staging`: bridge and worker `healthy`;
      `docker logs --since 10m priyo-staging-priyo-bridge-1 | grep -c Traceback` → 0.
- [ ] `curl -sI https://<staging-domain>/priyo/workspace/`: valid certificate for the staging name,
      `Strict-Transport-Security: max-age=31536000`, `X-Content-Type-Options: nosniff`.
- [ ] Sign in with the set-password link; turn on two-step sign-in for the administrator.
- [ ] Setup › Helpdesk › Staff: add a test agent (role **Agent**); sign in as them in a second browser.
- [ ] Tickets: create, reply, add a private note, assign, close, reopen. A private note is never shown to the
      customer.
- [ ] Customer portal and help centre (`https://<staging-domain>/help`): a test customer sees only their own requests.
- [ ] Attachments (scanner on): a normal file is accepted; the EICAR test file is refused. Scanner state:
      `curl -H "Authorization: Bearer <BRIDGE_OPERATOR_TOKEN>" https://<staging-domain>/priyo/ops/scanner/status`.
- [ ] Channels: only test accounts (a test sending mailbox, website chat on a test page). Check the send log shows
      `sent`, and that an uncertain send is not retried by itself.
- [ ] Live updates: a reply made in one browser appears in the other without reloading.
- [ ] Backup and restore: run the restore rehearsal in [UPGRADE-RESTORE-REHEARSAL.md](UPGRADE-RESTORE-REHEARSAL.md)
      §B against a staging backup.

## 7. Tear it down

Stop, keeping data:

```bash
python3 scripts/priyo stop
```

Remove the staging project and its volumes (staging data only). First confirm the name, then list what will go:

```bash
P=priyo-staging
C="docker compose -p $P --project-directory . --env-file .env -f deploy/compose.priyo.yml --profile attachment-scan"
docker ps -a --filter label=com.docker.compose.project=$P --format '{{.Names}}'
docker volume ls --filter label=com.docker.compose.project=$P --format '{{.Name}}'
$C down --volumes                   # removes only this project's containers, network and volumes
```

Add `-f deploy/compose.behind-proxy.yml` to `C` if staging ran behind a proxy. Every name listed must start with
`priyo-staging`; if any does not, stop. Never run `down --volumes` with the production project name or in the
production folder. Then delete `~/priyo_staging/.env` and any staging backups, and remove the host nginx site if
one was added.

---

## 8. Before a production deploy

- [ ] The owner has approved this deploy (and, separately, each push to Bitbucket).
- [ ] Checks pass on the laptop (Python 3.13+, Node.js 22, development dependencies installed):
  - `.venv/bin/python -m pytest -q <test files for the change>` plus `tests/test_foundation.py`. Never the whole
    suite with `-n logical`.
  - `.venv/bin/python scripts/test_postgres.py <test files>`. With no paths it runs the whole suite and hits its
    15-minute limit.
  - `npm --prefix apps/workspace test`, `npm --prefix apps/workspace run build`,
    `npm --prefix apps/workspace run check:design`.
  - `docker build -f services/bridge/Dockerfile -t priyo-cx/bridge:0.3.0 .` then
    `.venv/bin/python scripts/smoke_bridge.py`.
  - Scanner changes: `scripts/test_clamd.py` and `scripts/test_scanner_profile.py` (the latter can time out while
    ClamAV downloads signatures; that is a signature-download failure, not a pass).
- [ ] A staging run (§4–§6) passed on the same commit when the change touches migrations, Compose, the edge,
      sign-in, channels or attachments.
- [ ] A new migration: a restore rehearsal is recorded and a fresh backup exists, because there is no downgrade.
- [ ] `BRIDGE_CORE_SECRET_KEY` has a copy outside the server.
- [ ] Deploy with `scripts/deploy_local_core.sh` ([DEPLOY_PLAN.md](DEPLOY_PLAN.md) §4); note the commit, backup file
      and rollback image; run the five-minute checks there.
