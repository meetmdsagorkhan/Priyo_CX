"""Channel and integration registry for Priyo CX (Increment 12).

Single source of truth for the connection inventory: every channel and
integration in scope, its implementation status, its transport, its
webhook signature scheme, and exactly what the user must still supply
for a live connection. This module is pure data — no imports from the
bridge — so the connection manager, the webhook receiver, the
inventory script and the docs all read the same list.

Status vocabulary (honest, no live claims):

* ``implemented`` — bridge code exists and runs (on the test transport
  unless stated otherwise).
* ``implemented_native`` — Zammad 7.3.0 owns the channel; the bridge
  does not re-implement it. "Native" is not "configured": native
  configuration and credentials are still open until an administrator
  configures them in Zammad.
* ``test_transport`` — a bridge adapter exists on the in-memory
  ``test-fake`` transport only. It never contacts a provider.
* ``missing`` — no adapter exists. Registration / live use returns 501.

No entry here holds a credential, a key, an account id or a phone
number. ``user_supply`` lists what the user must provide, in words,
so he can answer it in one pass.
"""

# Channels with a bridge adapter on the test-fake transport. The legacy
# adapter-registry endpoint (channel_adapter.register_adapter) allows
# ``transport: 'test-fake'`` registration for exactly these channels.
# WhatsApp keeps its own adapter class; the others use
# channel_adapters.BaseChannelAdapter.
ADAPTER_CHANNELS = frozenset({
    'whatsapp', 'email', 'messenger', 'instagram', 'telegram', 'sms',
    'facebook', 'phone', 'webform',
})

# Channels whose ingress is native Zammad (bridge webhook receiver
# refuses them: Zammad, not the bridge, owns provider ingress there).
NATIVE_INGRESS_CHANNELS = frozenset({'email', 'livechat', 'widget'})

