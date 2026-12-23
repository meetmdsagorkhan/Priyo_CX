# Priyo Helpdesk — deploy plan

21 December 2026 · version 0.3.0 · schema revision 10 · local core (`BRIDGE_CORE_BACKEND=local`)

How to install, update, back up, restore and roll back Priyo Helpdesk, and the plan for retiring Zammad and moving
support@priyo.com off Zendesk. What the application does is in [APPLICATION_GUIDE.md](APPLICATION_GUIDE.md).
Server addresses, accounts and the dated history of each deploy are kept in the private operator notes
(`CONTINUE.md`), not here: this file is part of the public source download.

**Rules that apply to every step**

- Nothing goes to production without the owner's approval. Each push to GitHub also needs the owner's approval.
- Back up before every deploy. Migrations only go forward; a rollback past a migration means restoring the backup.
- Never delete a data-bearing Docker volume to "fix" startup.
- On a shared server, stop only Priyo's own containers.
- Run deploy commands in the foreground in one SSH session (the current host has cut sessions that leave
  background jobs and rapid reconnects).

---

## 1. What runs

| Container | Image | Job | Data |
|---|---|---|---|
| `priyo-db` | postgres 17 (pinned) | the database | volume `priyo-db-data` — **everything** (tickets, messages, customers, files) |
| `priyo-migrate` | `priyo-cx/bridge:0.3.0` (built here) | runs once per start: brings the schema to revision 10, refuses to go backwards | — |
| `priyo-bridge` | same | the application on port 8100 (internal only), including the SLA/automation background loop; health `/health/ready` | — |
| `priyo-worker` | same | outbox, mail fetch, messengers, webhooks, import; heartbeat health check | — |
| `priyo-edge` | Caddy 2.10 (pinned) | forwards `/priyo/*`, `/help` and `/ws` to the bridge (which serves the workspace) and redirects other addresses to it; behind a host proxy it listens on `127.0.0.1:8480` | — |
| `priyo-clamd` | ClamAV 1.5 (pinned, profile `attachment-scan`) | scans every file; signatures updated 12×/day | volume `priyo-clamav-data` |

Compose files:

1. `deploy/compose.priyo.yml` — the whole stack. Requires `BRIDGE_CORE_SECRET_KEY`; gives the database 1 GB and
   protects it from the out-of-memory killer; creates the application's database role on a new, empty volume.
2. `deploy/compose.behind-proxy.yml` — only when the host already runs an HTTPS proxy (`PRIYO_BEHIND_PROXY=true`):
   loopback port, memory/CPU caps, trusts the host proxy's `X-Forwarded-For`.

(Until 23 Dec 2026 a Zammad base file and `compose.local-core.yml` were layered too; both are gone.)

`scripts/deploy_local_core.sh` picks the right files and the scanner profile from `.env`.

### Server size

For 10–15 agents: 2 vCPU, 4 GB RAM (about 1 GB without the scanner, plus up to 2.5 GB for ClamAV), 40 GB disk plus
room for backups. Docker Engine with the Compose plugin, git. Ubuntu 22.04/24.04 tested.

---

## 2. Configuration (`.env`)

Start from `.env.example`. Never commit `.env`. Values marked secret are generated (`openssl rand -hex 32`).

| Variable | Required | Secret | Purpose |
|---|---|---|---|
| `PRIYO_DOMAIN` | yes | | public host name; production is `helpdesk.priyospace.com` |
| `ACME_EMAIL` | yes | | certificate contact (direct HTTPS only) |
| `PRIYO_BEHIND_PROXY` | | | `true` when a host proxy terminates HTTPS |
| `PRIYO_PROXY_PORT` | | | loopback port for the host proxy (default 8480) |
| `BRIDGE_CORE_BACKEND` | yes | | `local` |
| `BRIDGE_CORE_SECRET_KEY` | yes (local) | **yes** | encrypts mailbox, channel and two-step secrets. **Not in the database backup: keep a copy somewhere separate and safe.** Losing it means re-entering every mailbox/channel password and resetting two-step sign-in. |
| `BRIDGE_DB_PASS`, `BRIDGE_DB_ADMIN_PASS` | yes | yes | database passwords |
| `BRIDGE_WEBHOOK_SECRET`, `BRIDGE_OPERATOR_TOKEN` | yes | yes | 32+ characters; the operator token protects `/priyo/ops/*` |
| `BRIDGE_CLAMD_HOST` | recommended | | `priyo-clamd` turns attachment scanning on (without it no file is accepted) |
| `BRIDGE_ORGANIZATION_TIMEZONE` | | | default `Asia/Dhaka` |
| `BRIDGE_MANAGER_ROLE_IDS` | | | extra manager roles, default `[]` |
| `PRIYO_DB_MEM_LIMIT`, `PRIYO_CLAMD_MEM_LIMIT` | | | memory caps (1g, 2560m) |

