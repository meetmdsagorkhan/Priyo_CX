"""Tunable settings for the local core, edited by administrators in Setup › Channels › Advanced.

Nothing here is a secret: credentials live encrypted on their own mailbox or channel row.
Each definition has a type, a default, limits, a label and help text; the Setup page is drawn
from these definitions, so adding a tunable needs no frontend change. Stored values live in
``core_settings`` (the same table as the helpdesk switches), as ``{'value': ...}``.
"""
from .models import CoreSetting

# (key, section, type, default, extra) — extra holds min/max/choices/maxlength, label and help.
DEFINITIONS = [
    # -------------------------------------------------------------- delivery (email and messengers)
    {'key': 'delivery_max_attempts', 'section': 'Sending', 'type': 'int', 'default': 5, 'min': 1, 'max': 20,
     'label': 'Tries before a send fails',
     'help': 'How often a message is tried when nothing was handed to the server yet (connection refused, sign-in refused). '
             'A send whose result is unknown is never retried automatically.'},
    {'key': 'delivery_backoff_minutes', 'section': 'Sending', 'type': 'int_list', 'default': [1, 5, 15, 60, 180], 'min': 1,
     'max': 1440, 'max_items': 20, 'label': 'Wait between tries (minutes)',
     'help': 'Comma-separated; the last value repeats when there are more tries than values.'},
    {'key': 'delivery_stale_minutes', 'section': 'Sending', 'type': 'int', 'default': 10, 'min': 2, 'max': 240,
     'label': 'Mark a stuck send uncertain after (minutes)',
     'help': 'A send left half-way by a stopped worker becomes uncertain after this long, for an operator to decide.'},
    {'key': 'delivery_held_minutes', 'section': 'Sending', 'type': 'int', 'default': 5, 'min': 1, 'max': 240,
     'label': 'Re-check a held send after (minutes)',
     'help': 'A reply waits (without using a try) while its mailbox or channel is switched off or not set up.'},
    {'key': 'delivery_timeout_seconds', 'section': 'Sending', 'type': 'int', 'default': 30, 'min': 5, 'max': 180,
     'label': 'Server time-out (seconds)', 'help': 'For mail servers and messenger APIs.'},
    {'key': 'attachment_max_mb', 'section': 'Sending', 'type': 'int', 'default': 25, 'min': 1, 'max': 100,
     'label': 'Largest attachment (MB)', 'help': 'Bigger files are refused on upload and not downloaded from messengers.'},
    # -------------------------------------------------------------- email
    {'key': 'mail_fetch_seconds', 'section': 'Email', 'type': 'int', 'default': 30, 'min': 10, 'max': 3600,
     'label': 'Check mailboxes every (seconds)', 'help': 'How often active mailboxes are read over IMAP.'},
    {'key': 'mail_ack_subject', 'section': 'Email', 'type': 'text', 'default': 'Re: {title}', 'maxlength': 200,
     'label': 'Acknowledgement subject',
     'help': 'Sent for a new email ticket when the acknowledgement switch is on. Placeholders: {title} {number} {customer_name} {product_name}.'},
    {'key': 'mail_ack_body', 'section': 'Email', 'type': 'textarea', 'maxlength': 5000,
     'default': 'Dear {customer_name},\n\nThank you for contacting us. We have received your request "{title}" and gave it the '
                'number {number}. We will reply as soon as we can.\n\nPlease keep [#{number}] in the subject if you write to '
                'us about this request.\n\n{product_name}',
     'label': 'Acknowledgement text', 'help': 'Placeholders: {title} {number} {customer_name} {product_name}.'},
    {'key': 'mail_assign_subject', 'section': 'Email', 'type': 'text', 'default': '[#{number}] assigned to you: {title}',
     'maxlength': 200, 'label': 'Assignment notice subject', 'help': 'Placeholders: {title} {number} {actor_name}.'},
    {'key': 'mail_assign_body', 'section': 'Email', 'type': 'textarea', 'maxlength': 5000,
     'default': '{actor_name} assigned ticket #{number} to you.\n\n{title}\n\nOpen the helpdesk to read and answer it. '
                'This notice contains no customer message text.',
     'label': 'Assignment notice text', 'help': 'Placeholders: {title} {number} {actor_name}. Never include customer text.'},
    {'key': 'mail_customer_fallback_name', 'section': 'Email', 'type': 'text', 'default': 'customer', 'maxlength': 60,
     'label': 'Customer name when unknown', 'help': 'Used for {customer_name} when the customer has no name.'},
    # -------------------------------------------------------------- messengers
    {'key': 'meta_graph_url', 'section': 'Messengers', 'type': 'url', 'default': 'https://graph.facebook.com', 'maxlength': 200,
     'label': 'Meta Graph API address', 'help': 'WhatsApp Cloud API, Messenger and Instagram.'},
    {'key': 'meta_graph_version', 'section': 'Messengers', 'type': 'text', 'default': 'v21.0', 'maxlength': 10,
     'pattern': r'^v[0-9]{1,3}\.[0-9]{1,2}$', 'label': 'Meta Graph API version',
     'help': 'For example v21.0. Change it when Meta retires the version.'},
    {'key': 'telegram_api_url', 'section': 'Messengers', 'type': 'url', 'default': 'https://api.telegram.org', 'maxlength': 200,
     'label': 'Telegram Bot API address', 'help': 'Change only for a self-hosted Bot API server.'},
    {'key': 'messenger_new_ticket_after_close', 'section': 'Messengers', 'type': 'bool', 'default': True,
     'label': 'Open a new ticket when a closed conversation gets a new message',
     'help': 'Off: the closed ticket is reopened instead.'},
    {'key': 'messenger_unsupported_text', 'section': 'Messengers', 'type': 'text', 'maxlength': 200,
     'default': '[{kind} message: not shown here; open it on the phone]',
     'label': 'Text for a message type the helpdesk cannot show', 'help': 'Placeholder: {kind}.'},
    # -------------------------------------------------------------- background work (routing, rules, SLA, snooze)
    {'key': 'background_tick_seconds', 'section': 'Background work', 'type': 'int', 'default': 20, 'min': 5, 'max': 600,
     'label': 'Check for new work every (seconds)',
     'help': 'How soon new tickets are routed, automation rules run, SLA escalations are raised, snoozed tickets wake up and agents are notified.'},
    # -------------------------------------------------------------- contacts (one customer across channels)
    {'key': 'contacts_match_phone', 'section': 'Contacts', 'type': 'bool', 'default': True,
     'label': 'Join WhatsApp senders to the customer with that phone number',
     'help': 'Only when exactly one active customer has that number as phone or mobile; otherwise a new customer is made '
             'and you can merge them later.'},
    {'key': 'contacts_country_code', 'section': 'Contacts', 'type': 'text', 'maxlength': 4, 'default': 'none',
     'pattern': r'^(none|[1-9][0-9]{0,2})$',
     'label': 'Country calling code for numbers saved without one',
     'help': 'For example 880: a saved number 017… is then compared as 88017…. Write none to compare numbers only as saved.'},
    # -------------------------------------------------------------- history import (Zendesk)
    {'key': 'import_requests_per_minute', 'section': 'Import', 'type': 'int', 'default': 60, 'min': 1, 'max': 700,
     'label': 'Zendesk requests per minute',
     'help': 'Stay well under your Zendesk plan\'s API limit (200 to 700 a minute) so Zendesk keeps working for your agents.'},
    {'key': 'import_export_requests_per_minute', 'section': 'Import', 'type': 'int', 'default': 10, 'min': 1, 'max': 10,
     'label': 'Zendesk export pages per minute', 'help': 'Zendesk allows 10 a minute for its export lists (1,000 records each).'},
    {'key': 'import_round_seconds', 'section': 'Import', 'type': 'int', 'default': 20, 'min': 5, 'max': 50,
     'label': 'Import work per round (seconds)', 'help': 'The worker imports this long, then sends mail and messages, then goes on.'},
    {'key': 'import_max_attempts', 'section': 'Import', 'type': 'int', 'default': 3, 'min': 1, 'max': 10,
     'label': 'Tries per ticket', 'help': 'A ticket that still cannot be imported is listed with the reason.'},
    # -------------------------------------------------------------- website chat (the support widget)
    {'key': 'livechat_enabled', 'section': 'Website chat', 'type': 'bool', 'default': False,
     'label': 'Website chat switched on',
     'help': 'Visitors can start a chat from the support widget when at least one agent is available in the live-chat screen.'},
    {'key': 'livechat_max_waiting', 'section': 'Website chat', 'type': 'int', 'default': 20, 'min': 1, 'max': 500,
     'label': 'Most visitors waiting at once',
     'help': 'When this many chats are waiting, new visitors are asked to leave a request instead.'},
    {'key': 'livechat_agent_max_chats', 'section': 'Website chat', 'type': 'int', 'default': 5, 'min': 1, 'max': 50,
     'label': 'Most chats per agent at once', 'help': 'An agent cannot accept another chat above this.'},
    {'key': 'livechat_abandon_minutes', 'section': 'Website chat', 'type': 'int', 'default': 10, 'min': 1, 'max': 240,
     'label': 'End a waiting chat after the visitor left (minutes)',
     'help': 'A chat nobody accepted is ended when the visitor has had the widget closed this long. Accepted chats are '
             'only ended by the agent or the visitor.'},
    {'key': 'livechat_recent_hours', 'section': 'Website chat', 'type': 'int', 'default': 12, 'min': 1, 'max': 72,
     'label': 'Keep ended chats in the agent\'s list for (hours)',
     'help': 'So an agent can still read an ended chat or make a ticket from it after reloading the page.'},
    {'key': 'livechat_max_visitor_connections', 'section': 'Website chat', 'type': 'int', 'default': 300, 'min': 10,
     'max': 5000, 'label': 'Most open visitor widgets', 'help': 'A safety limit; widgets above it show "not available".'},
    {'key': 'livechat_typing', 'section': 'Website chat', 'type': 'bool', 'default': True,
     'label': 'Show when the other side is typing', 'help': 'Visitors see "typing…" while an agent writes, and agents see it for visitors.'},
    {'key': 'livechat_files', 'section': 'Website chat', 'type': 'bool', 'default': False,
     'label': 'Visitors and agents can share files',
     'help': 'PNG and JPEG pictures, PDF and text files. Every file is checked by the attachment scanner first; without a working scanner '
             'files are refused.'},
    {'key': 'livechat_file_max_mb', 'section': 'Website chat', 'type': 'int', 'default': 5, 'min': 1, 'max': 5,
     'label': 'Largest chat file (MB)', 'help': 'Bigger files are refused.'},
    # -------------------------------------------------------------- satisfaction email (any resolved ticket)
    {'key': 'csat_email_enabled', 'section': 'Satisfaction', 'type': 'bool', 'default': False,
     'label': 'Ask for a rating by email when a ticket is resolved',
     'help': 'Sent once per ticket to a customer with an email address, from the department\'s mailbox. Never to customers '
             'on the survey suppression list, and not when the customer closed the ticket themselves.'},
    {'key': 'csat_email_subject', 'section': 'Satisfaction', 'type': 'text', 'default': 'How did we do? [Ticket #{number}]',
     'maxlength': 200, 'label': 'Rating email subject', 'help': 'Placeholders: {number}, {title}, {customer_name}, {product_name}.'},
    {'key': 'csat_email_body', 'section': 'Satisfaction', 'type': 'textarea',
     'default': 'Hello {customer_name},\n\nYour request "{title}" (#{number}) was resolved. How did we do? '
                'Open this link to choose a rating from 1 to 5:\n\n{rating_link}\n\nThank you,\n{product_name}',
     'maxlength': 2000, 'pattern': r'(?s).*\{rating_link\}', 'label': 'Rating email text',
     'help': 'Must contain {rating_link}. Also: {number}, {title}, {customer_name}, {product_name}.'},
    {'key': 'csat_link_days', 'section': 'Satisfaction', 'type': 'int', 'default': 14, 'min': 1, 'max': 90,
     'label': 'Rating link works for (days)', 'help': 'After this the link says it has expired.'},
    # Round 2.7: agent status (Available / Busy / Break / Offline, top bar) in ticket assignment.
    {'key': 'routing_by_status', 'section': 'Agent status', 'type': 'bool', 'default': False,
     'label': 'Give new tickets only to agents who are Available',
     'help': 'Automatic assignment (inbox turn-taking, teams, skill and least-busy routing) skips agents who are Busy, on a Break '
             'or Offline. Agents who have never set a status count as Available.'},
    {'key': 'agent_auto_away_minutes', 'section': 'Agent status', 'type': 'int', 'default': 15, 'min': 0, 'max': 480,
     'label': 'Set an idle agent Away after (minutes)',
     'help': 'An Available agent with no Priyo tab open, or not using it, for this long is shown as Away and gets no new '
             'tickets or chats until they come back. 0 turns this off.'},
    # -------------------------------------------------------------- agent notifications (round 2.8)
    {'key': 'notify_email', 'section': 'Agent notifications', 'type': 'bool', 'default': False,
     'label': 'Email agents about mentions, customer replies, ended snoozes and new tickets',
     'help': 'Each agent chooses which of these they want by email (Setup › Personal › Notifications). Sent from the '
             "ticket department's mailbox; never contains customer message text. Assignment emails have their own switch "
             '(Setup › General: "Email an agent when someone else assigns them a ticket").'},
    {'key': 'notify_link_base', 'section': 'Agent notifications', 'type': 'text', 'default': '', 'maxlength': 200,
     'label': 'Helpdesk web address for links in agent emails',
     'help': 'For example https://cx.example.com. When set, notification emails link straight to the ticket. Must start '
             'with https://.'},    # -------------------------------------------------------------- integrations (round 2.9)
    {'key': 'webhooks_enabled', 'section': 'Webhooks', 'type': 'bool', 'default': False,
     'label': 'Send outgoing webhooks',
     'help': 'Off: nothing is queued or sent, whatever the subscriptions in Setup › Developer space say. Uses the Sending '
             'tries, waits and time-out above. A webhook whose answer never came is not retried automatically.'},
    {'key': 'api_requests_per_minute', 'section': 'Webhooks', 'type': 'int', 'default': 120, 'min': 0, 'max': 6000,
     'label': 'API requests per token per minute',
     'help': 'Calls to /priyo/cx/api/v1/ with one API token. More within a minute are answered 429 with Retry-After. '
             '0 = no limit. Counted per bridge process.'},
]

