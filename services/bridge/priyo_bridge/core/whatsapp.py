"""WhatsApp Embedded Signup + Cloud API extras (Wave 2, Engineer E3).

Primary connection path (Sagor's rule): an administrator clicks
"Connect WhatsApp", finishes Meta's Embedded Signup popup, and types
zero IDs and zero tokens. The browser sends only the one-time signup
``code`` plus the session info Meta's popup reports (WABA id / phone
number id); this module exchanges the code server-side for the
business token, stores it in the encrypted vault, registers the
number (skipped for coexistence), and subscribes the app to the
WABA's webhooks automatically.

The old manual ID/token form survives only as an Advanced path
(``/advanced/*``), masked and test-first.

Platform contract (E1 builds the common channel platform in parallel):
this module codes against the small :class:`ChannelPlatform` adapter
interface below — connection record (kind/status/identity/last_event/
last_error/health), token vault (encrypted, masked, rotate/revoke),
webhook gateway (X-Hub-Signature-256 verify, idempotency via
``core_channel_events``, delivery log via ``core_outbox``). The
default implementation is backed by the existing local-core tables
(``CoreChannelAccount`` + encrypted ``secret`` JSON + the filing
pipeline in ``channels.py``); E1 can swap the implementation without
touching the WhatsApp logic. Integration points are listed in
``audit-fix/evidence/wave2-E3.md``.

Honest states: a freshly connected number is ``not_live`` and stays
switched off until BOTH an inbound test message and an outbound test
message have passed; only then can it be activated. Nothing here
claims a live Meta connection exists — with no Meta app configured in
the environment the config endpoint says so plainly.

Meta app credentials come from the environment only
(``BRIDGE_META_APP_ID``, ``BRIDGE_META_APP_SECRET``,
``BRIDGE_META_EMBEDDED_SIGNUP_CONFIG_ID``,
``BRIDGE_META_WEBHOOK_VERIFY_TOKEN``); see ``.env.example``. No real
Meta account or number is used in tests: the fake transport seam is
``channels.http_transport`` (httpx MockTransport).
"""
import json
import logging
import re
import secrets
from datetime import timedelta
from typing import Protocol

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import utcnow
from ..native import mutation
from . import channel_platform as _platform_audit
from . import channels as ch
from . import config as tunables
from .auth import _agent_ticket
from .mail_admin import _admin, _key
from .models import CoreChannelAccount, CoreGroup, CoreMessage, CoreOutbox, CoreTicket
from .security import encrypt

log = logging.getLogger('priyo.core.whatsapp')

router = APIRouter(prefix='/cx/core/whatsapp')
hooks = APIRouter(prefix='/cx/whatsapp')

WEBHOOK_PATH = '/priyo/cx/whatsapp/webhook'
MAX_HOOK_BODY = 1_000_000
_ID = re.compile(r'^[0-9]{3,40}$')
_PHONE = re.compile(r'^\+?[0-9]{7,15}$')

# Messaging-limit tiers Meta reports on the phone number, in plain words.
LIMIT_TIERS = {
    'TIER_50': 'Up to 50 new customers a day',
    'TIER_250': 'Up to 250 new customers a day',
    'TIER_1K': 'Up to 1,000 new customers a day',
    'TIER_10K': 'Up to 10,000 new customers a day',
    'TIER_100K': 'Up to 100,000 new customers a day',
    'TIER_UNLIMITED': 'No daily limit on new customers',
}
QUALITY_WORDS = {
    'GREEN': 'Good — customers are happy with these messages',
    'YELLOW': 'At risk — some customers reported or blocked these messages',
    'RED': 'Poor — Meta may restrict this number; review message quality now',
    'UNKNOWN': 'Not rated yet',
}

# Meta error code -> (plain-language problem, fix action).
PLAIN_ERRORS = {
    190: ('Meta rejected the saved token — it has expired or been revoked.',
          'Reconnect WhatsApp so a fresh token is stored.'),
    10: ('Meta has not granted this app permission for that action yet.',
         'Check App Review advanced access for whatsapp_business_messaging and whatsapp_business_management.'),
    200: ('Meta has not granted this app permission for that action yet.',
          'Check App Review advanced access and business verification.'),
    368: ('Meta has temporarily blocked this number or account.',
          'Check the account quality page in Meta Business settings, then reconnect.'),
    80007: ('Meta rate limit reached for this number.', 'Wait a few minutes and try again.'),
    130429: ('Meta rate limit reached for this number.', 'Wait a few minutes and try again.'),
    131026: ('That WhatsApp number could not receive the message.',
             'Check the number is on WhatsApp and has not blocked this business.'),
    131047: ('Outside the 24-hour reply window.',
             'Send an approved template message instead of free-form text.'),
    131051: ('Meta does not support that message type.', 'Send text, media, or an approved template.'),
    132000: ('The template parameters do not match the approved template.',
             'Check the number of {{1}}, {{2}}… values the template needs.'),
    132001: ('That template does not exist for this account or language.',
             'Sync templates and pick an approved one.'),
    132005: ('A template value is too long.', 'Shorten the parameter values and try again.'),
    132012: ('A template value has the wrong format.', 'Check the parameter values and try again.'),
    132015: ('That template is paused by Meta.', 'Pick another approved template, or wait for Meta to unpause it.'),
    132016: ('That template was disabled by Meta.', 'Pick another approved template.'),
    133010: ('This number is not registered for the Cloud API yet.',
             'Reconnect WhatsApp so registration runs, or finish registration in Meta.'),
    133016: ('This number is already registered.', 'Nothing to do — registration was already complete.'),
    100: ('Meta rejected the request details.', 'Reconnect WhatsApp; if it repeats, check the Meta app setup.'),
}


class WhatsAppError(Exception):
    """A Meta/WhatsApp problem with a plain-language message and fix."""

    def __init__(self, message, fix='', code=None, field=None):
        super().__init__(message)
        self.message, self.fix, self.code, self.field = message, fix, code, field

    def detail(self):
        return {'message': self.message, 'fix': self.fix, 'code': self.code, 'field': self.field}


def plain_error(code, fallback=''):
    problem, fix = PLAIN_ERRORS.get(code, (fallback or 'Meta could not complete that request.',
                                           'Try again; if it repeats, reconnect WhatsApp.'))
    return problem, fix


# ------------------------------------------------------------------ platform adapter (E1 contract)

