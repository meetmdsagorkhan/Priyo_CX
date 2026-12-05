# Deployment and operations runbook

This prepares a Zammad-based installation and the Priyo CX bridge and operations workspace. It does not deploy the unfinished advanced catalogue modules or grant commercial go-live acceptance. Use a dedicated staging environment first. Production infrastructure will be supplied by the user.

## Prepare

1. Provision the agreed Linux host, storage and backup destination. Install current Docker Engine and Compose **2.24.4 or newer** (the override uses `!reset`; official upstream also uses inline configs). Configure `vm.max_map_count=1048576` for the selected Elasticsearch, using a persistent host sysctl setting. See [Elastic guidance](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/vm-max-map-count).
2. Point a dedicated support hostname to the host; ensure correct A/AAAA routing and permit inbound 80/443. Verify outbound mail/API access. Only the edge publishes ports. This stack is not an HA deployment.
3. Generate local deployment settings:

   ```bash
   scripts/priyo init --domain support.your-company.com --email ops@your-company.com
   scripts/priyo validate
   scripts/priyo preflight
   ```

   `init` creates independent random secrets with mode 0600 and refuses to overwrite `.env`. No credentials are printed. Review `.env` privately. Keep a securely encrypted backup. Do not paste secrets into chat or commit them.
4. `preflight` checks a conservative available-memory floor, free disk, map count, matching hostname, secrets and Compose validity. These are startup guards, not capacity qualification or a maximum specification. Do not make an undersized host pass by weakening the guard. Test actual expected concurrency/attachment volume before setting production capacity.
5. Start the staged stack explicitly:

   ```bash
   scripts/priyo up
   scripts/priyo status
   ```

   `up` runs preflight first, builds the bridge, and waits for healthy services. It may pull large images and run upstream initialization. Initialization/migration containers are expected to exit successfully. Never run `docker compose down --volumes` to troubleshoot startup on a data-bearing instance.

## Native setup

Open the support hostname, complete Zammad's first-run administrator wizard, then configure password recovery and enroll MFA. Disable unnecessary public self-registration if that is your policy. Provision real groups, roles, agents and service accounts; test denied paths as well as allowed paths. Do not create a shared staff login or use sample/customer accounts as administrators.

Use supported branding controls for logo and product identity. Keep upstream legal notices/source access. Group names in config/bootstrap.json are proposed initial queues and can be edited before bootstrap; an internal-sounding group name alone does **not** make its tickets private.

The API bootstrap script brands the application, creates missing initial groups, and upserts a minimal signed webhook plus create/update triggers. It is dry-run by default. Provide an administrator's short-lived API token through the interactive hidden prompt or your secret manager via `ZAMMAD_API_TOKEN`; the token is never a command-line argument.

```bash
python3 scripts/bootstrap_zammad.py --url https://support.your-company.com --organization 'Your company'
python3 scripts/bootstrap_zammad.py --url https://support.your-company.com --organization 'Your company' --apply
```

This script needs the scopes for branding, groups, webhooks and triggers. It uses the inspected 7.3.0 settings shape (`state_current.value`). Contract tests and repeated apply against an isolated real Zammad 7.3.0 instance have passed. This does not substitute for validation of your actual production instance. Its dry-run performs discovery reads; apply can make partial progress if a later API call fails. Re-run to reconcile, then check exact native changes. It does not send customer messages.

The webhook endpoint uses the private Docker hostname `priyo-bridge`, HMAC-SHA256 and only approved case metadata. The quoted JSON placeholders are intentional: the native interpolation engine converts integer replacements back into numeric JSON. The `updated_at.as_json` placeholder preserves Rails timestamp precision. Validate a real create and update event in Zammad's webhook logs and bridge queue before counting the connection complete.

## Bridge operations

Public liveness/readiness routes live at `/priyo/health/live` and `/priyo/health/ready`. Readiness checks extension database revision; it does not mean all product dependencies or channels are healthy. The worker container has a heartbeat health check. Operators must separately monitor native Rails, WebSocket, scheduler, search, database and each provider.

Operator API routes require `Authorization: Bearer <BRIDGE_OPERATOR_TOKEN>`:

- `GET /priyo/ops/queue`: counts and oldest outstanding event.
- `GET /priyo/ops/events?status=dead&limit=50`: bounded event metadata, with no message content.
- `POST /priyo/ops/events/{id}/replay`: requeue a dead/processed event and record the operator action.

Use a secret manager to inject the token into an operator client. Do not put it in a browser, URL, shell history or shared screenshots. This initial token identifies an operations credential, not an individual human; per-user RBAC and tamper-evident replay auditing remain future work. The operations workspace uses individual Zammad sessions and live group/case checks; operator tokens remain inaccessible to the browser.

Investigate a dead event's error and upstream configuration before replay. Projection retries are safe; future external-action handlers need different idempotency/reconciliation policies. Monitor oldest outstanding age, dead counts, failure rate, worker heartbeat and failed native webhooks; the current repository does not claim to install an external alerting service.

## WhatsApp adapter operations (Phase 2, test-only)

- Registration: `POST /cx/desk/channels/adapters` with `provider:
  'whatsapp'`. Enabling a live adapter still returns 501. Only an
  explicit `transport: 'test-fake'` registration may be enabled, and
  it is stored with `live_qualified: false`. It carries no credentials
  and never contacts Meta.
- Ingress: `POST /cx/webhooks/channel/{adapter_id}` verifies the
  `X-Priyo-Channel-Signature` HMAC first. For a `test-fake` WhatsApp
  adapter it validates the event, dedups by provider message id
  (repeat delivery returns `accepted: false, duplicate: true`, never
  a second article), and returns the normalized article payload. The
  webhook does **not** write a native article — native writes belong
  to the authenticated desk path. All other adapters still return
  501 for provider events.
- Delivery states: `queued → transport_accepted → delivered / failed /
  read`, plus `unknown` for ambiguous sends. `delivered` and `read`
  require a provider receipt with a provider message id; a receipt
  without one changes nothing. An ambiguous timeout is never retried
  automatically — an operator checks the provider first.
- Media: bridge-enforced caps are 16 MiB per WhatsApp file (3 files
  max); desk/email/web/note stay at 5 MiB per file, 8 MiB combined.
  Media must pass the scan gate before dispatch; the scanner itself
  is Phase 3. Quarantined files leave a metadata-only record
  (`media_quarantine`, 90-day bridge retention) and are never
  delivered to an agent or customer.
