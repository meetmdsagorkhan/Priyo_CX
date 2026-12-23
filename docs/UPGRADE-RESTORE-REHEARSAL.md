# Image upgrade and restore rehearsal

Updated 23 December 2026 for the local core (`BRIDGE_CORE_BACKEND=local`, schema revision 10).

How to move a pinned image to a newer release, and how to prove a backup restores, in a disposable Compose project.
[DEPLOY_PLAN.md](DEPLOY_PLAN.md) is authoritative for production deploy, backup (§6) and rollback (§5).

**Status:** a restore was rehearsed on 21 December 2026 on a throwaway PostgreSQL 17 with a revision-10 database
(DEPLOY_PLAN.md §6). It has **not** been rehearsed with production-size data; do §B once real tickets exist.

**Rules**

- Never pin `latest`. Every image is pinned by tag **and** digest.
- Take a backup before any upgrade. Migrations only go forward; going back past one means restoring a backup.
- Rehearse in a disposable project with its own name (`-p`), never in the production project.
- Never delete a data-bearing volume of a real install; never stop or remove other projects' containers.

---

## A. Upgrade a pinned image

### Where each pin lives

| Image | Pinned in | Record in `deploy/images.lock.json` |
|---|---|---|
| PostgreSQL (`postgres:17.12-alpine`) | `.env.example` `POSTGRES_VERSION` (tag@digest), the server's `.env`, the fallback tag in `deploy/compose.priyo.yml` | `postgresql` |
| Caddy (`caddy:2.10.2-alpine`) | `.env.example` `CADDY_IMAGE` (tag@digest), the server's `.env`, the fallback in `deploy/compose.priyo.yml` | `caddy` |
| Python base (`python:3.13-slim`) | `services/bridge/Dockerfile`, two `FROM` lines | `python` |
| Node base (`node:22-slim`) | `services/bridge/Dockerfile`, first `FROM` line | `node` |
| ClamAV (`clamav/clamav:1.5`) | `deploy/compose.priyo.yml` `priyo-clamd` image; `IMAGE` in `scripts/test_clamd.py` | `clamav` |

`tests/test_foundation.py` checks that `.env.example`, the Dockerfile and the scanner service match the lock file.

### Resolve digests

`scripts/lock_images.py` asks Docker Hub for the current digest of each tag (no layers pulled, nothing started) and
rewrites `deploy/images.lock.json`. It has no options: the tags are the `IMAGES` list at the top of the script, so
edit that list to change a tag.

```bash
python3 scripts/lock_images.py
git diff deploy/images.lock.json
```

Known gaps in the script:

- It covers postgresql, caddy, python and node only, and rewrites the whole file, so the `clamav` entry is
  **dropped**. Put it back from `git diff` (or update it by hand when upgrading ClamAV; one way to read a digest is
  `docker buildx imagetools inspect clamav/clamav:<tag>`).
- It does not edit `.env.example`, the Dockerfile or the Compose file. Copy each new `tag@digest` there by hand.

### Steps

1. Read the release notes for the new version (breaking changes, security fixes).
2. Update the tag in `scripts/lock_images.py` if it changes, run it (it keeps the `clamav` entry), copy the new pins
   to the files in the table.
3. Run the checks for that image (and the normal checks, [STAGING-RUNBOOK.md](STAGING-RUNBOOK.md) §8):

   | Image | Checks |
   |---|---|
   | any | `.venv/bin/python -m pytest -q tests/test_foundation.py` |
   | PostgreSQL | `.venv/bin/python scripts/test_postgres.py <test files>` (it uses the locked image) and a restore rehearsal (§B) on the new image |
   | Caddy | a staging run; `curl -sI` shows the security headers; live updates arrive |
   | Python / Node | `docker build -f services/bridge/Dockerfile -t priyo-cx/bridge:0.3.0 .`, `.venv/bin/python scripts/smoke_bridge.py`, `npm --prefix apps/workspace test`, `run build`, `run check:design` |
   | ClamAV | `.venv/bin/python scripts/test_clamd.py`, `.venv/bin/python scripts/test_scanner_profile.py` |

4. Run a staging copy on the new pins ([STAGING-RUNBOOK.md](STAGING-RUNBOOK.md)).
5. With the owner's approval: commit, push, and on the server put the new `POSTGRES_VERSION` / `CADDY_IMAGE` in
   `.env` (it is not in git), then `scripts/deploy_local_core.sh`. It backs up first; Compose pulls the new image and
   recreates that container. Check health as in DEPLOY_PLAN.md §4.

**PostgreSQL major version (17 → 18):** not an image swap. A newer major version cannot open the old data directory.
It needs a dump, a new empty volume on the new version and a restore, rehearsed first with §B. No script for this
exists yet. Check the new image's notes on its data path before changing the volume mount.

**Rollback of an image upgrade:** put the old pin back (`.env` or the Dockerfile), `up -d` again. For PostgreSQL this
is only safe for a minor-version change; after a major-version move, go back by restoring the pre-upgrade backup.

---

## B. Restore rehearsal

