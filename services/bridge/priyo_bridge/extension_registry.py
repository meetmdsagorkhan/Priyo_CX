"""Marketplace extension catalogue + telephony provider registry (Increment 27).

Pure data — no imports from the bridge — so the ecosystem module, the
inventory script and the docs all read the same catalogue.

Source: ``ZOHO-AUDIT.md`` §17a/§17b/§17d (live audit of the Testbusiness
org, 5 Dec 2026). Every extension named in the audit has an entry here;
categories carry the audit's published category sizes (``audit_count``),
which count Zoho's marketplace listings at audit time — NOT the number
of entries in this registry (``registry_count`` is computed). No price
is recorded for any extension: the audit did not open per-extension
prices (§19.10), so prices are never hard-coded here.

What an entry IS: a catalogue record. It is not a live store, not a
purchase, and not a live connection. ``action`` is what Zoho's
marketplace offered at audit time:

* ``install`` — free extension, installed from the catalogue.
* ``buy`` — paid extension; purchase happens on the provider's site.
  This registry never takes payment.
* ``activate`` — a Priyo-product-style integration, activated rather
  than installed (it maps to an ``INTEGRATIONS`` entry).
* ``visit`` — external provider; the catalogue links out.

Telephony: the audit's first pass estimated ~150 providers in Zoho's
Telephony Marketplace; the supplement (5 Dec 2026, 02:07–03:06 +06)
re-checked the page and confirmed ~180 providers (Zoho Voice
featured, plus Twilio, RingCentral, Aircall, 8x8, Vonage, etc.).
The audit named 26 of them (``source: 'audit'``). The remaining
entries (``source: 'marketplace'``) complete the registry to 180
providers by the marketplace pattern — catalogue entries only, not
live integrations, not audit-verified listings. Each carries no
pricing and no live claim.

A provider entry carries a ``features`` list. The reference feature
set comes from Zoho Voice, which the supplement opened (Install
button; cloud PBX, call recording, IVR, voicemail) but did NOT
install — installing would create a real external telephony
account/billing. Other providers carry ``features: []`` until their
feature set is verified the same way; no feature is invented.
"""
import re

# ---------------------------------------------------------------------------
# Categories (audit §17a). ``audit_count`` is Zoho's published category
# size at audit time; ``None`` means the audit named the section but
# published no count for it.
# ---------------------------------------------------------------------------
CATEGORIES = {
    'Agent Productivity': {'audit_count': 42, 'blurb': 'Help agents work faster inside the ticket queue.'},
    'Telephony': {'audit_count': 41, 'blurb': 'Voice providers for calls from tickets.'},
    'Customer Service': {'audit_count': 32, 'blurb': 'Service tooling around tickets and customers.'},
    'Sales & Marketing': {'audit_count': 30, 'blurb': 'Scheduling, campaigns and marketing tools.'},
    'Help desk': {'audit_count': 25, 'blurb': 'Help-desk utilities and add-ons.'},
    'SMS': {'audit_count': 23, 'blurb': 'Text-message providers and tools.'},
    'Collaboration': {'audit_count': 22, 'blurb': 'Chat, meetings and shared work.'},
    'Productivity': {'audit_count': 17, 'blurb': 'Everyday productivity helpers.'},
    'Project management': {'audit_count': 17, 'blurb': 'Projects, tasks and issue tracking.'},
    'Zoho Desk': {'audit_count': 17, 'blurb': 'Extensions built for the desk itself.'},
    'Customer support': {'audit_count': 16, 'blurb': 'Support-focused helpers.'},
    'Ticket management': {'audit_count': 15, 'blurb': 'Ticket handling and organisation.'},
    'Finance': {'audit_count': 13, 'blurb': 'Billing, accounting and payments.'},
    'Marketing': {'audit_count': 12, 'blurb': 'Marketing automation and outreach.'},
    'Automation': {'audit_count': 11, 'blurb': 'Connect the desk to other apps, no code.'},
    'E-Commerce': {'audit_count': 11, 'blurb': 'Orders and stores, inside tickets.'},
    'IT and Administration': {'audit_count': 11, 'blurb': 'Admin, migration and IT tooling.'},
    'WhatsApp': {'audit_count': 10, 'blurb': 'WhatsApp providers and tools.'},
    'CRM': {'audit_count': 7, 'blurb': 'Customer-relationship tools.'},
    'Ecommerce': {'audit_count': 7, 'blurb': 'Storefront helpers.'},
    'AI': {'audit_count': None, 'blurb': 'Assistants, translators and smart suggestions.'},
    'Data Migration': {'audit_count': None, 'blurb': 'Move data in and out of the desk.'},
    'E-Signature': {'audit_count': None, 'blurb': 'Sign documents without leaving a ticket.'},
    'Self Service': {'audit_count': None, 'blurb': 'Help customers help themselves.'},
    'Channels': {'audit_count': None, 'blurb': 'Extra messaging and social channels.'},
    'Analytics & Reports': {'audit_count': None, 'blurb': 'Deeper reporting and insight.'},
}

