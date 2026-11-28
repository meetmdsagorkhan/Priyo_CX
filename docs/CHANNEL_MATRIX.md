# Channel qualification matrix

All user-listed channels remain in scope. None is live-connected or production accepted in this checkout. Native support below means an implementation candidate confirmed in documentation/source, not that credentials, settings, bidirectional behavior or the complete requested feature set have been tested.

| Channel/integration | Starting point | What must be built or verified | External prerequisites |
| --- | --- | --- | --- |
| Website chat | Native widget + Priyo agent view (local native protocol qualified) | Offline contact, persistent identity, consent, attachments, chat-to-ticket history, recovery, optional call controls | Controlled website, HTTPS, widget allowlist, staffing |
| Mobile-app chat | Custom SDK/embedded entry | Signed app identity, notifications, conversation persistence, uploads and reconnect | iOS/Android application integration and push credentials |
| IMAP/SMTP email | Native | Threading, spoofing/loop handling, attachment limits, delivery and recovery | Mailbox credentials, SMTP identity, SPF/DKIM/DMARC |
| Gmail/Google Workspace | Native Google email integration | OAuth scopes, consent configuration, refresh/revocation and mail round trip | Organization-owned Google project and mailbox |
| Microsoft Outlook/M365 | Native Graph/IMAP options | Tenant consent, least scopes, token refresh and inbound/outbound verification | Microsoft tenant/app/mailbox |
| WhatsApp | Native Cloud API driver | Current 24-hour/template policy, templates, media, receipts, failed deliveries, identity and rate limits | Meta business/app, eligible phone number, webhooks, provider charges |
| Facebook feed posts/comments | Native Facebook channel | Page permission review, supported comment types, permissions, media and lifecycle | Meta Page/app and review |
| Facebook Messenger | Custom official adapter | DM subscription, two-way dispatch, allowed messaging windows, reply composer integration and receipts | Meta Page/app and required permissions/review |
| Instagram DMs/comments | Custom official adapter | Supported professional-account DM/comment events, media, identity and reply limitations | Eligible account, Meta app and relevant permissions |
| SMS | Native driver candidates include Twilio/MessageBird and massenversand | Country sender rules, number provisioning, encoding/segments, STOP/consent, inbound signatures and delivery receipts | SMS provider account and approved sender |
| Telegram | Native bot driver | Bot chat behavior, media, group/scope requirements, webhook verification/reconnect | Bot token, public HTTPS webhook |
| LINE | Custom official adapter | Messaging API events, signature, two-way replies/push quotas/media/identity | LINE official account/channel and approved access |
| WeChat | Custom official adapter | Exact account/product eligibility, event encryption/signature, session windows, messaging scope | Eligible official account and region/provider approvals |
| WeCom | Custom official adapter | Separate enterprise/customer-service product selection, encrypted callbacks, user mapping and scopes | Enterprise/WeCom account, application access |
| X | Conditional official API adapter | Current approved DM/post use case, commercial access, subscriptions/rate limits and privacy | Approved developer application and applicable API plan |
| Discord | Custom official bot adapter | Guild/channel access, DM limitations, permitted intents, moderation, attachments and thread mapping | Controlled bot installation and required permissions |
| Twilio voice | Native CTI/call-log integration candidate plus provider media | Call control vs logging, routing, consent/recording, callback, transcript and ticket linkage | Voice account/number, regulatory and recording settings |
| SIP/PBX | Generic CTI/call events plus chosen PBX integration | CDR ingestion, call state, transfer/recording permissions and provider signaling | PBX/SIP trunk, network and telephony operations |
| Browser audio/video | Separate qualified WebRTC integration | Invite/accept/reject/end, TURN, device permissions, transfer, recording and interrupted sessions | Media service/server, TURN networking and storage |
| Screen sharing/cobrowsing | Browser capture plus dedicated session integration | Separate explicit consent, sensitive-area masking, revoke/disconnect and activity logs | Browser/device permission and controlled app integration |
| Remote device control | Separate implementation and explicit authorization | Scope, consent, revocation, OS limits, audit, isolation; browser screen sharing does not confer remote control | Supported host agent, security review and user opt-in |
| Custom channel | Versioned adapter contract | Idempotent ingress/outbox, identity, provider message IDs, delivery reconciliation, permissions and media | Documented supported provider API |

## Business and productivity integrations

