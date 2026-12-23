# Priyo Helpdesk — Continuation Roadmap

Updated 23 December 2026 for the local core.

**Starting point:** version 0.3.0, schema revision 10, production live on the local core since 22 December 2026.
Zammad is gone; nothing below depends on it.

The full scope is the 34-module catalogue (`docs/FEATURE_CATALOGUE.md`, 568 requirements in
`docs/REQUIREMENTS.json`); the work packages are in `docs/DELIVERY_PLAN.md`. This roadmap orders the open work by
dependency and business impact. Items marked **owner** need a decision, an account or an approval from the owner
before engineering can finish them. Every deploy and every push to Bitbucket needs the owner's approval.

---

## Phase 1 — Go-live completion (do first)

### 1.1 — Sending mailbox and email channel (**owner** supplies the mailbox)
**Where:** Setup › Channels › Email (`core/mail.py`, `core/mail_admin.py`, `SetupChannels.tsx`)
- Add a **test** sending mailbox (not support@) — `DEPLOY_PLAN.md` §8 step 1
- Prove: a password-reset email and a ticket reply reach a real inbox; the send log shows `sent`
- Then satisfaction, transcript, missed-chat and notification emails can be switched on one by one
- Add a change-password form to the account menu (today an administrator issues a one-time link)

### 1.2 — Website chat and messenger channels (**owner** supplies provider accounts)
**Where:** Setup › Channels (`core/channels.py`, `core/channels_admin.py`, `core/website_chat.py`)
- Website chat on a test page first, then WhatsApp, Messenger, Instagram, Telegram one at a time (§8 step 2)
- Per channel: a real message in, a reply out, media, delivery status; record the evidence per
  `docs/CHANNEL_MATRIX.md` (that matrix still describes Zammad-era channel support in places — update it as you go)

### 1.3 — Zendesk import and cut-over (**owner** sets the date)
**Where:** Setup › Import (`core/zendesk.py`, `core/import_admin.py`, `SetupImport.tsx`)
- Final import: customers, organisations, tickets, conversations, files; counts match, spot-check 20 tickets (§8 step 3)
- Agent accounts (Agent role), training, two-step sign-in for administrators (§8 step 4)
- Cut-over in a quiet hour: support@ to the helpdesk mailbox, last delta import, Zendesk read-only (§8 step 5)
- Watch a week: send log (uncertain/failed), SLA board, backups (§8 step 6)

### 1.4 — Off-server backups (**owner** prepares the destination)
- Set `OFFSITE_COMMAND` in `deploy/systemd/priyo-backup.service` (destination chosen; waiting for the owner)
- Until then copy a recent dump off the server by hand weekly; check with `scripts/verify_backup.py`
- Confirm the owner holds a separate copy of `BRIDGE_CORE_SECRET_KEY`

### 1.5 — External uptime monitoring (**owner** chooses the service)
- Check `https://<domain>/priyo/health/ready` every minute; alert when not `ready`
- Alert on scanner signatures older than 2 days (`/priyo/ops/scanner/status`, `DEPLOY_PLAN.md` §9)

### 1.6 — Restore rehearsal with real data
- Once real tickets exist: restore the latest dump into a throwaway Compose project on the server, compare row
  counts, record the restore time (`DEPLOY_PLAN.md` §6, `docs/UPGRADE-RESTORE-REHEARSAL.md`)

### 1.7 — Host proxy check
- Confirm live desk updates (`/priyo/cx/desk/stream`) arrive promptly through the host nginx; add
  `proxy_buffering off` for that path if not (`DEPLOY_PLAN.md` §10)

---

## Phase 2 — Requirement acceptance (ongoing, from now)

**Who:** tech lead + owner
- For each of the 568 IDs in `docs/REQUIREMENTS.json` (today 208 `partial`, 360 `unverified`): implementation file,
  test, observed result, evidence; compound requirements need every clause
- Re-base the Zammad-era baselines in `config/modules.json` and `docs/IMPLEMENTATION_STATUS.md` on the local core
- Do not mark a requirement accepted because a screen exists or a test passes

---

## Phase 3 — Privacy and portal completion