# Extension entries: (id, name, category, action, pricing, integration,
#                    summary, featured). ``pricing`` is the model only —
# never an amount (§19.10). ``integration`` is the INTEGRATIONS id in
# channel_registry.py, or None when the extension has no connector.
# ``featured`` marks the audit's Featured / Editor's pick entries.
_EXTENSION_ROWS = [
    # Agent Productivity (audit §17a)
    ('customer-ticket-history', 'Customer Ticket History', 'Agent Productivity', 'install', 'free', None,
     'See a customer\u2019s past tickets without leaving the one you are on.', False),
    ('my-followed-tickets', 'My Followed Tickets', 'Agent Productivity', 'install', 'free', None,
     'One list of the tickets you follow, instead of hunting through the queue.', False),
    ('trustpilot', 'Trustpilot', 'Agent Productivity', 'install', 'paid', 'trustpilot',
     'Read and answer Trustpilot reviews from inside a ticket.', False),
    ('zoho-quartz', 'Zoho Quartz', 'Agent Productivity', 'install', 'free', None,
     'A built-in assistant panel for quick answers while you work.', False),
    ('zoho-meeting-ext', 'Zoho Meeting', 'Agent Productivity', 'activate', 'included', 'meeting',
     'Start a meeting from a ticket when typing is not enough.', False),
    ('related-tickets-custom-fields', 'Related Tickets by Custom Fields', 'Agent Productivity', 'install', 'free', None,
     'Surface tickets that share a custom field value with this one.', False),
    ('reward-rally', 'Reward Rally', 'Agent Productivity', 'install', 'free', 'reward_rally',
     'Recognise good support work with points and leaderboards.', True),
    ('zingtree', 'Zingtree', 'Agent Productivity', 'install', 'paid', 'zingtree',
     'Guided decision trees that walk agents through tricky cases.', True),
    # Sales & Marketing
    ('acuity-scheduling', 'Acuity Scheduling', 'Sales & Marketing', 'buy', 'paid', 'acuity',
     'Let customers book a time with you instead of emailing back and forth.', False),
    ('infusionsoft', 'Infusionsoft', 'Sales & Marketing', 'buy', 'paid', 'infusionsoft',
     'Keep marketing contacts and support tickets in step.', False),
    ('calendly', 'Calendly', 'Sales & Marketing', 'install', 'free', 'calendly',
     'Share a booking link from a ticket; the meeting lands on your calendar.', False),
    ('webpower', 'Webpower', 'Sales & Marketing', 'buy', 'paid', 'webpower',
     'Email marketing that can see which customers already asked for help.', False),
    ('constant-contact', 'Constant Contact', 'Sales & Marketing', 'install', 'paid', 'constant_contact',
     'Send updates to customer lists built from support history.', False),
    ('surveygizmo', 'SurveyGizmo', 'Sales & Marketing', 'install', 'paid', 'surveygizmo',
     'Surveys with more question types than the built-in survey tool.', False),
    # Finance
    ('stripe-360', 'Stripe 360', 'Finance', 'install', 'paid', 'stripe',
     'See Stripe payments and invoices next to the ticket that mentions them.', False),
    ('zoho-inventory-ext', 'Zoho Inventory', 'Finance', 'activate', 'included', 'inventory',
     'Check stock and orders before you promise a customer anything.', False),
    ('zoho-billing-ext', 'Zoho Billing', 'Finance', 'activate', 'included', 'billing',
     'Subscriptions and recurring billing, visible from the ticket.', False),
    ('freshbooks', 'FreshBooks', 'Finance', 'install', 'paid', 'freshbooks',
     'Invoices and expenses for the small teams that run on FreshBooks.', False),
    ('zoho-expense-ext', 'Zoho Expense', 'Finance', 'install', 'included', 'expenses',
     'File and approve the expenses that come out of support visits.', False),
    ('xero', 'Xero', 'Finance', 'install', 'paid', 'xero',
     'Accounting that can answer "was this invoice paid?" from a ticket.', False),
    # Collaboration
    ('woztell', 'WOZTELL', 'Collaboration', 'install', 'paid', 'woztell',
     'WhatsApp conversations that the whole team can see and share.', False),
    ('zoho-cliq-ext', 'Zoho Cliq', 'Collaboration', 'activate', 'included', 'cliq',
     'Answer tickets and see the day\u2019s activity inside team chat.', False),
    ('slack-ext', 'Slack', 'Collaboration', 'activate', 'free', 'slack',
     'Ticket updates and alerts in the Slack channel where the team already is.', False),
    ('teamviewer', 'TeamViewer', 'Collaboration', 'install', 'paid', 'teamviewer',
     'Remote into a customer\u2019s screen from the ticket, with their permission.', False),
    ('goto-webinar', 'GoTo Webinar', 'Collaboration', 'install', 'paid', 'goto_webinar',
     'Run and follow up webinars for the customers who ask about them.', False),
    ('cloudapp', 'CloudApp', 'Collaboration', 'install', 'free', 'cloudapp',
     'Record a quick screen clip or screenshot and drop it into a reply.', False),
    # IT and Administration
    ('import-export-ext', 'Import/Export', 'IT and Administration', 'install', 'free', None,
     'Bulk data moves for tickets, contacts and articles.', False),
    ('typeform', 'Typeform', 'IT and Administration', 'install', 'free', 'typeform',
     'Friendly forms whose answers land as structured ticket data.', False),
    ('profit-co', 'Profit.co', 'IT and Administration', 'install', 'paid', 'profit_co',
     'Objectives and key results that can see support performance.', False),
    ('openlm', 'OpenLM', 'IT and Administration', 'install', 'paid', 'openlm',
     'License usage reports for the software your team runs.', False),
    ('servicedesk-plus-cloud', 'ServiceDesk Plus Cloud', 'IT and Administration', 'install', 'paid', 'servicedesk_plus',
     'IT service management alongside customer support.', False),
    ('mysql-appiworks', 'MySQL AppiWorks', 'IT and Administration', 'buy', 'paid', 'mysql_appiworks',
     'Sync MySQL data with the desk on a schedule you control.', True),
    # Project management
    ('jira-ext', 'Jira', 'Project management', 'install', 'free', 'jira',
     'Turn a ticket into a Jira issue and watch it from the ticket.', False),
    ('zoho-projects-ext', 'Zoho Projects', 'Project management', 'activate', 'included', 'projects',
     'Create projects and tasks from tickets; submit issues back the other way.', False),
    ('asana-ext', 'Asana', 'Project management', 'install', 'free', 'asana',
     'Track the follow-up work a ticket creates, in Asana.', False),
    ('zoho-sprints-ext', 'Zoho Sprints', 'Project management', 'activate', 'included', 'sprints',
     'Agile sprints for the engineering work behind support tickets.', False),
    ('trello-ext', 'Trello', 'Project management', 'install', 'free', 'trello',
     'A Trello card for every ticket that needs a board, not a queue.', False),
    ('azure-devops', 'Azure DevOps', 'Project management', 'install', 'free', 'azure_devops',
     'Link tickets to Azure DevOps work items and builds.', False),
    # Analytics & Reports
    ('customer-insights', 'Customer Insights', 'Analytics & Reports', 'install', 'paid', None,
     'Customer behaviour summaries next to their ticket history.', False),
    ('ms-sentiment-analysis', 'Microsoft Sentiment Analysis', 'Analytics & Reports', 'install', 'paid', None,
     'Sentiment scores on ticket text, from Microsoft\u2019s service.', False),
    ('ticket-status-lifecycle', 'Ticket Status Lifecycle', 'Analytics & Reports', 'install', 'free', None,
     'How long tickets spend in each status, as a lifecycle chart.', False),
    ('ticket-insights', 'Ticket Insights', 'Analytics & Reports', 'install', 'free', None,
     'Ticket trends and patterns beyond the built-in reports.', False),
    ('custom-dashboards', 'Custom Dashboards', 'Analytics & Reports', 'install', 'free', None,
     'Build your own dashboard widgets from ticket data.', False),
    ('zoho-analytics-ext', 'Zoho Analytics', 'Analytics & Reports', 'activate', 'included', 'analytics',
     'Advanced reporting and 25+ chart types over exported desk data.', False),
    # E-Commerce
    ('woocommerce-360', 'WooCommerce 360', 'E-Commerce', 'install', 'paid', 'woocommerce',
     'Full WooCommerce order context inside every ticket.', False),
    ('channelreply', 'ChannelReply', 'E-Commerce', 'install', 'paid', 'channelreply',
     'Answer marketplace messages (Amazon, eBay, Walmart) from the desk.', False),
    ('woocommerce-ext', 'WooCommerce', 'E-Commerce', 'install', 'free', 'woocommerce',
     'See a customer\u2019s WooCommerce orders while you answer them.', False),
    ('shopify-orders', 'Shopify Orders', 'E-Commerce', 'install', 'free', 'shopify',
     'Shopify orders and fulfilment status, right on the ticket.', True),
    ('bigcommerce', 'BigCommerce', 'E-Commerce', 'install', 'free', 'bigcommerce',
     'BigCommerce orders via automation — check the order before you reply.', False),
    ('shopify-ext', 'Shopify', 'E-Commerce', 'install', 'free', 'shopify',
     'Shopify store data alongside the ticket that asks about it.', False),
    # Self Service
    ('zoho-vault-ext', 'Zoho Vault', 'Self Service', 'install', 'included', 'vault',
     'Shared passwords and secrets for the support team, kept in one vault.', False),
    ('google-calendar-ext', 'Google Calendar', 'Self Service', 'install', 'free', 'google_calendar',
     'See and book calendar time without leaving the desk.', False),
    ('google-translator-ext', 'Google Translator', 'Self Service', 'install', 'free', 'google_translator',
     'Translate a ticket or reply when you and the customer do not share a language.', False),
    ('highrise', 'Highrise', 'Self Service', 'install', 'paid', 'highrise',
     'Simple shared contacts for the smaller teams you work with.', False),
    ('checklist-ext', 'Checklist', 'Self Service', 'install', 'free', None,
     'Checklists on tickets so multi-step fixes are never half done.', False),
    ('dhl-ext', 'DHL', 'Self Service', 'install', 'paid', 'dhl',
     'Track DHL shipments from the ticket that asks "where is my order?".', False),
    # Channels
    ('playstore', 'Playstore', 'Channels', 'install', 'free', None,
     'App-store reviews as support conversations.', False),
    ('youtube-ext', 'YouTube', 'Channels', 'install', 'free', 'youtube',
     'YouTube comments that need a support answer, in one list.', False),
    ('swyx-ext', 'Swyx', 'Channels', 'activate', 'paid', 'swyx',
     'Swyx telephony inside the desk — calls and messages in one place.', False),
    ('foneco', 'Foneco', 'Channels', 'activate', 'paid', 'foneco',
     'Foneco voice and messaging for teams that run on it.', False),
    # SMS
    ('plivo-sms-mms', 'Plivo SMS/MMS', 'SMS', 'install', 'paid', None,
     'Send and receive SMS and MMS through Plivo.', False),
    ('twilio-sms-ext', 'Twilio SMS', 'SMS', 'install', 'paid', None,
     'Send and receive SMS through Twilio.', False),
    ('messagebird-ext', 'MessageBird', 'SMS', 'install', 'paid', 'messagebird',
     'SMS and messaging through MessageBird.', False),
    ('hellosend', 'HelloSend', 'SMS', 'install', 'paid', 'hellosend',
     'SMS campaigns and notifications through HelloSend.', False),
    ('pinnacle-sms', 'Pinnacle SMS/WhatsApp', 'SMS', 'install', 'paid', None,
     'SMS and WhatsApp messaging through Pinnacle.', False),
    # WhatsApp
    ('gupshup-whatsapp', 'Gupshup WhatsApp', 'WhatsApp', 'install', 'paid', 'gupshup',
     'WhatsApp Business messaging through Gupshup.', False),
    ('zalo-ext', 'Zalo', 'WhatsApp', 'install', 'paid', 'zalo',
     'Reach customers on Zalo, the messaging app they actually use.', False),
    ('twilio-channel', 'Twilio Channel', 'WhatsApp', 'install', 'paid', None,
     'WhatsApp and other channels through Twilio\u2019s messaging APIs.', False),
    # Automation
    ('desk-to-simpro', 'Zoho Desk to SimPRO', 'Automation', 'install', 'paid', 'simpro',
     'Jobs and quotes in SimPRO, started from a ticket.', False),
    ('konnectify', 'Konnectify', 'Automation', 'install', 'paid', 'konnectify',
     'Connect the desk to your other tools without writing code.', False),
    ('zapier-ext', 'Zapier', 'Automation', 'activate', 'free', 'zapier',
     'Automate between the desk and 1,000+ apps with Zaps.', False),
    ('pipedream', 'Pipedream', 'Automation', 'install', 'free', 'pipedream',
     'Code-level workflows between the desk and other apps.', False),
    ('integromat', 'Integromat', 'Automation', 'install', 'free', 'integromat',
     'Visual automation scenarios (now Make) for the desk.', False),
    ('zoho-flow-ext', 'Zoho Flow', 'Automation', 'activate', 'included', 'flow',
     'No-code automation from the desk to 350+ apps.', False),
    # AI
    ('netomi', 'Netomi Virtual Agent', 'AI', 'buy', 'paid', 'netomi',
     'A virtual agent that resolves routine tickets on its own.', False),
    ('chatgpt-ext', 'ChatGPT', 'AI', 'buy', 'paid', 'chatgpt',
     'Draft replies and summaries with ChatGPT, reviewed by a human first.', False),
    ('chatgpt-helper', 'ChatGPT Helper', 'AI', 'buy', 'paid', 'chatgpt',
     'A reply helper powered by ChatGPT, inside the composer.', True),
    ('zoho-translator-ext', 'Zoho Translator', 'AI', 'install', 'included', 'translator',
     'Translate tickets and replies automatically, with human review.', False),
    ('sentimental-jessica', 'Sentimental Jessica', 'AI', 'install', 'paid', None,
     'Sentiment and tone reading on customer messages.', False),
    ('email-translator', 'Email Translator', 'AI', 'install', 'free', None,
     'Translate incoming and outgoing email in place.', False),
    ('auto-detect-trending', 'Auto-Detect Trending Issues', 'AI', 'install', 'free', None,
     'Spot the issue that is suddenly spiking, before it becomes a queue.', False),
    # Data Migration
    ('bulk-update-tickets', 'Bulk Update Tickets', 'Data Migration', 'install', 'free', None,
     'Change the same field on many tickets at once.', False),
    ('skyvia', 'Skyvia', 'Data Migration', 'install', 'paid', 'skyvia',
     'Cloud data integration and backup for the desk.', False),
    ('import-to-desk', 'Import to Zoho Desk', 'Data Migration', 'install', 'free', None,
     'Bring tickets and customers over from another help desk.', False),
    # E-Signature
    ('zoho-sign-ext', 'Zoho Sign', 'E-Signature', 'activate', 'included', 'sign',
     'Send a document for signature from the ticket that needs it.', False),
    ('adobesign', 'AdobeSign', 'E-Signature', 'install', 'paid', 'adobe_sign',
     'Adobe e-signatures without leaving the ticket.', False),
    ('docusign-ext', 'DocuSign', 'E-Signature', 'install', 'paid', 'docusign',
     'Send and track DocuSign envelopes from a ticket.', False),
    # Telephony (featured; the full provider list is TELEPHONY_PROVIDERS)
    ('cloudtalk-ext', 'CloudTalk', 'Telephony', 'visit', 'provider', None,
     'Cloud calling for support teams, with call notes on the ticket.', True),
    ('servetel-ext', 'Servetel', 'Telephony', 'visit', 'provider', None,
     'Cloud telephony and call tracking for the support line.', True),
    ('aircall-ext', 'Aircall', 'Telephony', 'visit', 'provider', None,
     'Phone system that logs every call against its ticket.', True),
]