The catalogue also names internal systems, Google Sheets, Notion, Confluence, SharePoint, Zapier, Make and n8n. These are not chat channels. Implement connectors using supported APIs/webhooks and permission-scoped access. Provider installation alone does not provide data synchronization. Confirm exact objects, direction, consent/retention, change detection, replay and reconciliation before implementation. No external account access or plugin installation has been performed merely because a service appears in the catalogue.

## Acceptance template for each adapter

Record provider/account/test environment, API version, scopes, review status and test timestamp. Run real inbound and outbound plain text, Unicode/Bengali text, each supported media type, identity reconnection, repeated delivery, revoked credentials, rate limiting, retry/ambiguous timeout, delivery/read events, private-note exclusion, reply-in-history and customer-to-agent handoff. Add unsupported operations with the exact provider reason. Every accepted operation links to evidence; “configured” is not “accepted.”

First-party starting references: [Zammad channel index](https://admin-docs.zammad.org/en/latest/), [WhatsApp limitations](https://admin-docs.zammad.org/en/latest/channels/whatsapp/limitations.html), [Facebook feed behavior](https://admin-docs.zammad.org/en/latest/channels/facebook.html), [article types](https://docs.zammad.org/en/latest/api/ticket/articles.html). Detailed implementation of custom providers must consult their current official API documentation at that time; this matrix deliberately does not invent their changing limits or approval outcomes.

## Workspace media checkpoint

Existing tickets support file attachments on private notes and eligible native email replies. New tickets can include attachments on a private first note or an explicit outgoing email. Outgoing first email derives its recipient and department sender from current native records; it does not accept browser-supplied envelopes. The attachment and body share one native article write and one duplicate-write receipt. A successful email response reports queued. The same receipt never establishes provider delivery. Other channel conversations retain private notes and defer customer dispatch to their native or future adapter workflows. Channel labels use native article types, including distinct Facebook feed and Messenger labels.

Actual pinned ClamAV clean/EICAR/ZIP/size/unavailable checks and a disposable Zammad private-attachment byte round trip passed on 27 November. Loaded-signature freshness is checked before each workspace file request. The rendered private scanner passed startup/clean/EICAR checks; FreshClam downloads timed out before its 240-second deadline. Remaining qualification includes successful production signature updates/reload and monitoring, protected downloads after access revocation, and a controlled mailbox round trip with attachment checksum comparison. Provider-specific limits, outbound delivery status and reconciliation remain open. The sample workspace and mocked tests are integration mechanics evidence only.

Home-machine follow-up: disposable Zammad 7.3.0 private-first-note attachment bytes, duplicate creation and customer-session denial passed using only the fixture scanner. Browser post-commit response interruption and receipt recovery also passed, including the 60-second deadline without reloading. This earlier checkpoint used a fixture scanner. The actual-daemon qualification above supersedes its scanner gap; provider media and live delivery remain unqualified.

## Native website chat checkpoint — 27 November 2026

Tickets → Live chat uses the native same-origin WebSocket and cookie session. Actual disposable Zammad passed visitor queue, agent acceptance, two-way Bengali text, native acknowledgements/history, visitor reconnect and close/offline. The synthetic browser verified agent controls and responsive message discovery. Production website installation, identity/consent, attachments, ticket transcript linking and live browser recovery remain open; see LIVE_CHAT.md. No social-media account is connected by this implementation.

## Channel-source navigation — 28 November

Channels now separates native creation-source ticket filters from the dedicated Live chat workspace. Email, WhatsApp, Facebook feed, Messenger, Telegram, SMS, Phone, Web forms and X filters are navigation over native tickets, not connection status or proof of outbound support. Filters use the creation article type; the inspector still identifies the current conversation channel. New provider adapters and all live qualification in this matrix remain open.

Native selector references: [indexed creation attributes](https://docs.zammad.org/en/latest/install/elasticsearch/indexed-attributes.html), [ticket search and conditions](https://docs.zammad.org/en/latest/api/intro.html). SQL fallback does not interpret Lucene query text as these field conditions; the source filter uses structured conditions with native IDs.


## Email attempt reconciliation — 28 November

Public outgoing email now shows native mail-transport acceptance, last-attempt failure or unconfirmed status. These do not establish recipient delivery or read status. Failed native jobs may still retry; the workspace adds no automatic resend. Read-only conversation refresh keeps the draft and focus. Actual isolated loopback SMTP failure metadata passed; transport-success UI fixtures are synthetic. Successful real mailbox round trips, bounces, delivery receipts and provider reconciliation remain unqualified.