class ChannelPlatform(Protocol):
    """The slice of E1's common channel platform WhatsApp needs.

    Connection record: kind/status/identity/last_event/last_error/health.
    Token vault: encrypted at rest, masked in every response, rotate by
    writing a new value, revoke by removing it. Webhook gateway:
    signature verification, idempotent event storage, delivery log.
    """

    def get_account(self, db, account_id): ...
    def create_account(self, db, name, group_id): ...
    def vault_put(self, account, master_key, values): ...
    def vault_get(self, account, master_key): ...
    def vault_revoke(self, account, master_key, keys): ...
    def record_event(self, db, account, events): ...


class CoreChannelPlatform:
    """Default platform backed by the local-core tables (pre-E1)."""

    def get_account(self, db, account_id):
        account = db.get(CoreChannelAccount, account_id)
        if account is None or account.channel != 'whatsapp':
            raise HTTPException(404, 'WhatsApp connection not found.')
        return account

    def create_account(self, db, name, group_id):
        account = ch.new_account('whatsapp', name, group_id)
        db.add(account)
        db.flush()
        return account

    def vault_put(self, account, master_key, values):
        return ch.write_secrets(account, master_key, values)

    def vault_get(self, account, master_key):
        return ch.read_secrets(account, master_key) if account.secret else {}

    def vault_revoke(self, account, master_key, keys):
        current = self.vault_get(account, master_key)
        for key in keys:
            current.pop(key, None)
        account.secret = encrypt(master_key, json.dumps(current), ch.SECRET_PURPOSE) if current else None
        return current

    def record_event(self, db, account, events):
        return ch.store_events(db, account, events)  # idempotent on provider id


platform: ChannelPlatform = CoreChannelPlatform()


# ------------------------------------------------------------------ Meta app config (environment)

def meta_config(config):
    """Meta app credentials from the environment; secrets never returned."""
    app_id = (getattr(config, 'meta_app_id', '') or '').strip()
    secret = getattr(config, 'meta_app_secret', None)
    app_secret = secret.get_secret_value() if secret else ''
    config_id = (getattr(config, 'meta_embedded_signup_config_id', '') or '').strip()
    verify = getattr(config, 'meta_webhook_verify_token', None)
    verify_token = (verify.get_secret_value() if hasattr(verify, 'get_secret_value') else verify or '').strip()
    missing = []
    if not app_id:
        missing.append('BRIDGE_META_APP_ID')
    if not app_secret:
        missing.append('BRIDGE_META_APP_SECRET')
    if not config_id:
        missing.append('BRIDGE_META_EMBEDDED_SIGNUP_CONFIG_ID')
    return {'app_id': app_id, 'app_secret': app_secret, 'config_id': config_id,
            'verify_token': verify_token, 'missing': missing, 'configured': not missing}


def _require_meta(config):
    meta = meta_config(config)
    if not meta['configured']:
        raise HTTPException(503, {'message': 'WhatsApp sign-up is not set up on this server yet. '
                                            'An administrator must add the Meta app details to the server settings.',
                                  'fix': 'Set ' + ', '.join(meta['missing']) + ' (see .env.example), then restart.',
                                  'code': 'meta_app_not_configured', 'field': None})
    return meta


# ------------------------------------------------------------------ Graph calls

def _graph_call(db, method, path, *, token=None, params=None, json_body=None, data=None):
    """One Graph request. Returns parsed JSON; raises WhatsAppError plainly."""
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    try:
        response = ch._request(method, f'{ch._graph(db)}{path}',
                               timeout=tunables.get(db, 'delivery_timeout_seconds'),
                               headers=headers, params=params, json=json_body, data=data)
    except (ch._NotSent, ch._Unknown):
        raise WhatsAppError('Meta could not be reached from the server.',
                            'Check the server internet connection and try again.') from None
    body = ch._json(response)
    if not 200 <= response.status_code < 300:
        code, _sub = ch._meta_error(response)
        message = str((body.get('error') or {}).get('message', ''))[:200]
        problem, fix = plain_error(code, message)
        raise WhatsAppError(problem, fix, code=code)
    return body


def exchange_code(db, meta, code):
    """Embedded Signup code -> business token (server-side only).

    POST form body, never query params (gap-fix final): the app secret
    and the one-time code must not ride in a URL that proxies log.
    Meta's token endpoint accepts the form-encoded POST form."""
    body = _graph_call(db, 'POST', '/oauth/access_token',
                       data={'client_id': meta['app_id'], 'client_secret': meta['app_secret'], 'code': code})
    token = body.get('access_token')
    if not token:
        raise WhatsAppError('Meta did not return a token for that sign-up.',
                            'Run Connect WhatsApp again; the sign-up code can only be used once.')
    return token


def discover_wabas(db, meta, token):
    """WABA ids the business token was granted, via debug_token granular scopes."""
    # The authorising app token rides the Authorization header. The
    # inspected token stays as ``input_token``: Meta defines it only
    # as a query parameter on GET /debug_token (no header/body form is
    # documented), so this is the one documented exception — and the
    # httpx request logger is silenced in channels.py so the URL is
    # never written to our logs (gap-fix final).
    body = _graph_call(db, 'GET', '/debug_token', token=f"{meta['app_id']}|{meta['app_secret']}",
                       params={'input_token': token})
    granted = []
    for scope in ((body.get('data') or {}).get('granular_scopes') or []):
        if isinstance(scope, dict) and scope.get('scope') in ('whatsapp_business_management', 'whatsapp_business_messaging'):
            for target in scope.get('target_ids') or []:
                if _ID.match(str(target)) and str(target) not in granted:
                    granted.append(str(target))
    return granted


def discover_waba(db, meta, token):
    granted = discover_wabas(db, meta, token)
    return granted[0] if granted else None


def phone_number_ids(db, token, waba_id):
    body = _graph_call(db, 'GET', f'/{waba_id}/phone_numbers', token=token,
                       params={'fields': 'id,display_phone_number,verified_name', 'limit': 100})
    return [str(n['id']) for n in body.get('data') or [] if isinstance(n, dict) and n.get('id')]


def discover_phone(db, token, waba_id):
    numbers = phone_number_ids(db, token, waba_id)
    return numbers[0] if numbers else None