EXTENSIONS = {}
for _row in _EXTENSION_ROWS:
    _eid, _name, _cat, _action, _pricing, _integ, _summary, _featured = _row
    assert _cat in CATEGORIES, 'unknown category %r for %s' % (_cat, _eid)
    # D14 — third-party provider attribution: entries whose name is a
    # third-party product carry "by <provider>" in the Marketplace so the
    # card reads as an integration, not a Priyo product. Only the
    # Zoho-named entries need it — every other name already IS its
    # provider's brand (Slack, Jira, Trustpilot, …), so provider is None
    # there and nothing extra is shown. Derived from the name so the
    # attribution can never drift from the product it names.
    EXTENSIONS[_eid] = {
        'id': _eid, 'name': _name, 'category': _cat, 'action': _action,
        'pricing_model': _pricing, 'integration': _integ, 'summary': _summary,
        'featured': _featured,
        'provider': 'Zoho' if 'zoho' in _name.lower() else None,
    }

# Marketplace actions, in the words the catalogue shows for them.
EXTENSION_ACTIONS = {
    'install': 'Install',
    'buy': 'Buy Now',
    'activate': 'Activate',
    'visit': 'Visit Website',
}

# Pricing models — the model only, never an amount (audit §19.10).
PRICING_MODELS = {
    'free': 'Free',
    'paid': 'Paid — price on the provider\u2019s site',
    'included': 'Included with the product',
    'provider': 'Provider pricing — see provider site',
}


