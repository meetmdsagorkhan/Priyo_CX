# Connections, channels and integrations — Increment 12

Local-only. No channel in this checkout is live-connected, and nothing
in this document claims otherwise. The single source of truth for the
inventory is `services/bridge/priyo_bridge/channel_registry.py`; the
operator script `scripts/channel_inventory.py` prints it without a
server, database or credentials (`python scripts/channel_inventory.py`
or `--json`).

## Connection manager

`services/bridge/priyo_bridge/connections.py` — one stored record per
channel (`WorkspaceRecord` kind `channel_connection`, id `conn-<channel>`).

| Endpoint | Method | Auth | Purpose |
| --- | --- | --- | --- |
| `/cx/connections` | GET | manager | Every channel with its status, health, transport, `live_qualified`. |
| `/cx/connections/health` | GET | manager | Operator health report: per-channel health + counts + `live_connected` (empty until a live qualification exists). |
| `/cx/connections/{channel}` | GET | manager | One channel's status. |
| `/cx/connections/{channel}/connect` | POST | manager + mutation | Connect on `test-fake` or `native`; `live` is refused with 501 and stored as `pending_live` (disabled). |
| `/cx/connections/{channel}/disconnect` | POST | manager + mutation | Disable the channel. |
| `/cx/connections/{channel}/check` | POST | manager + mutation | Re-check health. Only the test transport can be checked by the bridge. |

Connection states: `not_connected`, `connected_test`, `via_native`,
`pending_live`, `disabled`, `error`. Health: `ok` (test transport
answering), `degraded`, `down`, `unknown` (not connected, native — the
bridge cannot check native health — or pending live).

**Secrets.** A connection record never holds a secret value. It holds
`secret_ref`: the *name* of a secret in the operator secret store, e.g.
`WHATSAPP_ACCESS_TOKEN`. The name must match `^[A-Za-z][A-Za-z0-9_]{2,119}$`;
anything else (including a pasted token) is rejected with 422.

## Channel adapters (test transport)

`services/bridge/priyo_bridge/channel_adapters.py` — one generic adapter
(`BaseChannelAdapter` over an injected `FakeTransport`, labelled
`test-fake`) for email, Messenger, Instagram, Telegram, SMS, Facebook,
phone and web forms. WhatsApp keeps its Phase 2 `WhatsAppAdapter`.
LINE, WeChat, WeCom, X and Discord have no adapter; enabling them
returns 501, and the legacy adapter registry (`POST
/cx/desk/channels/adapters`) now allows `transport: 'test-fake'`
registration for exactly the nine adapter channels, always with
`live_qualified: false`.

Shared policy for every adapter:

* Private notes are never sent; inbound events never create one.
* Repeat delivery of the same provider message id returns a duplicate
  marker and creates no second article.
* Media is dispatched or released only with a passing scan gate
  (`scanned=True`); inbound media without one is quarantined, never released.
* Messaging windows are enforced where the provider has one
  (Messenger and Instagram: 24 hours; WhatsApp: 24 hours, Phase 2).
* SMS sends require a recorded opt-in consent entry per recipient.
* Phone records call logs only; web forms are inbound only. Their
  `send_*` methods refuse with `ChannelNotSupported` rather than
  pretending to send.
* An ambiguous send (transport timeout) lands on `unknown` and is
  never retried automatically.

## Delivery reconciliation and retry

`services/bridge/priyo_bridge/delivery.py` — `channel_delivery()` now
covers every generic provider article type (Messenger, Facebook,
Instagram, Telegram, SMS) with the same rule as WhatsApp: `delivered`
/ `read` / `failed` only from a provider receipt carrying a provider
message id; anything else is `unknown`. Queued/accepted is never
delivered.

`retry_decision(state, failure_kind)` — the bridge **never automatically
retries an outbound customer message**, for any failure kind
(`timeout`, `send_failed`, `rate_limited`, `not_sent`). An ambiguous
send may already have been delivered, so a resend risks a duplicate;
only a human operator, after checking the provider, may deliberately
resend. `not_sent` items (never left the outbox) may be sent once.

## Webhooks

`services/bridge/priyo_bridge/webhooks.py` — `POST /cx/webhooks/{channel}`.

1. Unknown channel → 404; no adapter → 501; channel not connected on
   the test transport, or webhook not configured → 409 (refused before
   any signature work).
2. Signature verification (timing-safe) per the channel's declared
   scheme: `hmac-sha256` (`X-Hub-Signature-256` / `X-Priyo-Channel-Signature`),
   `hmac-sha1` (`X-Twilio-Signature` / `X-Hub-Signature`, hex or base64),
   `secret-token` (`X-Telegram-Bot-Api-Secret-Token`). Bad or missing
   signature → 401.