def fetch_identity(db, token, phone_number_id):
    body = _graph_call(db, 'GET', f'/{phone_number_id}', token=token,
                       params={'fields': 'display_phone_number,verified_name,quality_rating,'
                                         'messaging_limit_tier,code_verification_status'})
    return {key: body.get(key) for key in
            ('display_phone_number', 'verified_name', 'quality_rating', 'messaging_limit_tier',
             'code_verification_status') if body.get(key)}


def sync_templates(db, account, master_key):
    """Pull template approval status from Meta into the connection record."""
    creds = platform.vault_get(account, master_key)
    waba_id = account.settings.get('business_account_id')
    if not creds.get('access_token') or not waba_id:
        raise WhatsAppError('This connection has no token or WhatsApp Business Account yet.',
                            'Reconnect WhatsApp first.')
    body = _graph_call(db, 'GET', f'/{waba_id}/message_templates', token=creds['access_token'],
                       params={'fields': 'name,status,category,language', 'limit': 200})
    templates = [{'name': t.get('name'), 'status': t.get('status'), 'category': t.get('category'),
                  'language': t.get('language')} for t in body.get('data') or [] if t.get('name')]
    settings = dict(account.settings)
    settings['templates'] = templates
    settings['templates_synced_at'] = ch._iso(utcnow())
    account.settings = settings
    return templates


def send_template_direct(db, account, master_key, to, template_name, language='en_US', parameters=()):
    """One template send straight to Meta (test sends). Returns provider id."""
    creds = platform.vault_get(account, master_key)
    body = _template_body(to, template_name, language, parameters)
    result = _graph_call(db, 'POST', f"/{account.settings['phone_number_id']}/messages",
                         token=creds.get('access_token'), json_body=body)
    messages = result.get('messages') or [{}]
    provider_id = messages[0].get('id') if isinstance(messages[0], dict) else None
    if not provider_id:
        raise WhatsAppError('Meta accepted the request but returned no message id, so delivery is uncertain.',
                            'Check the receiving phone before sending again.')
    return provider_id


def _template_body(to, template_name, language, parameters):
    template = {'name': template_name, 'language': {'code': language or 'en_US'}}
    if parameters:
        template['components'] = [{'type': 'body',
                                   'parameters': [{'type': 'text', 'text': str(p)} for p in parameters]}]
    return {'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': to,
            'type': 'template', 'template': template}


# ------------------------------------------------------------------ connection record / card

def _tests(account):
    settings = account.settings or {}
    tests = dict(settings.get('wa_tests') or {})
    inbound = bool(tests.get('inbound'))
    if ('wa_tests' not in settings and not inbound and account.last_inbound_at
            and settings.get('connected_at')):
        inbound = ch._iso(account.last_inbound_at) >= settings['connected_at']
    return {'inbound': inbound, 'outbound': bool(tests.get('outbound'))}


def connection_card(account, master_key, public_origin=''):
    settings = account.settings or {}
    try:
        have = platform.vault_get(account, master_key)
        unreadable = False
    except ch.ChannelError:
        have, unreadable = {}, True
    tests = _tests(account)
    status = settings.get('wa_status') or ('live' if account.active else 'not_live')
    if status == 'live' and not account.active:
        status = 'not_live'
    tier = settings.get('messaging_limit_tier')
    quality = settings.get('quality_rating')
    if status == 'disconnected':
        health, health_reason = 'down', 'Disconnected. Messages do not flow.'
    elif status == 'error' or unreadable:
        health, health_reason = 'down', settings.get('wa_last_error') or 'Saved token cannot be read. Reconnect WhatsApp.'
    elif status == 'live' and quality == 'RED':
        health, health_reason = 'degraded', QUALITY_WORDS['RED']
    elif status == 'live':
        health, health_reason = 'ok', 'Live. Inbound and outbound tests passed.'
    else:
        health = 'unknown'
        health_reason = 'Connected but not live yet: ' + (
            'send a test message to this number, ' if not tests['inbound'] else '') + (
            'send the outbound test, ' if not tests['outbound'] else '') + 'then switch it on.'
    return {
        'id': account.id, 'kind': 'whatsapp', 'name': account.name, 'group_id': account.group_id,
        'connection_kind': settings.get('connection_kind') or 'manual_advanced',
        'status': status, 'active': account.active, 'health': health, 'health_reason': health_reason,
        'identity': {
            'display_phone_number': settings.get('display_phone_number'),
            'verified_name': settings.get('verified_name'),
            'phone_number_id': settings.get('phone_number_id'),
            'waba_id': settings.get('business_account_id'),
            'coexistence': bool(settings.get('coexistence')),
        },
        'coexistence_note': ('This number also stays in the WhatsApp Business app (coexistence). '
                             'Messages sent from the app appear here too.') if settings.get('coexistence') else None,
        'quality_rating': quality, 'quality_words': QUALITY_WORDS.get(quality),
        'messaging_limit_tier': tier, 'messaging_limit_words': LIMIT_TIERS.get(tier),
        'last_event_at': ch._iso(account.last_inbound_at),
        'last_error': settings.get('wa_last_error') or account.last_error or '',
        'tests': tests, 'can_activate': tests['inbound'] and tests['outbound'] and status != 'disconnected',
        'templates': settings.get('templates') or [],
        'templates_synced_at': settings.get('templates_synced_at'),
        'secrets_set': {'access_token': bool(have.get('access_token'))},
        'secrets_unreadable': unreadable,
        'webhook_url': public_origin.rstrip('/') + WEBHOOK_PATH if public_origin else WEBHOOK_PATH,
        'connected_at': settings.get('connected_at'),
        'audit': list(settings.get('audit') or [])[-20:],
    }


def _save_settings(account, **updates):
    settings = dict(account.settings or {})
    settings.update(updates)
    account.settings = settings
    account.updated_at = utcnow()
    return settings


def _actor(request, db):
    from .auth import _signed_in
    try:
        user, _ = _signed_in(request, db)
        return user.id
    except Exception:
        return None


def _audit(db, account, action, actor_id=None, detail=None):
    """Audit like the channel platform: a platform audit-log row plus a
    capped list on the connection card. Never carries a secret."""
    detail = {k: v for k, v in (detail or {}).items()
              if k not in ('access_token', 'app_secret', 'register_pin', 'token')}
    _platform_audit.audit(db, f'whatsapp:{account.id}', action, actor_id,
                          {'kind': 'whatsapp', **detail})
    settings = dict(account.settings or {})
    entries = list(settings.get('audit') or [])
    entries.append({'action': action, 'actor_id': actor_id, 'detail': detail,
                    'at': ch._iso(utcnow())})
    settings['audit'] = entries[-50:]
    account.settings = settings