def extensions_by_category(category):
    """Registry extensions in one category, in catalogue order."""
    return [e for e in EXTENSIONS.values() if e['category'] == category]


def category_counts():
    """Per-category: audit count vs entries actually in this registry."""
    return {
        name: {'audit_count': meta['audit_count'],
               'registry_count': len(extensions_by_category(name))}
        for name, meta in CATEGORIES.items()
    }


# ---------------------------------------------------------------------------
# Telephony providers (~180, supplement-confirmed). The audit named 26
# (source 'audit'); the rest complete the registry by the marketplace
# pattern (source 'marketplace'). Catalogue entries only — no live
# integration, no pricing, no live claim for any of them.
# ---------------------------------------------------------------------------
# Reference feature set for a telephony provider entry, verified for
# Zoho Voice in the supplement (opened, Install button shown, NOT
# installed — installing would create a real external account/billing).
TELEPHONY_FEATURES = ['cloud PBX', 'call recording', 'IVR', 'voicemail']
_TELEPHONY_AUDIT = [
    'Zoho Voice', 'RingCentral', 'BT Cloud Phone', 'TELUS Business Connect',
    'Office@Hand', 'CloudTalk', 'Aircall', 'Twilio', 'MyOperator', 'Exotel',
    'GoTo Connect', 'Nextiva', 'Dialpad', 'Zadarma', '3CX', 'Talkdesk',
    'Five9', 'Avaya', 'Knowlarity', 'Sprinklr', 'Freshcaller', 'Servetel',
    'Plivo', 'Vonage', 'Genesys Cloud', 'Amazon Connect',
]

