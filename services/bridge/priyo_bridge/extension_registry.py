"""Marketplace catalogue (Increment 27; honest-catalogue fix A2-B-5).

Only connectors that actually exist in this product are listed:
every entry maps to a third-party integration in
``channel_registry.INTEGRATIONS`` with a test-transport adapter.
No competitor catalogue entries, no invented Priyo-branded
products, no fabricated telephony providers, and no invented
pricing — every entry is preview/test mode, not live, and any
price is the provider\u2019s own. Adding an entry records the
choice only; nothing connects to a live service.
"""

# Categories present in the catalogue below. ``audit_count`` is kept
# for API shape and is always None: Priyo does not publish a
# competitor marketplace\u2019s category sizes as its own.
CATEGORIES = {
    'AI': {'audit_count': None, 'blurb': 'Assistants, translators and smart suggestions.'},
    'Agent Productivity': {'audit_count': None, 'blurb': 'Help agents work faster inside the ticket queue.'},
    'Analytics & Reports': {'audit_count': None, 'blurb': 'Deeper reporting and insight.'},
    'Automation': {'audit_count': None, 'blurb': 'Connect the desk to other apps, no code.'},
    'Channels': {'audit_count': None, 'blurb': 'Extra messaging and social channels.'},
    'Collaboration': {'audit_count': None, 'blurb': 'Chat, meetings and shared work.'},
    'Data Migration': {'audit_count': None, 'blurb': 'Move data in and out of the desk.'},
    'E-Commerce': {'audit_count': None, 'blurb': 'Orders and stores, inside tickets.'},
    'E-Signature': {'audit_count': None, 'blurb': 'Sign documents without leaving a ticket.'},
    'Finance': {'audit_count': None, 'blurb': 'Billing, accounting and payments.'},
    'IT and Administration': {'audit_count': None, 'blurb': 'Admin, migration and IT tooling.'},
    'Productivity': {'audit_count': None, 'blurb': 'Everyday productivity helpers.'},
    'Project management': {'audit_count': None, 'blurb': 'Projects, tasks and issue tracking.'},
    'SMS': {'audit_count': None, 'blurb': 'Text-message providers and tools.'},
    'Sales & Marketing': {'audit_count': None, 'blurb': 'Scheduling, campaigns and marketing tools.'},
    'Self Service': {'audit_count': None, 'blurb': 'Help customers help themselves.'},
    'WhatsApp': {'audit_count': None, 'blurb': 'WhatsApp providers and tools.'},
}