Proves that a backup from `scripts/backup_local_core.sh` comes back as a working database at schema revision 10,
and measures how long it takes. **There is no restore script in `scripts/`**: the steps below are by hand.
Check the file first with `python3 scripts/verify_backup.py <file>.dump` (compares it with its `.sha256`).

### Before you start

- A backup: `priyo_bridge-<UTC time>.dump` and its `.sha256` (nightly in `~/backups/priyo_cx-nightly` on the server,
  or by hand: `scripts/backup_local_core.sh`).
- Straight after taking it, record row counts on the source (read-only; save the output as `counts-source.txt`):

  ```bash
  Q="SELECT table_name, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text FROM information_schema.tables WHERE table_type = 'BASE TABLE' AND table_schema NOT IN ('pg_catalog', 'information_schema') ORDER BY 1"
  docker exec priyo-cx-priyo-db-1 psql -U postgres -d priyo_bridge -Atc "$Q" > counts-source.txt
  ```

- A folder for the rehearsal with the **same commit** as the source, e.g. `~/priyo_rehearsal`, and its own `.env`
  (`python3 scripts/priyo init --domain <rehearsal-domain> --email <ops-email>`), with
  `COMPOSE_PROJECT_NAME=priyo-rehearsal` and the same `POSTGRES_VERSION` as the source (or the new one, when
  rehearsing a PostgreSQL upgrade).
- To prove the separate copy of `BRIDGE_CORE_SECRET_KEY` works, put that copy in the rehearsal `.env`. Otherwise
  leave the generated key: stored mailbox and channel secrets then show as unreadable, which is expected.
- The application image `priyo-cx/bridge:0.3.0` for that commit. On the production host it already exists: do not
  build there (the tag is shared with production). Elsewhere, build it from the same commit.

### Steps

The worker and the edge are **never started** in a rehearsal: the worker fetches mail and sends queued replies,
webhooks and messenger messages, and the restored database holds real channel settings.

```bash
cd ~/priyo_rehearsal
P=priyo-rehearsal
C="docker compose -p $P --project-directory . --env-file .env -f deploy/compose.priyo.yml"
$C config | head -1                                  # must print: name: priyo-rehearsal

# 1. Check the file
(cd <backup folder> && sha256sum -c priyo_bridge-<UTC time>.dump.sha256)

# 2. Empty database (the init script creates the priyo_bridge role and an empty priyo_bridge database)
date -u +%FT%TZ                                      # restore start
$C up -d --wait priyo-db

# 3. Restore before the migration runs
docker exec -i $P-priyo-db-1 pg_restore -U postgres -d priyo_bridge --no-owner --role=priyo_bridge \
  --exit-on-error < <backup folder>/priyo_bridge-<UTC time>.dump
echo "pg_restore exit: $?"

# 4. Migration and application only (no worker, no edge)
$C up -d --wait --no-build priyo-bridge              # starts priyo-migrate first
docker logs $P-priyo-migrate-1 | tail -1             # "Bridge schema revision 10 is ready."
docker exec $P-priyo-bridge-1 python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8100/health/ready').read().decode())"
date -u +%FT%TZ                                      # restore end

# 5. Compare
docker exec $P-priyo-db-1 psql -U postgres -d priyo_bridge -Atc "$Q" > counts-restored.txt   # same $Q as above
diff counts-source.txt counts-restored.txt && echo "counts identical"
```

Counts differ only if the source changed between the backup and the count; a table with rows in the source and none
in the restore is a failure. To also check sign-in and a ticket in a browser, use a staging host with HTTPS
([STAGING-RUNBOOK.md](STAGING-RUNBOOK.md)) with channels left off, not this project.

### Tear down

The rehearsal volume is a copy of customer data: remove it the same day.

```bash
docker ps -a --filter label=com.docker.compose.project=$P --format '{{.Names}}'
docker volume ls --filter label=com.docker.compose.project=$P --format '{{.Name}}'   # every name starts with priyo-rehearsal
$C down --volumes
rm .env counts-source.txt counts-restored.txt        # and any copied dump
```

If a listed name does not start with `priyo-rehearsal`, stop. Never run this with the production project name or in
the production folder.

### Proof to record

Keep in the operator notes (not in this public file):

| Item | Value |
|---|---|
| Date, host (`<server>` or other), operator | |
| Commit and image pins (`deploy/images.lock.json`) | |
| Backup file name, size, `sha256sum -c` result | |
| `pg_restore` exit code | |
| Migration last line; `/health/ready` output (`schema_revision` 10) | |
| Row counts: tables compared, differences and why | |
| Secret key copy tested? (yes / no) | |
| Restore time (start → ready) | |
| Data loss window: backup age at restore (nightly → up to 24 h) | |
| Teardown done (containers and volumes listed, then removed) | |

---

## C. Missing in the repository

- No restore script; §B is manual.
- `scripts/lock_images.py` re-resolves postgres, caddy, python and node only (ClamAV is kept as is) and does not
  update the files that use the pins.
- `scripts/deploy_local_core.sh` and `scripts/backup_local_core.sh` assume the production project name
  (`priyo-cx-…` containers); the backup script accepts `DB_CONTAINER` and `BACKUP_DIR`, the deploy script has no
  such setting.
- No script for a PostgreSQL major-version upgrade.
