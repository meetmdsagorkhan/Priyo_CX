# Staging deployment runbook (Phase 9)

**Status: procedure only. No staging deployment has been run.**
There is no staging host, no hostname/DNS, and no deployment access
on this VM (see blockers B1–B2 in `docs/GO-LIVE-ACCEPTANCE.md`).
This runbook is reproducible from the repo's existing tooling —
`scripts/priyo`, `deploy/compose.priyo.yml` (Priyo override, layered
over the unmodified upstream stack in `deploy/upstream/`), and
`docs/OPERATIONS.md` — so the first staging run follows it exactly
instead of improvising. Do not record a staging deployment as done
until every step below has actually run and its outputs are attached
to the acceptance record.

Base: `dev` at `8452cfd6` (PR #1 merged, schema 6) with local
increments 0, 2–9 applied in order. Zammad 7.3.0 pinned
(`VERSION=7.3.0-0001@sha256:4208261ceecd31b70ba28ce03c5c7250af75ba8dd4f04d5ba4a3958087b3bd8d`
in `.env.example`). Never use `latest`/`develop` for staging or
production; record the running image digests (see step 6).

## 0. Prerequisites (blockers B1, B2 — user supplies)

- [ ] Real public hostname for staging (a subdomain of the production
      domain, never the production hostname) with DNS pointing at the
      staging host.
- [ ] Operations email address for ACME certificates.
- [ ] SSH/host access to the staging host (or the managed-host
      arrangement), meeting the preflight floors: Docker Engine and
      Compose **2.24.4 or newer**, `vm.max_map_count=1048576`
      (persistent host sysctl), **≥ 10 GiB available RAM**,
      **≥ 20 GiB free disk**.
- [ ] The final-push source: all increments applied, CI green on the
      final push (see `increment-9/TESTS-TO-RUN.md`). Staging is not a
      substitute for CI.

## 1. Prepare the host

```bash
# On the staging host. Provision storage and the backup destination
# first (OPERATIONS.md §1). Install current Docker Engine + Compose.
# Persistent sysctl for Elasticsearch:
sudo sysctl -w vm.max_map_count=1048576
# Make it persistent (distribution-specific, e.g. /etc/sysctl.conf
# or /etc/sysctl.d/99-priyo-cx.conf), then verify:
sysctl vm.max_map_count
```

## 2. Check out the exact source

```bash
git clone https://github.com/meetmdsagorkhan/Priyo_CX.git
cd Priyo_CX
git checkout dev
git rev-parse HEAD          # record the commit in the acceptance record
git status --short          # must be clean; a dirty tree invalidates the run
```

## 3. Initialise secrets (once per environment)

```bash
python3 scripts/priyo init --domain <STAGING_HOSTNAME> --email <OPERATIONS_EMAIL>
```

- `init` refuses `.example.com` hostnames, refuses to overwrite an
  existing `.env`, generates independent random secrets, and writes
  `.env` with mode `0600`. No credentials are printed.
- Review `.env` privately. Keep a securely encrypted backup of it.
  **Never paste secrets into chat and never commit `.env`.**
- If the environment already has a `.env`, do **not** re-run `init`;
  rotate secrets only by the documented operator procedure.

## 4. Preflight and compose validation

```bash
python3 scripts/priyo validate    # docker compose config --quiet; validity only
python3 scripts/priyo preflight   # secrets, hostname match, .env mode,
                                  # map count, memory, disk, compose validity
```

Preflight prints JSON with `ready_to_start`, `problems`, `warnings`
and `production_approved: false`. **A problem is a stop, not a
warning to waive.** Do not make an undersized host pass by weakening
the guard — the guard is not capacity qualification (see step 8).

Expected preflight warnings to triage, not ignore:

- `Zammad image differs from the tested configuration` — stop and run
  the upgrade qualification suite (`docs/UPGRADE-RESTORE-REHEARSAL.md`).
- Any `example.com` value remaining — the hostname was not replaced.

## 5. Start staging

```bash
python3 scripts/priyo up
# Equivalent to: preflight, then
#   docker compose --project-directory . --env-file .env \
#     -f deploy/upstream/compose.yml -f deploy/compose.priyo.yml \
#     up --detach --build --wait --wait-timeout 900
```

`--wait` (900 s) waits for healthchecks, including the bridge
`/health/ready` (schema revision must equal the pinned revision, 6)
and the clamd healthcheck (start period 120 s). A timeout is a
failed deployment, not a slow one — capture logs before retrying:

```bash
python3 scripts/priyo status
python3 scripts/priyo logs
```

## 6. Verify the running staging stack

Record every output in the acceptance record. Do not set
`production_approved` true because containers started.

- [ ] `python3 scripts/priyo status` — every service `running`
      (except `priyo-migrate`, which must be `exited (0)`), no
      restarts looping.
- [ ] `curl -s https://<STAGING_HOSTNAME>/priyo/health/ready` —
      `{"status": "ready", "schema_revision": 6}`.
- [ ] `curl -s https://<STAGING_HOSTNAME>/cx/status` — bridge status
      (preview: false on staging).
- [ ] Sign in to Zammad at the same public origin first, then open
      `/priyo/workspace/` — the workspace must load on the native
      session cookie. No second password database exists.
- [ ] `GET /priyo/ops/scanner/status` (operator token) —
      `database_fresh` and `freshness_gate: enforced`; a stale or
      unconfirmed scanner database blocks files (Phase 3).
- [ ] Record the running image digests:
      `docker compose -f deploy/upstream/compose.yml -f deploy/compose.priyo.yml images`
      and compare them with `deploy/images.lock.json`.
- [ ] TLS: certificate valid for the staging hostname, HSTS present
      (`Strict-Transport-Security: max-age=31536000`), `X-Content-Type-Options: nosniff`.
- [ ] Create / reply / close / reopen one ticket end-to-end as an
      agent, and confirm a customer account sees only its own request
      in the portal (the same flows the Phase 9 suite proves against
      test doubles in `tests/test_phase9_golive.py`).
- [ ] Confirm outbound side effects are staging-safe: no production
      provider credentials, no production mail identity, no live
      channel sends (blockers B6–B7).

## 7. Back up staging immediately after a good deploy

```bash
python3 scripts/priyo backup
python3 scripts/verify_backup.py backups/<RETURNED_TIMESTAMP>
```

The bundle holds Zammad's native backup directory, the bridge SQL
dump, `.env`, sizes and SHA-256 hashes. It is sensitive: encrypt and
copy it off-host to controlled storage. Checksum success is **not**
restore evidence — the restore drill is a separate, still-open gate
(`docs/UPGRADE-RESTORE-REHEARSAL.md`, blocker B12).

## 8. Capacity smoke on staging (not a load qualification)

Preflight's memory/disk floors are startup guards. Before any
production decision, run the staging load pass against the workload
the user supplies (blocker B10: concurrent agents, tickets/day,
messages/day, attachment volume, peak concurrency). Until B10 is
supplied there is no load target, and the local smoke in
`tests/test_phase9_golive.py::test_capacity_smoke_against_test_doubles`
(20 sequential operations against test doubles) must not be quoted
as capacity evidence.

## 9. Stop / tear down

```bash
python3 scripts/priyo stop    # stops services; does NOT delete volumes
```

Never delete data-bearing volumes to fix a startup problem
(AGENTS.md). A failed staging host is diagnosed from logs and
rebuilt from the runbook + a backup bundle, not wiped in place.

## 10. Rollback

- Image-only rollback is **unsafe** once a database migration has
  run: roll back with the tested database-and-attachment recovery
  procedure for the matching application version
  (`docs/UPGRADE-RESTORE-REHEARSAL.md`), preserving or reconciling
  post-backup events.
- Never delete volumes, uninstall unrelated services, or restore
  unreviewed data as an automatic "repair".

## What this runbook deliberately does not cover

- Production deployment (same commands, different host/hostname, and
  only after the signed go-live acceptance exists).
- Live provider qualification (WhatsApp/Messenger/email) — needs
  official non-production accounts (blocker B7).
- The restore drill, the live-browser accessibility pass, and live
  load qualification — each is its own gate in
  `docs/GO-LIVE-ACCEPTANCE.md`.
