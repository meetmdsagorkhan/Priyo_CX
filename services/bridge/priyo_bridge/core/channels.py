"""Messenger channels for the local core: WhatsApp (Cloud API), Facebook Messenger, Instagram messages, Telegram.

Nothing about a provider account is in code or the environment. Every connection is made in
Setup › Channels from the field definitions below (KINDS); the Setup page draws its forms from
them. Secret fields are stored encrypted (BRIDGE_CORE_SECRET_KEY) and never returned. Every
connection starts switched off; an administrator switches it on after entering the settings.

Inbound: each connection has its own webhook address (``/priyo/cx/channels/hooks/<key>``).
A request is accepted only with a valid provider signature (Meta: X-Hub-Signature-256 with the
app secret; Telegram: the secret token we registered). Each message or status is stored first
(``core_channel_events``, deduplicated by provider id), then filed into a ticket; filing can be
re-run.

Outbound: an agent reply on a messenger ticket goes into ``core_outbox`` with ``channel`` set and
is sent by the worker with the same rule as email:
* the row is committed as ``sending`` before the request is made;
* a failure before the request reached the provider (connection refused, DNS) is retried;
* an explicit refusal is final (4xx), except rate limits and rejected credentials, which wait;
* a time-out or broken connection after the request was sent, a 5xx answer, or a success answer
  without a message id is **uncertain** and never resent without an operator.
"Sent" means the provider accepted it; WhatsApp/Messenger delivery and read receipts are recorded
when they arrive, and a later failure status marks the message failed.
"""
import hashlib
import hmac
import json
import logging
import mimetypes
import secrets
import time
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select

from ..db import utcnow
from . import config
from .models import (CoreAttachment, CoreChannelAccount, CoreChannelContact, CoreChannelEvent, CoreFile, CoreMessage,
                     CoreOutbox, CoreTicket, CoreTicketEvent, CoreUser, CoreUserRole)
from .reference import ROLE_CUSTOMER, setting
from .security import decrypt, encrypt

log = logging.getLogger('priyo.core.channels')
logging.getLogger('httpx').setLevel(logging.WARNING)  # request URLs can carry tokens; never log them

SECRET_PURPOSE = 'core.channel_secret'
HOOK_PATH = '/priyo/cx/channels/hooks/'

# Tests replace this with an httpx.MockTransport; None = the real network.
http_transport = None

_ID = r'^[0-9]{3,40}$'


def _f(key, label, help_, *, kind='text', required=True, pattern=None, default=None, secret=False, minimum=None, maximum=None):
    field = {'key': key, 'label': label, 'help': help_, 'type': 'secret' if secret else kind, 'required': required}
    if pattern:
        field['pattern'] = pattern
    if default is not None:
        field['default'] = default
    if minimum is not None:
        field['min'], field['max'] = minimum, maximum
    return field


KINDS = {
    'whatsapp': {
        'label': 'WhatsApp', 'provider': 'Meta WhatsApp Cloud API', 'type': 'whatsapp message', 'max_text': 4096,
        'webhook': 'meta', 'meta_object': 'whatsapp_business_account', 'meta_fields': ['messages'],
        'guide': 'Meta for Developers › your app › WhatsApp › API setup. Use a permanent System User token with '
                 'whatsapp_business_messaging and whatsapp_business_management.',
        'fields': [
            _f('phone_number_id', 'Phone number ID', 'WhatsApp › API setup › Phone number ID (not the phone number).', pattern=_ID),
            _f('business_account_id', 'WhatsApp Business Account ID', 'WhatsApp › API setup. Needed to subscribe the app to this number.',
               pattern=_ID),
            _f('app_id', 'App ID', 'App settings › Basic. Lets "Register webhook" set the callback address for you.', pattern=_ID,
               required=False),
            _f('access_token', 'Access token', 'Permanent System User token.', secret=True),
            _f('app_secret', 'App secret', 'App settings › Basic › App secret. Proves that webhooks come from Meta.', secret=True),
            _f('reply_window_hours', 'Reply window (hours)', 'WhatsApp allows free-form replies for 24 hours after the customer\'s '
               'last message.', kind='int', default=24, minimum=1, maximum=24),
        ],
    },
    'messenger': {
        'label': 'Facebook Messenger', 'provider': 'Meta Messenger Platform', 'type': 'facebook direct-message', 'max_text': 2000,
        'webhook': 'meta', 'meta_object': 'page', 'meta_fields': ['messages', 'messaging_postbacks', 'message_deliveries', 'message_reads', 'feed'],
        'guide': 'Meta for Developers › your app › Messenger › Messenger API settings. Use a Page access token with '
                 'pages_messaging and pages_manage_metadata.',
        'fields': [
            _f('page_id', 'Facebook Page ID', 'The Page people message. Page › About › Page transparency, or the token\'s Page.',
               pattern=_ID),
            _f('app_id', 'App ID', 'App settings › Basic. Lets "Register webhook" set the callback address for you.', pattern=_ID,
               required=False),
            _f('page_access_token', 'Page access token', 'A long-lived Page access token.', secret=True),
            _f('app_secret', 'App secret', 'App settings › Basic › App secret. Proves that webhooks come from Meta.', secret=True),
            _f('human_agent_tag', 'Allow replies for 7 days (Human Agent tag)', 'Needs Meta\'s Human Agent permission for your '
               'app. Off: replies are allowed for 24 hours after the customer\'s last message.', kind='bool', default=False,
               required=False),
        ],
    },
    'instagram': {
        'label': 'Instagram', 'provider': 'Meta Messenger Platform (Instagram)', 'type': 'instagram direct-message', 'max_text': 1000,
        'webhook': 'meta', 'meta_object': 'instagram', 'meta_fields': ['messages', 'messaging_postbacks', 'message_deliveries', 'message_reads', 'comments'],
        'guide': 'The Instagram professional account must be linked to a Facebook Page. Use that Page\'s access token with '
                 'instagram_basic, instagram_manage_messages and pages_manage_metadata.',
        'fields': [
            _f('instagram_account_id', 'Instagram account ID', 'The Instagram professional account\'s id (instagram_business_account '
               'of the Page).', pattern=_ID),
            _f('page_id', 'Linked Facebook Page ID', 'The Page the Instagram account is linked to.', pattern=_ID),
            _f('app_id', 'App ID', 'App settings › Basic. Lets "Register webhook" set the callback address for you.', pattern=_ID,
               required=False),
            _f('page_access_token', 'Page access token', 'A long-lived access token of the linked Page.', secret=True),
            _f('app_secret', 'App secret', 'App settings › Basic › App secret. Proves that webhooks come from Meta.', secret=True),
        ],
    },
    'telegram': {
        'label': 'Telegram', 'provider': 'Telegram Bot API', 'type': 'telegram personal-message', 'max_text': 4096,
        'webhook': 'telegram',
        'guide': 'Create a bot with @BotFather and paste its token. "Register webhook" tells Telegram where to send messages. '
                 'Only private chats with the bot become tickets.',
        'fields': [
            _f('bot_token', 'Bot token', 'From @BotFather, for example 123456:ABC-DEF…', secret=True),
        ],
    },
    'api': {
        'label': 'API channel', 'provider': 'Your own system (app, website, shop)', 'type': 'api message', 'max_text': 10000,
        'webhook': 'api',
        'guide': 'Your system posts customer messages to the receive address below, signed with the signing secret; agent replies '
                 'are posted to your callback address, signed the same way. Format and signature: docs/API_CHANNEL.md.',
        'fields': [
            _f('callback_url', 'Callback address', 'https:// address of your system that receives agent replies. Without it, '
               'agents cannot reply in this channel.', required=False, pattern=r'^https://[^\s]+$'),
            _f('signing_secret', 'Signing secret', 'Shared with your system; signs messages both ways. Made for you when the '
               'connection is created (shown once); paste a new value to replace it.', secret=True),
        ],
    },
}
TYPE_TO_KIND = {spec['type']: kind for kind, spec in KINDS.items()}
API_MAX_AGE_SECONDS = 300  # an API channel request older (or newer) than this is refused: no replays


