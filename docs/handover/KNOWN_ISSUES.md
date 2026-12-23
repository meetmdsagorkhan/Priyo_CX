# Priyo Helpdesk — Known Issues and Technical Debt

Updated 23 December 2026 for the local core.

As of 23 December 2026 (version 0.3.0, schema revision 10, production on the local core). These are documented,
honest gaps. Issues that only existed because of Zammad (Zammad SMTP configuration, Zammad compare-and-swap, the
Zammad AGPL source-download duty for a running Zammad, "never write to Zammad's tables", Elasticsearch search,
native knowledge publication returning 501, the missing production server) have been removed: Zammad no longer runs
and production exists. `docs/APPLICATION_GUIDE.md` §6 and §8 keep the user-facing version of this list.

---

## 🔴 Before full go-live

### 1. Channels are built but not configured or verified live
- Every channel (email, website chat, WhatsApp, Messenger, Instagram, Telegram, API channel) ships switched off.
- **No sending mailbox is connected**, so password-reset, invitation, notification, satisfaction, transcript and
  missed-chat emails cannot go out. Until one is connected, staff passwords are changed by an administrator issuing
  a one-time link (Setup › Helpdesk › Staff › New link); there is no change-password form in the account menu yet.
- No channel has been verified with real customers and real provider accounts.

**What needs doing:** `docs/DEPLOY_PLAN.md` §8 steps 1–2 (a test mailbox first, then channels one at a time), with
proof per step. Provider accounts are the owner's to supply.

### 2. Zendesk cut-over not done
support@ mail is still handled in Zendesk. The import (Setup › Import, `core/zendesk.py`) is built and tested, but
the final import, agent training and moving support@ to the helpdesk mailbox (`DEPLOY_PLAN.md` §8 steps 3–6) are
open. Do not connect support@ before the agreed date.

### 3. No off-server backup yet
A nightly timer (`deploy/systemd/priyo-backup.timer` → `scripts/backup_local_core.sh`, 14 days kept) and a backup per
deploy exist, but both stay on the same server. The destination is chosen; `OFFSITE_COMMAND` is not set until the
owner prepares it. `BRIDGE_CORE_SECRET_KEY` is **not** in the database backup; the owner must keep a separate copy.

### 4. No external uptime monitoring
Docker restarts stopped containers, not hung ones. An external check of `https://<domain>/priyo/health/ready` is
needed (`DEPLOY_PLAN.md` §9); the service is the owner's choice.

### 5. Restore not rehearsed on the server
Restore was rehearsed on 21 Dec 2026 on a throwaway PostgreSQL 17, not on the production server or with
production-size data (`DEPLOY_PLAN.md` §6, `docs/UPGRADE-RESTORE-REHEARSAL.md`).

### 6. ClamAV signature freshness
Uploads are refused when signatures are stale (blocked after 7 days). FreshClam downloads timed out during
development, and the latest local `scripts/test_scanner_profile.py` run timed out waiting for signatures. Watch
`/priyo/ops/scanner/status` on the server and alert when signatures are older than 2 days.

### 7. Live updates through the host proxy
The host nginx site has no `proxy_buffering off` for `/priyo/cx/desk/stream`; the bridge sends
`X-Accel-Buffering: no`. Confirm live desk updates arrive promptly; add the line if not.

### 8. No requirement formally accepted
`docs/REQUIREMENTS.json`: 568 requirements — 208 `partial`, 360 `unverified`, 0 accepted. Each needs implementation
file + test + observed result + evidence before it counts.

---

## 🟡 Significant gaps (required for the full catalogue)

### 9. Privacy erasure covers bridge-held data only
**File:** `privacy.py`. Dual-approved erasure deletes consent, CSAT, community, survey and custom-object records and
verifies them, then returns `native_erasure_required: true`. It does **not** erase the customer's `core_users`
record, tickets, messages or files. That step was meant for a Zammad admin; on the local core it has to be built
(core erasure/anonymisation + audit + backup reconciliation).

### 10. Customer self-registration email is a test fake
**File:** `portal_account.py`. Registration and recovery mail is written to a test outbox, not sent. Keep portal
self-registration switched off until it uses the core's outbox and requires confirmation.

### 11. AI is deterministic only
**Files:** `copilot.py`, `ai_provider.py`, `zia.py`. Providers are `deterministic` (grounded matching) and `fake`
(tests). No LLM is connected; choosing one needs an owner decision and a data-handling policy.

### 12. Campaign delivery not built
**File:** `campaigns.py`. Campaigns can be created and approved; sending waits for owner decision D8.

