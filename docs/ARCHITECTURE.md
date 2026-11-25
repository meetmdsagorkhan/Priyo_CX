# Priyo CX architecture

Status: selected architecture with a working extension-ingress foundation and six persisted operations workflow areas; full catalogue implementation and production acceptance remain open. See REQUIREMENTS.json for individual requirements. Nothing in this document is a certification that a planned component is implemented.

## One product, clear ownership

Zammad owns people, customers, permissions, groups, tickets, messages/articles, assignments, native automation, knowledge, native audit, time accounting, and native portal authentication. Priyo CX must never maintain competing authoritative copies of those records. Its native web/mobile agent workspace is the initial working UI.

Extension storage owns only genuinely additional records: incidents, approval instances, structured form submissions, quality reviews, coaching, shift plans, survey responses, consent evidence, campaigns/experiments, AI evaluations, custom objects and recognition. Each reference to a case/user stores its Zammad ID and enforces live authorization through Zammad. Do not expose extension records using knowledge of a ticket ID alone.

```mermaid
flowchart LR
    C[Customers and agents] --> E[HTTPS edge]
    E --> Z[Zammad workspace, portal and API]
    E --> P[Priyo CX extensions]
    Z --> DB[(Zammad PostgreSQL)]
    Z --> ES[(Elasticsearch)]
    Z --> R[Redis and Memcached]
    Z -->|signed webhooks| B[Durable bridge inbox]
    B --> Q[(Extension PostgreSQL)]
    Q --> W[Extension workers]
    W --> P
    P -->|scoped API, user authorization| Z
    N[Native channel providers] <--> Z
    X[Additional official channel adapters] <--> P
```

The bridge currently receives authenticated ticket metadata and builds a projection. It does **not** yet dispatch channels, award points, send campaigns, or run AI. Those handlers require their own models, authorization policies, tests and acceptance records.

## Boundaries

- Maintain the official Zammad Compose definition unchanged in deploy/upstream. Use a versioned Priyo CX override, supported settings, Object Manager fields, APIs and webhooks first. Any unavoidable Ruby/frontend package must be scoped, documented, licensed appropriately, and run in upstream regression tests on every upgrade.
- Same domain and navigation for agents. Add tested extension panels to the native workspace; do not hide different unrelated applications behind a menu and call that one app. Native Zammad remains usable if nonessential analytics extensions are unavailable. The operations workspace is served at `/priyo/workspace/` alongside the native support inbox. Its six workflow areas are detailed in IMPLEMENTATION_STATUS.md; native navigation integration and all catalogue acceptance remain open.
- Browser identity must come from the authenticated Zammad user. Never place the bridge operator token or a system integration token in a browser bundle. Use native session authentication for native components. The extension BFF verifies native session identity and case/group permissions on every request, with exact-origin and custom-header CSRF protection for cookie-authenticated writes. Do not assume a reverse proxy or a customer organization provides authorization.
- Service accounts are separate by function, with minimum API scopes, documented ownership, rotation and revocation. Customer portals must never use an agent-wide service token to return customer cases.
- External identities use `(provider, provider_account, external_user_id)`. Verification is required before merging contacts across channels. Matching an unverified display name/email is insufficient.
- Channel replies must have actual dispatch, delivery status, provider IDs and reconciliation. A public note saved to a ticket is not proof that a message was sent. Internal collaboration always uses non-delivery article types.
- Database changes go through explicit migrations; application startup does not opportunistically alter production schema. No direct writes to Zammad database tables from the Python bridge.

## Event contract

Signed ingress: `POST /priyo/webhooks/zammad`; signature `X-Hub-Signature-256: sha256=<hex HMAC over exact raw body>`. Secret is generated locally. The raw body is bounded and verified before parsing. Only ticket ID, update timestamp, state ID, owner ID and group ID are stored; names, emails, subjects, article bodies, attachments and private notes are excluded.

Canonical metadata produces an event key. A unique primary key deduplicates concurrent provider retries. HTTP 202 is sent after database commit, never before. The current key deliberately represents a ticket **snapshot**, not every message or business action: two different activities with the same case snapshot can collapse. Future message/action handlers require explicit source event/article IDs and a separately versioned event contract.