class ChannelError(Exception):
    """A configuration or request problem with a message for the administrator."""


# ------------------------------------------------------------------ settings and secrets

def fields(kind):
    return KINDS[kind]['fields']


def secret_keys(kind):
    return [f['key'] for f in fields(kind) if f['type'] == 'secret']


def clean_settings(kind, given, *, existing=None, partial=False):
    """Validate the non-secret fields. Returns the settings dict or raises ChannelError."""
    import re
    out = dict(existing or {})
    for field in fields(kind):
        key = field['key']
        if field['type'] == 'secret':
            continue
        if key not in given:
            if key not in out:
                if field.get('default') is not None:
                    out[key] = field['default']
                elif field['required'] and not partial:
                    raise ChannelError(f'{field["label"]} is required.')
            continue
        value = given[key]
        if field['type'] == 'bool':
            if not isinstance(value, bool):
                raise ChannelError(f'{field["label"]}: choose on or off.')
        elif field['type'] == 'int':
            if isinstance(value, bool) or not isinstance(value, int) or not field['min'] <= value <= field['max']:
                raise ChannelError(f'{field["label"]}: enter a whole number from {field["min"]} to {field["max"]}.')
        else:
            value = (value or '').strip() if isinstance(value, str) else None
            if value is None or len(value) > 200:
                raise ChannelError(f'{field["label"]}: enter text.')
            if not value:
                if field['required']:
                    raise ChannelError(f'{field["label"]} is required.')
                out.pop(key, None)
                continue
            if field.get('pattern') and not re.match(field['pattern'], value):
                raise ChannelError(f'{field["label"]} has the wrong form. {field["help"]}')
        out[key] = value
    unknown = set(given) - {f['key'] for f in fields(kind)}
    if unknown:
        raise ChannelError('Unknown field: ' + ', '.join(sorted(unknown)) + '.')
    return out


def read_secrets(account, master_key):
    if not account.secret:
        return {}
    if not master_key:
        raise ChannelError('secret_key_missing')
    try:
        return json.loads(decrypt(master_key, account.secret, SECRET_PURPOSE))
    except Exception:  # wrong key or damaged value: never log the value
        raise ChannelError('secret_unreadable') from None


def write_secrets(account, master_key, given):
    """Store secret fields. A missing or empty value keeps the stored one."""
    allowed = set(secret_keys(account.channel)) | {'webhook_secret', 'register_pin'}
    unknown = set(given) - allowed
    if unknown:
        raise ChannelError('Unknown field: ' + ', '.join(sorted(unknown)) + '.')
    current = read_secrets(account, master_key) if account.secret else {}
    changed = False
    for key, value in given.items():
        if value is None or value == '':
            continue
        if not isinstance(value, str) or len(value) > 1000 or any(c.isspace() for c in value.strip()):
            raise ChannelError('A secret must be a single value without spaces.')
        current[key] = value.strip()
        changed = True
    if changed:
        if not master_key:
            raise ChannelError('Set BRIDGE_CORE_SECRET_KEY on the server before storing channel secrets.')
        account.secret = encrypt(master_key, json.dumps(current), SECRET_PURPOSE)
    return current


def missing(account, master_key):
    """Required settings or secrets not yet entered (labels)."""
    have = read_secrets(account, master_key) if account.secret else {}
    out = []
    for field in fields(account.channel):
        if not field['required']:
            continue
        if field['type'] == 'secret' and not have.get(field['key']):
            out.append(field['label'])
        elif field['type'] != 'secret' and account.settings.get(field['key']) in (None, ''):
            out.append(field['label'])
    return out


def new_account(kind, name, group_id):
    account = CoreChannelAccount(channel=kind, name=name, group_id=group_id, settings={}, webhook_key=secrets.token_urlsafe(32),
                                 active=False, last_check={})
    if KINDS[kind]['webhook'] == 'meta':
        account.settings = {'verify_token': secrets.token_urlsafe(24)}
    return account


def account_json(account, public_origin, master_key):
    try:
        have = read_secrets(account, master_key) if account.secret else {}
        unreadable = False
    except ChannelError:
        have, unreadable = {}, True
    spec = KINDS[account.channel]
    return {
        'id': account.id, 'channel': account.channel, 'label': spec['label'], 'name': account.name, 'group_id': account.group_id,
        'active': account.active,
        'settings': {k: v for k, v in account.settings.items() if k != 'verify_token'},
        'secrets_set': {key: bool(have.get(key)) for key in secret_keys(account.channel)},
        'secrets_unreadable': unreadable,
        'webhook_url': public_origin.rstrip('/') + HOOK_PATH + account.webhook_key,
        'verify_token': account.settings.get('verify_token') if spec['webhook'] == 'meta' else None,
        'missing': [] if unreadable else missing(account, master_key),
        'last_error': account.last_error, 'last_check': account.last_check or {},
        'last_check_at': _iso(account.last_check_at), 'last_inbound_at': _iso(account.last_inbound_at),
    }


def kinds_json():
    return [{'channel': kind, 'label': spec['label'], 'provider': spec['provider'], 'guide': spec['guide'],
             'max_text': spec['max_text'], 'webhook': spec['webhook'], 'fields': spec['fields']} for kind, spec in KINDS.items()]


def _iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat().replace('+00:00', 'Z')


# ------------------------------------------------------------------ HTTP

class _NotSent(Exception):
    pass


class _Unknown(Exception):
    pass


def _request(method, url, *, timeout, **kwargs):
    """One provider request. _NotSent: nothing reached the provider. _Unknown: it may have."""
    try:
        with httpx.Client(transport=http_transport, timeout=timeout, follow_redirects=False) as client:
            return client.request(method, url, **kwargs)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol, httpx.InvalidURL):
        raise _NotSent from None
    except httpx.HTTPError:
        raise _Unknown from None


def _graph(db):
    return f'{config.get(db, "meta_graph_url")}/{config.get(db, "meta_graph_version")}'


def _json(response):
    try:
        data = response.json()
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _meta_error(response):
    error = _json(response).get('error') or {}
    return error.get('code'), error.get('error_subcode')


# ------------------------------------------------------------------ sending

SENT, RETRY, FAILED, UNCERTAIN = 'sent', 'retry', 'failed', 'uncertain'