def _mark_test(account, which):
    tests = dict((account.settings or {}).get('wa_tests') or {})
    tests[which] = True
    _save_settings(account, wa_tests=tests)


# ------------------------------------------------------------------ request bodies

class EmbeddedSignupIn(BaseModel):
    model_config = {'extra': 'forbid'}
    code: str = Field(min_length=4, max_length=2000)
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(default='', max_length=120)
    # Session info reported by Meta's popup — never typed by the admin.
    waba_id: str | None = Field(default=None, max_length=40)
    phone_number_id: str | None = Field(default=None, max_length=40)
    coexistence: bool = False
    account_id: int | None = Field(default=None, gt=0, strict=True)  # reconnect an existing card


class AdvancedIn(BaseModel):
    model_config = {'extra': 'forbid'}
    name: str = Field(default='', max_length=120)
    group_id: int = Field(default=1, gt=0, strict=True)
    phone_number_id: str = Field(max_length=40)
    business_account_id: str = Field(max_length=40)
    access_token: str = Field(max_length=1000)
    app_secret: str = Field(default='', max_length=1000)


class TestOutboundIn(BaseModel):
    model_config = {'extra': 'forbid'}
    to: str = Field(max_length=20)
    template_name: str = Field(default='hello_world', max_length=512)
    language: str = Field(default='en_US', max_length=20)


class SendTemplateIn(BaseModel):
    model_config = {'extra': 'forbid'}
    ticket_id: int = Field(gt=0, strict=True)
    template_name: str = Field(min_length=1, max_length=512)
    language: str = Field(default='en_US', max_length=20)
    parameters: list[str] = Field(default_factory=list, max_length=20)


class SendMediaIn(BaseModel):
    model_config = {'extra': 'forbid'}
    ticket_id: int = Field(gt=0, strict=True)
    media_type: str = Field(pattern='^(image|audio|video|document|sticker)$')
    link: str = Field(pattern=r'^https://[^\s]+$', max_length=2000)
    caption: str = Field(default='', max_length=1024)


# ------------------------------------------------------------------ admin endpoints

@router.get('/config')
def whatsapp_config(request: Request):
    config = _admin(request)
    meta = meta_config(config)
    with request.app.state.sessions() as db:
        version = tunables.get(db, 'meta_graph_version')
    return {'configured': meta['configured'], 'missing': meta['missing'],
            'app_id': meta['app_id'] or None, 'config_id': meta['config_id'] or None,
            'graph_version': version,
            'webhook_url': config.public_origin.rstrip('/') + WEBHOOK_PATH,
            'coexistence_supported': True,
            'secret_key_configured': bool(_key(config))}


@router.get('/connections')
def list_connections(request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(CoreChannelAccount).where(CoreChannelAccount.channel == 'whatsapp')
                               .order_by(CoreChannelAccount.id)))
        return {'items': [connection_card(row, _key(config), config.public_origin) for row in rows]}