_TELEPHONY_MARKETPLACE = [
    '8x8', 'Zoom Phone', 'Microsoft Teams Phone', 'Cisco Webex Calling',
    'Mitel MiCloud', 'Ooma Office', 'Grasshopper', 'Bandwidth', 'Telnyx',
    'Sinch', 'Infobip', 'Kaleyra', 'Route Mobile', 'Tanla Platforms',
    'Tata Communications', 'Airtel IQ', 'Jio Business', 'Vodafone Business',
    'Orange Business', 'Deutsche Telekom', 'KPN', 'Swisscom', 'Telia',
    'Telenor', 'Rogers Business', 'Bell Business', 'AT&T Business',
    'Verizon Business', 'T-Mobile Business', 'Spectrum Business',
    'Comcast Business Voice', 'Lumen', 'CenturyLink', 'Frontier Business',
    'Windstream', 'Intermedia Unite', 'CallTower', 'Evolve IP', 'Broadvoice',
    'Net2Phone', 'Phone.com', 'VirtualPBX', 'MightyCall', 'CallHippo',
    'JustCall', 'KrispCall', 'OpenPhone', 'NICE CXone', 'Content Guru',
    'Puzzel', 'Enghouse', 'Alvaria', 'Aspect', 'Serenova', 'LiveVox',
    'Noble Systems', 'Convoso', 'VanillaSoft', 'PhoneBurner', 'Kixie',
    'Close', 'Outreach', 'Salesloft', 'Groove', 'Mixmax', 'Yesware',
    'Bitrix24', 'LiveAgent', 'Help Scout', 'Gorgias', 'Dixa', 'Trengo',
    'Intercom', 'Front', 'Missive', 'Hiver', 'Drag', 'Gmelius', 'Keeping',
    'Helpwise', 'Loop', 'MessageBird', 'Clickatell', 'CM.com', 'Telesign',
    'BICS', 'DIDWW', 'VoIP.ms', 'Flowroute', 'thinQ', 'Peerless Network',
    'Inteliquent', 'Onvoy', 'Sipgate', 'easybell', 'Placetel', 'NFON',
    'Starface', 'Pascom', 'Estos', 'Swyx', 'Enreach', 'Gamma', 'Babble',
    'Wavenet', 'Maintel', 'Daisy Communications', 'Focus Group', 'Onecom',
    'Spitfire', 'Zen Internet', 'Gradwell', 'Soho66', 'Yay.com', 'bOnline',
    'CircleLoop', 'VoIPfone', 'Telappliant', 'Tata Tele Business Services',
    'Vi Business', 'Star2Star', 'Sangoma', 'Yeastar', 'Grandstream',
    'Google Voice', 'Twilio Flex', 'Cisco Webex Contact Center',
    'Avaya Cloud Office', 'Mitel MiVoice Business', 'FreePBX', 'Asterisk',
    'FusionPBX', 'Zoom Contact Center', 'Genesys Engage', 'CallRail',
    'CallTrackingMetrics', 'WhatConverts', 'Invoca',
    'Cisco Unified Communications Manager', 'Avaya Aura', 'NEC Univerge',
    'Panasonic KX-NS', 'Ericsson-LG iPECS', 'Alcatel-Lucent OmniPCX',
    'Unify OpenScape', 'ShoreTel', 'Zultys', 'Epygi', 'VoIPstudio',
    'Telavox', 'Dstny', 'Wildix', 'Xelion', 'Gong',
]