# Meta codes meaning "outside the customer-service window" (WhatsApp 131047; Messenger 10/2018278, 551).
_WINDOW_CODES = {131047, 2018278, 551}


def _classify(kind, response, provider_id):
    status = response.status_code
    if 200 <= status < 300:
        return (SENT, '', provider_id) if provider_id else (UNCERTAIN, 'accepted_without_message_id', None)
    if status == 429:
        return RETRY, 'rate_limited', None
    if kind == 'telegram':
        description = str(_json(response).get('description', ''))[:80]
        if status in (401, 404):
            return RETRY, 'credentials_rejected', None
        if status == 403:
            return FAILED, 'customer_blocked_the_bot', None
        if status >= 500:
            return UNCERTAIN, f'server_{status}', None
        return FAILED, f'telegram_{status}' + (f': {description}' if description else ''), None
    code, subcode = _meta_error(response)
    if code == 190 or status == 401:
        return RETRY, 'credentials_rejected', None
    if code in (4, 80007, 130429, 131048, 131056) or code == 613:
        return RETRY, 'rate_limited', None
    if code in _WINDOW_CODES or subcode in _WINDOW_CODES:
        return FAILED, 'outside_reply_window', None
    if status >= 500:
        return UNCERTAIN, f'server_{status}', None
    return FAILED, f'{kind}_{status}_{code or ""}'.rstrip('_'), None


def sign_api(secret, stamp, raw):
    return 'sha256=' + hmac.new(secret.encode(), f'{stamp}.'.encode() + raw, hashlib.sha256).hexdigest()


def _transmit_api(account, creds, recipient, text, timeout, message):
    """Post an agent reply to the API channel's callback address, signed. Same rules as other customer messages."""
    from ..webhooks_out import address_problem
    url = account.settings.get('callback_url') or ''
    if not url or not creds.get('signing_secret'):
        return RETRY, 'settings_incomplete', None
    problem = address_problem(url)
    if problem == 'dns_failed':
        return RETRY, problem, None
    if problem:
        return FAILED, problem, None
    body = {'event': 'message.created', 'contact': {'id': recipient},
            'message': {'id': message.id if message else None, 'text': text, 'from': 'agent',
                        'created_at': _iso(message.created_at) if message else None},
            'ticket': {'id': message.ticket_id if message else None}}
    raw = json.dumps(body, separators=(',', ':')).encode()
    stamp = str(int(time.time()))
    headers = {'Content-Type': 'application/json', 'User-Agent': 'Priyo-Helpdesk-API-Channel/1', 'X-Priyo-Timestamp': stamp,
               'X-Priyo-Delivery': f'message:{message.id if message else ""}', 'X-Priyo-Signature': sign_api(creds['signing_secret'], stamp, raw)}
    try:
        response = _request('POST', url, timeout=timeout, content=raw, headers=headers)
    except _NotSent:
        return RETRY, 'connect_failed', None
    except _Unknown:
        return UNCERTAIN, 'no_answer_after_sending', None
    status = response.status_code
    if 200 <= status < 300:
        given = _json(response).get('id')
        return SENT, '', str(given)[:200] if given else f'priyo-{message.id if message else ""}'
    if status == 429:
        return RETRY, 'rate_limited', None
    if status >= 500:
        return UNCERTAIN, f'server_{status}', None  # the receiver may have stored it: never retried automatically
    if 300 <= status < 400:
        return FAILED, 'redirect_not_followed', None
    return FAILED, f'api_{status}', None


def transmit(db, account, creds, recipient, text, timeout, message=None, payload=None):
    """Send one text (or a WhatsApp template/media from the outbox payload).

    Returns (outcome, code, provider_message_id). Template sends are the
    only WhatsApp sends allowed outside the 24-hour window; the window
    decision is made when queueing (core/whatsapp.py), never here.
    """
    kind, s = account.channel, account.settings
    if kind == 'api':
        return _transmit_api(account, creds, recipient, text, timeout, message)
    try:
        if kind == 'whatsapp':
            payload = payload or {}
            if payload.get('whatsapp_template'):
                from .whatsapp import _template_body
                spec = payload['whatsapp_template']
                body = _template_body(recipient, spec['name'], spec.get('language', 'en_US'),
                                      spec.get('parameters') or ())
            elif payload.get('whatsapp_media'):
                media = payload['whatsapp_media']
                part = {'link': media['link']}
                if media.get('caption'):
                    part['caption'] = media['caption']
                body = {'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': recipient,
                        'type': media['type'], media['type']: part}
            else:
                body = {'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': recipient, 'type': 'text',
                        'text': {'preview_url': False, 'body': text}}
            response = _request('POST', f'{_graph(db)}/{s["phone_number_id"]}/messages', timeout=timeout,
                                headers={'Authorization': f'Bearer {creds["access_token"]}'}, json=body)
            messages = _json(response).get('messages') or [{}]
            provider_id = messages[0].get('id') if isinstance(messages[0], dict) else None
        elif kind in ('messenger', 'instagram'):
            body = {'recipient': {'id': recipient}, 'message': {'text': text}}
            if kind == 'messenger':
                # 24h window: RESPONSE. Outside it, only the tag queue_reply recorded
                # (HUMAN_AGENT, up to 7 days, when enabled) may be used — never tag in-window.
                tag = (message.preferences or {}).get('messenger_tag') if message is not None else None
                if tag:
                    body.update({'messaging_type': 'MESSAGE_TAG', 'tag': tag})
                elif message is None and s.get('human_agent_tag'):
                    body.update({'messaging_type': 'MESSAGE_TAG', 'tag': 'HUMAN_AGENT'})
                else:
                    body.update({'messaging_type': 'RESPONSE'})
            target = 'me' if kind == 'messenger' else s['page_id']
            response = _request('POST', f'{_graph(db)}/{target}/messages', timeout=timeout,
                                headers={'Authorization': f'Bearer {creds["page_access_token"]}'}, json=body)
            provider_id = _json(response).get('message_id')
        else:
            response = _request('POST', f'{config.get(db, "telegram_api_url")}/bot{creds["bot_token"]}/sendMessage', timeout=timeout,
                                json={'chat_id': recipient, 'text': text})
            result = _json(response).get('result') or {}
            provider_id = f'{recipient}:{result["message_id"]}' if isinstance(result, dict) and result.get('message_id') else None
    except _NotSent:
        return RETRY, 'connect_failed', None
    except _Unknown:
        return UNCERTAIN, 'no_answer_after_sending', None
    except KeyError:
        return RETRY, 'settings_incomplete', None
    return _classify(kind, response, provider_id)


def reply_window(db, account, contact):
    """(open?, hours) for a free-form reply to this contact now."""
    if account.channel in ('telegram', 'api'):
        return True, None
    hours = 168 if account.channel == 'messenger' and account.settings.get('human_agent_tag') else \
        int(account.settings.get('reply_window_hours') or 24)
    if contact is None or contact.last_inbound_at is None:
        return False, hours
    last = contact.last_inbound_at if contact.last_inbound_at.tzinfo else contact.last_inbound_at.replace(tzinfo=timezone.utc)
    return utcnow() - last < timedelta(hours=hours), hours