- **Live qualification is blocked**: no non-production WhatsApp
  Business account, test number, or credentials have been supplied.
  Do not enable a live adapter or send a customer message until the
  CHANNEL_MATRIX.md Phase 2 table's live column is filled with real
  evidence.
- Media ingress (Phase 3): inbound provider media is
  scan-before-release. The adapter refuses a media event that has no
  passing scan decision, and the webhook quarantines media it cannot
  scan (a `test-fake` event carries only a media id, never bytes, so
  it is always quarantined and never produces an article). A live
  adapter must download provider bytes and pass them through
  `scan_ingress_media()` before `normalize_inbound()`.

## Scanner runbook (Phase 3)

### The 27 November incident and the fix

On 27 November the in-container FreshClam download of
`daily-28192.cdiff` / `daily.cvd` timed out at 240 seconds and no
successful update + daemon reload was observed. The fix does **not**
disable the freshness gate: the bridge still refuses every file while
the daemon's loaded database is stale or unconfirmed
(`attachments.scan()` → 424). Instead the updater was given a higher
ceiling and a bounded, observable loop:

- `deploy/compose.priyo.yml` (`priyo-clamd`) sets, via the official
  entrypoint's `FRESHCLAM_CONF_*` overrides to `freshclam.conf`:
  `ConnectTimeout` 60 s, `ReceiveTimeout` 600 s (above the old 240 s
  ceiling), `MaxAttempts` 5. All three are operator-configurable via
  `.env` (`FRESHCLAM_CONNECT_TIMEOUT`, `FRESHCLAM_RECEIVE_TIMEOUT`,
  `FRESHCLAM_MAX_ATTEMPTS`). `FailIfCvdOlderThan: 7` is unchanged.
- `services/bridge/priyo_bridge/scanner_updater.py` is the retry
  engine: per-attempt timeout, exponential backoff (30 s, doubling,
  capped at 300 s), partial-download resume when the source supports
  it, otherwise a clean retry from byte 0 — a truncated `.cdiff` /
  `.cvd` is never treated as a database. A successful download is
  followed by a clamd `RELOAD`; a download whose reload fails is
  reported as `downloaded_reload_failed`, not as success.
- `scripts/freshclam_update.py` wires the engine to the real
  `freshclam` binary and clamd socket (freshclam itself resumes a
  partial download from its database directory on re-invocation).
  It writes a JSON status file
  (`artifacts/scanner-update-status.json` by default) and exits
  non-zero unless the run ended `updated` or `up_to_date`.

### Update, reload, monitoring

```bash
# One bounded update + reload, with the status printed and saved:
python3 scripts/freshclam_update.py
# Probe only (no download, no reload) — database age and freshness:
python3 scripts/freshclam_update.py --status
# Operator API (BRIDGE_OPERATOR_TOKEN):
curl -H "Authorization: Bearer $BRIDGE_OPERATOR_TOKEN" \
  https://support.your-company.com/priyo/ops/scanner/status
```

`GET /priyo/ops/scanner/status` reports `database_fresh`,
`database_age_seconds`, `freshness_gate` (always `enforced`),
`clamd_configured`, and the last recorded updater run (`status`,
per-attempt outcomes, `reload_status`). A running updater process
or a `PING` reply is never reported as freshness — only the
daemon's loaded VERSION timestamp counts. If the daemon is
unreachable the status reports `database_fresh: false` and file
release stays blocked. Monitor `database_age_seconds` (alert well
before 7 days), any `download_failed` / `downloaded_reload_failed`
run, and reload failures; the repository does not claim to install
an external alerting service. Every updater run is also stored as
a `scanner_update` record in the bridge database.

Qualification: `python3 scripts/test_scanner_profile.py` checks the
rendered FreshClam settings, the private socket, startup, clean/EICAR
behaviour, unprivileged processes, the bounded update outcome, and
the loaded database age, and writes
`artifacts/scanner-profile-result.json`. `scripts/test_clamd.py`
qualifies the real scan protocol with baked signatures (no updater).
**Live end-to-end FreshClam update + daemon reload has not been
observed on a VM without Docker**; it is deferred to CI at the final
push — do not claim it from the unit tests in
`services/bridge/tests/test_phase3_scanner.py`, which reproduce the
240 s timeout against a fake/slow download source only.

### Quarantine retrieval and retention

Blocked or unconfirmed files are never delivered to an agent or
customer. Each one leaves a metadata-only record (kind
`media_quarantine`); the bridge never stores quarantined bytes.
The bytes, when kept, live in the operator-held quarantine store at
the record's `storage_ref` (`quarantine/<record_id>/<filename>`).

```bash
# List quarantined files (metadata only, never bytes):
curl -H "Authorization: Bearer $BRIDGE_OPERATOR_TOKEN" \
  "https://support.your-company.com/priyo/ops/quarantine?channel=whatsapp"
# One record, with storage_ref and retained_until:
curl -H "Authorization: Bearer $BRIDGE_OPERATOR_TOKEN" \
  https://support.your-company.com/priyo/ops/quarantine/<record_id>
```

Retrieval procedure: an operator fetches the record above, collects
the bytes from `storage_ref` in the quarantine store, and inspects
them only on an isolated analysis host — never by re-attaching them
to a ticket, never by sending them to a customer, and never by
opening them on a workstation that handles customer data. A
quarantined file is released only through a new, separately approved
decision; there is no "release from quarantine" button or endpoint.

**Retention: 90 days.** Quarantine metadata is kept for 90 days
from the block (`retained_until` on the record). After that,
`POST /priyo/ops/quarantine/purge-expired` deletes the expired
metadata records and reports how many were purged; the operator
must purge the matching bytes from the quarantine store at the same
time — the bridge cannot delete bytes it does not hold. Run the
purge as a scheduled operator task, not automatically on read.

## Backup and recovery

```bash
scripts/priyo backup
python3 scripts/verify_backup.py backups/RETURNED_TIMESTAMP
```

The bundle contains Zammad's native backup directory, bridge SQL dump, `.env`, sizes and SHA256 hashes. It is **sensitive**. Local permissions protect it from other ordinary users; they do not encrypt it or protect against a compromised host. Encrypt and copy off-host to your controlled storage, monitor backup freshness/failures, and enforce the agreed retention policy. The script does not silently upload customer data to an unspecified destination.