Workers claim with a row lock and skip locked on PostgreSQL, a compare-and-swap update, bounded attempts, leases and delayed retries. Processing and projection update commit together. An older source timestamp cannot overwrite a newer projection. Lost leases recover; exhausted jobs become dead and require investigation/replay. Operator replay creates an operation record. The operator token is for machine operations only; human per-user replay authorization and stronger audit are future work.

Exactly-once external delivery is not promised. Future outbound handlers must use a transactionally written outbox, provider idempotency where available, per-conversation ordering, rate-limit handling, signed receipt verification, and an `unknown` outcome for ambiguous network failures. Blindly retrying a timeout can send duplicates.

## Planned extension domains

| Domain | Models and invariant | Required integration |
| --- | --- | --- |
| Channels | Account, verified identity, conversation mapping, message, delivery attempt, receipt, media asset | Native adapters first; missing channels through official APIs. Outbound driver must appear in the case composer and retain full history. |
| Case operations | Incident, incident-ticket link, dependency, approval definition/version/instance/decision, form/schema/submission, guide/session | Zammad ticket authorization, state transitions, checklists and custom fields. Sensitive actions run only after server-side approval. |
| Service quality | Survey definition/invitation/response, rubric/version/evaluation, coaching action, appeal | Case resolution events, authenticated customer flow, deduplicated invitations, reviewer access. |
| Workforce | Shift, timezone, leave, roster, capacity, handover, assignment lease | Native groups/owners; staffing is advisory until routing has passed concurrency tests. |
| Engagement | Consent ledger, suppression, audience snapshot, campaign/version/approval, journey state, experiment allocation | Consent-aware dispatch, unsubscribe, frequency caps, reply-to-inbox mapping. |
| AI | Provider configuration, approved sources, access-scoped retrieval, prompt version, evaluation run, trace, budget, review | Upstream AI where sufficient; permitted tools, explicit human handoff, prompt-injection tests, cost accounting. |
| Live assistance | Call/session/participant, invitation, consent, recording reference, revocation | Qualified WebRTC provider/server plus TURN, device/network tests, recording policy and retention. Remote control is a separately governed feature. |
| Knowledge/community | Article review/expiry, topic/post/reaction/solution/moderation | Native knowledge plus extension workflows. Forum identity and moderation require their own abuse tests. |
| Business objects | Object definition/version, field policy, relationship, record, lifecycle | Schema validation, per-field/per-record policy, search and workflow events, import/export. |
| Recognition | Immutable award source, scoring version, adjustment/appeal, opt-out, challenge | Verified QA/CSAT/SLA events, eligibility/complexity normalization. Never award solely on closing volume. |
| Extensions | Package/version, requested scopes, approval, install, revocation, audit | Sandboxed embeds, restrictive CSP, authenticated capabilities, private extension registry. |

## Deployment and operations

The initial topology is a single production host with persistent volumes and a separate staging instance, backed by encrypted off-host backups. This is not high availability. Required RPO, RTO, uptime and capacity targets must be set before sizing and load qualification; no invented service guarantee is implied. A later HA topology needs tested PostgreSQL failover, shared object storage, redundant workers/web nodes, and replacement of any single-host assumptions.

Only the edge publishes ports 80/443. Databases, search, cache, Rails, WebSocket and bridge stay on the Compose network. Caddy terminates TLS and forwards WebSockets. Remove externally supplied identity headers before Zammad; configure trusted proxies and browser-facing HTTPS. Off-host integrations need outbound network access, so service networking is not globally marked `internal`.

Secrets are outside version control with owner-only access; Compose environment variables remain visible to Docker administrators. Production secret-manager integration, encrypted disks, key backup and rotation are deployment responsibilities to qualify, not capabilities implied by `.env`.

The bridge runs as an unprivileged OS user with no added Linux capabilities, a read-only root filesystem, explicit migration job and a worker heartbeat. Both application databases use separate non-superuser application roles. Native dependency bootstrap superusers are kept separate.

Backup includes Zammad's native backup, extension PostgreSQL dump, configuration, manifest and checksums. Local backups alone are not disaster recovery. Restore into an isolated instance, reconcile cases/attachments and queue state, measure recovery time, and retain a signed acceptance result before commercial go-live. Never restore into live volumes as an unreviewed script side effect.