def conversation_of(db, ticket):
    """(account, contact) a messenger ticket replies through, from its latest customer message."""
    message = db.scalar(select(CoreMessage).where(CoreMessage.ticket_id == ticket.id, CoreMessage.kind == 'customer',
                                                  CoreMessage.channel.in_(list(TYPE_TO_KIND)))
                        .order_by(CoreMessage.id.desc()).limit(1))
    if message is None or 'channel_contact_id' not in (message.preferences or {}):
        return None, None
    contact = db.get(CoreChannelContact, message.preferences['channel_contact_id'])
    account = db.get(CoreChannelAccount, contact.account_id) if contact else None
    return account, contact


def channel_live(account):
    """Panel connections send only when live (inbound + outbound tests
    passed). Legacy connections with no panel record keep the old
    active-switch meaning."""
    settings = account.settings or {}
    if account.channel in ('messenger', 'instagram'):
        status = (settings.get('connection') or {}).get('status')
        if status:
            return status == 'live' and bool(account.active)
    if account.channel == 'whatsapp' and settings.get('wa_status'):
        return settings['wa_status'] == 'live' and bool(account.active)
    return bool(account.active)


def reply_check(db, ticket):
    """Why a messenger reply cannot be sent now, or None. Shown to the agent before anything is queued."""
    account, contact = conversation_of(db, ticket)
    if account is None:
        return 'This conversation has no messenger contact to reply to.'
    settings = account.settings or {}
    panel_status = (settings.get('connection') or {}).get('status') \
        if account.channel in ('messenger', 'instagram') else settings.get('wa_status')
    if panel_status in ('connected_not_live', 'not_live') and (
            account.active or account.channel in ('messenger', 'instagram')):
        return (f'The {KINDS[account.channel]["label"]} connection "{account.name}" is not live yet. '
                'Finish its inbound and outbound tests in Setup › Channels first.')
    if account.active and not channel_live(account):
        return (f'The {KINDS[account.channel]["label"]} connection "{account.name}" is not live yet. '
                'Finish its inbound and outbound tests in Setup › Channels first.')
    if not account.active:
        return f'The {KINDS[account.channel]["label"]} connection "{account.name}" is switched off in Setup › Channels.'
    if account.channel == 'api' and not account.settings.get('callback_url'):
        return f'The API channel "{account.name}" has no callback address, so replies cannot be sent. Add it in Setup › Channels.'
    ok, hours = reply_window(db, account, contact)
    if not ok:
        return (f'{KINDS[account.channel]["label"]} only allows replies within {hours} hours of the customer\'s last message. '
                'Wait for the customer to write again, or contact them another way.')
    return None


def queue_reply(db, message, ticket):
    """Called by tickets.add_message for an agent reply on a messenger ticket (inside its transaction)."""
    problem = reply_check(db, ticket)
    if problem:
        raise ChannelError(problem)
    account, contact = conversation_of(db, ticket)
    limit = KINDS[account.channel]['max_text']
    if not message.body_text.strip():
        raise ChannelError('The reply has no text.')
    if len(message.body_text) > limit:
        raise ChannelError(f'{KINDS[account.channel]["label"]} messages can have at most {limit} characters.')
    message.to = contact.display_name or contact.external_id
    message.preferences = {**(message.preferences or {}), 'channel_account_id': account.id, 'channel_contact_id': contact.id,
                           f'{account.channel}_delivery_status': 'queued'}
    if account.channel == 'messenger' and account.settings.get('human_agent_tag') and contact.last_inbound_at is not None:
        last = contact.last_inbound_at if contact.last_inbound_at.tzinfo else contact.last_inbound_at.replace(tzinfo=timezone.utc)
        if utcnow() - last >= timedelta(hours=24):  # outside the window: the reply needs the tag
            message.preferences = {**message.preferences, 'messenger_tag': 'HUMAN_AGENT'}
    db.add(CoreOutbox(request_id=f'message:{message.id}', message_id=message.id, purpose='reply', recipient=contact.external_id,
                      payload={'account_id': account.id}, state='queued', channel=account.channel))


def _record(db, row, outcome, code, provider_id=None):
    now = utcnow()
    row.last_error = code[:500]
    message = db.get(CoreMessage, row.message_id) if row.message_id else None
    if outcome == RETRY and row.attempts < config.get(db, 'delivery_max_attempts'):
        row.state, row.next_attempt_at = 'queued', now + config.backoff(db, row.attempts)
        return
    if outcome == RETRY:
        outcome = FAILED
    row.state = outcome
    if outcome == SENT:
        row.sent_at = now
    if message is None:
        return
    message.delivery = outcome
    preferences = dict(message.preferences or {})
    preferences['delivery_retry'] = row.attempts
    preferences['delivery_status_date'] = _iso(now)
    # The desk reads <channel>_delivery_status / <channel>_provider_message_id (delivery.channel_delivery).
    status_key = f'{row.channel}_delivery_status'
    if outcome == SENT:
        preferences['delivery_status'] = 'success'  # accepted by the provider; delivery receipts may follow
        preferences[status_key] = 'sent'
        if provider_id:
            message.mail_message_id = f'{row.channel}:{provider_id}'[:255]
            preferences[f'{row.channel}_provider_message_id'] = provider_id
    elif outcome == FAILED:
        preferences['delivery_status'] = 'fail'
        preferences['delivery_status_message'] = code[:200]
        preferences[status_key] = 'failed'
    else:
        preferences.pop('delivery_status', None)
        preferences.pop(status_key, None)  # unknown: shown as uncertain, never as sent
        preferences['delivery_uncertain'] = True
    message.preferences = preferences
    db.add(CoreTicketEvent(ticket_id=message.ticket_id, actor_id=None, action='delivery', field='message', old_value=str(message.id),
                           new_value=outcome))


def recover_stale(sessions, now=None):
    now = now or utcnow()
    with sessions() as db:
        stale = timedelta(minutes=config.get(db, 'delivery_stale_minutes'))
        rows = list(db.scalars(select(CoreOutbox).where(CoreOutbox.channel != 'email', CoreOutbox.state == 'sending',
                                                        CoreOutbox.next_attempt_at < now - stale)))
        for row in rows:
            _record(db, row, UNCERTAIN, 'worker_stopped_during_send')
        db.commit()
        return len(rows)


def _claim(sessions, now, limit):
    with sessions() as db:
        statement = (select(CoreOutbox).where(CoreOutbox.channel != 'email', CoreOutbox.state == 'queued', CoreOutbox.next_attempt_at <= now)
                     .order_by(CoreOutbox.id).limit(limit))
        if db.bind.dialect.name == 'postgresql':
            statement = statement.with_for_update(skip_locked=True)
        held = timedelta(minutes=config.get(db, 'delivery_held_minutes'))
        claimed = []
        for row in db.scalars(statement):
            account = db.get(CoreChannelAccount, (row.payload or {}).get('account_id'))
            if account is None or not channel_live(account):
                row.last_error = 'channel_not_live' if account is not None and account.active \
                    else 'channel_switched_off'
                row.next_attempt_at = now + held  # held, not an attempt
                continue
            row.state, row.next_attempt_at = 'sending', now
            row.attempts += 1
            claimed.append(row.id)
        db.commit()  # 'sending' is on disk before any request is made
        return claimed