Everything about channels and providers (mailboxes, WhatsApp, Meta, Telegram, website chat, webhooks, API tokens)
is set in the application's Setup screens, not in `.env`.

---

## 3. First installation (a new server)

1. Install Docker and git; create the project folder, e.g. `~/priyo_cx`; put the code there (`git clone`, or a git
   bundle: `git clone priyo.bundle priyo_cx`).
2. `cp .env.example .env`, fill it in (§2). Generate secrets. Store `BRIDGE_CORE_SECRET_KEY` in the password manager.
3. If the host has its own nginx on 443: set `PRIYO_BEHIND_PROXY=true` and add a site that forwards to
   `127.0.0.1:8480` with `proxy_set_header Host $host`, `X-Forwarded-For $proxy_add_x_forwarded_for`,
   `X-Forwarded-Proto $scheme`, WebSocket upgrade (`Upgrade`/`Connection`), `client_max_body_size 55M`,
   `proxy_read_timeout 300s`, and no buffering for `/priyo/cx/desk/stream`. Get a certificate (certbot).
4. `scripts/deploy_local_core.sh` (on the first run there is no database or image yet, so it skips the backup and the
   rollback tag).
5. Create the first administrator:
   `docker exec priyo-cx-priyo-bridge-1 python -m priyo_bridge.core.admin create-admin --email you@priyo.com --name "Your Name" --agent`
   and open the printed set-password link (48 hours, once).
6. Install the nightly backup (§6) and external monitoring (§9).
7. In Setup: departments and staff (Setup › Helpdesk › Staff, each person needs **Agent**; administrators **Admin +
   Agent**), business hours, then channels one at a time (§8).

---

## 4. Routine deploy

**Before:** the owner has approved the deploy; all checks pass on the laptop:

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/test_postgres.py
npm --prefix apps/workspace test
npm --prefix apps/workspace run build
npm --prefix apps/workspace run check:design
```

**Send the code.** The source of truth is the private Bitbucket repository `priyoinc/priyo-helpdesk`, branch `main`
(push there first, with the owner's approval). The server has no Bitbucket access, so the code goes as a git bundle
from the laptop's `main`:

```bash
git bundle create /tmp/priyo.bundle <commit-on-server>..main
scp /tmp/priyo.bundle <server>:/tmp/
```

**On the server, in one foreground SSH session:**

```bash
cd ~/priyo_cx
git bundle verify /tmp/priyo.bundle
git fetch -q /tmp/priyo.bundle main && git merge --ff-only FETCH_HEAD   # the server's checkout branch is named lightweight-core
scripts/deploy_local_core.sh
rm /tmp/priyo.bundle
```

The script backs up first (and stops if the backup fails), keeps the running image as
`priyo-cx/bridge:rollback-<old commit>`, builds, starts (the migration runs first), waits for the bridge to be
healthy and restarts the edge.

**After — check (5 minutes):**

- `https://<domain>/priyo/health/ready` → `{"status":"ready","schema_revision":10,"core_backend":"local"}`.
- `docker ps`: bridge and worker `healthy`; `docker logs --since 10m priyo-cx-priyo-bridge-1 | grep -c Traceback` → 0.
- `docker logs priyo-cx-priyo-migrate-1 | tail -1` → "Bridge schema revision 10 is ready."
- Sign in; open a ticket; the changed screens show (reload the browser once to get the new bundle).
- Note the deploy (commit, time, backup file, rollback image) in the operator notes.