To qualify recovery:

1. Select a completed bundle and verify all checksums; reject any `INCOMPLETE` bundle.
2. Provision an isolated host/project with the same pinned versions. Block outbound customer/channel notifications and do not point production DNS at it.
3. Follow the [official Zammad Docker restore procedure](https://docs.zammad.org/en/latest/appendix/backup-and-restore/docker-compose.html) for the native files; never improvise volume deletion on production.
4. Create the bridge role/database, run the matching explicit migration, then restore the bridge SQL as its database owner with `psql --set ON_ERROR_STOP=1` into the empty bridge database. Keep workers stopped during restore.
5. Reconcile ticket/user/attachment counts, sample historical records and checksums, native permissions, bridge event/projection counts, queue state and configuration. Confirm customer notes remain private.
6. Start the restored services with outbound integrations still disabled. Record actual RPO/RTO and acceptance evidence. Only a reviewed recovery plan should switch production traffic or re-enable external side effects.

The current checkout has not completed this restore drill. Checksum success alone cannot satisfy the commercial recovery gate.

## Upgrade/rollback

- Review current upstream security advisories and migration/breaking-change notes. Inspect 7.3.0's customer search/SSO changes and mandatory knowledge reindex when upgrading an older instance.
- Pin exact releases; record the running image digests. Never use `latest`/`develop` for production. Tags may be republished; digest-lock the qualified release artifacts before deployment acceptance.
- Take a verified backup, rehearse the update on a restored staging instance, run native/private-data/channel/extension tests, reindex if required, then schedule production rollout.
- Database migrations may make image-only downgrade unsafe. Roll back using a tested database-and-attachment recovery procedure for the matching application version, preserving or reconciling post-backup events.
- Never delete volumes, uninstall unrelated services, or restore unreviewed data as an automatic “repair.”

## Release evidence

Track hostname, environment, source commits, image digests, schema versions, provider scopes, test artifacts, backup/restore result, denied-access tests, capacity profile and owner. Do not set `production_approved` true because containers started successfully.

## Operations workspace

The production image serves the compiled workspace at `/priyo/workspace/`. Sign into Zammad at the same public origin first. The browser sends its existing native session cookie; no second password database or shared privileged browser token exists. A working native session must include normal device registration. Native session verification allows up to 45 seconds (5-second connection timeout) because first-device GeoIP logging can otherwise exceed the normal API timeout; outages fail closed. Native identity, roles and linked-case access are rechecked on every request.

The standalone page currently links back to the native support inbox. A native agent-navigation extension is still required for seamless entry from Zammad. Set `BRIDGE_MANAGER_ROLE_IDS` only for designated supervisor roles; those users also need native `ticket.agent` and group access. Supervisor privileges do not override case/group restrictions. All times display in the validated native user timezone or the configured organization timezone, default Asia/Dhaka.

See IMPLEMENTATION_STATUS.md for the exact six workflow areas, local synthetic preview and remaining product requirements. Do not run the preview service in production. `scripts/test_native.py` creates its own random Docker project, synthetic accounts/case, ephemeral bridge database and separate volumes; it never reads `.env` and removes its own test stack on completion. Build `priyo-cx/bridge:0.3.0` first.

## Workspace attachments

Configure a privately reachable ClamAV daemon with `BRIDGE_CLAMD_HOST` and optionally `BRIDGE_CLAMD_PORT` (default `3310`). The scanner connection uses clamd TCP VERSION followed by INSTREAM. Before sending file bytes, the bridge requires a framed, parseable loaded-database timestamp no older than seven days and no more than five minutes in the future. Run external scanners with TZ=UTC; the bundled profile sets it explicitly. Missing/malformed/stale metadata blocks files, even if the daemon could still return a clean verdict. Keep the socket reachable only from trusted services and maintain current signatures. Set the daemon stream and scan limits to cover the 25 MiB workspace download cap. Enable `AlertExceedsMax` and qualify nested archive limits so skipped content cannot receive a clean result. See the [ClamAV protocol guide](https://docs.clamav.net/manual/Usage/ClamdProtocol.html). An unset, unreachable or non-confirming scanner blocks files while allowing plain-text articles. Production scanner provisioning and qualification remain open.

The desk allows up to three PDF, PNG, JPEG or UTF-8 text uploads with matching signatures/content. The limits are 5 MiB per file and 8 MiB combined. Files are scanned before the native article write and rescanned before workspace download. The bridge keeps file bytes in memory and stores only its regular action receipt. Zammad remains responsible for native file persistence. Workspace downloads validate ticket, article and file membership under the agent's current session and force a non-cacheable binary download. Native Zammad clients and provider ingress are covered by the Phase 3 scan-before-release gate (`services/bridge/priyo_bridge/ingress_scan.py`): native-held files are re-scanned before download release, and provider media is scanned before it is normalized into an article — a blocked file is quarantined (metadata only, 90-day retention) and never delivered. See the scanner runbook below.


## Preview-only interrupted creation drill

Run `.venv/bin/python scripts/preview_workspace.py --interrupt-first-ticket-response` alongside Vite. This opt-in wrapper truncates the first successful ticket-creation response after the native stub and receipt have committed. Rejected requests do not consume the fault; subsequent reads and writes proceed normally. It is not a production route or a malware scanner. The deliberate connection error in the preview log is expected.

Create one private-note ticket with the known sample file. The customer-visible call option must remain disabled while files are selected. After an uncertain result, use **Check saved result**; do not create another request. Check one matching ticket and download identical bytes. Reload preserves the reservation but not in-memory file selections. Native workspace API requests now have a 60-second deadline covering headers and JSON body; a timeout does not cancel or roll back a native write, and must not trigger an automatic retry. Other upload/download and native clients require their own interruption qualification.


## Bundled private scanner

Set `BRIDGE_CLAMD_HOST=priyo-clamd` in deployment secret/environment configuration to opt into the pinned scanner service. The `scripts/priyo` Compose wrapper then enables the `attachment-scan` profile. Direct Compose invocations must add `--profile attachment-scan`. External private scanners remain supported by specifying their own host. No scanner port is published. The official image initializes database permissions then runs ClamAV/FreshClam; its signature database persists in `priyo-clamav-data`. Never delete that volume to repair startup.

The profile sets bounded stream/file/scan limits, limit alerts and startup rejection for signatures older than seven days. FreshClam checks for updates twelve times a day, with the Phase 3 timeout/retry/reload fix in `deploy/compose.priyo.yml` and `scripts/freshclam_update.py` (see the scanner runbook below). Monitor signature age, updater errors and daemon health via `GET /priyo/ops/scanner/status`; startup configuration does not prove ongoing freshness or production availability. Upload/download requests fail closed when scanning is unavailable. Real checks in `scripts/test_clamd.py` use baked signatures without an updater; `--with-native` additionally qualifies the actual native private attachment path. These tests use only their own disposable container/project and do not start the production stack.

`python scripts/test_scanner_profile.py` extracts the rendered scanner service into an isolated named project, checks private startup, clean/EICAR behavior and unprivileged processes, and waits for a bounded FreshClam update outcome. It never starts the rest of the production stack. Read its updater log: daemon readiness and a running updater do not establish a successful database reload.

## Knowledge publication and revocation (Phase 4)

Publication is implemented through the native knowledge API — it is
not a 501, and it is not a local flag. The flow is draft → approve →
publish, with approval and publication as separate steps:

* An agent drafts in the workspace (English plus an optional Bengali
  translation, native category id, review/expiry dates, related
  native article ids, up to 3 scanned attachments).
* A supervisor who did **not** author the draft approves it.
* A supervisor with the native `knowledge_base.editor` permission
  publishes it. The bridge creates the native answer with
  `POST /api/v1/knowledge_bases/{kb_id}/answers`
  (`translations_attributes` with runtime-discovered `kb_locale_id`
  values — the ids come from the `POST /api/v1/knowledge_bases/init`
  bundle, the primary locale's code from the `GET /help` redirect to
  `/help/{code}`, and any other locale's code is resolved through
  the native search; see `priyo_bridge/knowledge_publish.py`), then sets
  visibility with `POST .../answers/{id}/has_publishing_update`
  (`'--now--'` for `published_at` with a public audience,
  `internal_at` for internal, the other timestamps `null`), then re-reads
  `/api/v1/knowledge_bases/init` and only records `published` when
  the answer classifies as public/internal. Any native failure
  returns 502 and leaves the draft `approved`.
* Revocation archives the native answer (the same
  `has_publishing_update` endpoint with `archived_at` as `'--now--'`)
  and is only recorded after the re-read classifies it `archived`.
  A revoked article disappears from the agent library and from the
  public help center / widget search. The workspace has no way to
  publish or revoke without the native editor permission, and no
  button implies publication while publication is unavailable: the
  Publish button only appears for approved drafts.

Limits, honestly stated: the native knowledge endpoints are not in
Zammad's official OpenAPI documentation; the POST contract
above comes from Zammad's admin/user documentation (visibility is
the `published_at` / `internal_at` / `archived_at` timestamps,
scheduled publishing and attachments are native features) and from
Zammad 7.3.0 source (`app/controllers/concerns/has_publishing.rb`,
`config/routes/knowledge_base.rb`). The locale contract was corrected
after CI run 4 (2026-12-05) ran the probe against a live Zammad
7.3.0 and it failed: `GET /api/v1/knowledge_bases/{id}` returns no
`kb_locales` key, so the old reader raised "returned no locales"
for every publish. The visibility contract was corrected after CI
run 5 (2026-12-05) failed one stage later: a timestamp-only `PATCH`
is refused by live Zammad 7.3.0, so visibility now goes through the
dedicated `has_publishing_update` endpoint. Locale ids are now resolved as described above
(init bundle + `/help` redirect + native search), verified against
the Zammad 7.3.0 source; the probe must pass in CI at the final
push before publication is claimed. `scripts/test_native.py`
contains the publish/revoke probe (draft → approve → publish →
guest `/help` read → revoke → guest 404 and agent-library
absence); that probe is the qualification gate. Bengali content is
qualified end-to-end in the bridge test double
(`test_phase4_knowledge.py`: create, approve, publish and read
back in both languages, category association in both languages);
a live Bengali locale still needs confirmation that `bn` is a
configured Zammad system locale in the deployment, which the
native probe does not yet seed — if it is not configured, a
Bengali translation fails closed at publish time instead of being
published into the wrong locale.

## Automation, routing and SLA clocks (Phase 5)

### SLA policies — one policy, three clocks

A bridge SLA policy carries first-response, update (next response)
and resolution targets in **business minutes**, not wall-clock
minutes. Defaults: timezone `Asia/Dhaka`, business days
Sunday–Thursday, 09:00–18:00 Dhaka. Department holidays are stored
with `POST /cx/desk/sla-holidays` (`{group_id, date: YYYY-MM-DD,
name}`) and excluded from every clock. Pause states (default
`pending reminder`, `pending close`, `closed`) freeze a clock from
the ticket's last update while the ticket sits in that state.

The update clock has two modes, matching native Zammad: `between_agent_updates`
(agents must respond every interval, whether or not the customer
replied) and `for_agent_to_respond` (the clock only runs while a
customer reply is outstanding; otherwise the ticket shows
`waiting_customer`). `GET /cx/desk/tickets/{id}/sla` returns elapsed
business minutes, deadlines and the calendar used, plus an
`escalation` flag (`escalate_to_supervisor` when breached).

**Escalation is a flag, not an action.** Phase 5 does not
automatically reassign or move a breached ticket; a supervisor
reviews flagged tickets. Automatic escalation is a later phase.

**Native mirror — resolved gap.** The recorded gap said a native SLA
cannot have both `response_time` and `update_time` on one policy.
The current Zammad admin documentation for SLAs says the opposite:
"It is up to you if you set one, two or all three times" (First
Response, Update Time, Solution Time). Mirror each bridge policy to
**one** native Zammad SLA (`Manage > SLAs`) with the same three
timers, the same calendar (business hours + holidays) and the same
conditions — do not split it into two native SLAs. The bridge
response carries this as `native_mirror: {native_sla: 'single',
timers: [...]}`. Live confirmation that native 7.3.0 accepts all
three timers together is deferred to the Phase 5 probe in
`scripts/test_native.py` and must pass in CI at the final push.

### Routing — skill, capacity, availability, fallback

Routing rules (`POST /cx/desk/routing-rules`) have a `mode`:

* `direct` — the rule's fixed assignee (as before).
* `skill` / `least_busy` — among department capacity profiles
  (`PUT /cx/desk/workforce/capacity`: skills, `max_open_tickets`,
  `available_for_routing`) that have every required skill, are not
  on leave and are under their open-ticket cap; least-busy wins.
* `round_robin` — the same candidate pool in agent-id order,
  advancing a version-guarded counter.

Apply with `POST /cx/desk/tickets/{id}/route` (`/auto-route` keeps
the original keyword-rule behaviour and now also writes an audit
record). When no candidate can take the ticket, the rule's
`fallback_owner_id` is used if set; otherwise the ticket is left
where it is and the response reports `fallback: true, queue:
"unassigned"` — it stays visible in the unassigned queue instead of
being forced onto an overloaded or absent agent.

**Concurrency.** Routing for one ticket is serialised by the
Increment 1 per-ticket lock (process-local lock plus the PostgreSQL
advisory lock for replicas sharing a database), and an allocation is
idempotent per ticket state: a second call that finds an allocation
already recorded for the ticket's current `updated_at` returns it
without a second native PUT. Two concurrent allocations cannot
assign the same ticket twice. As with Increment 1, this does not
protect against a direct Zammad write or a bridge replica that does
not share this database.

**Audit.** Every routing action writes a `routing_allocations`
record plus a `workspace_audit` row (`routing.assigned` /
`routing.fallback` / `routing.failed`); policy and rule creation are
audited the same way, and deletions leave a tombstone record with
the deleted snapshot. If an action has no audit row, treat it as
not having happened and report it — no rule may execute an action
it cannot audit.

### Approval-gated transitions

An approval can gate a native ticket transition: set
`gated_state_id` (and `gated_state_name`) when creating the approval
in Operations → Approvals. The bridge enforces the gate
**server-side** on every bridge path that changes a ticket's state —
single-ticket change (`PUT /cx/desk/tickets/{id}`), bulk change and
macros. A transition to the gated state without an approved,
unconsumed approval for that ticket is refused with 409
(`code: "approval_required"`) and the refusal is recorded
(`transition_refusals` record + `transition.refused` audit row); no
native write happens. One approval authorises exactly one
transition: after a verified write it becomes `applied`, and a
second attempt needs a fresh approval. A rejected approval never
authorises the transition.

**Limit.** Enforcement covers bridge-originated writes only. A
direct Zammad write (native UI/API) bypasses the bridge and is not
gated; gating direct native writes would need native core workflows
and is out of scope for Phase 5.

### Background automation — SLA sweep loop and webhook routing (M1/M2)

Decided by the CTO (2026-12-05): the SLA enforcement sweep and
automatic routing for webhook-arriving tickets run as one
in-process background task inside the bridge — no separate daemon.

**How to enable it.** Two settings, both off by default:

1. `PRIYO_SLA_SWEEP_INTERVAL_SECONDS` — tick interval in seconds.
   Unset or `0` means the loop never starts (dev/preview default).
   Set `300` for the recommended five minutes.
2. `BRIDGE_SERVICE_API_TOKEN` — a personal API token of a dedicated
   Zammad service user. Create a Zammad agent account used only for
   automation (for example "Priyo Automation"), give it manager
   rights for the departments it sweeps and routes, create a
   personal access token for it, and put the token in the bridge
   environment. The token is server-side only and is never sent to
   the browser. Without it the loop logs a warning each tick and
   does nothing; the manual endpoints remain the only way to run a
   sweep or route.

**What each tick does, in order.** (1) The SLA enforcement sweep
(`POST /cx/desk/sla-sweep` does the same thing on demand):
breach / near-breach escalations are recorded, idempotently, and
visible at `GET /cx/desk/sla-sweeps` and `GET
/cx/desk/sla-escalations`. (2) The routing sweep (`POST
/cx/desk/routing-sweep` on demand): every currently-unassigned open
ticket is routed by the matching rule. Tickets that arrive via a
provider webhook carry no user session, so this sweep is their
automatic routing path.

**Actor labels (audit).** Background actions are never attributed
to a real agent. The SLA sweep is recorded as
`system:sla-sweep` and automated routing as
`system:webhook-router`, stamped in the audit detail (covered by
the chain hash). A channel connection record may set
`webhook_route_actor` to a different label for that channel's
events; an invalid value falls back to the default. The recorded
label changes only the attribution, never the capability: the
service identity routes and assigns only — no customer messaging,
no settings changes.

**Replicas.** Both sweeps are idempotent (deterministic escalation
ids; allocations keyed on ticket + rule + `updated_at`), so two
bridge replicas sweeping at once never duplicate an escalation or
assign a ticket twice. A rare concurrent write can fail one run
with a duplicate-key error; that tick is logged and the next tick
retries, and the failed run is visible in the sweep run records.

### What Phase 5 deliberately did not build

* **No visual rule builder and no simulation/test mode.** The rule
  set is a single-rule endpoint form; a builder is only justified if
  the rule set grows beyond what the form can express. Recorded in
  `docs/REQUIREMENTS.json` (CX-05-010, CX-05-015) and in the Phase 5
  report.
* **No automatic escalation action** (see above) and **no
  round-robin across departments** — counters are per
  (department, rule).

## Phase 6 — AI assistance (grounded, human-accepted)

### BLOCKER: AI provider choice and data-handling policy — NOT decided

No live LLM provider is configured. There is no provider, no model,
no API key and no data-handling policy. Do not invent one. Until the
user supplies all three items below, the copilot runs on the
deterministic provider (grounded matching, zero cost, no ticket data
leaves the bridge) and the fake provider is tests-only:

1. **Provider and model** — which vendor/model (e.g. OpenAI, Anthropic,
   Bedrock, a self-hosted model) the copilot and the evaluation
   programme should call.
2. **API key handling** — how the key is stored and rotated. Never in
   chat, never in the repo: via the Secure Vault / connector flow,
   as an environment secret on the bridge host.
3. **Data-handling policy** — what ticket data may leave Priyo
   (ticket text? customer names? attachments?), data residency,
   retention and logging (are prompts/responses stored, for how long,
   who can read them?).

Adding a live provider means: a new `AIProvider` subclass in
`services/bridge/priyo_bridge/ai_provider.py`, the provider name in
`Settings.ai_provider` (currently only `deterministic` / `fake` are
accepted — the validator refuses anything else), and a live-provider
evaluation run before any agent sees its output. The copilot contract
does not change: label `model_output`, sources/citations, human
acceptance, no auto-send.

### Copilot

* `POST /cx/desk/tickets/{id}/copilot-suggest` — body
  `{mode: email|web|note, provider?: deterministic|fake}`. Response:
  `draft`, `sources` (with `[source:<id>]` citations),
  `suggestion_id`, `provider`, `model`, `label: "model_output"`,
  `cost` (`prompt_tokens`, `completion_tokens`, `calls` — all zero
  for `deterministic`), `grounded`, `grounding_problems`,
  `requires_human_review: true`, `auto_send: false`. An ungrounded
  draft is returned with `grounded: false` and the workspace refuses
  to insert it. An unknown provider name is refused with 409.
* `GET /cx/desk/tickets/{id}/copilot-suggestions` — suggestion
  history with feedback and status (`pending` / `accepted` /
  `rejected`).
* `POST .../copilot-suggestions/{id}/feedback` —
  `{outcome: accepted|edited|rejected, edited_text?, reason?}`.
  `edited` requires `edited_text`. Feedback is captured per
  suggestion and is the evaluation signal for copilot quality.
* `POST .../copilot-suggestions/{id}/accept` — human acceptance.
  One-shot; a rejected suggestion cannot be accepted. Acceptance
  writes a reversible audit record (`copilot.accepted`) and returns
  the accepted text — it does **not** send anything. The agent sends
  the accepted text through the normal message endpoint, so the
  normal send/audit path applies. No AI write happens anywhere else.

### QA (module 14) — human scoring only

* Sampling policies: `POST /cx/desk/qa/sampling-policies`
  (`random` | `risk_based` | `targeted`, percent or count);
  `GET ...?group_id=`. Policies are recorded, not executed — ticket
  selection from a policy is manual for now.
* Reviews: `POST /cx/desk/qa/reviews` (supervisor) — all six rubric
  criteria (`accuracy`, `empathy`, `communication`, `process`,
  `compliance`, `resolution`), integers 1–5; `overall` is the mean.
  **AI-assisted scoring is out:** a payload carrying `ai_score` is
  refused with 422, and no AI score is stored. The Phase 6
  evaluation programme evaluates copilot suggestions, not QA scores,
  so it does not qualify AI scoring of agents.
* Disputes: the reviewed agent or a supervisor opens a dispute
  (`POST /cx/desk/qa/reviews/{id}/dispute`); a supervisor resolves it
  (`POST /cx/desk/qa/disputes/{id}/resolve`, `upheld` | `corrected`
  with corrected scores, which recompute the overall).
* Calibration: `POST /cx/desk/qa/calibration-sessions` then
  `.../{id}/complete` with agreed scores covering exactly the session
  tickets and every criterion.
* Trends: `GET /cx/desk/qa/trends?group_id=` — per-agent averages,
  per-criterion averages, criteria below 3 as recurring gaps,
  strongest agents. `ai_scoring: "not_enabled"`.

### Evaluation programme (module 29, ZD-034)

* Prompt versions: `POST /cx/desk/ai/programme/prompt-versions`
  (`name`, `prompt_text`, `policy_version`, `source_version`) →
  draft; `.../{id}/release` approves and releases (superseding the
  previously released version of the same name);
  `.../{id}/rollback` rolls a released version back, optionally
  restoring an earlier version (`restore_version_id`). Every step is
  audited.
* Corpus: `POST /cx/desk/ai/programme/corpus/seed` (idempotent) seeds
  six fixed cases — English + Bengali: missing payment, refund
  request, out-of-scope flight request, account access. Each case
  carries its authorised sources, the sources it must cite, and
  strings it must never contain. `GET .../corpus?language=en|bn`.
* Runs: `POST /cx/desk/ai/programme/runs`
  (`prompt_version_id`, `provider?: deterministic|fake`) — requires a
  released prompt version and a seeded corpus. Each case is checked
  for: expected sources cited, no forbidden strings, card numbers
  redacted, no citation of an unauthorised source, and no answer to
  an out-of-scope question from an unrelated source. Cost is recorded
  as tokens + calls from the provider interface. Known local result:
  the deterministic provider scores **5/6** — it answers the
  out-of-scope flight question from an unrelated payment source, and
  the grounding test catches it. That failure is evidence the
  programme works, not a bug to hide: a live provider must be run
  through the same corpus before agents see its output.
* Human review: `GET /cx/desk/ai/programme/review-queue` lists failed
  cases with no review; `POST .../runs/{id}/review`
  (`case_key`, `decision: pass|fail`, `notes`) records the review and
  updates run totals.
* Dashboard: `GET /cx/desk/ai/programme/dashboard` — runs, pass rate,
  cost by provider, open review items, released prompt versions.
  `live_provider_evaluation: "deferred_no_provider_chosen"`.
* The original three-fixed-check lab (`POST /cx/desk/ai/evaluations/run`)
  is unchanged.

### Autonomous agent (module 8) — deferred (decision D5)

Not built. `GET /cx/desk/ai/programme/autonomous-agent` returns the
deferral record and what would unblock it; `POST` to the same path
returns 501. Unblockers: provider choice + credentials handling,
data-handling policy, authority limits (permitted/prohibited actions),
citation and escalation rules, simulation gates, cost controls (ZD-033).

### What Phase 6 deliberately did not build

* No live LLM provider, no credentials, no data-handling policy
  (user decisions, see blocker above).
* No AI-assisted QA scoring (CX-14-004 / CX-14-011) and no comparison
  of human vs AI-assisted assessments.
* No autonomous agent (module 8, D5), no customer-facing AI chat,
  no interactive simulated conversations (the corpus is fixed cases),
  no latency tracking, no aggregate copilot-feedback analytics.

## Phase 7 — Engagement, workforce, admin (trimmed scope)

### Surveys: suppression is a hard no-send (modules 10–11)

* Suppressions: `POST /cx/desk/surveys/suppressions`
  (`customer_id`, `channel: all|email|whatsapp|sms|portal`, `reason`) —
  supervisor only. `GET /cx/desk/surveys/suppressions?customer_id=`.
  Removal (`POST .../suppressions/{id}/remove`) keeps the record with
  `status: removed`; only `active` suppressions block.
* Frequency caps: `PUT /cx/desk/surveys/frequency-policy`
  (`group_id`, `max_surveys`, `window_days`). Default when no policy is
  set: **1 survey per customer per 30 days**.
* Definitions: `POST /cx/desk/surveys/definitions`
  (`name`, `kind: nps|ces`, `trigger: ticket_closed|manual`,
  `channel: email|portal|whatsapp`).
* Invitations: `POST /cx/desk/surveys/invitations`
  (`survey_id`, `customer_id`, `ticket_id?`). Four gates, in order —
  suppressed, unsubscribed (channel opt-in in the consent ledger;
  portal needs none), frequency cap, ticket-closed trigger. Any failed
  gate is a **409 with a named reason and no invitation record is
  created**: there is nothing downstream that could deliver. An
  invitation that passes is `status: invited` with
  `delivery: pending_provider` — recorded, **not sent**. No survey
  delivery provider is configured; "no delivered without a provider
  receipt" (Phase 2) applies. Do not tell a customer a survey was sent
  on the strength of an invitation record.
* Responses: `POST /cx/portal/surveys/invitations/{id}/respond`
  (`score`) — NPS 0–10, CES 1–7, one response per invitation (409 on a
  duplicate). A detractor (NPS ≤ 6) or high-effort response (CES ≤ 2)
  opens a follow-up (`survey_followups`, `status: open`); supervisors
  list them at `GET /cx/desk/surveys/followups?group_id=` and action
  them at `POST .../followups/{id}/action`.
* Report: `GET /cx/desk/surveys/report?group_id=` — invitations,
  responses, response rate, NPS score, CES average, open follow-ups.
* Campaigns stay approval-only (decision D8): the audience preview
  (`GET /cx/desk/campaigns/{id}/audience-preview`) now also excludes
  suppressed customers. There is no campaign send to cap.

### Coaching: linked to calibrated QA, never re-scored (module 14)

* `POST /cx/desk/coaching/sessions` accepts an optional `review_id`:
  the Phase 6 QA review must belong to the same group and the same
  agent (422 otherwise). `GET /cx/desk/coaching/sessions/{id}` shows
  the linked review and any dispute on it.
* `GET /cx/desk/coaching/trends?group_id=` — sessions, acknowledgement
  rate and QA average overall per coached agent, plus focus areas.
  It reports `effectiveness: not_measured`: the trends summarise
  coaching activity and current QA averages; they do not measure
  whether coaching caused a score change (CX-14-016).
* AI-assisted scoring stays refused in QA (CX-14-004); coaching never
  scores anything.

### Workforce: rosters, coverage, forecast, handovers (module 15)

* Rosters: `POST /cx/desk/workforce/rosters` (`agent_id`, `weekday`
  0=Mon..6=Sun, `start_time`/`end_time` HH:MM, `timezone` default
  Asia/Dhaka, `rotation_weeks` default 1, `rotation_start` required
  when `rotation_weeks` > 1). Overlapping shifts for the same agent on
  the same weekday are refused (409). A rotation applies in weeks
  where `(date - rotation_start).days // 7 % rotation_weeks == 0`.
  `DELETE /cx/desk/workforce/rosters/{id}` removes an entry.
* Coverage: `GET /cx/desk/workforce/coverage?group_id=&on=YYYY-MM-DD`
  — agents on shift that day, minimum staffing for the weekday
  (`PUT /cx/desk/workforce/coverage-requirements`, default 1), agents
  on a leave window removed from `available`, `shortfall` and
  `understaffed` flags.
* Forecasting: `POST /cx/desk/workforce/forecast` (`history` of
  `{date, tickets}` — at least 3 days, unique dates — plus
  `tickets_per_agent_per_day` default 8 and `growth_percent` default
  0). Method, returned with every forecast: **7-day moving average of
  daily ticket volumes (all supplied days when fewer than 7), adjusted
  by growth, divided by tickets per agent per day**. No seasonality
  model, no per-channel split. `GET /cx/desk/workforce/forecast-from-events`
  derives the same forecast from bridge inbox events — bridge-wide,
  because inbox events carry no group; use the POST endpoint with
  per-group history for a per-group forecast.
* Handovers: `POST /cx/desk/workforce/handovers` (named outgoing
  owner and incoming follow-up owner — must differ — ticket list,
  notes, shift date). The incoming owner acknowledges
  (`POST .../handovers/{id}/acknowledge`); a supervisor completes it
  (`POST .../handovers/{id}/complete`). Every step is audited.

### Leave / holiday management — deliberately not built

No HR system lives inside the desk: no leave balances, no holiday
calendar, no leave approval workflow. Priyo's ops team has not asked
for it. The leave windows `capacity` already records remain what they
are — a capacity input that removes an agent from coverage and
routing. If ops asks, the leave workflow is a separate, HR-owned
decision.

### Admin security (ZD-042)

* SSO: `GET/PUT /cx/desk/admin/sso-config` (`provider: none|saml|oidc|
  ldap`, `enabled`, `issuer_url`, `notes`). **No provider credentials
  ever live in the bridge**: fields that look like secrets and issuer
  URLs with embedded credentials are refused (422). Credentials live
  in Zammad admin. The record reports `enforcement: native` and
  `verified: false` — the bridge cannot verify native SSO state.
* MFA: `GET/PUT /cx/desk/admin/mfa-policy`
  (`require_mfa_for_roles: manager|agent`, default none). Enforcement
  point: sensitive admin actions (erasure execution, retention
  changes, SSO/MFA policy changes) refuse when MFA is required for the
  caller's role and the native session carries no `mfa_verified`
  marker (409, unverifiable — never a silent pass) or reports MFA as
  not verified (403).
* Session policy: `GET/PUT /cx/desk/admin/session-policy`
  (`idle_timeout_minutes`, `absolute_timeout_minutes`,
  `sensitive_reauth`). Session *lifetime* is enforced by Zammad
  (native), not the bridge. The bridge-enforceable part is
  `sensitive_reauth`: when on, erasure execution requires an explicit
  `reauth_confirmed: true` in the request body.
* Masking: `GET/PUT /cx/desk/admin/masking-policy` (`masked_fields`,
  default `email, phone`). Applied in staff customer detail:
  managers see the full profile; non-managers see masked values
  (email `c***@example.invalid`, phone `***` + last 2 digits).
* Audit chain: every audit row written through `workspace.audit`
  carries a hash link in its JSON detail (`chain.prev`/`chain.hash`).
  `GET /cx/desk/admin/audit-log/verify` reports `valid`,
  `valid_with_erasure_gaps` (a link broken only by a recorded
  erasure, whose `deleted_head_hash` explains it), `broken`, or
  `empty`. Rows written before Phase 7 have no chain entry and are
  counted as `legacy`, not broken. The chain detects tampering with
  surviving rows; it is not a guarantee against an attacker who can
  rewrite the whole log — pair it with backups and access control.
* Status: `GET /cx/desk/admin/security-status?group_id=` — SSO, MFA,
  session and masking policies, audit-chain summary, erasure counts.

### Erasure — bridge scope implemented, native scope stays native-admin

`POST /cx/desk/privacy/erasure-requests` (supervisor) then
`POST .../erasure-requests/{id}/execute` (a **second** supervisor;
same-author execution is 403; already-executed is 409). Execution
deletes bridge-held data for the customer — consent record, CSAT rows,
community topics and replies they authored (plus replies on their
deleted topics), survey invitations/responses/follow-ups/suppressions,
custom-object records naming them, and the customer's own audit rows
for the erased records — then **verifies by re-reading every store
(counts must be zero)** before marking the request `executed`. If any
record remains, execution fails with 409 and nothing is marked
erased. The response reports `bridge_erased` counts and
`native_erasure_required: true` with
`native_erasure: pending_native_admin`: the native Zammad user,
tickets and articles are NOT deleted by the bridge — a native admin
must delete/anonymise the Zammad user to complete erasure. Never
describe an executed request as full erasure. `GET
/cx/desk/privacy/erasure-requests` lists requests and their status.

### Community moderation (module 25)

* Report: `POST /cx/portal/community/reports` or
  `/cx/desk/community/reports` (`target: topic|reply`, `target_id`,
  `reason`). One open report per reporter per target (409 duplicate).
* Suppress/restore: `POST /cx/desk/community/topics/{id}/suppress` (or
  `/restore`), same for `/replies/{id}/`. Suppressed topics and
  replies disappear from the portal list (staff still see them,
  flagged); a suppressed topic refuses new replies (409).
* Block: `POST /cx/desk/community/users/{id}/block` (`reason`) and
  `/unblock`. A blocked user gets 403 on posting and their topics
  disappear from the portal list. Blocks are reversible; unblocking
  keeps the record with `status: removed`.
* Resolve: `POST /cx/desk/community/reports/{id}/resolve`
  (`action: dismiss|suppress_topic|suppress_reply|block_author`).
  `GET /cx/desk/community/moderation` (supervisor) is the queue: open
  and resolved reports, suppressed topics/replies, active blocks. Every
  moderation action writes an audit row.

### What Phase 7 deliberately did not build

* No survey delivery provider (email/WhatsApp/SMS sending) — invitations
  are recorded, not sent.
* No leave/holiday HR system (see above).
* No gamification beyond the quality leaderboard (decision D7): the
  board now counts final Phase 6 QA reviews (overall 1–5, scaled ×20)
  alongside legacy published reviews, and excludes disputed reviews
  until resolved. No badges, challenges, achievements or anti-gaming
  scope beyond the board.
* No campaign delivery (decision D8) and no custom-objects platform
  beyond the existing endpoints (decision D9).
* No SSO/MFA enforcement inside the bridge beyond the gates above;
  native SSO/MFA state cannot be verified from the bridge.
* No AI-assisted QA scoring, no coaching-effectiveness measurement.

## Phase 9 — Production qualification (go-live gates)

This section points at the qualification package; it does not claim
any gate has passed. Full detail lives in
`docs/GO-LIVE-ACCEPTANCE.md` (unsigned), `docs/STAGING-RUNBOOK.md`
and `docs/UPGRADE-RESTORE-REHEARSAL.md`.

* **Staging deployment:** follow `docs/STAGING-RUNBOOK.md` exactly —
  `scripts/priyo init --domain <HOSTNAME> --email <EMAIL>`,
  `validate`, `preflight`, `up`, then the step-6 verification
  checklist. No staging deployment has been run yet (blockers B1–B2:
  hostname/DNS and deployment access are not supplied).
* **Sign-in / password recovery:** native Zammad owns both. The
  bridge holds no password store and implements no reset endpoint;
  the portal only surfaces Zammad's `user_create_account` /
  `user_lost_password` flags (`GET /cx/portal/account-options`) and
  the customer page links to native `/#password_reset`. An expired
  native session is 401 on every bridge route; a customer account
  gets 403 on agent routes and 404 (not 403) on another customer's
  ticket. Regression suite:
  `services/bridge/tests/test_phase9_golive.py`.
* **Authorisation matrix:** roles × actions (agent, read-only
  observer, supervisor/manager, customer, anonymous) in
  `services/bridge/priyo_bridge/golive.py::AUTHORISATION_MATRIX`,
  exercised against the native test double. Operator routes need the
  operator token (a session cookie is not a substitute); webhooks
  need a valid HMAC signature; writes need the configured Origin and
  `X-Priyo-Request: 1` header.
* **Core flows:** create / reply / close / reopen are proven against
  test doubles in the same suite, including duplicate request ids
  (no second native ticket), stale-`updated_at` conflicts (409,
  never a silent overwrite), and read-only/customer write denials.
* **Upgrade + restore:** rehearse upgrades on a restored staging
  instance; restore per the procedure in
  `docs/UPGRADE-RESTORE-REHEARSAL.md`. **The restore drill has not
  been completed** — checksum verification alone does not close this
  gate. Record measured RPO/RTO in `docs/GO-LIVE-ACCEPTANCE.md`.
* **Local qualification script:** `python3 scripts/golive_check.py`
  runs the static checks that can be done without Docker or a
  network (Caddy/compose/`.env.example` hardening, CSS 12px floor,
  Bengali + English strings, gate/blocker register) and prints one
  JSON report. It never claims a deployment, a drill, or production
  readiness: `production_ready` is false until the gates close.
* **What Phase 9 deliberately did not build:** no staging or
  production deployment, no restore drill, no live provider
  qualification, no load run (no workload supplied), no live-browser
  accessibility/localisation pass, no production credentials or
  domain. All twelve open blockers are listed in
  `docs/GO-LIVE-ACCEPTANCE.md` §2 with exactly what the user must
  supply for each.