def send_due(sessions, master_key, now=None, limit=20):
    now = now or utcnow()
    counts = {'sent': 0, 'retry': 0, 'failed': 0, 'uncertain': 0}
    for row_id in _claim(sessions, now, limit):
        with sessions() as db:
            row = db.get(CoreOutbox, row_id)
            account = db.get(CoreChannelAccount, row.payload['account_id'])
            message = db.get(CoreMessage, row.message_id) if row.message_id else None
            provider_id = None
            if message is None or message.kind not in ('reply', 'system'):
                outcome, code = FAILED, 'not_a_customer_message'
            else:
                try:
                    creds = read_secrets(account, master_key)
                except ChannelError as error:
                    outcome, code = RETRY, str(error)
                else:
                    outcome, code, provider_id = transmit(db, account, creds, row.recipient, message.body_text,
                                                          config.get(db, 'delivery_timeout_seconds'), message=message,
                                                          payload=row.payload or {})
            _record(db, row, outcome, code, provider_id)
            if code == 'credentials_rejected':
                account.last_error = 'The provider rejected the saved token. Enter a new one in Setup › Channels.'
            elif outcome == SENT and account.last_error.startswith('The provider rejected'):
                account.last_error = ''
            db.commit()
            counts['retry' if row.state == 'queued' else row.state] += 1
            log.info('core_channel_send outbox=%s channel=%s outcome=%s code=%s', row_id, row.channel, row.state, code)
    return counts


# ------------------------------------------------------------------ webhooks in

def verify_meta(account, master_key, raw, signature):
    secret = read_secrets(account, master_key).get('app_secret')
    if not secret or not signature or not signature.startswith('sha256='):
        return False
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature[7:])


def verify_telegram(account, master_key, header):
    secret = read_secrets(account, master_key).get('webhook_secret')
    return bool(secret and header and hmac.compare_digest(secret, header))


def verify_api(account, master_key, raw, signature, stamp, now=None):
    """An API channel request: signed with the connection's secret over "<timestamp>.<body>", and recent."""
    secret = read_secrets(account, master_key).get('signing_secret')
    if not secret or not signature or not signature.startswith('sha256=') or not stamp:
        return False
    try:
        age = abs((now or time.time()) - int(stamp))
    except ValueError:
        return False
    if age > API_MAX_AGE_SECONDS:
        return False
    return hmac.compare_digest(sign_api(secret, stamp, raw), signature)