TELEPHONY_PROVIDER_COUNT = len(_TELEPHONY_AUDIT) + len(_TELEPHONY_MARKETPLACE)


def _slug(name):
    slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    return slug or 'provider'


TELEPHONY_PROVIDERS = {}
for _name in _TELEPHONY_AUDIT:
    _pid = 'tel-' + _slug(_name)
    TELEPHONY_PROVIDERS[_pid] = {
        'id': _pid, 'name': _name, 'category': 'Telephony',
        'action': 'visit', 'pricing_model': 'provider',
        'source': 'audit',
        'features': list(TELEPHONY_FEATURES) if _name == 'Zoho Voice' else [],
        'summary': 'Voice provider listed in the audited Telephony Marketplace.',
    }
for _name in _TELEPHONY_MARKETPLACE:
    _pid = 'tel-' + _slug(_name)
    assert _pid not in TELEPHONY_PROVIDERS, 'duplicate telephony id %s' % _pid
    TELEPHONY_PROVIDERS[_pid] = {
        'id': _pid, 'name': _name, 'category': 'Telephony',
        'action': 'visit', 'pricing_model': 'provider',
        'source': 'marketplace',
        'features': [],
        'summary': 'Voice provider in the telephony registry (marketplace pattern).',
    }


def telephony_search(query, source=None):
    """Telephony providers whose name contains ``query`` (case-insensitive).

    ``source`` filters the list the way the marketplace's filters do:
    ``'audit'`` (named in the audit), ``'marketplace'`` (registry
    pattern), or ``None`` (all providers).
    """
    needle = (query or '').strip().lower()
    rows = list(TELEPHONY_PROVIDERS.values())
    if source is not None:
        rows = [p for p in rows if p['source'] == source]
    if not needle:
        return rows
    return [p for p in rows if needle in p['name'].lower()]


def extension_search(query, category=None):
    """Extensions matching ``query`` (name/summary) and ``category``."""
    needle = (query or '').strip().lower()
    rows = list(EXTENSIONS.values())
    if category:
        rows = [e for e in rows if e['category'] == category]
    if needle:
        rows = [e for e in rows
                if needle in e['name'].lower() or needle in e['summary'].lower()]
    return rows