### 3.1 — Full customer erasure on the core
**Files:** `privacy.py`, `core/` (new erasure/anonymisation of `core_users`, tickets, messages, files)
- Today erasure covers bridge-held data and returns `native_erasure_required: true`
- Build core-side erasure with dual approval, verification and audit; a plan for records inside backups

### 3.2 — Portal self-registration with real email
**Files:** `portal_account.py`, `PortalRegister.tsx`, `PortalRecovery.tsx`
- Send confirmation and recovery mail through the core outbox instead of the test outbox; require confirmation
- Keep self-registration switched off until done

---

## Phase 4 — Gaps from the review rounds

From `docs/APPLICATION_GUIDE.md` §8 and `docs/UNIFIED_INBOX_PLAN.md`:
- Labels in automation conditions on the core; label trends
- Per-team open-ticket limit; shared/department signatures; files on the satisfaction page
- Proactive chat triggers on the core
- Undo for customer merge (or a documented reason not to); organisation merge
- Scheduled reports by email (needs the sending mailbox); real bulk export files; time billing
- Routing in the scheduler loop tested on SQLite as well as PostgreSQL
- A real version check (compare-and-swap) on core ticket updates, replacing the precheck in `ticket_conflicts.py`
- Implement any `core/calls.py` call that still answers 501 when a screen needs it

---

## Phase 5 — Legacy cleanup

Remove Zammad-mode code that no longer runs (see `KNOWN_ISSUES.md` › Legacy), in small reviewed steps with tests:
- Default `core_backend` to `local`, then remove the Zammad branch, `zammad_url` and `service_api_token`
- Remove `/webhooks/zammad` and `events.py` ingress once no test needs it
- Move the synthetic preview (`scripts/preview_workspace.py`, `preview.py`, the Vite proxy to `:8111`) onto the
  local core, or retire it in favour of `scripts/run_local_core.py --sample`
- Replace `tests/e2e/fake_zammad.py` with the local core
- Check and refresh Zammad-era docs: `docs/ARCHITECTURE.md`, `docs/OPERATIONS.md`, `docs/CHANNEL_MATRIX.md`, `docs/VERIFICATION.md`
- Keep `third_party/zammad/` and the AGPL notices

---

## Phase 6 — Owner-decision features

| Feature | Files | Waiting for |
|---|---|---|
| Campaign sending | `campaigns.py`, `consent.py` | owner decision D8; sending mailbox |
| AI copilot with a real model | `copilot.py`, `ai_provider.py`, `ai_eval*.py` | choice of provider, data-handling policy |
| SMS, LINE, WeChat; telephony | `core/channels.py` pattern | provider accounts |
| Social posting, IM hub, marketplace connectors | `social.py`, `im_hub.py`, `ecosystem.py` | provider choice; today test transports |
| Mobile apps | — | owner decision |

Human review stays mandatory for any AI suggestion; no automatic sending.

---

## Phase 7 — Production hardening

| Task | Notes |
|---|---|
| Load / performance test at production size | `scripts/load_test.py`; record results |
| Security penetration test | external or internal review of auth, webhooks, uploads, public API |
| Accessibility audit (WCAG 2.1 AA) | keyboard, ARIA, reduced motion are mandatory per `DESIGN.md` |
| Structured logs, metrics, alerts | beyond the uptime check |
| Disaster-recovery drill | new server from backup + `.env` + secret key |
| Base-image upgrades | PostgreSQL / Caddy / ClamAV / Python via `deploy/images.lock.json` and `scripts/lock_images.py`, each with backup and rollback image |

---

## Team allocation suggestion

| Role | Focus |
|---|---|
| Backend developer (1–2) | Channel go-live with provider accounts, Zendesk cut-over support, core erasure, portal mail, legacy cleanup |
| Frontend developer (1) | Review-round gaps, accessibility, change-password form, screens' loading/empty/error/uncertain states |
| DevOps (1) | Off-server backups, uptime monitoring, restore rehearsal, host proxy, image upgrades |
| QA (1) | Requirement acceptance evidence, channel acceptance per channel, security testing |
| Tech lead (1) | Owner decisions, deploy approvals, cut-over plan |