def _ts(value):
    try:
        return datetime.fromtimestamp(int(value) / (1000 if int(value) > 10**11 else 1), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return None


def parse(account, payload):
    """Events in a webhook body: [(event_key, kind, data)]. Data is what filing needs, nothing more."""
    out = []
    if not isinstance(payload, dict):
        return out
    kind = account.channel
    if kind == 'whatsapp':
        # Shape-tolerant (sibling audit): malformed entries/changes are
        # skipped, never an AttributeError 500 on a signed delivery.
        for entry in (payload.get('entry') if isinstance(payload.get('entry'), list) else []):
            if not isinstance(entry, dict):
                continue
            for change in (entry.get('changes') if isinstance(entry.get('changes'), list) else []):
                value = change.get('value') if isinstance(change, dict) else None
                if not isinstance(value, dict):
                    continue
                metadata = value.get('metadata') if isinstance(value.get('metadata'), dict) else {}
                if str(metadata.get('phone_number_id', '')) != str(account.settings.get('phone_number_id')):
                    continue
                names = {c.get('wa_id'): ((c.get('profile') if isinstance(c.get('profile'), dict) else {}).get('name') or '')
                         for c in (value.get('contacts') if isinstance(value.get('contacts'), list) else [])
                         if isinstance(c, dict)}
                for m in (value.get('messages') if isinstance(value.get('messages'), list) else []):
                    if not isinstance(m, dict) or not m.get('id') or not m.get('from'):
                        continue
                    mtype = m.get('type') or 'unknown'
                    part = m.get(mtype) if isinstance(m.get(mtype), dict) else {}
                    data = {'from': str(m['from']), 'name': names.get(m['from'], ''), 'id': m['id'], 'at': _ts(m.get('timestamp')),
                            'type': mtype, 'text': (m.get('text') if isinstance(m.get('text'), dict) else {}).get('body') if mtype == 'text' else part.get('caption') or '',
                            'phone': '+' + str(m['from'])}
                    if mtype in ('image', 'document', 'audio', 'video', 'sticker') and part.get('id'):
                        data['media'] = {'id': part['id'], 'mime_type': part.get('mime_type') or '', 'filename': part.get('filename') or ''}
                    elif mtype in ('button', 'interactive'):
                        data['text'] = (part.get('text')
                                        or (part.get('button_reply') if isinstance(part.get('button_reply'), dict) else {}).get('title')
                                        or (part.get('list_reply') if isinstance(part.get('list_reply'), dict) else {}).get('title') or '')
                    elif mtype == 'location':
                        data['text'] = f'Location: {part.get("latitude")}, {part.get("longitude")} {part.get("name") or ""}'.strip()
                    out.append(('m:' + str(m['id']), 'message', data))
                for s in (value.get('statuses') if isinstance(value.get('statuses'), list) else []):
                    if isinstance(s, dict) and s.get('id') and s.get('status'):
                        errors = [str(e.get('code', '')) + ' ' + str(e.get('title', ''))
                                  for e in (s.get('errors') if isinstance(s.get('errors'), list) else [])
                                  if isinstance(e, dict)]
                        out.append((f's:{s["id"]}:{s["status"]}', 'status', {'id': s['id'], 'status': s['status'], 'at': _ts(s.get('timestamp')),
                                                                             'error': '; '.join(errors)[:200]}))
    elif kind in ('messenger', 'instagram'):
        own = str(account.settings.get('page_id' if kind == 'messenger' else 'instagram_account_id'))
        for entry in (payload.get('entry') if isinstance(payload.get('entry'), list) else []):
            if not isinstance(entry, dict) or str(entry.get('id', '')) != own:
                continue
            for ev in (entry.get('messaging') if isinstance(entry.get('messaging'), list) else []):
                if not isinstance(ev, dict):
                    continue
                sender = str((ev.get('sender') if isinstance(ev.get('sender'), dict) else {}).get('id', ''))
                message = ev.get('message') if isinstance(ev.get('message'), dict) else None
                if message and message.get('mid') and not message.get('is_echo') and sender and sender != own:
                    attachments = [{'type': a.get('type'),
                                    'url': (a.get('payload') if isinstance(a.get('payload'), dict) else {}).get('url')}
                                   for a in (message.get('attachments') if isinstance(message.get('attachments'), list) else [])
                                   if isinstance(a, dict)]
                    out.append(('m:' + str(message['mid']), 'message', {'from': sender, 'name': '', 'id': message['mid'], 'at': _ts(ev.get('timestamp')),
                                                                    'type': 'text' if message.get('text') else (attachments[0]['type'] if attachments else 'unknown'),
                                                                    'text': message.get('text') or '', 'attachments': attachments}))
                delivery = ev.get('delivery') if isinstance(ev.get('delivery'), dict) else {}
                for mid in (delivery.get('mids') if isinstance(delivery.get('mids'), list) else []):
                    out.append((f's:{mid}:delivered', 'status', {'id': mid, 'status': 'delivered', 'at': _ts(ev.get('timestamp')), 'error': ''}))
                read_mid = (ev.get('read') if isinstance(ev.get('read'), dict) else {}).get('mid')
                if read_mid:
                    out.append((f's:{read_mid}:read', 'status', {'id': read_mid, 'status': 'read', 'at': _ts(ev.get('timestamp')), 'error': ''}))
    elif kind == 'api':
        contact, message = payload.get('contact'), payload.get('message')
        if not isinstance(contact, dict) or not isinstance(message, dict):
            return out
        who, mid = contact.get('id'), message.get('id')
        if not isinstance(who, (str, int)) or isinstance(who, bool) or not isinstance(mid, (str, int)) or isinstance(mid, bool):
            return out
        who, mid = str(who).strip()[:100], str(mid).strip()[:150]
        if not who or not mid:
            return out
        def text_of(key, limit):
            value = contact.get(key)
            return value.strip()[:limit] if isinstance(value, str) else ''
        body = message.get('text') if isinstance(message.get('text'), str) else ''
        out.append(('m:' + mid, 'message', {'from': who, 'name': text_of('name', 200), 'id': mid, 'at': None, 'type': 'text',
                                            'text': body[:KINDS['api']['max_text']], 'email': text_of('email', 254).casefold(),
                                            'phone': text_of('phone', 40)}))
    else:
        message = payload.get('message')
        if isinstance(message, dict) and isinstance(message.get('chat'), dict) and message['chat'].get('type') == 'private' and message.get('message_id'):
            chat = str(message['chat']['id'])
            person = message.get('from') if isinstance(message.get('from'), dict) else {}
            name = ' '.join(p for p in (person.get('first_name'), person.get('last_name')) if isinstance(p, str) and p) or person.get('username') or ''
            data = {'from': chat, 'name': name, 'id': f'{chat}:{message["message_id"]}', 'at': _ts(message.get('date')),
                    'type': 'text', 'text': message.get('text') or message.get('caption') or '', 'username': person.get('username') or ''}
            for mtype in ('photo', 'document', 'audio', 'voice', 'video', 'video_note', 'sticker'):
                part = message.get(mtype)
                if part:
                    data['type'] = mtype
                    item = part[-1] if isinstance(part, list) else part  # photos come in sizes; the last is the largest
                    if isinstance(item, dict) and item.get('file_id'):
                        data['media'] = {'id': item['file_id'], 'mime_type': item.get('mime_type') or ('image/jpeg' if mtype == 'photo' else ''),
                                         'filename': item.get('file_name') or ''}
                    break
            if isinstance(message.get('location'), dict):
                data['type'] = 'location'
                data['text'] = f'Location: {message["location"].get("latitude")}, {message["location"].get("longitude")}'
            out.append(('m:' + data['id'], 'message', data))
    return out


def store_events(db, account, events):
    """Store parsed events (dedup on provider id). Returns how many were new."""
    stored = 0
    for key, kind, data in events:
        key = key[:200]
        if db.scalar(select(CoreChannelEvent.id).where(CoreChannelEvent.account_id == account.id, CoreChannelEvent.event_key == key)):
            continue
        db.add(CoreChannelEvent(account_id=account.id, event_key=key, kind=kind, payload=data, state='new'))
        stored += 1
    return stored


# ------------------------------------------------------------------ filing

def _contact(db, account, data):
    contact = db.scalar(select(CoreChannelContact).where(CoreChannelContact.account_id == account.id,
                                                          CoreChannelContact.external_id == data['from']))
    name = (data.get('name') or '').strip()[:200]
    if contact is None and account.channel == 'api':
        known = _known_customer(db, data)
        if known is not None:
            contact = CoreChannelContact(account_id=account.id, external_id=data['from'], user_id=known.id, display_name=name)
            db.add(contact)
            db.flush()
            return contact
    if contact is None and account.channel == 'whatsapp':
        from .contacts import customer_by_phone
        known = customer_by_phone(db, data.get('phone') or data['from'])
        if known is not None:
            contact = CoreChannelContact(account_id=account.id, external_id=data['from'], user_id=known.id, display_name=name)
            db.add(contact)
            db.flush()
            return contact
    if contact is None:
        label = KINDS[account.channel]['label']
        first, _, last = (name or f'{label} {data["from"][-6:]}').partition(' ')
        email = data.get('email') if account.channel == 'api' and _usable_email(db, data.get('email')) else None
        user = CoreUser(email=email, firstname=first[:100], lastname=last[:100], active=True,
                        mobile=data.get('phone', '')[:40] if account.channel in ('whatsapp', 'api') else '',
                        extra={'source': account.channel, 'external_id': data['from'], 'username': data.get('username', '')})
        db.add(user)
        db.flush()
        db.add(CoreUserRole(user_id=user.id, role_id=ROLE_CUSTOMER))
        contact = CoreChannelContact(account_id=account.id, external_id=data['from'], user_id=user.id, display_name=name)
        db.add(contact)
        db.flush()
    elif name and contact.display_name != name:
        contact.display_name = name
    return contact


def _usable_email(db, email):
    """A plausible address nobody has yet."""
    import re
    if not email or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        return False
    return db.scalar(select(CoreUser.id).where(CoreUser.email == email)) is None


def _known_customer(db, data):
    """An API channel contact joins the customer with the same email address, else the same phone number."""
    from .contacts import customer_by_phone
    if data.get('email'):
        user = db.scalar(select(CoreUser).where(CoreUser.email == data['email']))
        if user is not None:
            return user
    if data.get('phone'):
        return customer_by_phone(db, data['phone'])
    return None


def _download(db, account, creds, media, timeout, limit):
    """(content, mime, filename) or raise ChannelError with a short code."""
    kind = account.channel
    try:
        if kind == 'whatsapp':
            auth = {'Authorization': f'Bearer {creds["access_token"]}'}
            info = _request('GET', f'{_graph(db)}/{media["id"]}', timeout=timeout, headers=auth)
            url = _json(info).get('url')
            if info.status_code != 200 or not url:
                raise ChannelError(f'media_info_{info.status_code}')
            response = _request('GET', url, timeout=timeout, headers=auth)
        elif kind == 'telegram':
            base = f'{config.get(db, "telegram_api_url")}'
            info = _request('GET', f'{base}/bot{creds["bot_token"]}/getFile', timeout=timeout, params={'file_id': media['id']})
            path = (_json(info).get('result') or {}).get('file_path')
            if info.status_code != 200 or not path:
                raise ChannelError(f'media_info_{info.status_code}')
            response = _request('GET', f'{base}/file/bot{creds["bot_token"]}/{path}', timeout=timeout)
            media = {**media, 'filename': media.get('filename') or path.rpartition('/')[2]}
        else:
            if not (media.get('url') or '').startswith('https://'):
                raise ChannelError('media_url_missing')
            response = _request('GET', media['url'], timeout=timeout)
    except (_NotSent, _Unknown):
        raise ChannelError('media_download_failed') from None
    if response.status_code != 200:
        raise ChannelError(f'media_{response.status_code}')
    content = response.content
    if len(content) > limit:
        raise ChannelError('media_too_large')
    mime = (media.get('mime_type') or response.headers.get('content-type', 'application/octet-stream')).split(';')[0].strip()[:127]
    name = media.get('filename') or ('attachment' + (mimetypes.guess_extension(mime) or ''))
    return content, mime, name.replace('/', '_').replace('\\', '_')[:255]


def _store_file(db, content):
    digest = hashlib.sha256(content).hexdigest()
    if db.get(CoreFile, digest) is None:
        db.add(CoreFile(sha256=digest, content=content, size=len(content)))
        db.flush()
    return digest


def _file_message(db, account, event, master_key):
    data = event.payload
    spec = KINDS[account.channel]
    now = utcnow()
    contact = _contact(db, account, data)
    contact.last_inbound_at = now
    account.last_inbound_at = now
    customer = db.get(CoreUser, contact.user_id)
    ticket = db.scalar(select(CoreTicket).where(CoreTicket.customer_id == customer.id, CoreTicket.channel == spec['type'],
                                                CoreTicket.state != 'merged').order_by(CoreTicket.id.desc()).limit(1))
    if ticket is not None and ticket.state == 'closed' and config.get(db, 'messenger_new_ticket_after_close'):
        ticket = None
    text = (data.get('text') or '').strip()
    kind_word = data.get('type') or 'unknown'
    media = data.get('media') or None
    links = [a for a in data.get('attachments') or [] if a.get('url')]
    if not text and not media and not links:
        text = config.render(config.get(db, 'messenger_unsupported_text'), kind=kind_word)
    new_ticket = ticket is None
    if ticket is None:
        title = (text.splitlines()[0] if text else f'{spec["label"]} {kind_word}')[:80] or f'{spec["label"]} message'
        ticket = CoreTicket(number='pending-' + secrets.token_hex(10), title=title, group_id=account.group_id, owner_id=1,
                            customer_id=customer.id, organization_id=customer.organization_id, state='new', priority=2,
                            channel=spec['type'], fields={}, search_text='')
        db.add(ticket)
        db.flush()
        ticket.number = str(10000 + ticket.id)
        db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='created', field='', old_value='', new_value=account.channel))
    elif ticket.state in ('closed', 'pending close', 'pending reminder'):
        db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='state', field='state', old_value=ticket.state, new_value='open'))
        ticket.state, ticket.pending_until = 'open', None
    message = CoreMessage(ticket_id=ticket.id, kind='customer', channel=spec['type'], author_id=customer.id, subject='', body=text,
                          content_type='text/plain', body_text=text, sender=(contact.display_name or data['from'])[:254],
                          to=account.name[:1000], cc='', bcc='', delivery='none', mail_message_id=f'{account.channel}:{data["id"]}'[:255],
                          in_reply_to='', preferences={'channel_account_id': account.id, 'channel_contact_id': contact.id,
                                                       'external_id': data['from'], 'message_type': kind_word})
    db.add(message)
    db.flush()
    problems = []
    downloads = ([media] if media else []) + [{'url': a['url'], 'mime_type': '', 'filename': ''} for a in links]
    if downloads:
        try:
            creds = read_secrets(account, master_key)
        except ChannelError as error:
            creds, problems = None, [str(error)]
        timeout = config.get(db, 'delivery_timeout_seconds')
        limit = config.get(db, 'attachment_max_mb') * 1024 * 1024
        for item in downloads if creds is not None else []:
            try:
                content, mime, name = _download(db, account, creds, item, timeout, limit)
            except ChannelError as error:
                problems.append(str(error))
                continue
            db.add(CoreAttachment(message_id=message.id, sha256=_store_file(db, content), filename=name, content_type=mime,
                                  size=len(content), scan_state='pending'))
    if problems:
        message.preferences = {**message.preferences, 'attachment_problems': problems}
        note = f'[{len(problems)} attachment(s) could not be downloaded: {", ".join(sorted(set(problems)))}]'
        message.body = message.body_text = (text + '\n\n' + note).strip()
    ticket.search_text = (ticket.search_text + '\n' + message.body_text)[-200_000:]
    ticket.updated_at = now
    ticket.last_contact_customer_at = now
    db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='message', field='kind', old_value='', new_value='customer'))
    if new_ticket:
        _greet(db, account, ticket, customer, now)
    return ticket.id