CHANNELS = {
    'email': {
        'label': 'Email (IMAP/SMTP)',
        'kind': 'channel',
        'article_type': 'email',
        'direction': 'both',
        'implementation': 'implemented_native',
        'transport': 'native',
        'signature': None,
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'Mailbox credentials for the support mailbox (IMAP) and SMTP identity (host, port, TLS, sender address).',
            'SPF, DKIM and DMARC records for the sending domain.',
            'Confirmation of the support mailbox address and the group it routes to.',
        ],
        'notes': 'Outbound email is native Zammad delivery. The bridge reads native attempt status only; a native "success" is transport acceptance, never recipient delivery.',
    },
    'gmail': {
        'label': 'Gmail / Google Workspace',
        'kind': 'channel',
        'article_type': 'email',
        'direction': 'both',
        'implementation': 'implemented_native',
        'transport': 'native',
        'signature': None,
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'An organization-owned Google Cloud project with the Gmail API enabled.',
            'OAuth client credentials and the mailbox to connect, with admin consent for the required scopes.',
            'Refresh-token / revocation procedure for the connected mailbox.',
        ],
        'notes': 'Native Google email integration in Zammad; not configured in this checkout. No live mailbox round trip has run.',
    },
    'outlook': {
        'label': 'Microsoft Outlook / M365',
        'kind': 'channel',
        'article_type': 'email',
        'direction': 'both',
        'implementation': 'implemented_native',
        'transport': 'native',
        'signature': None,
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A Microsoft Entra app registration in the organization tenant, with least-privilege Graph/mail scopes.',
            'Tenant admin consent and the mailbox to connect.',
            'Token refresh / revocation procedure for the connected mailbox.',
        ],
        'notes': 'Native Graph/IMAP options in Zammad; not configured in this checkout. No live mailbox round trip has run.',
    },
    'whatsapp': {
        'label': 'WhatsApp',
        'kind': 'channel',
        'article_type': 'whatsapp message',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': 24,
        'user_supply': [
            'A non-production WhatsApp Business account and test phone number.',
            'Meta app credentials (app id/secret, phone-number id, access token) — supplied via the operator secret store, never in code.',
            'The approved template list (template names and their approved wording).',
            'Webhook URL and verify token / app secret for signature verification.',
        ],
        'notes': 'Adapter policy (24-hour window, templates, dedup, scan gate, no auto-retry) implemented on test-fake only. Live qualification is open (blocker B-WhatsApp).',
    },
    'facebook': {
        'label': 'Facebook feed (posts / comments)',
        'kind': 'channel',
        'article_type': 'facebook feed comment',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A Meta app with the Facebook Pages permissions required for the Page, after Meta permission review.',
            'The Facebook Page id and a Page access token (operator secret store).',
            'Webhook subscription for feed events, with the app secret for signature verification.',
        ],
        'notes': 'Test-transport adapter replies to comments only; it never posts to a feed. Native Facebook channel is the live candidate and is not configured.',
    },
    'messenger': {
        'label': 'Facebook Messenger',
        'kind': 'channel',
        'article_type': 'facebook direct-message',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': 24,
        'user_supply': [
            'A Meta app with the Messenger permissions required for the Page, after Meta permission review.',
            'The Facebook Page id and a Page access token (operator secret store).',
            'Webhook subscription for Messenger events, with the app secret for signature verification.',
        ],
        'notes': 'Test-transport adapter enforces the 24-hour standard-messaging window. No live Page is connected.',
    },
    'instagram': {
        'label': 'Instagram DMs / comments',
        'kind': 'channel',
        'article_type': 'instagram direct-message',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': 24,
        'user_supply': [
            'An eligible Instagram professional account linked to a Facebook Page.',
            'A Meta app with the Instagram messaging permissions, after review.',
            'Webhook subscription for Instagram events, with the app secret for signature verification.',
        ],
        'notes': 'Test-transport adapter covers DMs and comment replies within the 24-hour window. No live account is connected.',
    },
    'telegram': {
        'label': 'Telegram',
        'kind': 'channel',
        'article_type': 'telegram',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'secret-token',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A Telegram bot token from @BotFather (operator secret store).',
            'The public HTTPS webhook URL and the secret token set on the webhook.',
            'The bot username and the chats/groups it is allowed to serve.',
        ],
        'notes': 'Test-transport adapter has no messaging window; group/scope behaviour still needs live qualification.',
    },
    'sms': {
        'label': 'SMS',
        'kind': 'channel',
        'article_type': 'sms',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha1',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'An SMS provider account (e.g. Twilio/MessageBird) and an approved sender number or alphanumeric sender id.',
            'Provider account SID / auth token (operator secret store) and the webhook signing secret.',
            'Country sender rules and the opt-in / STOP consent record for each recipient.',
        ],
        'notes': 'Test-transport adapter refuses to send without a recorded consent entry. Encoding/segments and delivery receipts need live qualification.',
    },
    'phone': {
        'label': 'Phone (voice / call log)',
        'kind': 'channel',
        'article_type': 'phone',
        'direction': 'inbound_log',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': None,
        'supports_outbound': False,
        'window_hours': None,
        'user_supply': [
            'A voice provider account and number (e.g. Twilio Voice) or a SIP/PBX trunk, with call-control vs call-logging scope decided.',
            'Recording consent wording and the recording retention setting.',
            'The CTI/call-event feed (CDR) the bridge should ingest, if any.',
        ],
        'notes': 'Test-transport adapter records call logs only. Outbound call control, transfer, recording and transcripts are NOT implemented.',
    },
    'webform': {
        'label': 'Web forms',
        'kind': 'channel',
        'article_type': 'web',
        'direction': 'inbound',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': None,
        'supports_outbound': False,
        'window_hours': None,
        'user_supply': [
            'The hosted form(s) and the endpoint that delivers submissions to the bridge.',
            'The field mapping (name, email, subject, message) for each form.',
            'Spam / abuse protection for the public form endpoint.',
        ],
        'notes': 'Inbound only. A web-form submission normalizes to a ticket payload; there is no outbound send on this channel.',
    },
    'livechat': {
        'label': 'Live chat (website)',
        'kind': 'channel',
        'article_type': None,
        'direction': 'both',
        'implementation': 'implemented_native',
        'transport': 'native',
        'signature': None,
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'The controlled website origin(s) and the native Chat topic id(s) to enable.',
            'Staffing and concurrent-session preferences for the chat topic.',
            'Visitor consent / privacy wording for the website.',
        ],
        'notes': 'Transport is native Zammad (same-origin WebSocket, cookie session); the bridge adds the session-as-conversation queue model in live_chat.py. Production website installation and browser qualification remain open.',
    },
    'widget': {
        'label': 'Support widget (knowledge / ticket / chat entry)',
        'kind': 'channel',
        'article_type': None,
        'direction': 'both',
        'implementation': 'implemented',
        'transport': 'native',
        'signature': None,
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'The exact HTTPS website origin(s) to allowlist for the widget.',
            'The knowledge base id and locale, and the chat topic id, to expose in the widget.',
        ],
        'notes': 'Widget settings, allowlisted origins and public knowledge search are implemented in the bridge. Widget-originated chat sessions use the live-chat session model; the visitor socket itself is native Zammad.',
    },
    'line': {
        'label': 'LINE',
        'kind': 'channel',
        'article_type': None,
        'direction': 'both',
        'implementation': 'missing',
        'transport': None,
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A LINE official account and Messaging API channel (channel secret + channel access token).',
            'Webhook URL with signature verification enabled.',
        ],
        'notes': 'No adapter exists. Push quotas, media and identity rules need live qualification.',
    },
    'wechat': {
        'label': 'WeChat',
        'kind': 'channel',
        'article_type': None,
        'direction': 'both',
        'implementation': 'missing',
        'transport': None,
        'signature': 'hmac-sha1',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'An eligible WeChat official account and its app id / app secret.',
            'Region/provider approvals and the event encryption / signature configuration.',
        ],
        'notes': 'No adapter exists. Account/product eligibility is unconfirmed.',
    },
    'wecom': {
        'label': 'WeCom',
        'kind': 'channel',
        'article_type': None,
        'direction': 'both',
        'implementation': 'missing',
        'transport': None,
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A WeCom enterprise account and the customer-service application access.',
            'Encrypted callback configuration and user-mapping rules.',
        ],
        'notes': 'No adapter exists. Enterprise/customer-service product selection is unconfirmed.',
    },
    'x': {
        'label': 'X (Twitter)',
        'kind': 'channel',
        'article_type': None,
        'direction': 'both',
        'implementation': 'missing',
        'transport': None,
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'An approved X developer application and the applicable API plan.',
            'The approved DM/post use case, with subscription and rate-limit terms.',
        ],
        'notes': 'No adapter exists. Commercial API access and the approved use case are unconfirmed.',
    },
    'discord': {
        'label': 'Discord',
        'kind': 'channel',
        'article_type': None,
        'direction': 'both',
        'implementation': 'missing',
        'transport': None,
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A controlled Discord bot installation with the required permissions and intents.',
            'The guild(s)/channel(s) the bot may serve and the moderation rules.',
        ],
        'notes': 'No adapter exists. DM limitations and permitted intents need live qualification.',
    },
}