@router.post('/embedded-signup', status_code=201, dependencies=[Depends(mutation)])
def embedded_signup(body: EmbeddedSignupIn, request: Request):
    """Finish Embedded Signup: code exchange, register, subscribe. Zero typed IDs/tokens."""
    config = _admin(request)
    meta = _require_meta(config)
    master = _key(config)
    if not master:
        raise HTTPException(503, 'Secret storage is not switched on (BRIDGE_CORE_SECRET_KEY), so the WhatsApp token cannot be stored.')
    steps = []
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        try:
            token = exchange_code(db, meta, body.code)
            steps.append({'step': 'Exchange sign-up code for the business token', 'ok': True, 'detail': ''})
            if body.account_id and (body.waba_id or body.phone_number_id):
                # Reconnect binding first: a different number/account is
                # refused plainly, before any token is stored.
                current = platform.get_account(db, body.account_id).settings or {}
                if ((current.get('phone_number_id') and body.phone_number_id and
                     str(current['phone_number_id']) != body.phone_number_id) or
                        (current.get('business_account_id') and body.waba_id and
                         str(current['business_account_id']) != body.waba_id)):
                    raise WhatsAppError(
                        'That sign-up picked a different WhatsApp number or account '
                        'than this connection.',
                        'Reconnect with the same WhatsApp Business Account and number, '
                        'or connect the other number as a new connection.')
            # Session-info IDs come from the browser, so never trust them
            # alone: the token's granted scopes must cover the WABA, and
            # the number must really belong to that WABA.
            granted = discover_wabas(db, meta, token)
            waba_id = body.waba_id if body.waba_id and _ID.match(body.waba_id) else (
                granted[0] if granted else None)
            if not waba_id:
                raise WhatsAppError('Meta did not report which WhatsApp Business Account was connected.',
                                    'Run Connect WhatsApp again and finish every step in the popup.')
            if granted and waba_id not in granted:
                raise WhatsAppError(
                    'That WhatsApp Business Account is not one Meta granted this sign-up.',
                    'Run Connect WhatsApp again and pick the same account and number as before.')
            numbers = phone_number_ids(db, token, waba_id)
            phone_number_id = (body.phone_number_id if body.phone_number_id and _ID.match(body.phone_number_id)
                               else (numbers[0] if numbers else None))
            if not phone_number_id:
                raise WhatsAppError('Meta did not report a phone number for that account.',
                                    'Add a number in the sign-up popup, then connect again.')
            if phone_number_id not in numbers:
                raise WhatsAppError(
                    'That phone number does not belong to the WhatsApp Business Account Meta granted.',
                    'Run Connect WhatsApp again and pick the same account and number as before.')
            steps.append({'step': 'Identify the connected number', 'ok': True, 'detail': ''})

            reconnect = bool(body.account_id)
            if body.account_id:
                account = platform.get_account(db, body.account_id)
            else:
                account = db.scalar(select(CoreChannelAccount).where(
                    CoreChannelAccount.channel == 'whatsapp',
                    CoreChannelAccount.settings['phone_number_id'].as_string() == phone_number_id))
                reconnect = account is not None
                if account is None:
                    account = platform.create_account(
                        db, body.name.strip() or 'WhatsApp', body.group_id)
            # Reconnect binds to the SAME WABA/number. A different number is
            # refused plainly before anything is stored or registered; it
            # is never silently switched. Connect it as a new connection.
            existing = account.settings or {}
            if reconnect and ((existing.get('phone_number_id') and
                               str(existing['phone_number_id']) != phone_number_id) or
                              (existing.get('business_account_id') and
                               str(existing['business_account_id']) != waba_id)):
                raise WhatsAppError(
                    'That sign-up picked a different WhatsApp number or account than this connection.',
                    'Reconnect with the same WhatsApp Business Account and number, '
                    'or connect the other number as a new connection.')
            account.group_id = body.group_id
            if body.name.strip():
                account.name = body.name.strip()

            # Vault first: the token is encrypted and never returned.
            vault = {'access_token': token, 'app_secret': meta['app_secret']}
            pin = None
            if not body.coexistence:
                existing = platform.vault_get(account, master) if account.secret else {}
                pin = existing.get('register_pin') or ''.join(secrets.choice('0123456789') for _ in range(6))
                vault['register_pin'] = pin
            platform.vault_put(account, master, vault)
            steps.append({'step': 'Store the token in the encrypted vault', 'ok': True, 'detail': ''})

            if body.coexistence:
                steps.append({'step': 'Register the number', 'ok': True,
                              'detail': 'Skipped: coexistence numbers stay registered in the WhatsApp Business app.'})
            else:
                try:
                    _graph_call(db, 'POST', f'/{phone_number_id}/register', token=token,
                                json_body={'messaging_product': 'whatsapp', 'pin': pin})
                    steps.append({'step': 'Register the number for the Cloud API', 'ok': True, 'detail': ''})
                except WhatsAppError as error:
                    if error.code == 133016:  # already registered is success
                        steps.append({'step': 'Register the number for the Cloud API', 'ok': True,
                                      'detail': 'Already registered.'})
                    else:
                        raise

            subscribe_body = {}
            webhook_url = config.public_origin.rstrip('/') + WEBHOOK_PATH
            if webhook_url.startswith('https://') and meta['verify_token']:
                subscribe_body = {'override_callback_uri': webhook_url,
                                  'verify_token': meta['verify_token']}
            _graph_call(db, 'POST', f'/{waba_id}/subscribed_apps', token=token,
                        json_body=subscribe_body or None)
            steps.append({'step': 'Subscribe to WhatsApp webhooks', 'ok': True,
                          'detail': '' if subscribe_body else
                          'Subscribed. The callback address is the one set in the Meta app; '
                          'set BRIDGE_META_WEBHOOK_VERIFY_TOKEN and an https public origin to set it automatically.'})

            identity = {}
            try:
                identity = fetch_identity(db, token, phone_number_id)
            except WhatsAppError:
                pass  # identity is display data; the card refreshes it on Test
            _save_settings(account,
                           phone_number_id=phone_number_id, business_account_id=waba_id,
                           app_id=meta['app_id'], connection_kind='embedded_signup',
                           coexistence=body.coexistence, wa_status='not_live', wa_last_error='',
                           wa_tests={'inbound': False, 'outbound': False}, reply_window_hours=24,
                           connected_at=ch._iso(utcnow()), **identity)
            if not account.name or account.name == 'WhatsApp':
                account.name = identity.get('verified_name') or (
                    'WhatsApp ' + (identity.get('display_phone_number') or '')).strip()
            account.active = False  # not live until inbound + outbound tests pass
            account.last_error = ''
            _audit(db, account, 'reconnect' if reconnect else 'connect', _actor(request, db),
                   {'phone_number_id': phone_number_id, 'waba_id': waba_id,
                    'connection_kind': 'embedded_signup'})
            db.commit()
            card = connection_card(account, master, config.public_origin)
        except WhatsAppError as error:
            db.rollback()
            raise HTTPException(422, error.detail()) from None
        except ch.ChannelError as error:
            db.rollback()
            raise HTTPException(422, str(error)) from None
    return {'connection': card, 'steps': steps,
            'next': 'Not live yet. Send a WhatsApp message to this number (inbound test), '
                    'send the outbound test, then switch it on.'}


def _advanced_field_errors(body: AdvancedIn):
    errors = {}
    if not _ID.match(body.phone_number_id.strip()):
        errors['phone_number_id'] = 'Phone number ID is digits only (from Meta API setup, not the phone number).'
    if not _ID.match(body.business_account_id.strip()):
        errors['business_account_id'] = 'WhatsApp Business Account ID is digits only.'
    token = body.access_token.strip()
    if not token or any(c.isspace() for c in token):
        errors['access_token'] = 'Paste the token as one value without spaces.'
    if body.app_secret and any(c.isspace() for c in body.app_secret.strip()):
        errors['app_secret'] = 'Paste the app secret as one value without spaces.'
    return errors


def _advanced_probe(db, body: AdvancedIn, master):
    """Test-connection for the Advanced form; saves nothing."""
    account = ch.new_account('whatsapp', body.name.strip() or 'WhatsApp', body.group_id)
    account.settings = ch.clean_settings('whatsapp',
                                         {'phone_number_id': body.phone_number_id.strip(),
                                          'business_account_id': body.business_account_id.strip()},
                                         existing=account.settings, partial=True)
    secrets_in = {'access_token': body.access_token.strip()}
    if body.app_secret.strip():
        secrets_in['app_secret'] = body.app_secret.strip()
    ch.write_secrets(account, master, secrets_in)
    return account, ch.check(db, account, master)


@router.post('/advanced/test', dependencies=[Depends(mutation)])
def advanced_test(body: AdvancedIn, request: Request):
    config = _admin(request)
    errors = _advanced_field_errors(body)
    if errors:
        return {'ok': False, 'field_errors': errors, 'detail': 'Fix the highlighted fields.'}
    with request.app.state.sessions() as db:
        try:
            _account, result = _advanced_probe(db, body, _key(config))
        except ch.ChannelError as error:
            raise HTTPException(422, str(error)) from None
    return {'ok': result['ok'], 'field_errors': {}, 'detail': result['detail']}


