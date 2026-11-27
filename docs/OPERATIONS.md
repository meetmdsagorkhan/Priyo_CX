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

The desk allows up to three PDF, PNG, JPEG or UTF-8 text uploads with matching signatures/content. The limits are 5 MiB per file and 8 MiB combined. Files are scanned before the native article write and rescanned before workspace download. The bridge keeps file bytes in memory and stores only its regular action receipt. Zammad remains responsible for native file persistence. Workspace downloads validate ticket, article and file membership under the agent's current session and force a non-cacheable binary download. Native Zammad clients and provider ingress have their own paths and require separate scan-before-release and quarantine coverage.


## Preview-only interrupted creation drill

Run `.venv/bin/python scripts/preview_workspace.py --interrupt-first-ticket-response` alongside Vite. This opt-in wrapper truncates the first successful ticket-creation response after the native stub and receipt have committed. Rejected requests do not consume the fault; subsequent reads and writes proceed normally. It is not a production route or a malware scanner. The deliberate connection error in the preview log is expected.

Create one private-note ticket with the known sample file. The customer-visible call option must remain disabled while files are selected. After an uncertain result, use **Check saved result**; do not create another request. Check one matching ticket and download identical bytes. Reload preserves the reservation but not in-memory file selections. Native workspace API requests now have a 60-second deadline covering headers and JSON body; a timeout does not cancel or roll back a native write, and must not trigger an automatic retry. Other upload/download and native clients require their own interruption qualification.


## Bundled private scanner

Set `BRIDGE_CLAMD_HOST=priyo-clamd` in deployment secret/environment configuration to opt into the pinned scanner service. The `scripts/priyo` Compose wrapper then enables the `attachment-scan` profile. Direct Compose invocations must add `--profile attachment-scan`. External private scanners remain supported by specifying their own host. No scanner port is published. The official image initializes database permissions then runs ClamAV/FreshClam; its signature database persists in `priyo-clamav-data`. Never delete that volume to repair startup.

The profile sets bounded stream/file/scan limits, limit alerts and startup rejection for signatures older than seven days. FreshClam checks for updates twelve times a day. Monitor signature age, updater errors and daemon health in production; startup configuration does not prove ongoing freshness or production availability. Upload/download requests fail closed when scanning is unavailable. Real checks in `scripts/test_clamd.py` use baked signatures without an updater; `--with-native` additionally qualifies the actual native private attachment path. These tests use only their own disposable container/project and do not start the production stack.

`python scripts/test_scanner_profile.py` extracts the rendered scanner service into an isolated named project, checks private startup, clean/EICAR behavior and unprivileged processes, and waits for a bounded FreshClam update outcome. It never starts the rest of the production stack. Read its updater log: daemon readiness and a running updater do not establish a successful database reload.