def _greet(db, account, ticket, customer, now):
    """This connection's greeting or away message for a new conversation, queued like a reply (core/inboxes.py)."""
    from . import inboxes
    purpose, text = inboxes.now_text(db, 'channel', account.id, now)
    if not text or not account.active or reply_check(db, ticket):
        return None
    body = config.render(text, **inboxes.render_values(db, ticket, customer)).strip()[:KINDS[account.channel]['max_text']]
    if not body:
        return None
    message = CoreMessage(ticket_id=ticket.id, kind='system', channel=KINDS[account.channel]['type'], author_id=None, subject='',
                          body=body, content_type='text/plain', body_text=body, sender=account.name[:254], to='', cc='', bcc='',
                          delivery='queued', preferences={'automatic': purpose}, in_reply_to='')
    db.add(message)
    db.flush()
    queue_reply(db, message, ticket)
    return message


def _file_status(db, account, event):
    data = event.payload
    message = db.scalar(select(CoreMessage).where(CoreMessage.mail_message_id == f'{account.channel}:{data["id"]}'[:255]))
    if message is None:
        return None
    preferences = dict(message.preferences or {})
    preferences['provider_status'] = data['status']
    preferences[f'provider_{data["status"]}_at'] = data.get('at')
    key = f'{account.channel}_delivery_status'
    order = {'queued': 0, 'sent': 1, 'delivered': 2, 'read': 3}
    current, new = preferences.get(key), data['status']
    if current not in ('read', 'failed') and new in ('delivered', 'read', 'failed') and (
            new == 'failed' or order[new] > order.get(current, -1)):  # forwards only; read and failed are final
        preferences[key] = new
    preferences.setdefault(f'{account.channel}_provider_message_id', data['id'])
    if data['status'] == 'failed':
        message.delivery = 'failed'
        preferences['delivery_status'] = 'fail'
        preferences['delivery_status_message'] = data.get('error') or 'failed'
        db.add(CoreTicketEvent(ticket_id=message.ticket_id, actor_id=None, action='delivery', field='message', old_value=str(message.id),
                               new_value='failed'))
    message.preferences = preferences
    return message.ticket_id