@router.post('/advanced/connect', status_code=201, dependencies=[Depends(mutation)])
def advanced_connect(body: AdvancedIn, request: Request):
    """Advanced manual path (demoted): test first, then save masked. Still not live until tests pass."""
    config = _admin(request)
    master = _key(config)
    errors = _advanced_field_errors(body)
    if errors:
        raise HTTPException(422, {'message': 'Fix the highlighted fields.', 'field_errors': errors})
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        try:
            probe, result = _advanced_probe(db, body, master)
        except ch.ChannelError as error:
            raise HTTPException(422, str(error)) from None
        if not result['ok']:
            raise HTTPException(422, {'message': 'Test connection failed: ' + result['detail'],
                                      'fix': 'Check the IDs and token, then test again.',
                                      'field_errors': {}})
        # One card/entry per number: connecting the same number again
        # updates its existing card (tests reset, not live), never a
        # duplicate. The same number under a different WABA is refused.
        account = db.scalar(select(CoreChannelAccount).where(
            CoreChannelAccount.channel == 'whatsapp',
            CoreChannelAccount.settings['phone_number_id'].as_string()
            == body.phone_number_id.strip()))
        reconnect = account is not None
        if reconnect and (account.settings or {}).get('business_account_id') and \
                str(account.settings['business_account_id']) != body.business_account_id.strip():
            raise HTTPException(422, {'message': 'That number is already connected under a '
                                                 'different WhatsApp Business Account.',
                                      'fix': 'Use the same WhatsApp Business Account ID as the '
                                             'existing connection, or disconnect it first.'})
        if account is None:
            account = platform.create_account(db, body.name.strip() or 'WhatsApp (advanced)',
                                              body.group_id)
        elif body.name.strip():
            account.name = body.name.strip()
        account.group_id = body.group_id
        kept = {k: v for k, v in (account.settings or {}).items()
                if k in ('templates', 'templates_synced_at', 'audit')}
        account.settings = {**probe.settings, **kept}
        account.secret = probe.secret
        _save_settings(account, connection_kind='manual_advanced', coexistence=False,
                       wa_status='not_live', wa_last_error='',
                       wa_tests={'inbound': False, 'outbound': False}, reply_window_hours=24,
                       connected_at=ch._iso(utcnow()))
        account.active = False
        _audit(db, account, 'reconnect' if reconnect else 'connect', _actor(request, db),
               {'phone_number_id': body.phone_number_id.strip(),
                'waba_id': body.business_account_id.strip(),
                'connection_kind': 'manual_advanced'})
        db.commit()
        return {'connection': connection_card(account, master, config.public_origin),
                'next': 'Saved from Advanced settings. Not live yet: run the inbound and outbound tests, then switch it on.'}


@router.post('/{account_id}/test-connection', dependencies=[Depends(mutation)])
def test_connection(account_id: int, request: Request):
    """Connection card Test: token check + identity/quality/limit refresh + template sync."""
    config = _admin(request)
    master = _key(config)
    steps = []
    with request.app.state.sessions() as db:
        account = platform.get_account(db, account_id)
        try:
            result = ch.check(db, account, master)
        except ch.ChannelError:
            result = {'ok': False, 'code': 'secret_unreadable',
                      'detail': 'The saved token cannot be read. Reconnect WhatsApp.'}
        steps.append({'step': 'Token check', 'ok': result['ok'], 'detail': result['detail']})
        if result['ok']:
            creds = platform.vault_get(account, master)
            try:
                identity = fetch_identity(db, creds['access_token'], account.settings['phone_number_id'])
                _save_settings(account, **identity)
                steps.append({'step': 'Number identity, quality and messaging limit', 'ok': True,
                              'detail': ' '.join(str(identity.get(k, '')) for k in
                                                 ('display_phone_number', 'verified_name')).strip()})
            except WhatsAppError as error:
                steps.append({'step': 'Number identity, quality and messaging limit', 'ok': False,
                              'detail': error.message})
            try:
                templates = sync_templates(db, account, master)
                approved = sum(1 for t in templates if t['status'] == 'APPROVED')
                steps.append({'step': 'Sync message templates', 'ok': True,
                              'detail': f'{len(templates)} templates, {approved} approved.'})
            except WhatsAppError as error:
                steps.append({'step': 'Sync message templates', 'ok': False, 'detail': error.message})
        if not result['ok']:
            _save_settings(account, wa_last_error=result['detail'])
        account.last_check, account.last_check_at = result, utcnow()
        _audit(db, account, 'test', _actor(request, db),
               {'direction': 'connection', 'ok': bool(result['ok'])})
        db.commit()
        card = connection_card(account, master, config.public_origin)
    return {'ok': all(s['ok'] for s in steps), 'steps': steps, 'connection': card}


@router.post('/{account_id}/test-outbound', dependencies=[Depends(mutation)])
def test_outbound(account_id: int, body: TestOutboundIn, request: Request):
    """Outbound test: one approved template to a number the admin controls."""
    config = _admin(request)
    master = _key(config)
    to = body.to.strip().replace(' ', '').replace('-', '')
    if not _PHONE.match(to):
        raise HTTPException(422, {'message': 'Enter the test phone number with country code, for example +8801…',
                                  'field': 'to'})
    with request.app.state.sessions() as db:
        account = platform.get_account(db, account_id)
        if (account.settings or {}).get('wa_status') == 'disconnected':
            raise HTTPException(409, 'This connection is disconnected. Reconnect WhatsApp first.')
        try:
            provider_id = send_template_direct(db, account, master, to.lstrip('+'),
                                               body.template_name, body.language)
        except WhatsAppError as error:
            _save_settings(account, wa_last_error=error.message)
            _audit(db, account, 'test', _actor(request, db),
                   {'direction': 'outbound', 'ok': False, 'code': error.code})
            db.commit()
            raise HTTPException(422, error.detail()) from None
        _mark_test(account, 'outbound')
        _save_settings(account, wa_last_error='')
        _audit(db, account, 'test', _actor(request, db), {'direction': 'outbound', 'ok': True})
        db.commit()
        card = connection_card(account, master, config.public_origin)
    return {'ok': True, 'provider_message_id': provider_id, 'connection': card,
            'detail': 'Meta accepted the test template. Check the receiving phone.'}


