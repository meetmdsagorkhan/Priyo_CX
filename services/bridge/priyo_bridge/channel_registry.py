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

Increment 23: the five channels that were ``missing`` (LINE, WeChat,
WeCom, X, Discord) now have test-transport adapters, so no channel is
``missing`` any more. Nothing here is live: every new adapter runs on
``test-fake`` only, and live qualification is still open for all of
them. This increment also adds the Social / IM channel groupings
(``SOCIAL_CHANNELS``, ``IM_CHANNELS``) used by ``social.py``,
``im_hub.py`` and the inventory script.
"""

# Channels with a bridge adapter on the test-fake transport. The legacy
# adapter-registry endpoint (channel_adapter.register_adapter) allows
# ``transport: 'test-fake'`` registration for exactly these channels.
# WhatsApp keeps its own adapter class; the others use
# channel_adapters.BaseChannelAdapter.
ADAPTER_CHANNELS = frozenset({
    'whatsapp', 'email', 'messenger', 'instagram', 'telegram', 'sms',
    'facebook', 'phone', 'webform',
    'line', 'wechat', 'wecom', 'x', 'discord',
})

# Channels whose ingress is native Zammad (bridge webhook receiver
# refuses them: Zammad, not the bridge, owns provider ingress there).
NATIVE_INGRESS_CHANNELS = frozenset({'email', 'livechat', 'widget'})

# Social brand channels (Increment 23, ``social.py``): public pages /
# profiles whose posts and comments an agent can publish, reply to and
# convert into tickets. A brand links one account per channel.
SOCIAL_CHANNELS = frozenset({'facebook', 'x', 'instagram'})

# Instant-messaging hub channels (Increment 23, ``im_hub.py``): the
# "All Conversations" hub covers these. Zoho's "Business Messaging"
# is not a separate channel here — it is Meta's umbrella name for
# business messaging on Messenger, Instagram and WhatsApp, which are
# already listed. No separate ``business_messaging`` channel exists.
IM_CHANNELS = frozenset({
    'whatsapp', 'telegram', 'line', 'wechat', 'wecom', 'messenger', 'instagram',
})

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
        'notes': 'Outbound email is Priyo Helpdesk delivery. The bridge reads native attempt status only; a native "success" is transport acceptance, never recipient delivery.',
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
        'notes': 'Native Google email integration in Priyo Helpdesk; not configured in this checkout. No live mailbox round trip has run.',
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
        'notes': 'Native Graph/IMAP options in Priyo Helpdesk; not configured in this checkout. No live mailbox round trip has run.',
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
        'notes': 'Adapter policy (24-hour window, templates, dedup, scan gate, no auto-retry) implemented on test-fake only. Live qualification is open (blocker B-WhatsApp). IM hub channel (Increment 23).',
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
        'notes': 'Test-transport adapter replies to comments only; it never posts to a feed. Native Facebook channel is the live candidate and is not configured. Social brand channel (Increment 23): public posts are published through social.py on the same test transport, never live.',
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
        'notes': 'Test-transport adapter enforces the 24-hour standard-messaging window. No live Page is connected. IM hub channel (Increment 23).',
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
        'notes': 'Test-transport adapter covers DMs and comment replies within the 24-hour window. No live account is connected. Social brand channel and IM hub channel (Increment 23).',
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
        'notes': 'Test-transport adapter has no messaging window; group/scope behaviour still needs live qualification. IM hub channel (Increment 23).',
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
        'notes': 'Transport is Priyo Helpdesk (same-origin WebSocket, cookie session); the bridge adds the session-as-conversation queue model in live_chat.py. Production website installation and browser qualification remain open.',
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
        'notes': 'Widget settings, allowlisted origins and public knowledge search are implemented in the bridge. Widget-originated chat sessions use the live-chat session model; the visitor socket itself is Priyo Helpdesk.',
    },
    'line': {
        'label': 'LINE',
        'kind': 'channel',
        'article_type': 'line message',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A LINE official account and Messaging API channel (channel secret + channel access token).',
            'Webhook URL with signature verification enabled.',
        ],
        'notes': 'Increment 23: test-transport adapter added (BaseChannelAdapter). Push quotas, media and identity rules need live qualification. IM hub channel.',
    },
    'wechat': {
        'label': 'WeChat',
        'kind': 'channel',
        'article_type': 'wechat message',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha1',
        'supports_outbound': True,
        'window_hours': 48,
        'user_supply': [
            'An eligible WeChat official account and its app id / app secret.',
            'Region/provider approvals and the event encryption / signature configuration.',
        ],
        'notes': 'Increment 23: test-transport adapter added (BaseChannelAdapter). The 48-hour window is the adapter\'s own policy; live qualification must confirm it against the provider. Account/product eligibility is unconfirmed. IM hub channel.',
    },
    'wecom': {
        'label': 'WeCom',
        'kind': 'channel',
        'article_type': 'wecom message',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A WeCom enterprise account and the customer-service application access.',
            'Encrypted callback configuration and user-mapping rules.',
        ],
        'notes': 'Increment 23: test-transport adapter added (BaseChannelAdapter). Enterprise/customer-service product selection is unconfirmed. IM hub channel.',
    },
    'x': {
        'label': 'X (Twitter)',
        'kind': 'channel',
        'article_type': 'twitter direct-message',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'An approved X developer application and the applicable API plan.',
            'The approved DM/post use case, with subscription and rate-limit terms.',
        ],
        'notes': 'Increment 23: test-transport adapter added (BaseChannelAdapter). Public posts use native article type "twitter status"; DMs use "twitter direct-message". Commercial API access and the approved use case are unconfirmed. Social brand channel.',
    },
    'discord': {
        'label': 'Discord',
        'kind': 'channel',
        'article_type': 'discord message',
        'direction': 'both',
        'implementation': 'test_transport',
        'transport': 'test-fake',
        'signature': 'hmac-sha256',
        'supports_outbound': True,
        'window_hours': None,
        'user_supply': [
            'A controlled Discord bot installation with the required permissions and intents.',
            'The guild(s)/channel(s) the bot may serve and the moderation rules.',
        ],
        'notes': 'Increment 23: test-transport adapter added (BaseChannelAdapter). DM limitations and permitted intents need live qualification. IM hub channel.',
    },
}

# Business / productivity integrations named in the catalogue, plus every
# Priyo-product-style and third-party integration from the Zoho audit
# (§17b/§17d). These are not chat channels.
#
# ``family``: ``priyo_product`` = the Priyo equivalent of a Zoho product
# (CRM, Projects, Flow, ...); ``third_party`` = an outside service.
# ``implementation`` is ``test_transport`` for every entry: each one has
# a test-fake adapter in ``integration_adapters.py`` that runs declared
# canned ``test_actions`` and never contacts a provider. Nothing here is
# live-connected; ``user_supply`` lists exactly what live qualification
# still needs, per integration. ``test_actions`` carry sample results
# only — clearly labelled sample data, never presented as live.
INTEGRATIONS = {
    'google_sheets': {
        'label': 'Google Sheets', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Google Cloud project with the Sheets API, the spreadsheet(s), and the exact objects/direction to sync.'],
        'notes': 'Test-fake adapter only. Appends a sample row preview; no sheet is written.',
        'test_actions': [{'id': 'append_row_preview', 'label': 'Preview appending a ticket row',
                          'sample': {'sample': True, 'sheet': 'Sample sheet', 'row': {'ticket': '#100', 'status': 'Open'}}}],
    },
    'notion': {
        'label': 'Notion', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Notion integration token and the database/page ids to sync, with the exact objects/direction.'],
        'notes': 'Test-fake adapter only. Returns a sample page preview; nothing is created in Notion.',
        'test_actions': [{'id': 'create_page_preview', 'label': 'Preview creating a page from a ticket',
                          'sample': {'sample': True, 'database': 'Sample database', 'title': 'Ticket #100 — sample'}}],
    },
    'confluence': {
        'label': 'Confluence', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Confluence site, an API token with the required scopes, and the spaces/pages to sync.'],
        'notes': 'Test-fake adapter only. Returns a sample page preview; nothing is created in Confluence.',
        'test_actions': [{'id': 'create_page_preview', 'label': 'Preview creating a page from a ticket',
                          'sample': {'sample': True, 'space': 'Sample space', 'title': 'Ticket #100 — sample'}}],
    },
    'sharepoint': {
        'label': 'SharePoint', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Microsoft tenant app with SharePoint scopes and the site/library to sync.'],
        'notes': 'Test-fake adapter only. Returns a sample upload preview; no file is uploaded.',
        'test_actions': [{'id': 'upload_file_preview', 'label': 'Preview uploading a ticket attachment',
                          'sample': {'sample': True, 'library': 'Sample library', 'file': 'ticket-100-sample.txt'}}],
    },
    'zapier': {
        'label': 'Zapier', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Zapier account and the exact Zaps (trigger/action, objects, direction) to build.'],
        'notes': 'Test-fake adapter only. The trigger/action catalogue is automation_catalogue.py; webhook endpoints for Zapier triggers are the generic receiver in webhooks.py.',
        'test_actions': [{'id': 'list_triggers', 'label': 'List the triggers Zapier can use',
                          'sample': {'sample': True, 'triggers': ['ticket.created', 'ticket.closed', 'webhook.received']}},
                         {'id': 'test_trigger', 'label': 'Send a test ticket.created event',
                          'sample': {'sample': True, 'event': 'ticket.created', 'ticket': '#100'}}],
    },
    'make': {
        'label': 'Make', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Make account and the exact scenarios (trigger/action, objects, direction) to build.'],
        'notes': 'Test-fake adapter only. Scenarios run against the trigger/action catalogue; no live Make scenario exists.',
        'test_actions': [{'id': 'list_triggers', 'label': 'List the triggers Make can use',
                          'sample': {'sample': True, 'triggers': ['ticket.created', 'ticket.closed', 'webhook.received']}}],
    },
    'n8n': {
        'label': 'n8n', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['An n8n instance (self-hosted or cloud) and the exact workflows to build.'],
        'notes': 'Test-fake adapter only. Workflows run against the trigger/action catalogue; no live n8n workflow exists.',
        'test_actions': [{'id': 'list_triggers', 'label': 'List the triggers n8n can use',
                          'sample': {'sample': True, 'triggers': ['ticket.created', 'ticket.closed', 'webhook.received']}}],
    },
    # --- Priyo-product-style integrations (Zoho equivalents, audit §17b) ---
    'crm': {
        'label': 'Priyo CRM', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The CRM workspace/account to sync with and the sync direction for tickets and contacts.',
                         'Which contact fields map to Priyo customers, and who owns conflicts.'],
        'notes': 'Priyo equivalent of Zoho CRM: two-way sync of tickets/contacts. Test-fake only; no CRM exists yet, so sync previews are samples.',
        'test_actions': [{'id': 'sync_contact_preview', 'label': 'Preview syncing a contact to the CRM',
                          'sample': {'sample': True, 'contact': 'Sample Customer', 'direction': 'priyo_to_crm'}},
                         {'id': 'sync_ticket_preview', 'label': 'Preview syncing a ticket to the CRM',
                          'sample': {'sample': True, 'ticket': '#100', 'direction': 'priyo_to_crm'}}],
    },
    'bigin': {
        'label': 'Priyo Bigin', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The small-business CRM workspace to sync with and the sync direction for tickets and contacts.'],
        'notes': 'Priyo equivalent of Bigin: two-way sync for smaller sales pipelines. Test-fake only.',
        'test_actions': [{'id': 'sync_contact_preview', 'label': 'Preview syncing a contact',
                          'sample': {'sample': True, 'contact': 'Sample Customer', 'direction': 'priyo_to_bigin'}}],
    },
    'projects': {
        'label': 'Priyo Projects', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The project workspace to create projects/tasks in and the default project for ticket work.',
                         'Which ticket fields map to a project task.'],
        'notes': 'Priyo equivalent of Zoho Projects: create projects/tasks and submit issues from tickets. Test-fake only.',
        'test_actions': [{'id': 'create_task_preview', 'label': 'Preview creating a project task from a ticket',
                          'sample': {'sample': True, 'project': 'Sample project', 'task': 'Follow up ticket #100'}},
                         {'id': 'submit_issue_preview', 'label': 'Preview submitting a ticket as a project issue',
                          'sample': {'sample': True, 'project': 'Sample project', 'issue': 'Ticket #100'}}],
    },
    'analytics': {
        'label': 'Priyo Analytics', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The analytics workspace and the desk datasets to export (tickets, CSAT, time).',
                         'Export schedule and who may see the dashboards.'],
        'notes': 'Priyo equivalent of Zoho Analytics: export desk data for advanced reporting. Test-fake only; exports are previews.',
        'test_actions': [{'id': 'export_preview', 'label': 'Preview an export of ticket counts',
                          'sample': {'sample': True, 'dataset': 'tickets', 'rows': 2, 'columns': ['number', 'status', 'channel']}}],
    },
    'assist': {
        'label': 'Priyo Assist', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The remote-support tool account and the agent seats allowed to start a session from a ticket.',
                         'Customer consent wording for a remote session.'],
        'notes': 'Priyo equivalent of Zoho Assist: remote support from tickets. Was ENABLED in the audit org but returned "Access denied" when opened — treat as unqualified here.',
        'test_actions': [{'id': 'start_session_preview', 'label': 'Preview starting a remote session',
                          'sample': {'sample': True, 'ticket': '#100', 'session': 'sample-session'}}],
    },
    'lens': {
        'label': 'Priyo Lens', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The AR guidance workspace and the instruction sets to offer from tickets.',
                         'Which devices/customers are eligible for AR help.'],
        'notes': 'Priyo equivalent of Zoho Lens: AR work instructions from tickets. Was ENABLED in the audit org. Test-fake only here.',
        'test_actions': [{'id': 'instruction_preview', 'label': 'Preview an AR instruction set for a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'instructions': ['Step 1 (sample)', 'Step 2 (sample)']}}],
    },
    'invoice': {
        'label': 'Priyo Invoice', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The invoicing workspace and the default invoice template.',
                         'Which ticket time/costs may become invoice lines.'],
        'notes': 'Priyo equivalent of Zoho Invoice: create invoices from tickets. Test-fake only; no invoice is issued.',
        'test_actions': [{'id': 'create_invoice_preview', 'label': 'Preview an invoice from ticket time entries',
                          'sample': {'sample': True, 'ticket': '#100', 'lines': 1, 'total': 'BDT 0 (sample)'}}],
    },
    'books': {
        'label': 'Priyo Books', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The accounting workspace and the chart of accounts for support invoices.',
                         'Tax/VAT treatment for invoiced support work.'],
        'notes': 'Priyo equivalent of Zoho Books: accounting and invoices from tickets. Test-fake only.',
        'test_actions': [{'id': 'create_invoice_preview', 'label': 'Preview an accounting entry for a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'entry': 'sample journal'}}],
    },
    'inventory': {
        'label': 'Priyo Inventory', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The inventory workspace and the product catalogue to check stock against.',
                         'Which warehouse/location answers stock questions.'],
        'notes': 'Priyo equivalent of Zoho Inventory: inventory and orders from tickets. Test-fake only.',
        'test_actions': [{'id': 'check_stock_preview', 'label': 'Preview a stock check for a product',
                          'sample': {'sample': True, 'product': 'Sample product', 'on_hand': 3}}],
    },
    'billing': {
        'label': 'Priyo Billing', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The billing workspace and the subscription plans to look up from tickets.',
                         'How billing disputes route back to support.'],
        'notes': 'Priyo equivalent of Zoho Billing: subscription billing from tickets. Test-fake only.',
        'test_actions': [{'id': 'lookup_subscription_preview', 'label': 'Preview a subscription lookup',
                          'sample': {'sample': True, 'customer': 'Sample Customer', 'plan': 'Sample plan'}}],
    },
    'flow': {
        'label': 'Priyo Flow', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The Flow workspace and the flows to build (trigger/action, objects, direction).'],
        'notes': 'Priyo equivalent of Zoho Flow: no-code automation connecting the desk to 350+ apps. Test-fake only; flows run against automation_catalogue.py.',
        'test_actions': [{'id': 'list_triggers', 'label': 'List the triggers Flow can use',
                          'sample': {'sample': True, 'triggers': ['ticket.created', 'ticket.closed', 'customer.created']}},
                         {'id': 'test_trigger', 'label': 'Send a test ticket.created event',
                          'sample': {'sample': True, 'event': 'ticket.created', 'ticket': '#100'}}],
    },
    'cliq': {
        'label': 'Priyo Cliq', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The team-chat workspace and the channels that should receive ticket alerts.',
                         'Which agents may answer tickets from chat.'],
        'notes': 'Priyo equivalent of Zoho Cliq: view and respond to tickets inside team chat. Test-fake only.',
        'test_actions': [{'id': 'post_alert_preview', 'label': 'Preview a ticket alert in chat',
                          'sample': {'sample': True, 'channel': '#support (sample)', 'ticket': '#100'}}],
    },
    'survey': {
        'label': 'Priyo Survey', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The survey workspace and the survey to send after a ticket closes.',
                         'Who sees survey responses and where they are stored.'],
        'notes': 'Priyo equivalent of Zoho Survey. Priyo already has its own surveys module (surveys.py) — this integration mirrors it for parity, it does not replace it.',
        'test_actions': [{'id': 'send_survey_preview', 'label': 'Preview sending a survey for a closed ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'survey': 'Sample survey'}}],
    },
    'workdrive': {
        'label': 'Priyo WorkDrive', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The file workspace and the folders agents may attach from.',
                         'Sharing rules for files attached to tickets.'],
        'notes': 'Priyo equivalent of Zoho WorkDrive: attach files from WorkDrive in tickets. Test-fake only; "Attach From Cloud" is still missing in the composer.',
        'test_actions': [{'id': 'attach_file_preview', 'label': 'Preview attaching a file from WorkDrive',
                          'sample': {'sample': True, 'file': 'sample-guide.pdf', 'ticket': '#100'}}],
    },
    'bookings': {
        'label': 'Priyo Bookings', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The booking workspace, services offered, and staff calendars.',
                         'Confirmation and reminder wording for bookings.'],
        'notes': 'Priyo equivalent of Zoho Bookings: appointment scheduling from tickets. Test-fake only.',
        'test_actions': [{'id': 'book_preview', 'label': 'Preview booking an appointment from a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'slot': 'Sample slot'}}],
    },
    'campaigns': {
        'label': 'Priyo Campaigns', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The campaigns workspace and the audience lists to use.',
                         'Consent rules for campaign mail (must match the consent ledger).'],
        'notes': 'Priyo equivalent of Zoho Campaigns. Priyo already has its own campaigns module (campaigns.py, consent-gated) — this integration mirrors it for parity.',
        'test_actions': [{'id': 'audience_preview', 'label': 'Preview an audience for a campaign',
                          'sample': {'sample': True, 'audience': 'Sample audience', 'contacts': 2}}],
    },
    'sign': {
        'label': 'Priyo Sign', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The e-signature workspace and the document templates to send.',
                         'Legal validity requirements for signed support documents.'],
        'notes': 'Priyo equivalent of Zoho Sign: send documents for signature from tickets. Test-fake only; nothing is sent for signature.',
        'test_actions': [{'id': 'send_envelope_preview', 'label': 'Preview sending a document for signature',
                          'sample': {'sample': True, 'ticket': '#100', 'document': 'sample-agreement.pdf'}}],
    },
    'vault': {
        'label': 'Priyo Vault', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The vault workspace and the secrets the support team needs to share.',
                         'Who may read vs administer shared secrets.'],
        'notes': 'Priyo equivalent of Zoho Vault: shared passwords and secrets. Test-fake only; no real secret is stored here.',
        'test_actions': [{'id': 'lookup_secret_preview', 'label': 'Preview looking up a shared secret name',
                          'sample': {'sample': True, 'secret_ref': 'SAMPLE_SECRET_REF'}}],
    },
    'expenses': {
        'label': 'Priyo Expenses', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The expenses workspace and the approval chain for support expenses.',
                         'Receipt and currency rules (BDT).'],
        'notes': 'Priyo equivalent of Zoho Expenses (listed as Zoho Expense in the marketplace). Test-fake only.',
        'test_actions': [{'id': 'file_expense_preview', 'label': 'Preview filing an expense from a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'amount': 'BDT 0 (sample)'}}],
    },
    'translator': {
        'label': 'Priyo Translator', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The translation service account and the languages to support (EN/BN first).',
                         'Whether machine translation may run without human review.'],
        'notes': 'Priyo equivalent of Zoho Translator. KB already ships EN/BN translations; this integration covers ticket/reply translation. Test-fake only.',
        'test_actions': [{'id': 'translate_preview', 'label': 'Preview translating a ticket reply',
                          'sample': {'sample': True, 'from': 'en', 'to': 'bn', 'text': 'Sample reply'}}],
    },
    'fsm': {
        'label': 'Priyo FSM', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The field-service workspace and the technicians/territories to dispatch.',
                         'How a field visit closes its ticket.'],
        'notes': 'Priyo equivalent of Zoho FSM (field service management). Test-fake only.',
        'test_actions': [{'id': 'dispatch_preview', 'label': 'Preview dispatching a field visit from a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'technician': 'Sample technician'}}],
    },
    'calendar': {
        'label': 'Priyo Calendar', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The calendar workspace and the calendars agents share.',
                         'Which ticket dates create calendar events.'],
        'notes': 'Priyo equivalent of Zoho Calendar (spelled "Calender" in Zoho\u2019s UI). Test-fake only.',
        'test_actions': [{'id': 'create_event_preview', 'label': 'Preview creating a calendar event from a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'event': 'Sample event'}}],
    },
    'qntrl': {
        'label': 'Priyo Qntrl', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The workflow-orchestration workspace and the processes to run from tickets.',
                         'Escalation paths when a process stalls.'],
        'notes': 'Priyo equivalent of Qntrl (workflow orchestration). Test-fake only.',
        'test_actions': [{'id': 'start_process_preview', 'label': 'Preview starting a process from a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'process': 'Sample process'}}],
    },
    'sprints': {
        'label': 'Priyo Sprints', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The sprints workspace and the team/board for ticket-driven work.'],
        'notes': 'Priyo equivalent of Zoho Sprints. Test-fake only.',
        'test_actions': [{'id': 'add_to_sprint_preview', 'label': 'Preview adding ticket work to a sprint',
                          'sample': {'sample': True, 'ticket': '#100', 'sprint': 'Sample sprint'}}],
    },
    'meeting': {
        'label': 'Priyo Meeting', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The meeting workspace and the hosts allowed to start meetings from tickets.'],
        'notes': 'Priyo equivalent of Zoho Meeting. Test-fake only.',
        'test_actions': [{'id': 'start_meeting_preview', 'label': 'Preview starting a meeting from a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'room': 'sample-room'}}],
    },
    'salesiq': {
        'label': 'Priyo SalesIQ', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The live-chat product workspace and the chat widget settings to use.',
                         'Chat-to-ticket conversion rules and the enabler account.'],
        'notes': 'Priyo equivalent of Zoho SalesIQ (live chat). Priyo already runs its own live chat on Priyo Helpdesk + the bridge queue — this integration mirrors SalesIQ for parity, it does not replace live chat. Supplement (2026-12-05): SalesIQ has NO manual chat-to-ticket button anywhere in its UI — a real Zoho gap Priyo should beat; Priyo\u2019s link-ticket flow is the better path.',
        'test_actions': [{'id': 'chat_preview', 'label': 'Preview a chat-to-ticket conversion',
                          'sample': {'sample': True, 'session': 'sample-session', 'ticket': '#100 (preview)'}}],
    },
    'voice': {
        'label': 'Priyo Voice', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The voice provider account and number, or a SIP/PBX trunk (see the phone channel supply list).'],
        'notes': 'Priyo equivalent of Zoho Voice (telephony). Phone in Priyo is call-log-only today; the full provider list is the telephony registry in extension_registry.py. Supplement (2026-12-05): Setup > Channels > Phone is NOT a settings page — it is a Telephony Marketplace (~180 providers); no native phone settings exist. Zoho Voice reference feature set (opened, not installed): cloud PBX, call recording, IVR, voicemail.',
        'test_actions': [{'id': 'call_log_preview', 'label': 'Preview a call log for a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'duration': '00:00 (sample)'}}],
    },
    'social': {
        'label': 'Priyo Social', 'family': 'priyo_product', 'implementation': 'test_transport',
        'user_supply': ['The social workspace and the brands/pages to manage.',
                         'Which social accounts may post or reply as Priyo.'],
        'notes': 'Priyo equivalent of Zoho Social. Priyo already has its own Social module (increment 23: brands, keyword capture, posts, convert) — this integration mirrors it for parity.',
        'test_actions': [{'id': 'brand_preview', 'label': 'Preview a brand stream summary',
                          'sample': {'sample': True, 'brand': 'Sample brand', 'posts': 0}}],
    },
    # --- Third-party integrations (audit §17d) ---
    'google_calendar': {
        'label': 'Google Calendar', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Google Cloud project with the Calendar API and the calendars to read/write.',
                         'OAuth consent for the connected calendars.'],
        'notes': 'Test-fake only. Returns a sample event preview; no calendar is touched.',
        'test_actions': [{'id': 'create_event_preview', 'label': 'Preview creating a calendar event',
                          'sample': {'sample': True, 'event': 'Sample event', 'calendar': 'Sample calendar'}}],
    },
    'google_translator': {
        'label': 'Google Translator', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Google Cloud project with the Translation API enabled.',
                         'Whether machine translation may run without human review.'],
        'notes': 'Test-fake only. Returns a sample translation preview; no text is sent to Google.',
        'test_actions': [{'id': 'translate_preview', 'label': 'Preview translating a reply',
                          'sample': {'sample': True, 'from': 'en', 'to': 'bn', 'text': 'Sample reply'}}],
    },
    'microsoft_teams': {
        'label': 'Microsoft Teams', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Microsoft Entra app with Teams scopes and the team/channel for ticket alerts.',
                         'Tenant admin consent.'],
        'notes': 'Test-fake only. Returns a sample alert preview; nothing is posted to Teams.',
        'test_actions': [{'id': 'post_alert_preview', 'label': 'Preview a ticket alert in Teams',
                          'sample': {'sample': True, 'channel': 'Sample channel', 'ticket': '#100'}}],
    },
    'microsoft_powerbi': {
        'label': 'Microsoft PowerBI', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A PowerBI workspace and the datasets to visualise desk data in.',
                         'Refresh schedule and who may see the reports.'],
        'notes': 'Test-fake only. Returns a sample dataset preview; no dashboard is built.',
        'test_actions': [{'id': 'dataset_preview', 'label': 'Preview a dataset export for PowerBI',
                          'sample': {'sample': True, 'dataset': 'tickets', 'rows': 2}}],
    },
    'microsoft_office365': {
        'label': 'Microsoft Office 365', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Microsoft Entra app registration with least-privilege scopes.',
                         'Tenant admin consent and the users/contacts to add.'],
        'notes': 'Test-fake only. Office 365 user/contact add is a preview; no tenant is touched.',
        'test_actions': [{'id': 'add_user_preview', 'label': 'Preview adding a user/contact',
                          'sample': {'sample': True, 'user': 'Sample User'}}],
    },
    'slack': {
        'label': 'Slack', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Slack workspace and the channel for ticket notifications.',
                         'A Slack app/bot token (operator secret store) and the permissions it needs.'],
        'notes': 'Test-fake only. Returns a sample notification preview; nothing is posted to Slack.',
        'test_actions': [{'id': 'post_message_preview', 'label': 'Preview a ticket notification in Slack',
                          'sample': {'sample': True, 'channel': '#support (sample)', 'ticket': '#100'}},
                         {'id': 'list_channels_preview', 'label': 'Preview the channels the bot can post to',
                          'sample': {'sample': True, 'channels': ['#support (sample)']}}],
    },
    'jira': {
        'label': 'JIRA', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Jira site and an API token with the required scopes.',
                         'The project and issue type for tickets that become issues.'],
        'notes': 'Test-fake only. Returns a sample issue preview; no issue is created in Jira.',
        'test_actions': [{'id': 'create_issue_preview', 'label': 'Preview creating a Jira issue from a ticket',
                          'sample': {'sample': True, 'project': 'SAMPLE', 'issue': 'Ticket #100'}}],
    },
    'asana': {
        'label': 'Asana', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['An Asana workspace and a personal access token (operator secret store).',
                         'The project for ticket follow-up tasks.'],
        'notes': 'Test-fake only. Returns a sample task preview; no task is created in Asana.',
        'test_actions': [{'id': 'create_task_preview', 'label': 'Preview creating an Asana task from a ticket',
                          'sample': {'sample': True, 'project': 'Sample project', 'task': 'Follow up ticket #100'}}],
    },
    'trello': {
        'label': 'Trello', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Trello API key/token and the board/list for ticket cards.'],
        'notes': 'Test-fake only. Returns a sample card preview; no card is created in Trello.',
        'test_actions': [{'id': 'create_card_preview', 'label': 'Preview creating a Trello card from a ticket',
                          'sample': {'sample': True, 'board': 'Sample board', 'card': 'Ticket #100'}}],
    },
    'azure_devops': {
        'label': 'Azure DevOps', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['An Azure DevOps organisation and a personal access token.',
                         'The project and work-item type for linked tickets.'],
        'notes': 'Test-fake only. Returns a sample work-item preview; nothing is created.',
        'test_actions': [{'id': 'create_work_item_preview', 'label': 'Preview creating a work item from a ticket',
                          'sample': {'sample': True, 'project': 'Sample project', 'item': 'Ticket #100'}}],
    },
    'shopify': {
        'label': 'Shopify', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Shopify store and an app/API access token (operator secret store).',
                         'Which order fields agents may see from a ticket.'],
        'notes': 'Test-fake only. Returns a sample order preview; no store is contacted.',
        'test_actions': [{'id': 'lookup_order_preview', 'label': 'Preview looking up an order',
                          'sample': {'sample': True, 'order': '#1001 (sample)', 'status': 'Fulfilled (sample)'}}],
    },
    'woocommerce': {
        'label': 'WooCommerce', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A WooCommerce store URL and API keys (operator secret store).',
                         'Which order fields agents may see from a ticket.'],
        'notes': 'Test-fake only. Returns a sample order preview; no store is contacted.',
        'test_actions': [{'id': 'lookup_order_preview', 'label': 'Preview looking up an order',
                          'sample': {'sample': True, 'order': '#1001 (sample)', 'status': 'Processing (sample)'}}],
    },
    'bigcommerce': {
        'label': 'BigCommerce', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A BigCommerce store and API credentials (operator secret store).'],
        'notes': 'Test-fake only; the audit notes BigCommerce reaches the desk via Flow. Returns a sample order preview.',
        'test_actions': [{'id': 'lookup_order_preview', 'label': 'Preview looking up an order',
                          'sample': {'sample': True, 'order': '#1001 (sample)', 'status': 'Shipped (sample)'}}],
    },
    'stripe': {
        'label': 'Stripe', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Stripe account and a restricted API key (operator secret store).',
                         'Which payment/invoice fields agents may see — never full card data.'],
        'notes': 'Test-fake only. Returns a sample invoice preview; no Stripe account is contacted and no card data is handled.',
        'test_actions': [{'id': 'lookup_invoice_preview', 'label': 'Preview looking up an invoice',
                          'sample': {'sample': True, 'invoice': 'in_sample', 'status': 'Paid (sample)'}}],
    },
    'freshbooks': {
        'label': 'FreshBooks', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A FreshBooks account and API credentials (operator secret store).'],
        'notes': 'Test-fake only. Returns a sample invoice preview; no account is contacted.',
        'test_actions': [{'id': 'lookup_invoice_preview', 'label': 'Preview looking up an invoice',
                          'sample': {'sample': True, 'invoice': 'Sample invoice', 'status': 'Sent (sample)'}}],
    },
    'xero': {
        'label': 'Xero', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Xero organisation and API credentials (operator secret store).'],
        'notes': 'Test-fake only. Returns a sample invoice preview; no organisation is contacted.',
        'test_actions': [{'id': 'lookup_invoice_preview', 'label': 'Preview looking up an invoice',
                          'sample': {'sample': True, 'invoice': 'Sample invoice', 'status': 'Paid (sample)'}}],
    },
    'docusign': {
        'label': 'DocuSign', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A DocuSign account and API credentials (operator secret store).',
                         'The envelope templates to send from tickets.'],
        'notes': 'Test-fake only. Returns a sample envelope preview; nothing is sent for signature.',
        'test_actions': [{'id': 'send_envelope_preview', 'label': 'Preview sending an envelope',
                          'sample': {'sample': True, 'template': 'Sample template', 'recipient': 'Sample Customer'}}],
    },
    'adobe_sign': {
        'label': 'Adobe Sign', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['An Adobe Sign account and API credentials (operator secret store).'],
        'notes': 'Test-fake only. Returns a sample agreement preview; nothing is sent for signature.',
        'test_actions': [{'id': 'send_agreement_preview', 'label': 'Preview sending an agreement',
                          'sample': {'sample': True, 'document': 'sample-agreement.pdf'}}],
    },
    'chatgpt': {
        'label': 'ChatGPT', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['The AI provider choice (this is the go-live AI decision — see ai_provider.py).',
                         'API credentials via the Secure Vault / connector flow and a data-handling policy (what ticket data may leave Priyo).'],
        'notes': 'Test-fake only. No live model is called: the deterministic copilot provider answers instead until the user chooses a provider and supplies credentials + policy.',
        'test_actions': [{'id': 'draft_preview', 'label': 'Preview a grounded draft (deterministic provider)',
                          'sample': {'sample': True, 'provider': 'deterministic', 'draft': 'Sample grounded draft'}}],
    },
    'typeform': {
        'label': 'Typeform', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Typeform account and API token (operator secret store).',
                         'The forms whose answers should become ticket data.'],
        'notes': 'Test-fake only. Returns a sample form-response preview; no form is read.',
        'test_actions': [{'id': 'fetch_responses_preview', 'label': 'Preview fetching form responses',
                          'sample': {'sample': True, 'form': 'Sample form', 'responses': 2}}],
    },
    'surveygizmo': {
        'label': 'SurveyGizmo', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A SurveyGizmo (Alchemer) account and API credentials.'],
        'notes': 'Test-fake only. Priyo\u2019s own surveys module covers the function without this integration.',
        'test_actions': [{'id': 'fetch_results_preview', 'label': 'Preview fetching survey results',
                          'sample': {'sample': True, 'survey': 'Sample survey', 'responses': 2}}],
    },
    'dhl': {
        'label': 'DHL', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A DHL account and API credentials for tracking (operator secret store).'],
        'notes': 'Test-fake only. Returns a sample tracking preview; no shipment is tracked live.',
        'test_actions': [{'id': 'track_preview', 'label': 'Preview tracking a shipment',
                          'sample': {'sample': True, 'tracking': 'SAMPLE123', 'status': 'In transit (sample)'}}],
    },
    'calendly': {
        'label': 'Calendly', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Calendly account and API token; the event types agents may book.'],
        'notes': 'Test-fake only. Returns a sample booking-link preview; no meeting is booked.',
        'test_actions': [{'id': 'booking_link_preview', 'label': 'Preview a booking link for a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'link': 'https://example.invalid/sample-booking'}}],
    },
    'constant_contact': {
        'label': 'Constant Contact', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Constant Contact account and API key (operator secret store).'],
        'notes': 'Test-fake only. Returns a sample list preview; no contacts are mailed.',
        'test_actions': [{'id': 'list_preview', 'label': 'Preview a contact list',
                          'sample': {'sample': True, 'list': 'Sample list', 'contacts': 2}}],
    },
    'acuity': {
        'label': 'Acuity Scheduling', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['An Acuity account and API credentials; the appointment types agents may book.'],
        'notes': 'Test-fake only. Returns a sample booking preview; no appointment is booked.',
        'test_actions': [{'id': 'book_preview', 'label': 'Preview booking an appointment',
                          'sample': {'sample': True, 'ticket': '#100', 'slot': 'Sample slot'}}],
    },
    'infusionsoft': {
        'label': 'Infusionsoft', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['An Infusionsoft (Keap) account and API credentials.'],
        'notes': 'Test-fake only. Returns a sample contact preview; no account is contacted.',
        'test_actions': [{'id': 'lookup_contact_preview', 'label': 'Preview looking up a contact',
                          'sample': {'sample': True, 'contact': 'Sample Customer'}}],
    },
    'webpower': {
        'label': 'Webpower', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Webpower account and API credentials.'],
        'notes': 'Test-fake only. Returns a sample campaign preview; no mail is sent.',
        'test_actions': [{'id': 'campaign_preview', 'label': 'Preview a campaign audience',
                          'sample': {'sample': True, 'campaign': 'Sample campaign', 'contacts': 2}}],
    },
    'teamviewer': {
        'label': 'TeamViewer', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A TeamViewer account and the agent seats allowed to start a remote session.',
                         'Customer consent wording for a remote session.'],
        'notes': 'Test-fake only. Returns a sample session preview; no remote session is started.',
        'test_actions': [{'id': 'start_session_preview', 'label': 'Preview starting a remote session',
                          'sample': {'sample': True, 'ticket': '#100', 'session': 'sample-session'}}],
    },
    'goto_webinar': {
        'label': 'GoTo Webinar', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A GoTo Webinar account and API credentials.'],
        'notes': 'Test-fake only. Returns a sample webinar preview; no webinar is scheduled.',
        'test_actions': [{'id': 'webinar_preview', 'label': 'Preview a webinar for ticket follow-up',
                          'sample': {'sample': True, 'webinar': 'Sample webinar'}}],
    },
    'cloudapp': {
        'label': 'CloudApp', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A CloudApp account and API token.'],
        'notes': 'Test-fake only. Returns a sample clip preview; no recording is made.',
        'test_actions': [{'id': 'clip_preview', 'label': 'Preview a screen clip for a reply',
                          'sample': {'sample': True, 'clip': 'sample-clip'}}],
    },
    'woztell': {
        'label': 'WOZTELL', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A WOZTELL account and WhatsApp Business credentials (operator secret store).'],
        'notes': 'Test-fake only. WhatsApp itself is a test-fake channel; WOZTELL adds no live path.',
        'test_actions': [{'id': 'message_preview', 'label': 'Preview a WhatsApp message via WOZTELL',
                          'sample': {'sample': True, 'to': '+00 sample', 'text': 'Sample message'}}],
    },
    'profit_co': {
        'label': 'Profit.co', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Profit.co account and API credentials.'],
        'notes': 'Test-fake only. Returns a sample objective preview; no data is synced.',
        'test_actions': [{'id': 'objective_preview', 'label': 'Preview a support objective',
                          'sample': {'sample': True, 'objective': 'Sample objective'}}],
    },
    'openlm': {
        'label': 'OpenLM', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['An OpenLM server and API access.'],
        'notes': 'Test-fake only. Returns a sample license-usage preview.',
        'test_actions': [{'id': 'usage_preview', 'label': 'Preview license usage',
                          'sample': {'sample': True, 'licenses': 2}}],
    },
    'servicedesk_plus': {
        'label': 'ServiceDesk Plus Cloud', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A ServiceDesk Plus Cloud account and API credentials.'],
        'notes': 'Test-fake only. Returns a sample ITSM ticket preview; no ticket is created.',
        'test_actions': [{'id': 'create_ticket_preview', 'label': 'Preview creating an ITSM ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'itsm': 'sample-ticket'}}],
    },
    'channelreply': {
        'label': 'ChannelReply', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A ChannelReply account and the marketplaces (Amazon, eBay, Walmart) to connect.',
                         'Marketplace API credentials for each connected marketplace.'],
        'notes': 'Test-fake only. Returns a sample marketplace-message preview; no marketplace is contacted.',
        'test_actions': [{'id': 'message_preview', 'label': 'Preview a marketplace message',
                          'sample': {'sample': True, 'marketplace': 'Sample marketplace', 'message': 'Sample message'}}],
    },
    'highrise': {
        'label': 'Highrise', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Highrise account and API token.'],
        'notes': 'Test-fake only. Returns a sample contact preview; no account is contacted.',
        'test_actions': [{'id': 'lookup_contact_preview', 'label': 'Preview looking up a contact',
                          'sample': {'sample': True, 'contact': 'Sample Customer'}}],
    },
    'youtube': {
        'label': 'YouTube', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A YouTube channel and API credentials with comment permissions.',
                         'Which videos\u2019 comments become support conversations.'],
        'notes': 'Test-fake only. Returns a sample comment preview; no comment is read or answered live.',
        'test_actions': [{'id': 'comment_preview', 'label': 'Preview a comment needing an answer',
                          'sample': {'sample': True, 'video': 'Sample video', 'comment': 'Sample comment'}}],
    },
    'gupshup': {
        'label': 'Gupshup', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Gupshup account and WhatsApp Business credentials (operator secret store).'],
        'notes': 'Test-fake only. WhatsApp itself is a test-fake channel; Gupshup adds no live path.',
        'test_actions': [{'id': 'message_preview', 'label': 'Preview a WhatsApp message via Gupshup',
                          'sample': {'sample': True, 'to': '+00 sample', 'text': 'Sample message'}}],
    },
    'zalo': {
        'label': 'Zalo', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Zalo Official Account and API credentials.'],
        'notes': 'Test-fake only. Returns a sample message preview; no Zalo account is contacted.',
        'test_actions': [{'id': 'message_preview', 'label': 'Preview a message via Zalo',
                          'sample': {'sample': True, 'to': 'sample-user', 'text': 'Sample message'}}],
    },
    'messagebird': {
        'label': 'MessageBird', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A MessageBird account and API key (operator secret store).',
                         'Approved sender ids and opt-in consent records.'],
        'notes': 'Test-fake only. SMS sends through the bridge SMS adapter are consent-gated; MessageBird adds no live path.',
        'test_actions': [{'id': 'send_preview', 'label': 'Preview an SMS via MessageBird',
                          'sample': {'sample': True, 'to': '+00 sample', 'text': 'Sample message'}}],
    },
    'hellosend': {
        'label': 'HelloSend', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A HelloSend account and API credentials.',
                         'Approved sender ids and opt-in consent records.'],
        'notes': 'Test-fake only. Returns a sample SMS preview; no message is sent.',
        'test_actions': [{'id': 'send_preview', 'label': 'Preview an SMS via HelloSend',
                          'sample': {'sample': True, 'to': '+00 sample', 'text': 'Sample message'}}],
    },
    'swyx': {
        'label': 'Swyx', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Swyx account and telephony configuration.',
                         'Call-control vs call-logging scope, decided up front.'],
        'notes': 'Test-fake only. Phone in Priyo is call-log-only; Swyx adds no live call control.',
        'test_actions': [{'id': 'call_log_preview', 'label': 'Preview a call log via Swyx',
                          'sample': {'sample': True, 'ticket': '#100', 'duration': '00:00 (sample)'}}],
    },
    'foneco': {
        'label': 'Foneco', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Foneco account and telephony configuration.'],
        'notes': 'Test-fake only. Phone in Priyo is call-log-only.',
        'test_actions': [{'id': 'call_log_preview', 'label': 'Preview a call log via Foneco',
                          'sample': {'sample': True, 'ticket': '#100', 'duration': '00:00 (sample)'}}],
    },
    'trustpilot': {
        'label': 'Trustpilot', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Trustpilot business account and API credentials.',
                         'Which review stars route to support as tickets.'],
        'notes': 'Test-fake only. Returns a sample review preview; no review is read or answered live.',
        'test_actions': [{'id': 'review_preview', 'label': 'Preview a review needing an answer',
                          'sample': {'sample': True, 'review': 'Sample review', 'stars': 4}}],
    },
    'pipedream': {
        'label': 'Pipedream', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Pipedream account and the workflows to build (trigger/action, objects, direction).'],
        'notes': 'Test-fake only. Workflows run against the trigger/action catalogue; no live workflow exists.',
        'test_actions': [{'id': 'list_triggers', 'label': 'List the triggers Pipedream can use',
                          'sample': {'sample': True, 'triggers': ['ticket.created', 'ticket.closed', 'webhook.received']}}],
    },
    'integromat': {
        'label': 'Integromat', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['An Integromat (Make) account and the scenarios to build.'],
        'notes': 'Test-fake only. Integromat is now Make; both names point at the same catalogue.',
        'test_actions': [{'id': 'list_triggers', 'label': 'List the triggers Integromat can use',
                          'sample': {'sample': True, 'triggers': ['ticket.created', 'ticket.closed', 'webhook.received']}}],
    },
    'netomi': {
        'label': 'Netomi Virtual Agent', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Netomi account and the intents/flows the virtual agent should handle.',
                         'Handover rules: when the agent takes over from the bot.'],
        'notes': 'Test-fake only. No live virtual agent answers customers; Zia (deterministic) is the in-house equivalent.',
        'test_actions': [{'id': 'resolve_preview', 'label': 'Preview a virtual-agent resolution',
                          'sample': {'sample': True, 'intent': 'Sample intent', 'resolved': False}}],
    },
    'skyvia': {
        'label': 'Skyvia', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Skyvia account and the connections (sources/targets) to sync.',
                         'Which objects sync, in which direction, and how often.'],
        'notes': 'Test-fake only. Returns a sample sync preview; no data moves.',
        'test_actions': [{'id': 'sync_preview', 'label': 'Preview a data sync',
                          'sample': {'sample': True, 'source': 'Sample source', 'rows': 2}}],
    },
    'simpro': {
        'label': 'SimPRO', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A SimPRO account and API credentials.',
                         'Which ticket fields map to a SimPRO job/quote.'],
        'notes': 'Test-fake only. Returns a sample job preview; no job is created.',
        'test_actions': [{'id': 'create_job_preview', 'label': 'Preview creating a SimPRO job from a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'job': 'Sample job'}}],
    },
    'konnectify': {
        'label': 'Konnectify', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Konnectify account and the apps to connect.'],
        'notes': 'Test-fake only. Runs against the trigger/action catalogue; no live connection exists.',
        'test_actions': [{'id': 'list_triggers', 'label': 'List the triggers Konnectify can use',
                          'sample': {'sample': True, 'triggers': ['ticket.created', 'ticket.closed']}}],
    },
    'zingtree': {
        'label': 'Zingtree', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Zingtree account and the decision trees agents should follow.',
                         'Which ticket types open which tree.'],
        'notes': 'Test-fake only. Returns a sample tree preview; no live tree is served.',
        'test_actions': [{'id': 'tree_preview', 'label': 'Preview a decision tree for a ticket',
                          'sample': {'sample': True, 'ticket': '#100', 'tree': 'Sample tree'}}],
    },
    'reward_rally': {
        'label': 'Reward Rally', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A Reward Rally account and the rewards catalogue for agents.'],
        'notes': 'Test-fake only. Priyo already has gamification (gamification.py) — this mirrors it for parity.',
        'test_actions': [{'id': 'points_preview', 'label': 'Preview awarding points',
                          'sample': {'sample': True, 'agent': 'Sample agent', 'points': 10}}],
    },
    'mysql_appiworks': {
        'label': 'MySQL AppiWorks', 'family': 'third_party', 'implementation': 'test_transport',
        'user_supply': ['A MySQL database and read credentials (operator secret store).',
                         'The tables/queries to sync and the sync schedule.'],
        'notes': 'Test-fake only. Returns a sample sync preview; no database is connected.',
        'test_actions': [{'id': 'sync_preview', 'label': 'Preview syncing a MySQL table',
                          'sample': {'sample': True, 'table': 'sample_table', 'rows': 2}}],
    },
}

# Native Zammad itself is the authoritative store; it is not a channel
# to "connect", but operators need it in the inventory.
ZAMMAD_NATIVE = {
    'label': 'Priyo Helpdesk (native)',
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
    summary['integrations_test_transport'] = sum(
        1 for entry in INTEGRATIONS.values() if entry['implementation'] == 'test_transport')
    summary['integrations_total'] = len(INTEGRATIONS)
    summary['total_channels'] = len(CHANNELS)
    return summary


def user_supply_list():
    """Exact itemised list of what the user must supply, per channel."""
    return {cid: list(entry['user_supply']) for cid, entry in CHANNELS.items()}


def integration_supply_list():
    """Exact itemised list of what the user must supply, per integration."""
    return {iid: list(entry['user_supply']) for iid, entry in INTEGRATIONS.items()}