# Business / productivity integrations named in the catalogue. These are
# not chat channels. None is implemented; provider installation alone
# would not provide data synchronization in any case.
INTEGRATIONS = {
    'google_sheets': {
        'label': 'Google Sheets',
        'implementation': 'missing',
        'user_supply': ['A Google Cloud project with the Sheets API, the spreadsheet(s), and the exact objects/direction to sync.'],
        'notes': 'No connector exists.',
    },
    'notion': {
        'label': 'Notion',
        'implementation': 'missing',
        'user_supply': ['A Notion integration token and the database/page ids to sync, with the exact objects/direction.'],
        'notes': 'No connector exists.',
    },
    'confluence': {
        'label': 'Confluence',
        'implementation': 'missing',
        'user_supply': ['A Confluence site, an API token with the required scopes, and the spaces/pages to sync.'],
        'notes': 'No connector exists.',
    },
    'sharepoint': {
        'label': 'SharePoint',
        'implementation': 'missing',
        'user_supply': ['A Microsoft tenant app with SharePoint scopes and the site/library to sync.'],
        'notes': 'No connector exists.',
    },
    'zapier': {
        'label': 'Zapier',
        'implementation': 'missing',
        'user_supply': ['A Zapier account and the exact Zaps (trigger/action, objects, direction) to build.'],
        'notes': 'No connector exists. Webhook endpoints for Zapier triggers are the generic receiver in webhooks.py.',
    },
    'make': {
        'label': 'Make',
        'implementation': 'missing',
        'user_supply': ['A Make account and the exact scenarios (trigger/action, objects, direction) to build.'],
        'notes': 'No connector exists.',
    },
    'n8n': {
        'label': 'n8n',
        'implementation': 'missing',
        'user_supply': ['An n8n instance (self-hosted or cloud) and the exact workflows to build.'],
        'notes': 'No connector exists.',
    },
}

# Native Zammad itself is the authoritative store; it is not a channel
# to "connect", but operators need it in the inventory.
ZAMMAD_NATIVE = {
    'label': 'Zammad 7.3.0 (native)',
    'kind': 'platform',
    'implementation': 'implemented_native',
    'user_supply': [
        'Production hostname and deployment access (go-live blocker B1).',
        'Production admin credentials / access for channel configuration.',
    ],
    'notes': 'Authoritative for identity, roles, groups, customers, tickets, articles and native delivery. The bridge never replaces it.',
}


def channel_ids():
    return list(CHANNELS)


def inventory_summary():
    """Counts by implementation status, for the health report and docs."""
    summary = {'implemented': 0, 'implemented_native': 0, 'test_transport': 0, 'missing': 0}
    for entry in CHANNELS.values():
        summary[entry['implementation']] += 1
    summary['integrations_missing'] = sum(
        1 for entry in INTEGRATIONS.values() if entry['implementation'] == 'missing')
    summary['total_channels'] = len(CHANNELS)
    return summary


def user_supply_list():
    """Exact itemised list of what the user must supply, per channel."""
    return {cid: list(entry['user_supply']) for cid, entry in CHANNELS.items()}
