# Go-live acceptance (Phase 9)

**Status: UNSIGNED — DO NOT TREAT AS PRODUCTION APPROVAL.**
**Production ready: NO.** Gates G1, G5 and G11 are open, twelve
blockers are unresolved, CI has not run on this work, and the
restore drill has not been completed. Signing this document before
those close would be a false record.

This template is the DELIVERY_PLAN package G acceptance record:
every required requirement ID linked to passing evidence. It is
filled in as gates close; a gate is "passed" only when its evidence
exists and is attached, not when the work was written.

Source base: `dev` at `8452cfd6` (PR #1 merged, schema 6) with local
increments 0, 2–9 applied in order. `main` untouched at `d67df1c1`.
Formal catalogue acceptance is still **0 / 568 requirements**
(`docs/REQUIREMENTS.json`: 208 partial / 360 unverified / 0
verified at Phase 9). The per-gate rows below link the governing
requirement IDs; the full 568-ID linkage lives in
`docs/REQUIREMENTS.json` and is not claimed complete here.

## 1. Gates

| Gate | Area | Requirement IDs (governing) | Evidence | Status |
|------|------|------------------------------|----------|--------|
| G1 | Staging deployment | CX-18-018 (partial), CX-18-001 (partial) | `docs/STAGING-RUNBOOK.md` — procedure only | **not-run** |
| G2 | Sign-in + password recovery | CX-16-007 (partial), CX-16-008 (partial), CX-12-001 (partial) | `services/bridge/tests/test_phase9_golive.py::test_sign_in_and_password_recovery_are_native_and_flagged` + `test_expired_native_session_is_401_not_a_silent_desk`; frontend: `apps/workspace/tests/phase9.test.mjs` (reset link is a native `/#password_reset` link, gated on the native flag) | local — test doubles only |
| G3 | Authorisation matrix | CX-16-001 (partial), CX-16-002 (partial), CX-16-003 (partial) | `services/bridge/tests/test_phase9_golive.py` permission-regression tests; matrix in `services/bridge/priyo_bridge/golive.py::AUTHORISATION_MATRIX` (roles agent / observer / supervisor / customer / anonymous × actions, incl. operator-token and webhook-signature gates) | local — test doubles only |
| G4 | Core flows (create/reply/close/reopen) | CX-01-001 (partial), CX-02-001 (partial), CX-02-002 (partial) | `services/bridge/tests/test_phase9_golive.py::test_core_flow_create_reply_close_reopen` + `test_core_flow_denies_read_only_and_customer_writers` | local — test doubles only |
| G5 | Upgrade + restore rehearsal | CX-18-010 (partial), CX-18-011 (unverified) | `docs/UPGRADE-RESTORE-REHEARSAL.md` — procedure only | **blocked — drill NOT run** |
| G6 | Capacity / load | CX-18-004 (unverified), CX-18-008 (unverified) | `services/bridge/tests/test_phase9_golive.py::test_capacity_smoke_against_test_doubles` — 20 sequential ops, smoke only | local smoke only — **not a load qualification** |
| G7 | Security | CX-16-009 (partial), CX-16-010 (partial), CX-16-016 (unverified) | `test_security_headers_on_public_and_authenticated_responses` (bridge CSP/nosniff/no-store, Caddy HSTS, compose hardening, `.env.example` placeholders); `test_operator_routes_and_webhook_require_their_own_credentials`; `test_mutation_csrf_gate_blocks_cross_origin_writes` | local — live scan deferred to staging/CI |
| G8 | Privacy | CX-16-010 (partial), CX-16-011 (partial), CX-16-017 (partial) | `test_privacy_masking_for_non_managers` (email/phone masked for non-managers, full for managers); `test_backup_manifest_reports_restore_not_verified` | local — masking only; retention/erasure policy open (B9) |
| G9 | Accessibility | CX-01-003 (partial) | `test_accessibility_floor_in_shipped_css` (cascade-aware 12px floor; only documented exceptions `.conversation-sample`, `.customer-avatar`, `.ticket-avatar`) + frontend `phase9.test.mjs` | local static only — **live browser pass still open** |
| G10 | Localisation | CX-06-001 (partial) | `test_localisation_bengali_and_english_core_strings` (`LOCALISATION` table, Bengali + English, verified Bengali script present) | local string checks only — **live locale pass still open** |
| G11 | Go-live acceptance | CX-18-019 (partial) | This document | **blocked — unsigned** |

Notes on "local" status: local means verified on this VM against
test doubles (in-process SQLite + a fake native Zammad transport) on
Python 3.12.3, where the repo needs 3.13+. It is indicative, not a
production claim. Every "local" gate still needs its CI-deferred
confirmation (§3) before it can be called passed for go-live.

## 2. Open blockers — what the user must supply

| ID | Gate | Blocker | Exactly what the user must supply |
|----|------|---------|-----------------------------------|
| B1 | G1/G5 | Production/staging hostname and DNS | Real public hostname + confirmation DNS points at the staging host; ACME/operations email |
| B2 | G1/G5 | Deployment access | SSH/host access for staging (then production); host meeting preflight floors (Docker + Compose ≥ 2.24.4, vm.max_map_count=1048576, ≥ 10 GiB RAM, ≥ 20 GiB disk) |
| B3 | G3 | Org/team structure | Real groups, roles, supervisor (manager) role IDs; who is agent / supervisor / admin — `BRIDGE_MANAGER_ROLE_IDS` cannot be guessed |
| B4 | G4/G6 | Business hours and holidays | Confirmed business hours, weekend days, holiday calendar for SLA clocks (Asia/Dhaka). Phase 5's Sun–Thu 09:00–18:00 is a placeholder |
| B5 | G4/G6 | Response targets | Agreed first-response / update / resolution targets per priority (and per channel if different) |
| B6 | G2 | Mail identity | Official sending identity (from address/domain, reply handling) for outbound and password-recovery mail |
| B7 | G1/G4 | Official provider accounts/permissions | Non-production WhatsApp Business / Messenger / email provider accounts, numbers/identities and credentials (or secure handover route) with the scopes the adapters need |
| B8 | G6/G7 | AI provider choice and data handling | Which AI provider (if any) the copilot may call, key handling, what customer data may leave Priyo, prompt/response retention |
| B9 | G8 | Retention rules | Agreed retention for tickets, articles, attachments, quarantine (90 days is the bridge default), audit, survey/consent records, backups; erasure owner for native identity/tickets |
| B10 | G6 | Workload | Expected concurrent agents, tickets/day, messages/day, attachment volume, peak concurrency — the load target |
| B11 | G5 | Migration exports | Exports (or a no-migration decision) from the system Priyo CX replaces, with cutover scope |
| B12 | G5 | Restore drill not completed | A scheduled restore drill on an isolated host per `docs/UPGRADE-RESTORE-REHEARSAL.md`, with measured RPO/RTO recorded here |

## 3. Deferred to CI at the final push (not passed)

- Full `pytest` on Python 3.13 and 3.14 (this VM is 3.12.3 —
  indicative only), `scripts/test_postgres.py`,
  `scripts/smoke_bridge.py`, `scripts/test_native.py`
  (including `--with-chat`), `npm test`, `npm run build` on the
  exact image. CI cannot run until the final push.
- Live native end-to-end verification of every gate that is
  "local" above (sign-in, permission matrix, core flows, scanner,
  knowledge, SLA/routing, AI, surveys, staging deploy).
- Live-browser pass: layouts at 1440/1100/760/320px, 200% zoom,
  keyboard-only walkthrough, WCAG AA contrast, live Bengali +
  English text.
- Staging load run against the B10 workload; live security scan.
- Known pre-existing failure (hygiene step before the final push,
  **do not weaken the test**):
  `tests/test_foundation.py::test_every_original_catalogue_bullet_is_traceable`
  — increment-0's `REQUIREMENTS.json` partial states no longer equal
  the generated register.

## 4. Local verification actually performed (Phase 9, this VM)

- `python -m pytest services/bridge/tests/test_phase9_golive.py -q`:
  **20 passed / 0 failed** (see `increment-9/REPORT.md` for the
  full-suite counts).
- `python3 scripts/golive_check.py`: exit 0, zero hard failures;
  report lists the 12 open blockers and `restore_drill_completed:
  false`, `staging_deployment_completed: false`,
  `production_ready: false`.
- `npm --prefix apps/workspace test`: Phase 9 frontend tests
  included (see `increment-9/REPORT.md` for the count).
- `npm --prefix apps/workspace run build` and `run check:design`:
  see `increment-9/REPORT.md`.

## 5. What is NOT done (do not sign past these)

- [ ] Staging deployment has not run (G1 not-run).
- [ ] Restore drill has not run (G5 blocked, B12).
- [ ] No live provider qualification (B7), no live load run (B10),
      no live-browser accessibility/localisation pass (G9/G10).
- [ ] CI has not run on this work (final push required).
- [ ] The `test_every_original_catalogue_bullet_is_traceable`
      hygiene step is not done.
- [ ] No production deployment, no production DNS change, no
      customer messaging has been authorised by this document.

## 6. Signature (leave blank until §1–§3 are closed)

| Role | Name | Signature | Date (Asia/Dhaka) |
|------|------|-----------|-------------------|
| Product / CX owner (Md Sagor Khan) | | _unsigned_ | |
| Technical reviewer | | _unsigned_ | |
| Operator (staging + restore drill) | | _unsigned_ | |

Signing confirms: the blockers in §2 are closed or explicitly
accepted in writing with the excluded scope named; the drill in §5
of `docs/UPGRADE-RESTORE-REHEARSAL.md` is complete with RPO/RTO
recorded below; CI is green on the final push; and the live
browser/load passes are recorded.

**Measured recovery (fill in at the drill, not before):**

- RPO: ____________________
- RTO: ____________________
- Drill date / host: ____________________
- Drill log attached: ☐ yes ☐ no
