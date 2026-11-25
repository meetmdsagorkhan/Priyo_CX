# Delivery and commercial release plan

The complete 34-module catalogue remains the product target. These are engineering work packages, **not** a silent reduction to an MVP. Commercial release is blocked until the agreed launch requirements and production gates pass. No dates are promised without provider readiness, staffing, data volumes, and acceptance scope.

## Sequence and exit criteria

| Package | Deliverables | Exit evidence |
| --- | --- | --- |
| A. Foundation | Pinned upstream deployment, TLS, identity/roles/groups, custom fields, case lifecycle, knowledge, private/public boundaries, backups, observability, durable extension events | Reproducible staging deployment; actual sign-in and password recovery; authorization matrix; case create/reply/close/reopen; upgrade and restore rehearsal |
| B. All-channel continuity | Configure native web/email/WhatsApp/Telegram/SMS/feed channels. Implement and qualify missing Messenger/Instagram/LINE/WeChat/WeCom/Discord/X/mobile adapters and generic SDK contract. Call records and attachment pipeline. | For each provider: real inbound and outbound message/media, retry, receipt, identity mapping, reconnect, permissions, rate limit and history preservation. Unsupported permissions are explicit launch blockers, not simulated successes. |
| C. Advanced case operations | Typed/linked cases, secure portal milestones, forms, incidents, approvals, guided troubleshooting, custom objects, time analysis | Parent/child dependency tests, server-enforced approval transitions, private-note isolation, authenticated form/file submission, incident fanout reconciliation |
| D. AI and quality | Approved retrieval, copilot, autonomous assistant with handoff, QA, coaching, vision/document analysis, command center and regression lab | Source/permission tests, tool approval boundaries, adversarial test corpus, human takeover, redaction, latency/cost budgets, prompt/model rollback |
| E. Engagement and workforce | Consent, surveys, campaigns, segmentation, journeys, experiments, onboarding, community, schedules/capacity/handover, quality-based recognition | No-send tests for unsubscribed/suppressed users, stable randomized allocation, timezones/DST, scoring fairness, abuse/moderation controls, campaign approvals |
| F. Extension platform and migration | Scoped embedded apps, install governance, APIs/OpenAPI/SDKs, Zendesk/Crisp imports with reconciliation, full reporting/export | Token/scope revocation, sandbox escape tests, import repeatability, attachment checksums, expected-vs-actual record reports, dashboard source reconciliation |
| G. Production qualification | Capacity, security, privacy, accessibility, recovery, deployment/upgrade rollback, operations training | Signed go-live acceptance with every required requirement ID linked to passing evidence |

## Full-scope acceptance

- Every catalogue bullet has an ID in REQUIREMENTS.json. `unverified`, `planned`, `blocked` and `implemented` are not interchangeable with `accepted`.
- Each accepted item records the implementation location/version, test, result, and evidence artifact. An upstream documentation page establishes an implementation candidate only; it does not pass our acceptance.
- All user-listed channels remain in scope. Where official provider permissions prevent a requested feature, record that exact restriction and resolve the release scope with the user. Never switch to scraping/unofficial personal-account automation to make a channel checkbox green.
- Per-channel available features differ. Media, delivery/read receipts, template messages, calls, comments and permitted outbound windows each need their own acceptance.
- “Single app” means shared identity, navigation, case context, permissions and history; it does not require one deployable process or one database for unrelated domains.

## Additional requirements worth including

These fill operational gaps without adding unrelated SaaS billing to an own-company product:

1. **Attachment quarantine and malware scanning:** MIME verification, size limits, signed downloads, storage encryption, scan-before-release, quarantine review and attachment retention.
2. **Outbound delivery reconciliation:** explicit queued/sent/delivered/failed/unknown states, provider IDs, idempotency policy and an operator recovery UI.
3. **Permission regression suite:** customer-to-customer, agent-to-group, suspended-session, internal-note, AI retrieval and extension scope tests.
4. **Configuration safety:** export/version/compare, dry runs, approval for dangerous changes, feature flags, staged rollout and rollback.
5. **Privacy operations:** consent evidence, audited export/erasure, retention/legal-hold policy, DLP masking and deletion reconciliation across backups/integrations.
6. **Operational acceptance:** restore drills, queue age and dead-letter alerts, provider health, certificates and credential-expiry alerts, delivery error budgets and runbooks.
7. **Accessibility/localization:** keyboard-only workflows, screen-reader checks, reduced motion, Bengali/English content validation and timezone-safe timestamps.
8. **AI release governance:** versioned evaluation data, cost caps, safe fallback, prompt-injection and source-access tests, and kill switches for automated actions.

## Inputs needed later

The user has a domain and will supply suitable hosting; infrastructure sizing does not limit the build. Before production onboarding we still need the actual support hostname/DNS, controlled deployment access, organization/team structure, business hours/holidays, response targets, mail identity, official provider accounts and permissions, AI provider choice/data handling, retention rules, expected workload and migration exports. None of these require stopping independent source implementation now. Secrets must go through deployment secret configuration, not chat or tracked files.

## Current delivery state

Research and architecture are recorded. Official Zammad deployment is pinned and locally configuration-validated. A tested signed metadata bridge, recovery worker and six persisted operations workflow areas exist. Real Zammad cookie authorization, repeated bootstrap and native ticket-create webhook/worker integration have passed isolated qualification. Complete native topology/UI acceptance, live provider integration, remaining advanced module implementations, backup restore, load/security qualification and commercial launch acceptance are outstanding. See IMPLEMENTATION_STATUS.md for implemented scope. See VERIFICATION.md for observed checks, not planned claims.