def file_pending(sessions, master_key, account_id=None, limit=50):
    """File stored events. A status for a message we have not recorded yet waits a few rounds (it can arrive first)."""
    with sessions() as db:
        statement = select(CoreChannelEvent.id).where(CoreChannelEvent.state == 'new').order_by(CoreChannelEvent.id).limit(limit)
        if account_id is not None:
            statement = statement.where(CoreChannelEvent.account_id == account_id)
        ids = list(db.scalars(statement))
    done = 0
    for event_id in ids:
        with sessions() as db:
            event = db.get(CoreChannelEvent, event_id)
            if event is None or event.state != 'new':
                continue
            account = db.get(CoreChannelAccount, event.account_id)
            event.attempts += 1
            try:
                if event.kind == 'message':
                    event.ticket_id, event.state = _file_message(db, account, event, master_key), 'filed'
                else:
                    ticket_id = _file_status(db, account, event)
                    if ticket_id is not None:
                        event.ticket_id, event.state = ticket_id, 'filed'
                    elif event.attempts >= 10:
                        event.state, event.reason = 'ignored', 'no message with this id'
                db.commit()
                done += 1
            except Exception as error:  # keep the event; record why, never the message text
                db.rollback()
                event = db.get(CoreChannelEvent, event_id)
                event.attempts += 1
                if event.attempts >= 5:
                    event.state = 'failed'
                event.reason = type(error).__name__[:200]
                db.commit()
                log.exception('core_channel_file_failed event=%s', event_id)
    return done


# ------------------------------------------------------------------ check and register

def check(db, account, master_key):
    """Ask the provider who this token belongs to. Returns {'ok', 'detail', 'code'}; never raises."""
    missing_now = missing(account, master_key)
    if missing_now:
        return {'ok': False, 'code': 'incomplete', 'detail': 'Enter: ' + ', '.join(missing_now) + '.'}
    creds = read_secrets(account, master_key)
    s, timeout = account.settings, config.get(db, 'delivery_timeout_seconds')
    if account.channel == 'api':
        from ..webhooks_out import address_problem
        if not s.get('callback_url'):
            return {'ok': True, 'code': 'receive_only', 'detail': 'Ready to receive. Without a callback address agents cannot reply.'}
        problem = address_problem(s['callback_url'])
        words = {'dns_failed': 'The callback address could not be looked up.', 'private_address': 'The callback address is on a private '
                 'or local network; it is refused.', 'not_https': 'The callback address must start with https://.'}
        if problem:
            return {'ok': False, 'code': problem, 'detail': words.get(problem, problem)}
        return {'ok': True, 'code': 'ok', 'detail': 'Ready: messages can come in and replies go to the callback address. Nothing was sent.'}
    try:
        if account.channel == 'whatsapp':
            r = _request('GET', f'{_graph(db)}/{s["phone_number_id"]}', timeout=timeout, params={'fields': 'display_phone_number,verified_name'},
                         headers={'Authorization': f'Bearer {creds["access_token"]}'})
            data = _json(r)
            detail = f'{data.get("display_phone_number", "")} {data.get("verified_name", "")}'.strip()
        elif account.channel == 'messenger':
            r = _request('GET', f'{_graph(db)}/me', timeout=timeout, params={'fields': 'id,name'},
                         headers={'Authorization': f'Bearer {creds["page_access_token"]}'})
            data = _json(r)
            if r.status_code == 200 and str(data.get('id')) != str(s['page_id']):
                return {'ok': False, 'code': 'wrong_page', 'detail': f'The token belongs to Page {data.get("id")}, not {s["page_id"]}.'}
            detail = data.get('name', '')
        elif account.channel == 'instagram':
            r = _request('GET', f'{_graph(db)}/{s["instagram_account_id"]}', timeout=timeout, params={'fields': 'username'},
                         headers={'Authorization': f'Bearer {creds["page_access_token"]}'})
            detail = '@' + str(_json(r).get('username', ''))
        else:
            r = _request('GET', f'{config.get(db, "telegram_api_url")}/bot{creds["bot_token"]}/getMe', timeout=timeout)
            detail = '@' + str((_json(r).get('result') or {}).get('username', ''))
    except (_NotSent, _Unknown):
        return {'ok': False, 'code': 'unreachable', 'detail': 'The provider could not be reached from the server.'}
    if r.status_code != 200:
        code, _ = _meta_error(r) if account.channel != 'telegram' else (None, None)
        reason = 'The token was rejected.' if r.status_code in (401, 403) or code == 190 or account.channel == 'telegram' and r.status_code == 404 \
            else f'The provider answered {r.status_code}.'
        return {'ok': False, 'code': f'http_{r.status_code}', 'detail': reason}
    return {'ok': True, 'code': 'ok', 'detail': detail}


def register_webhook(db, account, master_key, webhook_url):
    """Point the provider at this connection's webhook. Returns a list of {'step', 'ok', 'detail'}."""
    if not webhook_url.startswith('https://'):
        return [{'step': 'address', 'ok': False, 'detail': 'Providers only call https:// addresses. Set BRIDGE_PUBLIC_ORIGIN.'}]
    if account.channel == 'api':
        return [{'step': 'Give your system the receive address and the signing secret', 'ok': True,
                 'detail': 'Nothing to register with a provider: your system posts to ' + webhook_url}]
    creds = read_secrets(account, master_key)
    timeout = config.get(db, 'delivery_timeout_seconds')
    steps = []

    def call(step, method, url, ok_test=lambda r: r.status_code == 200, **kwargs):
        try:
            r = _request(method, url, timeout=timeout, **kwargs)
        except (_NotSent, _Unknown):
            steps.append({'step': step, 'ok': False, 'detail': 'The provider could not be reached.'})
            return None
        good = ok_test(r)
        message = '' if good else (str((_json(r).get('error') or {}).get('message', '')) or str(_json(r).get('description', '')) or f'HTTP {r.status_code}')
        steps.append({'step': step, 'ok': good, 'detail': message[:200]})
        return r

    if account.channel == 'telegram':
        secret = secrets.token_urlsafe(32)
        r = call('Tell Telegram the webhook address', 'POST', f'{config.get(db, "telegram_api_url")}/bot{creds.get("bot_token", "")}/setWebhook',
                 ok_test=lambda r: r.status_code == 200 and _json(r).get('ok') is True,
                 json={'url': webhook_url, 'secret_token': secret, 'allowed_updates': ['message']})
        if r is not None and steps[-1]['ok']:
            write_secrets(account, master_key, {'webhook_secret': secret})
        return steps
    graph, s = _graph(db), account.settings
    spec = KINDS[account.channel]
    if s.get('app_id') and creds.get('app_secret'):
        call('Set the app\'s callback address', 'POST', f'{graph}/{s["app_id"]}/subscriptions',
             headers={'Authorization': f'Bearer {s["app_id"]}|{creds["app_secret"]}'},
             data={'object': spec['meta_object'], 'callback_url': webhook_url, 'verify_token': s['verify_token'],
                   'fields': ','.join(spec['meta_fields']), 'include_values': 'true'})
    else:
        steps.append({'step': 'Set the app\'s callback address', 'ok': False,
                      'detail': 'Enter the App ID, or paste the callback address and verify token into the Meta app yourself.'})
    if account.channel == 'whatsapp':
        call('Subscribe the app to the WhatsApp Business Account', 'POST', f'{graph}/{s["business_account_id"]}/subscribed_apps',
             headers={'Authorization': f'Bearer {creds.get("access_token", "")}'})
    else:
        fields_ = ','.join(spec['meta_fields'])
        call('Subscribe the app to the Page', 'POST', f'{graph}/{s["page_id"]}/subscribed_apps',
             params={'subscribed_fields': fields_}, headers={'Authorization': f'Bearer {creds.get("page_access_token", "")}'})
    return steps