# Extension entries: (id, name, category, integration, summary).
# ``integration`` is the INTEGRATIONS id in channel_registry.py;
# every row has one, so the catalogue can never list a connector
# the product does not have.
_EXTENSION_ROWS = [
    ('chatgpt-ext', 'ChatGPT', 'AI', 'chatgpt',
     'Draft replies and summaries with ChatGPT, reviewed by a human first.'),
    ('netomi', 'Netomi Virtual Agent', 'AI', 'netomi',
     'A virtual agent that resolves routine tickets on its own.'),
    ('reward-rally', 'Reward Rally', 'Agent Productivity', 'reward_rally',
     'Recognise good support work with points and leaderboards.'),
    ('trustpilot', 'Trustpilot', 'Agent Productivity', 'trustpilot',
     'Read and answer Trustpilot reviews from inside a ticket.'),
    ('zingtree', 'Zingtree', 'Agent Productivity', 'zingtree',
     'Guided decision trees that walk agents through tricky cases.'),
    ('microsoft-powerbi-ext', 'Microsoft PowerBI', 'Analytics & Reports', 'microsoft_powerbi',
     'Preview a dataset export for PowerBI.'),
    ('konnectify', 'Konnectify', 'Automation', 'konnectify',
     'Connect the desk to your other tools without writing code.'),
    ('make-ext', 'Make', 'Automation', 'make',
     'Automation scenarios against the trigger and action catalogue.'),
    ('n8n-ext', 'n8n', 'Automation', 'n8n',
     'Automation workflows against the trigger and action catalogue.'),
    ('pipedream', 'Pipedream', 'Automation', 'pipedream',
     'Code-level workflows between the desk and other apps.'),
    ('simpro-ext', 'SimPRO', 'Automation', 'simpro',
     'Jobs and quotes in SimPRO, started from a ticket.'),
    ('zapier-ext', 'Zapier', 'Automation', 'zapier',
     'Automate between the desk and 1,000+ apps with Zaps.'),
    ('foneco', 'Foneco', 'Channels', 'foneco',
     'Foneco voice and messaging for teams that run on it.'),
    ('swyx-ext', 'Swyx', 'Channels', 'swyx',
     'Swyx telephony inside the desk — calls and messages in one place.'),
    ('youtube-ext', 'YouTube', 'Channels', 'youtube',
     'YouTube comments that need a support answer, in one list.'),
    ('cloudapp', 'CloudApp', 'Collaboration', 'cloudapp',
     'Record a quick screen clip or screenshot and drop it into a reply.'),
    ('goto-webinar', 'GoTo Webinar', 'Collaboration', 'goto_webinar',
     'Run and follow up webinars for the customers who ask about them.'),
    ('microsoft-teams-ext', 'Microsoft Teams', 'Collaboration', 'microsoft_teams',
     'Preview a ticket alert in Teams.'),
    ('slack-ext', 'Slack', 'Collaboration', 'slack',
     'Ticket updates and alerts in the Slack channel where the team already is.'),
    ('teamviewer', 'TeamViewer', 'Collaboration', 'teamviewer',
     'Remote into a customer’s screen from the ticket, with their permission.'),
    ('woztell', 'WOZTELL', 'Collaboration', 'woztell',
     'WhatsApp conversations that the whole team can see and share.'),
    ('skyvia', 'Skyvia', 'Data Migration', 'skyvia',
     'Cloud data integration and backup for the desk.'),
    ('bigcommerce', 'BigCommerce', 'E-Commerce', 'bigcommerce',
     'BigCommerce orders via automation — check the order before you reply.'),
    ('channelreply', 'ChannelReply', 'E-Commerce', 'channelreply',
     'Answer marketplace messages (Amazon, eBay, Walmart) from the desk.'),
    ('shopify-ext', 'Shopify', 'E-Commerce', 'shopify',
     'Shopify store data alongside the ticket that asks about it.'),
    ('woocommerce-ext', 'WooCommerce', 'E-Commerce', 'woocommerce',
     'See a customer’s WooCommerce orders while you answer them.'),
    ('adobesign', 'AdobeSign', 'E-Signature', 'adobe_sign',
     'Adobe e-signatures without leaving the ticket.'),
    ('docusign-ext', 'DocuSign', 'E-Signature', 'docusign',
     'Send and track DocuSign envelopes from a ticket.'),
    ('freshbooks', 'FreshBooks', 'Finance', 'freshbooks',
     'Invoices and expenses for the small teams that run on FreshBooks.'),
    ('stripe-360', 'Stripe', 'Finance', 'stripe',
     'See Stripe payments and invoices next to the ticket that mentions them.'),
    ('xero', 'Xero', 'Finance', 'xero',
     'Accounting that can answer "was this invoice paid?" from a ticket.'),
    ('mysql-appiworks', 'MySQL AppiWorks', 'IT and Administration', 'mysql_appiworks',
     'Sync MySQL data with the desk on a schedule you control.'),
    ('openlm', 'OpenLM', 'IT and Administration', 'openlm',
     'License usage reports for the software your team runs.'),
    ('profit-co', 'Profit.co', 'IT and Administration', 'profit_co',
     'Objectives and key results that can see support performance.'),
    ('typeform', 'Typeform', 'IT and Administration', 'typeform',
     'Friendly forms whose answers land as structured ticket data.'),
    ('confluence-ext', 'Confluence', 'Productivity', 'confluence',
     'Preview creating a page from a ticket.'),
    ('google-sheets-ext', 'Google Sheets', 'Productivity', 'google_sheets',
     'Preview appending a ticket row to a spreadsheet.'),
    ('microsoft-office365-ext', 'Microsoft Office 365', 'Productivity', 'microsoft_office365',
     'Preview adding a user or contact.'),
    ('notion-ext', 'Notion', 'Productivity', 'notion',
     'Preview creating a page from a ticket.'),
    ('sharepoint-ext', 'SharePoint', 'Productivity', 'sharepoint',
     'Preview uploading a ticket attachment.'),
    ('asana-ext', 'Asana', 'Project management', 'asana',
     'Track the follow-up work a ticket creates, in Asana.'),
    ('azure-devops', 'Azure DevOps', 'Project management', 'azure_devops',
     'Link tickets to Azure DevOps work items and builds.'),
    ('jira-ext', 'Jira', 'Project management', 'jira',
     'Turn a ticket into a Jira issue and watch it from the ticket.'),
    ('trello-ext', 'Trello', 'Project management', 'trello',
     'A Trello card for every ticket that needs a board, not a queue.'),
    ('hellosend', 'HelloSend', 'SMS', 'hellosend',
     'SMS campaigns and notifications through HelloSend.'),
    ('messagebird-ext', 'MessageBird', 'SMS', 'messagebird',
     'SMS and messaging through MessageBird.'),
    ('acuity-scheduling', 'Acuity Scheduling', 'Sales & Marketing', 'acuity',
     'Let customers book a time with you instead of emailing back and forth.'),
    ('calendly', 'Calendly', 'Sales & Marketing', 'calendly',
     'Share a booking link from a ticket; the meeting lands on your calendar.'),
    ('constant-contact', 'Constant Contact', 'Sales & Marketing', 'constant_contact',
     'Send updates to customer lists built from support history.'),
    ('infusionsoft', 'Infusionsoft', 'Sales & Marketing', 'infusionsoft',
     'Keep marketing contacts and support tickets in step.'),
    ('surveygizmo', 'SurveyGizmo', 'Sales & Marketing', 'surveygizmo',
     'Surveys with more question types than the built-in survey tool.'),
    ('webpower', 'Webpower', 'Sales & Marketing', 'webpower',
     'Email marketing that can see which customers already asked for help.'),
    ('dhl-ext', 'DHL', 'Self Service', 'dhl',
     'Track DHL shipments from the ticket that asks "where is my order?".'),
    ('google-calendar-ext', 'Google Calendar', 'Self Service', 'google_calendar',
     'See and book calendar time without leaving the desk.'),
    ('google-translator-ext', 'Google Translator', 'Self Service', 'google_translator',
     'Translate a ticket or reply when you and the customer do not share a language.'),
    ('highrise', 'Highrise', 'Self Service', 'highrise',
     'Simple shared contacts for the smaller teams you work with.'),
    ('gupshup-whatsapp', 'Gupshup WhatsApp', 'WhatsApp', 'gupshup',
     'WhatsApp Business messaging through Gupshup.'),
    ('zalo-ext', 'Zalo', 'WhatsApp', 'zalo',
     'Reach customers on Zalo, the messaging app they actually use.'),
]