3. The body must be the bridge-normalized envelope
   `{provider_message_id, from, type, body, media_id}` (WhatsApp uses
   `from_phone`). A live provider needs a provider-to-envelope
   translator; that translator is not implemented and is part of live
   qualification.
4. Text events are deduped by provider message id and return the
   normalized article payload (the caller posts it through the
   authenticated desk path; the webhook never writes a native article).
   Media events carry no provider bytes on the test transport, so the
   file is quarantined by metadata and no article is produced.

**Limitation, recorded honestly:** the bridge stores no per-provider
webhook secret, so verification currently uses the bridge's own
`webhook_secret` (the Phase 2 precedent). Until per-channel secrets
exist in the operator secret store, the operator must configure the
provider's webhook secret to that value.

## Live chat: a session IS a conversation

`services/bridge/priyo_bridge/live_chat.py` — the bridge owns only the
queue record (session state, participants, message list). The visitor
socket, presence and actual transport remain native Zammad.

Lifecycle: `waiting` → `active` → `closed` (terminal). A waiting chat
is an unassigned conversation in the unified queue.

| Endpoint | Method | Auth | Purpose |
| --- | --- | --- | --- |
| `/cx/chat/sessions` | POST | — (visitor entry) | Create a waiting session (`visitor_id`, optional `topic_id`, `origin`). |
| `/cx/chat/queue` | GET | agent | Waiting sessions as unified-queue items. |
| `/cx/chat/sessions/{id}` | GET | agent | Full session with messages. |
| `/cx/chat/sessions/{id}/accept` | POST | agent + `chat.agent` | Accept a waiting session. |
| `/cx/chat/sessions/{id}/messages` | POST | agent (+ `chat.agent` for agent messages) | Append one message (1–4096 chars, max 500/session). |
| `/cx/chat/sessions/{id}/close` | POST | agent + `chat.agent` | Explicit close; terminal. |
| `/cx/chat/sessions/{id}/link-ticket` | POST | agent + `chat.agent` | Record the native ticket the transcript belongs to. |

Queue item shape (for the Increment 10 unified-inbox frontend):
`{session_id, kind: 'chat_session', channel: 'livechat', state,
visitor_id, topic_id, owner_id, ticket_id, created_at, waiting_seconds,
messages_count, preview}`. The frontend renders these in the same queue
as tickets (filter `?source=livechat`); selecting one opens the session
detail. Stored agent messages carry `delivery: {status: 'queued'}` —
the bridge accepted the write; visitor receipt is native Zammad's
evidence and is never claimed here. No automatic retry, no offline
write queue, no message may be added to a closed session.

## What the user must still supply (live connections)

Per channel, in full, in `channel_registry.py` (`user_supply_list()`)
and printed by `scripts/channel_inventory.py`. In short:

* **Email:** mailbox (IMAP) credentials + SMTP identity, SPF/DKIM/DMARC, support mailbox address and routing group.
* **Gmail:** org-owned Google Cloud project (Gmail API), OAuth client credentials + mailbox, admin consent, refresh/revocation procedure.
* **Outlook/M365:** Entra app registration with least-privilege scopes, tenant admin consent + mailbox, refresh/revocation procedure.
* **WhatsApp:** non-production WhatsApp Business account + test number, Meta app credentials, approved template list, webhook URL + verify token/app secret.
* **Facebook feed / Messenger / Instagram:** Meta app with the required permissions after review, Page id + Page access token, webhook subscription + app secret (Instagram: professional account linked to a Page).
* **Telegram:** bot token from @BotFather, public HTTPS webhook URL + secret token, bot username and allowed chats/groups.
* **SMS:** provider account (e.g. Twilio/MessageBird), approved sender number/id, account credentials + webhook signing secret, country sender rules and opt-in/STOP consent records.
* **Phone:** voice provider account + number or SIP/PBX trunk, call-control-vs-logging scope, recording consent wording + retention, CDR feed if any.
* **Web forms:** hosted form(s) + delivery endpoint, field mapping, spam/abuse protection.
* **Live chat / widget:** controlled website origin(s), native Chat topic id(s), staffing + concurrency preferences, visitor consent wording, knowledge base id + locale.
* **LINE / WeChat / WeCom / X / Discord:** accounts, app credentials and webhook configuration as listed in the registry — plus an adapter still has to be built; none exists.
* **Integrations (Sheets, Notion, Confluence, SharePoint, Zapier, Make, n8n):** accounts, tokens and the exact objects/direction to sync — plus a connector still has to be built; none exists.
* **Platform:** production hostname + deployment access (blocker B1) and production admin access.

Live WhatsApp qualification, live AI provider choice, SMTP identity and
go-live blockers B1–B12 remain open. Nothing in Increment 12 closes them.