BY_KEY = {d['key']: d for d in DEFINITIONS}


def _url_ok(value):
    return value.startswith('https://') or value.startswith('http://127.0.0.1') or value.startswith('http://localhost')


def validate(key, value):
    """The cleaned value, or ValueError with a message for the person editing it."""
    d = BY_KEY.get(key)
    if d is None:
        raise ValueError('Unknown setting.')
    kind = d['type']
    if kind == 'bool':
        if not isinstance(value, bool):
            raise ValueError('Choose on or off.')
        return value
    if kind == 'int':
        if isinstance(value, bool) or not isinstance(value, int) or not d['min'] <= value <= d['max']:
            raise ValueError(f'Enter a whole number from {d["min"]} to {d["max"]}.')
        return value
    if kind == 'int_list':
        if isinstance(value, str):
            try:
                value = [int(p) for p in value.replace(' ', '').split(',') if p]
            except ValueError:
                raise ValueError('Enter whole numbers separated by commas.') from None
        if (not isinstance(value, list) or not value or len(value) > d['max_items']
                or any(isinstance(v, bool) or not isinstance(v, int) or not d['min'] <= v <= d['max'] for v in value)):
            raise ValueError(f'Enter 1 to {d["max_items"]} whole numbers from {d["min"]} to {d["max"]}, separated by commas.')
        return value
    if not isinstance(value, str):
        raise ValueError('Enter text.')
    value = value.strip() if kind != 'textarea' else value.replace('\r\n', '\n').strip()
    if not value or len(value) > d['maxlength']:
        raise ValueError(f'Enter 1 to {d["maxlength"]} characters.')
    if kind == 'url':
        value = value.rstrip('/')
        if not _url_ok(value) or any(c.isspace() for c in value):
            raise ValueError('Enter an https:// address.')
    if 'pattern' in d:
        import re
        if not re.match(d['pattern'], value):
            raise ValueError('That value has the wrong form. ' + d['help'])
    if kind in ('text', 'textarea') and '{' in value:
        try:
            value.format_map(_Probe())
        except (ValueError, IndexError):
            raise ValueError('A { or } is not closed. Write placeholders like {title}.') from None
    return value


class _Probe(dict):
    def __missing__(self, key):
        return ''


def get(db, key):
    row = db.get(CoreSetting, key)
    if row is not None and isinstance(row.value, dict) and 'value' in row.value:
        try:
            return validate(key, row.value['value'])
        except ValueError:
            pass  # a value stored by an older release that no longer validates: use the default
    return BY_KEY[key]['default']


def put(db, key, value):
    value = validate(key, value)
    row = db.get(CoreSetting, key)
    if row is None:
        db.add(CoreSetting(key=key, value={'value': value}))
    else:
        row.value = {'value': value}
    return value


def view(db):
    return [{**{k: v for k, v in d.items()}, 'value': get(db, d['key'])} for d in DEFINITIONS]


def render(template, **values):
    """Fill {placeholders}; unknown ones become empty, so a template can never raise."""
    probe = _Probe({k: ('' if v is None else str(v)) for k, v in values.items()})
    try:
        return template.format_map(probe)
    except (ValueError, IndexError):
        return template


def backoff(db, attempts):
    from datetime import timedelta
    steps = get(db, 'delivery_backoff_minutes')
    return timedelta(minutes=steps[min(max(attempts, 1), len(steps)) - 1])
