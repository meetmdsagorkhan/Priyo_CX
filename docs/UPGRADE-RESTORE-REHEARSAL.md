# Upgrade + restore rehearsal procedure (Phase 9)

**Status: NOT RUN. This is a go-live blocker (B12), not a nice-to-have.**
No restore drill has been completed on any host. No staging host,
deployment access, or backup bundle from a real deployment exists on
this VM, so the drill cannot be run here. Checksum verification
(`scripts/verify_backup.py`) proves a bundle's bytes match its
manifest; it proves nothing about whether the system comes back.
Only a completed drill, with measured RPO/RTO recorded in
`docs/GO-LIVE-ACCEPTANCE.md`, closes gate G5.

This procedure is the one the operator follows. It is written so the
first drill needs no improvisation.

## A. Upgrade rehearsal (do this before any production upgrade)

Applies to a Zammad/bridge version change, including the pinned
7.3.0 image digest changing. The rule from `docs/OPERATIONS.md`:
never use `latest`/`develop`; digest-lock the qualified release
artifacts before deployment acceptance.

1. **Read the advisories.** Review current upstream security
   advisories and migration/breaking-change notes for the target
   release. Inspect 7.3.0's customer search/SSO changes and the
   mandatory knowledge reindex when upgrading an older instance.
2. **Pin exact releases.** Record the current and target image
   digests (`deploy/images.lock.json`, `.env.example` `VERSION`,
   `POSTGRES_VERSION`, `ELASTICSEARCH_VERSION`). Tags may be
   republished; digests may not.
3. **Take a verified backup** of the running instance first
   (section B, steps 1–2). Do not upgrade without one.
4. **Rehearse on a restored staging instance** — restore the backup
   onto the isolated staging host (section B, steps 3–8), then apply
   the upgrade there. Never rehearse an upgrade on production.
5. **Run the qualification suite on the upgraded staging instance:**
   full `pytest`, `scripts/test_postgres.py`,
   `scripts/smoke_bridge.py`, `scripts/test_native.py`
   (including `--with-chat`), `npm test`, `npm run build`
   (see `increment-9/TESTS-TO-RUN.md`). Reindex if required.
6. **Decide explicitly.** Only a green rehearsal plus a reviewed
   rollback plan schedules the production rollout. Record the
   decision, the digests, and the test artifacts in the acceptance
   record.

## B. Restore drill (the procedure)

### Prerequisites

- A completed backup bundle from `scripts/priyo backup` (Zammad
  native backup directory + bridge SQL dump + `.env` + manifest).
- An isolated host/project with the **same pinned versions** as the
  backup's source (same `VERSION`, PostgreSQL, Elasticsearch,
  Caddy and bridge digests).
- Outbound customer/channel notifications **blocked** on the drill
  host, and production DNS **never** pointed at it.

### Steps

| # | Step | Evidence to record |
|---|------|--------------------|
| 1 | Select a completed bundle. Reject any bundle with an `INCOMPLETE` marker. | Bundle timestamp, source host, source commit/digests |
| 2 | Verify all checksums: `python3 scripts/verify_backup.py backups/<TIMESTAMP>` — it must print `Verified N file checksums.` Any mismatch stops the drill. | Full command output |
| 3 | Provision the isolated host/project with the same pinned versions. Block outbound notifications; confirm production DNS does not resolve to it. | Host/project name, digests, DNS check output |
| 4 | Follow the [official Zammad Docker restore procedure](https://docs.zammad.org/en/latest/appendix/backup-and-restore/docker-compose.html) for the native files. Never improvise volume deletion. | Steps followed, any deviation + reason |
| 5 | Create the bridge role/database, run the matching explicit migration (`python -m priyo_bridge.migrate`, schema revision 6), then restore the bridge SQL as its database owner with `psql --set ON_ERROR_STOP=1` into the **empty** bridge database. Keep workers stopped during the restore. | Migration output, psql exit code, row counts |
| 6 | Reconcile: ticket/user/attachment counts, sample historical records and checksums, native permissions, bridge event/projection counts, queue state, configuration. Confirm customer notes remain private. | Count table before/after, samples checked |
| 7 | Start the restored services with outbound integrations **still disabled**. Check `/health/ready` (`schema_revision: 6`), `/cx/status`, sign-in, and one create/reply/close/reopen cycle as an agent. | Health outputs, flow results |
| 8 | Record actual **RPO** (how much data would be lost: backup age at restore time) and **RTO** (wall-clock time from "start restore" to "verified usable"), and file them in `docs/GO-LIVE-ACCEPTANCE.md`. | RPO: ___ · RTO: ___ |
| 9 | Only a reviewed recovery plan switches production traffic or re-enables external side effects. Destroy or fully isolate the drill instance afterwards; never leave a second live copy of customer data running. | Reviewer, decision, teardown confirmation |

### Operator checklist (copy to the drill log)

- [ ] Bundle selected; `INCOMPLETE` absent; checksums verified.
- [ ] Drill host isolated; same pinned versions; outbound blocked; DNS checked.
- [ ] Native restore followed the official procedure (no improvised volume deletion).
- [ ] Bridge role/database created; migration run; SQL restored with `ON_ERROR_STOP=1`; workers stopped throughout.
- [ ] Counts reconciled; samples spot-checked; private notes confirmed private.
- [ ] Services started with integrations disabled; health + core flows verified.
- [ ] RPO and RTO measured and recorded.
- [ ] Recovery plan reviewed; traffic switch / re-enable decision recorded.
- [ ] Drill instance destroyed or isolated; no second live copy remains.

## C. Rollback (when an upgrade or deploy goes wrong)

- Database migrations may make image-only downgrade unsafe. Roll
  back using the tested database-and-attachment recovery procedure
  for the matching application version (section B), preserving or
  reconciling post-backup events.
- Never delete volumes, uninstall unrelated services, or restore
  unreviewed data as an automatic "repair".
- A rollback that has never been rehearsed is a plan, not a
  capability — rehearse it on staging before relying on it.

## D. What closes this gate

Gate G5 closes only when **all** of these are true and recorded:

1. One full restore drill completed per section B, on an isolated
   host, from a real backup bundle (not a synthetic one).
2. RPO and RTO measured and written into
   `docs/GO-LIVE-ACCEPTANCE.md`.
3. One upgrade rehearsal completed per section A on a restored
   staging instance (or an explicit, recorded decision that no
   upgrade is in scope for go-live, with the rehearsal still due
   before the first upgrade).
4. The drill log is attached to the acceptance record and reviewed
   by the user.

Until then the gate stays **blocked**, and go-live stays open.