---

## 5. Rollback

**Code only (no migration in the deploy — the usual case):**

```bash
cd ~/priyo_cx
git checkout <previous commit>            # or: git reset --hard <previous commit> on the deploy branch
docker tag priyo-cx/bridge:rollback-<previous commit> priyo-cx/bridge:0.3.0
docker compose <same files as the deploy> up -d      # no --build
docker compose <same files> restart priyo-edge
```

**After a migration (schema revision changed):** stop bridge and worker, restore the pre-deploy backup (§6), then the
code-only steps above. There is no downgrade migration.

---

## 6. Backups and restore

**What to back up:** the `priyo_bridge` database (everything, files included) and, separately and once,
`BRIDGE_CORE_SECRET_KEY` and `.env`.

**Nightly (to install on the server — needs the owner's approval):**

```bash
sudo cp deploy/systemd/priyo-backup.service deploy/systemd/priyo-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now priyo-backup.timer
systemctl list-timers priyo-backup.timer
```

It runs `scripts/backup_local_core.sh` at 02:30 Dhaka time: `pg_dump -Fc`, checks the dump with
`pg_restore --list`, writes a `.sha256`, keeps 14 days in `~/backups/priyo_cx-nightly`.

**Off the server:** a backup on the same disk does not survive losing the server. Set `OFFSITE_COMMAND` in the
service (for example `rclone copy "$FILE" remote:priyo-backups/` to object storage, or `scp` to another machine)
once a destination is chosen — an owner decision. Until then, copy a recent dump off the server by hand weekly.

**By hand:** `scripts/backup_local_core.sh` (also run by every deploy).

**Restore** (into a fresh, empty database; the application stopped):

```bash
C="docker compose <same files as the deploy>"
$C stop priyo-bridge priyo-worker priyo-edge
docker exec priyo-cx-priyo-db-1 psql -U postgres -c "ALTER DATABASE priyo_bridge RENAME TO priyo_bridge_before_restore"
docker exec priyo-cx-priyo-db-1 createdb -U postgres -O priyo_bridge priyo_bridge
docker exec -i priyo-cx-priyo-db-1 pg_restore -U postgres -d priyo_bridge --no-owner --role=priyo_bridge --exit-on-error < backup.dump
$C up -d                                   # the migration accepts the restored revision and continues
$C restart priyo-edge
```

Keep `priyo_bridge_before_restore` until the restore is confirmed, then drop it. The same `BRIDGE_CORE_SECRET_KEY`
must be in `.env`, or stored secrets cannot be read (mail then shows `secret_unreadable`).

**Rehearsed on 21 Dec 2026** on a throwaway PostgreSQL 17 with a revision-10 database: backup script → checksum
check → restore into an empty database → identical row counts in every table → the migration accepted the restored
database. **Not yet rehearsed on the production server or with production-size data**; do that once, on a
throwaway Compose project, before go-live (it also gives real restore times).

---

## 7. Retire the old Zammad containers on the current server (one-time, needs approval)

**Done 22 December 2026** (owner: archive, then remove): final Zammad database dump, file storage and its own backups
are in `~/backups/priyo_cx-final-20261222/` on the server; the ten containers, five volumes and the images are removed.
The Zammad Compose files themselves were removed from the repository on 23 Dec 2026, so the steps below are
historical only.

Since 15 Dec 2026 production runs on the local core, but the ten Zammad containers (Rails, Elasticsearch, Postgres,
Redis, memcached, nginx, websocket, scheduler, backup, init) are still running and use roughly 4.5 GB of memory on a
shared host, and each deploy without `compose.local-core.yml` started them again.

1. Take a final backup of the Zammad database for the record (the Zammad backup container's latest file, or
   `docker exec priyo-cx-zammad-postgresql-1 pg_dumpall -U postgres > zammad-final.sql`), and copy it off the server.
2. Stop them, keeping their volumes:
   ```bash
   docker compose <deploy files incl. compose.local-core.yml> --profile zammad stop \
     zammad-nginx zammad-railsserver zammad-websocket zammad-scheduler zammad-backup \
     zammad-elasticsearch zammad-postgresql zammad-redis zammad-memcached
   ```
3. Check the helpdesk still works (§4 checks). From now on deploy only with `scripts/deploy_local_core.sh`.
4. Removing the stopped containers and the Zammad volumes is a separate decision, after the final backup is verified
   and kept off the server.

---

## 8. Go-live: channels and the Zendesk cut-over

support@priyo.com stays on Zendesk until this plan's last step. Every connection ships switched off.

| Step | What | Proof before the next step |
|---|---|---|
| 1 | Add a **test sending mailbox** (not support@priyo.com) in Setup › Channels › Email. Password reset, notifications and satisfaction emails start working. | A reset email and a reply reach a real inbox; the send log shows `sent`. |
| 2 | Turn on website chat on a test page; then other channels one by one (WhatsApp, Messenger, Instagram, Telegram) with the provider accounts. | A real message in and a reply out per channel. |
| 3 | Final Zendesk import (Setup › Import): customers, organisations, tickets, conversations, files. Read-only on Zendesk. | Counts match; spot-check 20 tickets. |
| 4 | Agent training; staff accounts with Agent role; two-step sign-in for administrators. | Every agent signs in and handles a test ticket. |
| 5 | **Cut-over** (agreed date, quiet hour): point support@priyo.com's mail to the helpdesk mailbox (IMAP fetch or forwarding), add it in Setup › Channels › Email as live, run a last import of tickets created since step 3, put Zendesk in read-only use. | Customer mail arrives as tickets; replies arrive at customers. |
| 6 | Watch for a week: send log (uncertain/failed), SLA board, backups. Keep Zendesk read-only for reference. | — |

---

## 9. Monitoring and upkeep

- **External uptime check** (to set up — owner's choice of service): `https://<domain>/priyo/health/ready` every
  minute; alert when not `ready`.
- **Scanner signatures:** `curl -H "Host: <domain>" -H "Authorization: Bearer $BRIDGE_OPERATOR_TOKEN" http://127.0.0.1:8480/priyo/ops/scanner/status`
  (on the server); alert when signatures are older than 2 days — stale signatures block every upload after 7 days.
- **Send log:** Setup › Channels shows queued, uncertain and failed sends; an uncertain send needs a person to decide
  (it is never resent automatically).
- **Disk:** `df -h`, `docker system df`. Prune old images monthly: keep the current and the last two
  `rollback-*` tags; `docker image prune` removes dangling layers. Backups prune themselves after 14 days.
- **Logs:** Docker keeps 5 × 20 MB per container.
- **Docker restarts** containers that stop, not containers that are "unhealthy": the uptime check is what notices a
  hung bridge or worker.

---

## 10. Open items (owner decisions or not yet done)

| Item | Status |
|---|---|
| Nightly backup timer on the server | installed on the current server 21 Dec 2026; first manual run succeeded |
| Off-server backup destination | Google Drive chosen; waiting for the owner to prepare it (backups stay on the server until then) |
| Copy of `BRIDGE_CORE_SECRET_KEY` in a password manager | **new key generated at go-live 22 Dec 2026**; owner to keep a copy (read it from `~/priyo_cx/.env` on the server) |
| Retire Zammad containers (§7) | done 22 Dec 2026 (archived, then removed) |
| External uptime monitoring | needs a choice of service |
| Restore rehearsal on the server with real data size | to do once real tickets exist (production started empty 22 Dec 2026) |
| Code repository | private Bitbucket `priyoinc/priyo-helpdesk` (project Priyo System), pushed 23 Dec 2026; branches `main` (production) and `deploy-20261214` (history). Each push needs the owner's approval |
| Sending mailbox, channel provider accounts, cut-over date | owner |
| Host nginx: `proxy_buffering off` for `/priyo/cx/desk/stream` (live updates) | the current site config has no such line; check live updates still arrive promptly, add it if not |