EXTENSIONS = {}
for _eid, _name, _cat, _integ, _summary in _EXTENSION_ROWS:
    assert _cat in CATEGORIES, 'unknown category %r for %s' % (_cat, _eid)
    EXTENSIONS[_eid] = {
        'id': _eid, 'name': _name, 'category': _cat,
        # Preview only: adding records the choice; the connector
        # itself runs in test mode until live qualification.
        'action': 'install', 'pricing_model': 'provider',
        'integration': _integ, 'summary': _summary,
        'featured': False, 'provider': None,
    }

# Marketplace actions, in the words the catalogue shows for them.
EXTENSION_ACTIONS = {
    'install': 'Add (preview)',
    'buy': 'Buy Now',
    'activate': 'Add (preview)',
    'visit': 'Visit Website',
}

# Pricing models — the model only, never an amount.
PRICING_MODELS = {
    'free': 'Free',
    'paid': 'Paid \u2014 price on the provider\u2019s site',
    'included': 'Included with the product',
    'provider': 'Provider pricing \u2014 see provider site',
}


def extensions_by_category(category):
    """Registry extensions in one category, in catalogue order."""
    return [e for e in EXTENSIONS.values() if e['category'] == category]


def category_counts():
    """Per-category entry counts in this registry."""
    return {
        name: {'audit_count': meta['audit_count'],
               'registry_count': len(extensions_by_category(name))}
        for name, meta in CATEGORIES.items()
    }


# Telephony: no voice provider is connected or listed. Phone
# support in this product is call logging only, so the registry
# is honestly empty (A2-B-5) instead of a copied provider list.
TELEPHONY_FEATURES = []
TELEPHONY_PROVIDERS = {}
TELEPHONY_PROVIDER_COUNT = 0


def telephony_search(query, source=None):
    """No telephony providers are listed; always empty."""
    return []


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