### 13. Test-transport integrations
Social (`social.py`), IM hub (`im_hub.py`), knowledge gallery sharing, marketplace connectors (`ecosystem.py`,
`integration_adapters.py`) and the older generic channel adapters (`channel_adapter.py`, `webhooks.py`,
`connections.py`) post nothing to a real network; live use answers 501. SMS, LINE and WeChat are not built; phone is
call logging only. Developer › Functions are definitions only (no runtime).

### 14. Reports and data jobs
Scheduled reports are not emailed (a schedule produces a CSV download). Data › bulk export produces manifests only;
Data › migration jobs (`migrations.py`) only preview — the real import is Setup › Import. Time billing is not built.

### 15. Smaller gaps from the review rounds (`docs/UNIFIED_INBOX_PLAN.md`)
- Customer merge cannot be undone; organisations and staff accounts cannot be merged.
- Labels cannot be used in automation conditions on the core; no label trends.
- Phone matching with/without country code needs the country code set in Setup.
- No per-team open-ticket limit; no shared/department signatures; no files on the satisfaction page; no proactive
  chat triggers on the core.
- Routing in the scheduler loop has been tested on PostgreSQL only.
- Outgoing webhooks may be delivered twice after a worker crash or a 5xx; receivers should de-duplicate on
  `X-Priyo-Delivery`.

### 16. Unbuilt core calls answer 501
`core/calls.py` lists each Zammad-shaped call the bridge makes; any listed call not yet implemented answers 501
"Not built yet in the Priyo core". A screen that hits one shows an error rather than empty data. Check the list
before relying on a rarely used screen.

---

## 🟠 Legacy Zammad-mode code still in the repository

Zammad is gone from deployment, but the code still carries its shape. None of this runs in production; it is
cleanup work, and must be removed carefully (tests depend on parts of it).

| Item | Where | Note |
|---|---|---|
| Default `core_backend = 'zammad'` | `settings.py` | Compose and `run_local_core.py` set `local`; a bare `Settings()` without `BRIDGE_CORE_BACKEND=local` still selects Zammad mode |
| `zammad_url`, `service_api_token` settings | `settings.py` | Zammad-mode only |
| `/webhooks/zammad` ingress | `api.py`, `events.py` | Unused on the local core |
| Zammad-mode synthetic preview | `scripts/preview_workspace.py`, `preview.py`; Vite dev proxy to `127.0.0.1:8111` | Fake native service; use `scripts/run_local_core.py` instead for day-to-day work |
| Fake Zammad in e2e harness | `tests/e2e/fake_zammad.py` | Test-only |
| Zammad wording in docstrings, error texts and planning data | many modules, `config/modules.json`, older docs | "native" = the core's records now |

---

## 🟢 Deliberate decisions (not bugs)

### A. Conflict detection is a precheck, not compare-and-swap
`ticket_conflicts.py` re-reads the ticket before and after a write and reports a 409 `ticket_conflict` instead of
silently overwriting, but it is not atomic. With the core in-house, a real version check could now be added; until
then do not claim atomic conflict protection.

### B. Unknown outcomes never auto-retry
A send or write whose outcome is unknown is marked `unknown` / `uncertain` and blocked from replay; a person
decides in the send log. Do not add automatic retries for uncertain outcomes.

### C. Receipts do not store message bodies
`native_actions` holds request id, fingerprint, status and reference — not the body.

### D. Laptop data is synthetic
`scripts/run_local_core.py --sample` creates synthetic data (`example.invalid` addresses) in SQLite; without
`--data` it uses a temporary folder that disappears. Never point it at a production database.

### E. Widget design concepts are unapproved
`.impeccable/mocks/decision/widget-modern/concepts.html` holds design studies only; do not ship them without the
owner's selection.

### F. AGPL and provenance
The application baseline is AGPL-3.0 (`LICENSE`). Keep the notices, `third_party/zammad/` (licence and
`PROVENANCE.json` for Zammad-derived code) and the exact source download (`/priyo/workspace/source.tar.gz`,
`scripts/package_source.py`) in the production image.

### G. Migrations only go forward
There is no downgrade; rollback past a migration is a database restore. Never delete `priyo-db-data`.

---

## Open quality items

| Item | Severity | Notes |
|---|---|---|
| Load / performance testing | High | `scripts/load_test.py` exists; no recorded production-size run |
| Security penetration testing | High | Not done |
| Restore drill on the server | High | See issue 5 |
| Accessibility audit (keyboard, ARIA, reduced motion) | Medium | Mandatory per `DESIGN.md`; not fully audited |
| Pagination across all list endpoints | Medium | Not audited endpoint by endpoint |
| Signed-in production walkthrough after each deploy | Medium | Deploy checks cover health, bundle and logs; screens are checked by a person |