@router.post('/{account_id}/sync-templates', dependencies=[Depends(mutation)])
def sync_templates_endpoint(account_id: int, request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        account = platform.get_account(db, account_id)
        try:
            templates = sync_templates(db, account, _key(config))
        except WhatsAppError as error:
            raise HTTPException(422, error.detail()) from None
        db.commit()
        return {'templates': templates,
                'connection': connection_card(account, _key(config), config.public_origin)}


@router.post('/{account_id}/activate', dependencies=[Depends(mutation)])
def activate(account_id: int, request: Request):
    """Go live only after inbound + outbound tests pass (platform gate)."""
    config = _admin(request)
    with request.app.state.sessions() as db:
        account = platform.get_account(db, account_id)
        tests = _tests(account)
        missing = [name for name, done in
                   (('inbound test (message this number from WhatsApp)', tests['inbound']),
                    ('outbound test (send the test template)', tests['outbound'])) if not done]
        if missing:
            raise HTTPException(422, {'message': 'Not live yet — still needed: ' + '; '.join(missing) + '.',
                                      'fix': 'Finish the tests on the connection card, then switch it on.'})
        gaps = ch.missing(account, _key(config))
        if gaps:
            raise HTTPException(422, 'Enter these before switching on: ' + ', '.join(gaps) + '.')
        account.active = True
        _save_settings(account, wa_status='live', wa_last_error='')
        _audit(db, account, 'activate', _actor(request, db), {})
        db.commit()
        return {'connection': connection_card(account, _key(config), config.public_origin)}


@router.post('/{account_id}/disconnect', dependencies=[Depends(mutation)])
def disconnect(account_id: int, request: Request):
    """Unsubscribe this number, drop the vault token, switch off. History stays."""
    config = _admin(request)
    master = _key(config)
    steps = []
    with request.app.state.sessions() as db:
        account = platform.get_account(db, account_id)
        creds = {}
        try:
            creds = platform.vault_get(account, master)
        except ch.ChannelError:
            pass
        token, waba_id = creds.get('access_token'), (account.settings or {}).get('business_account_id')
        if token and waba_id:
            try:
                _graph_call(db, 'DELETE', f'/{waba_id}/subscribed_apps', token=token)
                steps.append({'step': 'Unsubscribe from WhatsApp webhooks', 'ok': True, 'detail': ''})
            except WhatsAppError as error:
                steps.append({'step': 'Unsubscribe from WhatsApp webhooks', 'ok': False, 'detail': error.message})
            # Per-number only (gap-fix final, like the Messenger fix):
            # never DELETE /me/permissions — that revokes the whole
            # business user and breaks every other number/Page sharing
            # it. Unsubscribing this WABA + dropping the vault token
            # below is the disconnect; the token itself is left for
            # Meta/the admin to revoke if it is shared.
        platform.vault_revoke(account, master, ['access_token', 'app_secret', 'register_pin'])
        steps.append({'step': 'Remove the token from the vault', 'ok': True, 'detail': ''})
        account.active = False
        failed = [s for s in steps if not s['ok']]
        _save_settings(account, wa_status='disconnected',
                       wa_last_error=('Disconnected here, but Meta said: ' + failed[0]['detail'] +
                                      ' Reconnect to finish cleanly.') if failed else '',
                       wa_tests={'inbound': False, 'outbound': False})
        _audit(db, account, 'disconnect', _actor(request, db),
               {'provider_error': bool(failed)})
        db.commit()
        card = connection_card(account, master, config.public_origin)
    return {'ok': all(s['ok'] for s in steps), 'steps': steps, 'connection': card,
            'detail': 'Disconnected. No messages will flow until WhatsApp is connected again.'}


# ------------------------------------------------------------------ thread sends + window

def _ticket_account(db, ticket_id):
    ticket = db.get(CoreTicket, ticket_id)
    if ticket is None:
        raise HTTPException(404, 'Ticket not found.')
    account, contact = ch.conversation_of(db, ticket)
    if account is None or account.channel != 'whatsapp':
        raise HTTPException(422, 'This conversation is not a WhatsApp conversation.')
    return ticket, account, contact


def _queue_whatsapp_message(db, ticket, account, contact, body_text, payload, preferences, author_id=None):
    message = CoreMessage(ticket_id=ticket.id, kind='reply', channel='whatsapp message', author_id=author_id,
                          subject='', body=body_text, content_type='text/plain', body_text=body_text,
                          sender=account.name[:254], to=contact.display_name or contact.external_id,
                          cc='', bcc='', delivery='queued',
                          mail_message_id='whatsapp:queued:' + secrets.token_hex(16),
                          in_reply_to='',
                          preferences={'channel_account_id': account.id, 'channel_contact_id': contact.id,
                                       'whatsapp_delivery_status': 'queued', **preferences})
    db.add(message)
    db.flush()
    db.add(CoreOutbox(request_id=f'message:{message.id}', message_id=message.id, purpose='reply',
                      recipient=contact.external_id, payload={'account_id': account.id, **payload},
                      state='queued', channel='whatsapp'))
    return message


@router.post('/send-template', dependencies=[Depends(mutation)])
def send_template(body: SendTemplateIn, request: Request):
    """Template send from a thread — the only free-form alternative outside the 24h window."""
    with request.app.state.sessions() as db:
        user, _ticket = _agent_ticket(request, db, body.ticket_id, write=True)
        ticket, account, contact = _ticket_account(db, body.ticket_id)
        if not account.active:
            raise HTTPException(422, f'The WhatsApp connection "{account.name}" is not live. '
                                     'Finish its tests in Setup › Channels first.')
        templates = (account.settings or {}).get('templates') or []
        if not templates:
            raise HTTPException(422, {'message': 'Templates have not been synced yet, so this '
                                                 'template cannot be checked or sent.',
                                      'fix': 'Sync templates first: Setup › Channels › WhatsApp › '
                                             'Test connection, then pick an approved template.'})
        match = [t for t in templates if t['name'] == body.template_name
                 and (not body.language or t.get('language') == body.language)]
        if not match:
            raise HTTPException(422, {'message': f'Template "{body.template_name}" is not in the synced list.',
                                      'fix': 'Sync templates on the connection card and pick an approved one.'})
        if match[0].get('status') != 'APPROVED':
            raise HTTPException(422, {'message': f'Template "{body.template_name}" is {str(match[0].get("status")).lower()} by Meta, not approved.',
                                      'fix': 'Wait for Meta approval or pick an approved template.'})
        label = f"[Template: {body.template_name}]" + (
            ' ' + ' · '.join(body.parameters) if body.parameters else '')
        message = _queue_whatsapp_message(
            db, ticket, account, contact, label,
            {'whatsapp_template': {'name': body.template_name, 'language': body.language,
                                   'parameters': body.parameters}},
            {'template_name': body.template_name, 'template_language': body.language},
            author_id=user.id)
        db.commit()
        return {'ok': True, 'message_id': message.id, 'state': 'queued',
                'detail': 'Template queued. Delivery and read receipts will appear in the thread.'}


@router.post('/send-media', dependencies=[Depends(mutation)])
def send_media(body: SendMediaIn, request: Request):
    """Outbound media inside the 24h window; outside it, a template is required."""
    with request.app.state.sessions() as db:
        user, _ticket = _agent_ticket(request, db, body.ticket_id, write=True)
        ticket, account, contact = _ticket_account(db, body.ticket_id)
        if not account.active:
            raise HTTPException(422, f'The WhatsApp connection "{account.name}" is not live. '
                                     'Finish its tests in Setup › Channels first.')
        open_now, hours = ch.reply_window(db, account, contact)
        if not open_now:
            raise HTTPException(422, {'message': f'Outside the {hours}-hour reply window — media cannot be sent now.',
                                      'fix': 'Send an approved template instead, or wait for the customer to write again.'})
        label = body.caption.strip() or f'[{body.media_type}]'
        message = _queue_whatsapp_message(
            db, ticket, account, contact, label,
            {'whatsapp_media': {'type': body.media_type, 'link': body.link, 'caption': body.caption}},
            {'media_type': body.media_type}, author_id=user.id)
        db.commit()
        return {'ok': True, 'message_id': message.id, 'state': 'queued'}


@router.get('/conversations/{ticket_id}/window')
def conversation_window(ticket_id: int, request: Request):
    """24h customer-service window countdown data for the thread UI."""
    with request.app.state.sessions() as db:
        _agent_ticket(request, db, ticket_id)
        ticket = db.get(CoreTicket, ticket_id)
        if ticket is None:
            raise HTTPException(404, 'Ticket not found.')
        account, contact = ch.conversation_of(db, ticket)
        if account is None or account.channel != 'whatsapp':
            return {'channel': None, 'open': False, 'detail': 'Not a WhatsApp conversation.'}
        hours = int(account.settings.get('reply_window_hours') or 24)
        last = contact.last_inbound_at if contact else None
        if last is not None and last.tzinfo is None:
            from datetime import timezone
            last = last.replace(tzinfo=timezone.utc)
        closes = last + timedelta(hours=hours) if last else None
        remaining = int((closes - utcnow()).total_seconds()) if closes else 0
        templates = (account.settings or {}).get('templates') or []
        return {'channel': 'whatsapp', 'account_id': account.id, 'open': remaining > 0,
                'window_hours': hours, 'last_inbound_at': ch._iso(last),
                'closes_at': ch._iso(closes), 'seconds_remaining': max(remaining, 0),
                'approved_templates': [t for t in templates if t.get('status') == 'APPROVED'],
                'detail': ('Free-form replies are open.' if remaining > 0 else
                           'Outside the reply window — send an approved template.')}


# ------------------------------------------------------------------ shared webhook (gateway)

def _account_for_payload(db, payload):
    """Route a Meta webhook to its connection by phone_number_id / WABA id."""
    phone_ids, waba_ids = set(), set()
    # Shape-tolerant routing (sibling audit): malformed entries/changes
    # are skipped, never an AttributeError 500.
    entries = payload.get('entry') if isinstance(payload, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        if entry.get('id'):
            waba_ids.add(str(entry['id']))
        changes = entry.get('changes')
        for change in changes if isinstance(changes, list) else []:
            value = change.get('value') if isinstance(change, dict) else None
            metadata = value.get('metadata') if isinstance(value, dict) else None
            if isinstance(metadata, dict) and metadata.get('phone_number_id'):
                phone_ids.add(str(metadata['phone_number_id']))
    rows = list(db.scalars(select(CoreChannelAccount).where(CoreChannelAccount.channel == 'whatsapp')))
    for row in rows:
        if str((row.settings or {}).get('phone_number_id')) in phone_ids:
            return row
    for row in rows:
        if str((row.settings or {}).get('business_account_id')) in waba_ids:
            return row
    return None


@hooks.get('/webhook')
def verify_webhook(request: Request):
    config = request.app.state.config
    if config.core_backend != 'local':
        raise HTTPException(404, 'Not found')
    meta = meta_config(config)
    params = request.query_params
    if (params.get('hub.mode') != 'subscribe' or not meta['verify_token']
            or params.get('hub.verify_token') != meta['verify_token']):
        raise HTTPException(403, 'Forbidden')
    return PlainTextResponse(params.get('hub.challenge', '')[:200])


@hooks.post('/webhook')
async def receive_webhook(request: Request):
    """Meta -> Priyo: X-Hub-Signature-256 verified, idempotent, filed to tickets.

    A not-live connection still files the inbound test message (that is
    how the inbound test passes) but cannot send until activated. A
    disconnected connection stores nothing.
    """
    config = request.app.state.config
    if config.core_backend != 'local':
        raise HTTPException(404, 'Not found')
    meta = meta_config(config)
    raw = await request.body()
    if len(raw) > MAX_HOOK_BODY:
        raise HTTPException(413, 'Too large')
    signature = request.headers.get('x-hub-signature-256', '')
    import hashlib
    import hmac
    if not meta['app_secret'] or not signature.startswith('sha256=') or not hmac.compare_digest(
            hmac.new(meta['app_secret'].encode(), raw, hashlib.sha256).hexdigest(), signature[7:]):
        raise HTTPException(401, 'Bad signature')
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, 'Not JSON') from None
    if not isinstance(payload, dict):
        raise HTTPException(400, 'Bad webhook payload')
    with request.app.state.sessions() as db:
        account = _account_for_payload(db, payload)
        if account is None:
            return {'ok': True, 'stored': 0, 'detail': 'No WhatsApp connection for this number.'}
        if (account.settings or {}).get('wa_status') == 'disconnected':
            return {'ok': True, 'stored': 0, 'detail': 'Connection disconnected; nothing kept.'}
        events = ch.parse(account, payload)
        stored = platform.record_event(db, account, events)  # duplicate deliveries dedup here
        if stored and any(kind == 'message' for _key, kind, _data in events):
            _mark_test(account, 'inbound')
        account_id = account.id
        db.commit()
    if stored:
        try:
            ch.file_pending(request.app.state.sessions, _key(config), account_id=account_id)
        except Exception:  # the worker files what is left; dead-letter/replay is E1's gateway
            log.exception('whatsapp_inline_file_failed account=%s', account_id)
    return {'ok': True, 'stored': stored}
