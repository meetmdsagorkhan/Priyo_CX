"""Facebook Messenger + Instagram connect flow (Wave 2, E4): "Connect Facebook", never token pasting.

Primary path: Meta Login for Business -> Page picker -> server exchanges the code, vaults the
Page access token, subscribes the Page (and its linked Instagram account) to webhooks. A manual
Page-token form exists only as an Advanced fallback (``/manual``), masked in the UI.

This module is built against the Wave 2 common channel platform contract (connection record
kind/status/identity/last_event/last_error/health, token vault, webhook gateway with
X-Hub-Signature-256 + idempotency, Test/Reconnect/Disconnect, not-live until inbound+outbound
test passes). E1 builds that platform in parallel; until it lands, ``LocalChannelPlatform``
below is the adapter over what exists today (``CoreChannelAccount`` + encrypted secret blob in
``channels.py``, ``CoreChannelEvent`` dedup, ticket filing in ``channels.py``). Integration
points for E1 are marked ``# E1:`` — swap the adapter, keep the routes and payloads.

Meta app credentials come from the environment, never from the browser or the database:
``BRIDGE_META_APP_ID``, ``BRIDGE_META_APP_SECRET``, ``BRIDGE_META_LOGIN_CONFIG_ID`` (the Login
for Business configuration id; without it a scope-based dialog is used). Placeholders live in
``.env.example``. Nothing here is live until a real Meta app, App Review advanced access and a
Page admin complete the flow; tests use a fake Meta transport (``channels.http_transport``).
"""
import hashlib
import hmac
import html
import json
import logging
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Protocol
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import utcnow
from ..native import mutation
from . import channels as ch
from . import config as tunables
from .auth import _agent_ticket
from .mail_admin import _admin, _key
from .models import CoreChannelAccount, CoreChannelContact, CoreChannelEvent, CoreGroup, CoreMessage

log = logging.getLogger('priyo.core.messenger')

router = APIRouter(prefix='/cx/core/messenger')
hooks = APIRouter(prefix='/cx/messenger/hooks')

HOOK_PATH = '/priyo/cx/messenger/hooks/'
CALLBACK_PATH = '/priyo/cx/core/messenger/oauth/callback'
SCOPES = ['pages_show_list', 'pages_messaging', 'pages_manage_metadata', 'pages_read_engagement',
          'instagram_basic', 'instagram_manage_messages']
PAGE_FIELDS = ['messages', 'messaging_postbacks', 'message_deliveries', 'message_reads']
COMMENT_FIELDS = ['feed']  # Page post comments -> comment-to-DM / private replies
IG_FIELDS = ['messages', 'messaging_postbacks', 'message_deliveries', 'message_reads']
IG_COMMENT_FIELDS = ['comments']
WINDOW_HOURS = 24
HUMAN_AGENT_DAYS = 7
PRIVATE_REPLY_DAYS = 7
# Message tags Meta allows outside the 24h window. Only HUMAN_AGENT is used by default;
# the others are named so a tag is never invented or silently substituted.
ALLOWED_TAGS = {'HUMAN_AGENT', 'CONFIRMED_EVENT_UPDATE', 'POST_PURCHASE_UPDATE', 'ACCOUNT_UPDATE'}

MAX_HOOK_BODY = 1_000_000
_STATE_TTL = 600
_PENDING_TTL = 600
_pending = {}   # selection_id -> {pages (with tokens, server-side only), group_id, comments, reconnect_id, actor, expires}
_states = {}    # nonce -> expiry; one-time OAuth state


class MessengerError(Exception):
    """Plain-language problem plus the fix action shown to the administrator."""

    def __init__(self, message, fix='', code='messenger_error', status=422, field_errors=None):
        super().__init__(message)
        self.message, self.fix, self.code, self.status = message, fix, code, status
        self.field_errors = field_errors or {}

    def detail(self):
        out = {'message': self.message, 'fix': self.fix, 'code': self.code}
        if self.field_errors:
            out['field_errors'] = self.field_errors
        return out


def _http_error(error):
    return HTTPException(error.status, error.detail())


# ------------------------------------------------------------------ Meta app config (env)

class MetaApp:
    """The Priyo Meta app. Credentials from env/config only; placeholders in .env.example."""

    def __init__(self, app_id='', app_secret='', login_config_id=''):
        self.app_id, self.app_secret, self.login_config_id = app_id.strip(), app_secret.strip(), login_config_id.strip()

    @classmethod
    def from_env(cls, environ=None):
        env = os.environ if environ is None else environ
        return cls(env.get('BRIDGE_META_APP_ID', ''), env.get('BRIDGE_META_APP_SECRET', ''),
                   env.get('BRIDGE_META_LOGIN_CONFIG_ID', ''))

    @classmethod
    def from_config(cls, config):
        """Settings first (shared Priyo Meta app with WhatsApp, E3), env as fallback.
        The Login for Business configuration id is separate from Embedded Signup's."""
        env = cls.from_env()
        secret = getattr(config, 'meta_app_secret', None)
        return cls(getattr(config, 'meta_app_id', '') or env.app_id,
                   (secret.get_secret_value() if secret else '') or env.app_secret,
                   getattr(config, 'meta_login_config_id', '') or env.login_config_id)

    @property
    def configured(self):
        return bool(self.app_id.isdigit() and self.app_secret)

    def require(self):
        if not self.configured:
            raise MessengerError(
                'Facebook connect is not set up on this server yet.',
                'An administrator must create the Priyo Meta app and set BRIDGE_META_APP_ID and '
                'BRIDGE_META_APP_SECRET on the server. No Page can be connected until then.',
                code='meta_app_not_configured', status=503)
        return self

    @property
    def app_token(self):
        return f'{self.app_id}|{self.app_secret}'


# ------------------------------------------------------------------ platform adapter (E1 contract)

class ChannelPlatform(Protocol):
    """The slice of the common channel platform this module needs.

    E1: implement this over the platform connection record + token vault + webhook gateway
    (retry/backoff, dead-letter + replay, delivery log) and pass it in; the local adapter
    below keeps today's tables. Record shape: kind/status/identity/last_event/last_error/health.
    """

    def record(self, account): ...
    def vault_put(self, account, master_key, values): ...
    def vault_get(self, account, master_key): ...
    def vault_revoke(self, account): ...
    def audit(self, account, action, actor, detail=''): ...
    def verify_signature(self, account, master_key, raw, signature): ...
    def store_events(self, db, account, events): ...


def _connection(account):
    return dict((account.settings or {}).get('connection') or {})


def _set_connection(account, **patch):
    settings = dict(account.settings or {})
    record = {**_connection(account), **patch}
    settings['connection'] = record
    account.settings = settings
    return record


class LocalChannelPlatform:
    """Adapter over CoreChannelAccount until E1's platform exists. Secrets stay in the
    existing encrypted blob (channels.write_secrets/read_secrets); never returned by any route."""

    def record(self, account):
        conn = _connection(account)
        identity = conn.get('identity') or {}
        if not identity:
            identity = {'page_id': (account.settings or {}).get('page_id', ''),
                        'page_name': account.name,
                        'instagram_account_id': (account.settings or {}).get('instagram_account_id', ''),
                        'instagram_username': ''}
        status = conn.get('status') or ('connected' if account.active else 'disconnected')
        return {'id': account.id, 'kind': account.channel, 'status': status, 'identity': identity,
                'connected_via': conn.get('connected_via', 'manual' if account.id else ''),
                'connected_at': conn.get('connected_at'), 'connected_by': conn.get('connected_by', ''),
                'last_event_at': conn.get('last_event_at') or ch._iso(account.last_inbound_at),
                'last_error': conn.get('last_error') or account.last_error or '',
                'health': conn.get('health') or ('ok' if account.active else 'unknown'),
                'token_expires_at': conn.get('token_expires_at'),
                'scopes': conn.get('scopes') or [],
                'comments_enabled': bool(conn.get('comments_enabled')),
                'test': conn.get('test') or {'inbound_at': None, 'outbound_at': None},
                'live': status == 'live',
                'subscription': {k: v for k, v in
                                 ((account.settings or {}).get('subscription') or {}).items()
                                 if k != 'verify_token'},
                'active': account.active, 'group_id': account.group_id, 'name': account.name}

    def vault_put(self, account, master_key, values):
        return ch.write_secrets(account, master_key, values)

    def vault_get(self, account, master_key):
        return ch.read_secrets(account, master_key)

    def vault_revoke(self, account):
        account.secret = None

    def audit(self, account, action, actor, detail=''):
        # E1: platform audit log. Locally: capped list on the connection record (admin-only reads).
        settings = dict(account.settings or {})
        entries = list(settings.get('audit') or [])
        entries.append({'action': action, 'actor': actor or '', 'detail': str(detail)[:200],
                        'at': ch._iso(utcnow())})
        settings['audit'] = entries[-50:]
        account.settings = settings

    def verify_signature(self, account, master_key, raw, signature):
        return ch.verify_meta(account, master_key, raw, signature)

    def store_events(self, db, account, events):
        return ch.store_events(db, account, events)


platform = LocalChannelPlatform()


def _refresh_status(account):
    """Honest state: live only after inbound AND outbound tests pass, and
    ``active`` (the outbox switch) is on only then — never before. A
    connected-but-not-live Page still receives its inbound test and can
    send its outbound test; agent replies cannot queue until live."""
    conn = _connection(account)
    if conn.get('status') == 'disconnected':
        account.active = False
        return _set_connection(account, status='disconnected', health='unknown')
    test = conn.get('test') or {}
    live = bool(test.get('inbound_at') and test.get('outbound_at'))
    account.active = live
    return _set_connection(account, status='live' if live else 'connected_not_live')


def _is_live(account):
    conn = _connection(account)
    if conn.get('status'):
        return conn.get('status') == 'live' and bool(account.active)
    return bool(account.active)  # legacy connection with no panel record


# ------------------------------------------------------------------ Graph calls (fake transport in tests)

def _graph(db):
    return ch._graph(db)


def _call(db, method, path, *, token=None, params=None, data=None, json_body=None):
    """One Graph call. Returns parsed dict; raises MessengerError in plain language."""
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    try:
        response = ch._request(method, f'{_graph(db)}/{path.lstrip("/")}',
                               timeout=tunables.get(db, 'delivery_timeout_seconds'),
                               headers=headers, params=params, data=data, json=json_body)
    except ch._NotSent:
        raise MessengerError('Meta could not be reached from the server.',
                             'Check the server internet connection, then try again.',
                             code='meta_unreachable', status=502) from None
    except ch._Unknown:
        raise MessengerError('Meta did not answer. The change may or may not have happened.',
                             'Wait a moment, check the connection card, then try again.',
                             code='meta_no_answer', status=502) from None
    body = ch._json(response)
    if response.status_code >= 400 or 'error' in body:
        raise _meta_error(body, response.status_code)
    return body


def _meta_error(body, status):
    error = (body or {}).get('error') or {}
    code, subcode = error.get('code'), error.get('error_subcode')
    if code == 190 or subcode in (463, 467):
        return MessengerError('The Facebook access has expired or was removed.',
                              'Use Reconnect and sign in with a Page admin account again.',
                              code='token_expired', status=401)
    if code in (10, 200, 294) or subcode == 2018028:
        return MessengerError('Meta refused this because the app does not have permission yet.',
                              'A Page admin must grant access, and the Priyo Meta app needs App Review '
                              'advanced access for Messenger/Instagram messaging.',
                              code='permission_denied', status=403)
    if code in (4, 17, 32, 613) or status == 429:
        return MessengerError('Meta is rate-limiting requests right now.',
                              'Wait a few minutes, then try again.', code='rate_limited', status=429)
    if code == 100:
        return MessengerError('Meta rejected the request as invalid.',
                              'Check the Page is still available and reconnect if it was renamed or merged.',
                              code='invalid_request', status=422)
    return MessengerError(f'Meta answered with an error ({status}).',
                          'Try again. If it keeps failing, reconnect the Page.',
                          code=f'meta_{status}_{code or ""}'.rstrip('_'), status=502)


# ------------------------------------------------------------------ OAuth: Connect Facebook -> Page picker

def authorize_url(app, public_origin, state, version='v21.0'):
    params = {'client_id': app.app_id, 'redirect_uri': public_origin.rstrip('/') + CALLBACK_PATH,
              'state': state, 'response_type': 'code'}
    if app.login_config_id:
        params['config_id'] = app.login_config_id  # Login for Business: permissions live in the config
    else:
        params['scope'] = ','.join(SCOPES)
    return f'https://www.facebook.com/{version}/dialog/oauth?' + urlencode(params)


def _make_state(master_key, payload):
    nonce = secrets.token_urlsafe(24)
    _states[nonce] = time.time() + _STATE_TTL
    body = {**payload, 'nonce': nonce, 'exp': int(time.time()) + _STATE_TTL}
    raw = json.dumps(body, separators=(',', ':')).encode()
    import base64
    encoded = base64.urlsafe_b64encode(raw).decode().rstrip('=')
    signature = hmac.new(master_key.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f'{encoded}.{signature}'


def _read_state(master_key, state):
    import base64
    try:
        encoded, signature = state.rsplit('.', 1)
        expected = hmac.new(master_key.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ValueError
        body = json.loads(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
    except Exception:
        raise MessengerError('This Facebook sign-in link is not valid.',
                             'Start again with Connect Facebook.', code='bad_state', status=400) from None
    nonce = body.get('nonce', '')
    if _states.pop(nonce, 0) < time.time() or body.get('exp', 0) < time.time():
        raise MessengerError('This Facebook sign-in took too long or was already used.',
                             'Start again with Connect Facebook.', code='state_expired', status=400)
    return body


def exchange_code(db, app, public_origin, code):
    """Code -> short-lived user token -> long-lived user token. Tokens stay server-side."""
    # POST form bodies, never query params (gap-fix final): the app
    # secret, the one-time code and the short-lived token must not
    # ride in a URL that proxies log. Meta's token endpoint accepts
    # the form-encoded POST form.
    short = _call(db, 'POST', 'oauth/access_token', data={
        'client_id': app.app_id, 'client_secret': app.app_secret,
        'redirect_uri': public_origin.rstrip('/') + CALLBACK_PATH, 'code': code})
    if not short.get('access_token'):
        raise MessengerError('Facebook did not return access. Nothing was connected.',
                             'Try Connect Facebook again and approve every permission.',
                             code='no_token', status=502)
    long = _call(db, 'POST', 'oauth/access_token', data={
        'client_id': app.app_id, 'client_secret': app.app_secret,
        'grant_type': 'fb_exchange_token', 'fb_exchange_token': short['access_token']})
    return long.get('access_token') or short['access_token']


def list_pages(db, user_token):
    """Pages the admin manages, each with its linked Instagram account (same flow). No tokens out."""
    data = _call(db, 'GET', 'me/accounts', token=user_token, params={
        'fields': 'id,name,access_token,tasks,instagram_business_account{id,username,name}', 'limit': 100})
    pages = []
    for page in data.get('data') or []:
        if not page.get('id') or not page.get('access_token'):
            continue
        ig = page.get('instagram_business_account') or {}
        pages.append({'page_id': str(page['id']), 'page_name': page.get('name') or 'Facebook Page',
                      'page_token': page['access_token'], 'tasks': page.get('tasks') or [],
                      'instagram': ({'id': str(ig['id']), 'username': ig.get('username') or '',
                                     'name': ig.get('name') or ''} if ig.get('id') else None)})
    return pages


def public_pages(pages):
    return [{'page_id': p['page_id'], 'page_name': p['page_name'], 'tasks': p['tasks'],
             'instagram': p['instagram']} for p in pages]


# ------------------------------------------------------------------ connect / subscribe / health / disconnect

def _find_account(db, channel, key, value):
    for account in db.scalars(select(CoreChannelAccount).where(CoreChannelAccount.channel == channel)):
        if str((account.settings or {}).get(key, '')) == str(value):
            return account
    return None


def _hook_url(public_origin, account):
    return public_origin.rstrip('/') + HOOK_PATH + account.webhook_key


SHARED_HOOK_KEY = 'shared'


def _shared_hook_url(public_origin):
    """The ONE app-level callback Meta keeps per object (page/instagram).

    Every Page shares this address; deliveries are routed by Page /
    Instagram id. A per-Page callback URL here would let connecting
    Page B silently overwrite Page A's webhook."""
    return public_origin.rstrip('/') + HOOK_PATH + SHARED_HOOK_KEY


def _shared_verify_token(app):
    return hmac.new(app.app_secret.encode(), b'priyo-messenger-webhook',
                    hashlib.sha256).hexdigest()[:48]


def subscribe(db, app, account, page_token, public_origin, *, comments):
    """Subscribe the app + Page automatically. Returns step dicts; raises on hard failure.

    App-level subscriptions (one callback per object at Meta) always use
    the shared callback with the union of fields every connected Page
    needs, so connecting another Page never overwrites this one. The
    per-Page subscription is ``{page_id}/subscribed_apps`` plus the
    recorded state on this connection."""
    fields = list(PAGE_FIELDS)
    others = [row for row in db.scalars(select(CoreChannelAccount).where(
        CoreChannelAccount.channel == 'messenger')) if row.id != account.id]
    if comments or any(_connection(row).get('comments_enabled')
                       and _connection(row).get('status') != 'disconnected' for row in others):
        fields += COMMENT_FIELDS
    callback = _shared_hook_url(public_origin)
    verify_token = _shared_verify_token(app)
    steps = []
    _call(db, 'POST', f'{app.app_id}/subscriptions', token=app.app_token, data={
        'object': 'page', 'callback_url': callback,
        'verify_token': verify_token, 'fields': ','.join(fields), 'include_values': 'true'})
    steps.append({'step': 'Webhook address set with Meta', 'ok': True, 'detail': ''})
    page_fields = PAGE_FIELDS + (COMMENT_FIELDS if comments else [])
    _call(db, 'POST', f'{account.settings["page_id"]}/subscribed_apps', token=page_token,
          params={'subscribed_fields': ','.join(page_fields)})
    steps.append({'step': 'Page subscribed to messages' + (' and comments' if comments else ''), 'ok': True, 'detail': ''})
    ig_fields = []
    if account.channel == 'instagram' or _connection(account).get('identity', {}).get('instagram_account_id'):
        ig_fields = list(IG_FIELDS)
        if comments or any(_connection(row).get('comments_enabled')
                           and _connection(row).get('status') != 'disconnected' for row in others):
            ig_fields += IG_COMMENT_FIELDS
        _call(db, 'POST', f'{app.app_id}/subscriptions', token=app.app_token, data={
            'object': 'instagram', 'callback_url': callback,
            'verify_token': verify_token, 'fields': ','.join(ig_fields), 'include_values': 'true'})
        steps.append({'step': 'Instagram webhook address set with Meta', 'ok': True, 'detail': ''})
    settings = dict(account.settings or {})
    settings['subscription'] = {
        'callback_url': callback, 'verify_token': verify_token,
        'page_id': str(account.settings.get('page_id', '')),
        'page_fields': page_fields, 'instagram_fields': ig_fields,
        'comments_enabled': bool(comments), 'subscribed_at': ch._iso(utcnow()),
        'shared_app_callback': True}
    account.settings = settings
    return steps


def token_health(db, app, token):
    """debug_token: validity, expiry, scopes. Never returns the token."""
    # Authorising app token in the Authorization header; the inspected
    # token stays as ``input_token`` — Meta defines it only as a query
    # parameter on GET /debug_token (no header/body form documented),
    # the one documented exception. The httpx request logger is
    # silenced in channels.py so the URL is never logged (gap-fix final).
    data = _call(db, 'GET', 'debug_token', token=app.app_token, params={'input_token': token})
    info = data.get('data') if isinstance(data.get('data'), dict) else {}
    expires = info.get('expires_at') or 0
    return {'is_valid': bool(info.get('is_valid')),
            'expires_at': (datetime.fromtimestamp(expires, tz=timezone.utc).isoformat().replace('+00:00', 'Z')
                           if expires else None),  # 0 = Page tokens from long-lived user tokens do not expire
            'scopes': info.get('scopes') or []}


def connect_page(db, app, master_key, public_origin, *, page, group_id, comments, include_instagram,
                 actor, reconnect_id=None):
    """Create or reconnect the Messenger (+ linked Instagram) connection for one picked Page."""
    if db.get(CoreGroup, group_id) is None:
        raise MessengerError('Choose a department for new conversations.', code='bad_group')
    tasks = page.get('tasks') or []
    if tasks and not ({'MANAGE', 'MODERATE', 'CREATE_CONTENT'} & set(tasks)):
        raise MessengerError(f'You do not have admin access to “{page["page_name"]}”.',
                             'Ask a Page admin to connect it, or get admin access first.',
                             code='not_page_admin', status=403)
    account = db.get(CoreChannelAccount, reconnect_id) if reconnect_id else None
    if account is not None and str((account.settings or {}).get('page_id', '')) != page['page_id']:
        raise MessengerError('That reconnect sign-in was for a different Page.',
                             'Reconnect the same Page, or connect this Page as a new connection.',
                             code='reconnect_page_mismatch')
    account = account or _find_account(db, 'messenger', 'page_id', page['page_id'])
    if account is None:
        account = ch.new_account('messenger', page['page_name'][:120], group_id)
        db.add(account)
        db.flush()
    # Connect AND reconnect start not live: tests reset, active off until
    # inbound + outbound tests pass again. Notice and state agree.
    account.name, account.group_id, account.active = page['page_name'][:120], group_id, False
    settings = dict(account.settings or {})
    settings.update({'page_id': page['page_id'], 'app_id': app.app_id, 'human_agent_tag': settings.get('human_agent_tag', False)})
    settings.setdefault('verify_token', secrets.token_urlsafe(24))
    account.settings = settings
    platform.vault_put(account, master_key,
                       {'page_access_token': page['page_token'], 'app_secret': app.app_secret})
    ig = page.get('instagram') if include_instagram else None
    _set_connection(account, status='connected_not_live', connected_via='facebook_login', connected_at=ch._iso(utcnow()),
                    connected_by=actor, comments_enabled=bool(comments), last_error='', health='ok',
                    identity={'page_id': page['page_id'], 'page_name': page['page_name'],
                              'instagram_account_id': ig['id'] if ig else '',
                              'instagram_username': ig['username'] if ig else ''},
                    test={'inbound_at': None, 'outbound_at': None})
    steps = subscribe(db, app, account, page['page_token'], public_origin, comments=comments)
    try:
        health = token_health(db, app, page['page_token'])
        _set_connection(account, token_expires_at=health['expires_at'], scopes=health['scopes'],
                        health='ok' if health['is_valid'] else 'degraded')
    except MessengerError:
        _set_connection(account, health='degraded')
    ig_account = None
    if ig:
        ig_account = _find_account(db, 'instagram', 'instagram_account_id', ig['id'])
        if ig_account is None:
            ig_account = ch.new_account('instagram', ('@' + ig['username'])[:120] if ig['username'] else 'Instagram', group_id)
            db.add(ig_account)
            db.flush()
        ig_settings = dict(ig_account.settings or {})
        ig_settings.update({'instagram_account_id': ig['id'], 'page_id': page['page_id'], 'app_id': app.app_id})
        ig_settings.setdefault('verify_token', account.settings['verify_token'])
        ig_account.settings, ig_account.group_id, ig_account.active = ig_settings, group_id, False
        platform.vault_put(ig_account, master_key,
                           {'page_access_token': page['page_token'], 'app_secret': app.app_secret})
        _set_connection(ig_account, status='connected_not_live', connected_via='facebook_login', connected_at=ch._iso(utcnow()),
                        connected_by=actor, comments_enabled=bool(comments), last_error='', health='ok',
                        identity={'page_id': page['page_id'], 'page_name': page['page_name'],
                                  'instagram_account_id': ig['id'], 'instagram_username': ig['username']},
                        linked_account_id=account.id,
                        test={'inbound_at': None, 'outbound_at': None})
        _set_connection(account, linked_account_id=ig_account.id)
        ig_settings = dict(ig_account.settings or {})
        ig_settings['subscription'] = dict((account.settings or {}).get('subscription') or {})
        ig_account.settings = ig_settings
        _refresh_status(ig_account)
    _refresh_status(account)
    platform.audit(account, 'reconnected' if reconnect_id else 'connected', actor, page['page_name'])
    account.last_error = ''
    db.commit()
    return account, ig_account, steps


def disconnect(db, app, account, master_key, actor):
    """Per-Page disconnect: unsubscribe + revoke at Meta, then vault-revoke locally.
    Local disconnect always happens; Meta step failures are reported, never hidden."""
    steps = []
    try:
        token = platform.vault_get(account, master_key).get('page_access_token', '')
    except ch.ChannelError:
        token = ''
    page_id = (account.settings or {}).get('page_id', '')
    if token and page_id:
        # Per-Page only: unsubscribe THIS Page. Never DELETE
        # me/permissions or the shared app subscription — those would
        # break every other Page/number sharing the app.
        try:
            _call(db, 'DELETE', f'{page_id}/subscribed_apps', token=token)
            steps.append({'step': 'Page unsubscribed from webhooks', 'ok': True, 'detail': ''})
        except MessengerError as error:
            steps.append({'step': 'Page unsubscribed from webhooks', 'ok': False,
                          'detail': error.message})
    else:
        steps.append({'step': 'Page unsubscribed from webhooks', 'ok': False,
                      'detail': 'No saved token was available to ask Meta; access was removed locally.'})
    linked_id = _connection(account).get('linked_account_id')
    for row in [account] + ([db.get(CoreChannelAccount, linked_id)] if linked_id else []):
        if row is None:
            continue
        row.active = False
        platform.vault_revoke(row)
        _set_connection(row, status='disconnected', health='unknown', token_expires_at=None,
                        scopes=[], test={'inbound_at': None, 'outbound_at': None})
        platform.audit(row, 'disconnected', actor)
    db.commit()
    return steps


def test_connection(db, app, account, master_key, actor):
    """Connection-card Test: token valid + Page identity + subscription present. Sends nothing."""
    try:
        token = platform.vault_get(account, master_key).get('page_access_token', '')
    except ch.ChannelError:
        token = ''
    if not token:
        result = {'ok': False, 'code': 'no_token',
                  'detail': 'No Facebook access is saved. Use Reconnect and sign in again.'}
        _set_connection(account, health='down', last_error=result['detail'])
        db.commit()
        return result
    try:
        me = _call(db, 'GET', 'me', token=token, params={'fields': 'id,name'})
        page_id = str((account.settings or {}).get('page_id', ''))
        if str(me.get('id')) != page_id:
            raise MessengerError('The saved access belongs to a different Page.',
                                 'Use Reconnect and pick this Page again.', code='wrong_page')
        health = token_health(db, app, token) if app.configured else {'is_valid': True, 'expires_at': None, 'scopes': []}
        if not health['is_valid']:
            raise MessengerError('The Facebook access has expired or was removed.',
                                 'Use Reconnect and sign in with a Page admin account again.',
                                 code='token_expired', status=401)
        subscribed = _call(db, 'GET', f'{page_id}/subscribed_apps', token=token)
        apps = subscribed.get('data') or []
        fields = sorted({f for a in apps for f in (a.get('subscribed_fields') or [])})
        if apps and 'messages' not in fields:
            raise MessengerError('This Page is not subscribed to messages, so new DMs will not arrive.',
                                 'Use Reconnect; subscribing happens automatically.', code='not_subscribed')
        _set_connection(account, health='ok', last_error='', token_expires_at=health['expires_at'],
                        scopes=health['scopes'] or _connection(account).get('scopes') or [])
        account.last_error = ''
        result = {'ok': True, 'code': 'ok',
                  'detail': f'Connected to {me.get("name") or "the Page"}. '
                            + ('Subscribed to: ' + ', '.join(fields) + '.' if fields else 'Subscription confirmed.')}
    except MessengerError as error:
        _set_connection(account, health='down', last_error=error.message)
        account.last_error = error.message
        result = {'ok': False, 'code': error.code, 'detail': error.message + (' ' + error.fix if error.fix else '')}
    account.last_check, account.last_check_at = result, utcnow()
    platform.audit(account, 'tested', actor, result['code'])
    if _connection(account).get('status') != 'disconnected':
        _refresh_status(account)
    db.commit()
    return result


# ------------------------------------------------------------------ messaging policy: 24h window + tags

def window_state(contact, now=None, *, human_agent=False):
    """{'open', 'hours_left', 'tag'} — RESPONSE inside 24h, HUMAN_AGENT tag up to 7 days if enabled."""
    now = now or utcnow()
    last = getattr(contact, 'last_inbound_at', None)
    if last is None:
        return {'open': False, 'hours_left': 0, 'tag': None, 'reason': 'no_customer_message'}
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    age = now - last
    if age < timedelta(hours=WINDOW_HOURS):
        return {'open': True, 'hours_left': round((timedelta(hours=WINDOW_HOURS) - age).total_seconds() / 3600, 1),
                'tag': None, 'reason': ''}
    if human_agent and age < timedelta(days=HUMAN_AGENT_DAYS):
        return {'open': False, 'hours_left': 0, 'tag': 'HUMAN_AGENT', 'reason': 'outside_24h_human_agent'}
    return {'open': False, 'hours_left': 0, 'tag': None, 'reason': 'outside_window'}


def send_policy(account, contact, *, tag=None, now=None):
    """(messaging_type, tag) or raise MessengerError. A tag is never silently substituted."""
    if tag is not None and tag not in ALLOWED_TAGS:
        raise MessengerError(f'“{tag}” is not a message tag Meta allows.',
                             'Reply inside the 24-hour window, or use an approved tag for its exact purpose.',
                             code='bad_tag')
    state = window_state(contact, now, human_agent=bool((account.settings or {}).get('human_agent_tag')))
    if state['open']:
        return 'RESPONSE', None
    if tag:
        return 'MESSAGE_TAG', tag
    if state['tag']:
        return 'MESSAGE_TAG', state['tag']
    label = 'Instagram' if account.channel == 'instagram' else 'Messenger'
    raise MessengerError(
        f'{label} only allows replies within 24 hours of the customer’s last message'
        + (' (7 days with the Human Agent tag, which is off for this connection).'
           if account.channel == 'messenger' else '.'),
        'Wait for the customer to write again, reply to their comment privately if they commented '
        'recently, or contact them another way.',
        code='outside_window', status=409)


def send_message(db, account, master_key, recipient, text, *, contact=None, tag=None,
                 comment_id=None, allow_not_live=False):
    """Direct send (test message / private reply). Agent replies still go through the outbox
    in channels.py; this shares its transport and classification. Returns provider message id."""
    if _connection(account).get('status') == 'disconnected' or (
            not _connection(account).get('status') and not account.active):
        raise MessengerError('This connection is disconnected, so nothing was sent.',
                             'Reconnect the Page first.', code='disconnected', status=409)
    if not allow_not_live and not _is_live(account):
        # Only the outbound test may send before live; customer messages
        # wait for inbound + outbound tests to pass.
        raise MessengerError('This connection is not live yet, so nothing was sent.',
                             'Finish the inbound and outbound tests on its card in '
                             'Setup › Channels first.', code='not_live', status=409)
    if not text.strip() or len(text) > ch.KINDS[account.channel]['max_text']:
        raise MessengerError(f'Write a message of at most {ch.KINDS[account.channel]["max_text"]} characters.',
                             code='bad_text')
    try:
        token = platform.vault_get(account, master_key)['page_access_token']
    except (ch.ChannelError, KeyError):
        raise MessengerError('No Facebook access is saved. Use Reconnect and sign in again.',
                             code='no_token', status=401) from None
    body = {'message': {'text': text}}
    if comment_id:
        body['recipient'] = {'comment_id': str(comment_id)}
        body['messaging_type'] = 'RESPONSE'  # private reply: one reply, within 7 days of the comment
        target = 'me' if account.channel == 'messenger' else str(account.settings['page_id'])
    else:
        messaging_type, chosen_tag = send_policy(account, contact, tag=tag)
        body['recipient'] = {'id': str(recipient)}
        body['messaging_type'] = messaging_type
        if chosen_tag:
            body['tag'] = chosen_tag
        target = 'me' if account.channel == 'messenger' else str(account.settings['page_id'])
    result = _call(db, 'POST', f'{target}/messages', token=token, json_body=body)
    if not result.get('message_id'):
        raise MessengerError('Meta accepted the request without confirming the message.',
                             'Check the conversation in Meta Business Suite before sending again; '
                             'it may have arrived.', code='uncertain_send', status=502)
    return result['message_id']


def _private_reply_recorded(db, account, comment_id):
    """True when a private reply to this comment was already sent (Meta
    allows exactly one). Checked from recorded state and thread history."""
    for entry in (account.settings or {}).get('private_replies') or []:
        if str(entry.get('comment_id')) == str(comment_id):
            return True
    for message in db.scalars(select(CoreMessage).where(
            CoreMessage.kind == 'reply',
            CoreMessage.preferences['comment_id'].as_string() == str(comment_id))):
        if (message.preferences or {}).get('private_reply'):
            return True
    return False


def _record_private_reply(account, comment_id, provider_message_id):
    settings = dict(account.settings or {})
    entries = list(settings.get('private_replies') or [])
    entries.append({'comment_id': str(comment_id),
                    'provider_message_id': str(provider_message_id),
                    'at': ch._iso(utcnow())})
    settings['private_replies'] = entries[-1000:]
    account.settings = settings


def private_reply(db, account, master_key, comment_id, text, *, comment_at=None):
    if _private_reply_recorded(db, account, comment_id):
        raise MessengerError(
            'A private reply was already sent to this comment. Meta allows '
            'only one private reply per comment, so nothing was sent again.',
            'Reply publicly on the comment, or wait for the customer to message the Page.',
            code='private_reply_already_sent', status=409)
    if comment_at is not None:
        if comment_at.tzinfo is None:
            comment_at = comment_at.replace(tzinfo=timezone.utc)
        if utcnow() - comment_at > timedelta(days=PRIVATE_REPLY_DAYS):
            raise MessengerError('Private replies are only allowed within 7 days of the comment.',
                                 'Reply publicly on the comment, or wait for the customer to message the Page.',
                                 code='private_reply_expired', status=409)
    message_id = send_message(db, account, master_key, '', text, comment_id=comment_id)
    _record_private_reply(account, comment_id, message_id)  # state recorded before returning
    return message_id


# ------------------------------------------------------------------ inbound: DM, postback, comment, receipts

def parse_extra(account, payload):
    """Events channels.parse does not cover yet: postbacks, Page comments (feed), IG comments.
    Returns [(event_key, kind, data)] in channels.parse's shape so dedup/filing are shared.
    E1: fold into the webhook gateway parser."""
    out = []
    if not isinstance(payload, dict):
        return out
    obj = payload.get('object')
    for entry in payload.get('entry') or []:
        if not isinstance(entry, dict):
            continue
        entry_id = str(entry.get('id', ''))
        for ev in (entry.get('messaging') if isinstance(entry.get('messaging'), list) else []):
            if not isinstance(ev, dict):
                continue
            postback = ev.get('postback') if isinstance(ev.get('postback'), dict) else None
            sender = str((ev.get('sender') if isinstance(ev.get('sender'), dict) else {}).get('id', ''))
            if postback and sender and sender != entry_id:
                mid = postback.get('mid') or f'pb:{sender}:{ev.get("timestamp")}:{postback.get("payload", "")}'
                out.append(('m:' + str(mid), 'message',
                            {'from': sender, 'name': '', 'id': str(mid), 'at': ch._ts(ev.get('timestamp')),
                             'type': 'postback', 'text': postback.get('title') or postback.get('payload') or '',
                             'attachments': []}))
        for change in (entry.get('changes') if isinstance(entry.get('changes'), list) else []):
            if not isinstance(change, dict):
                continue
            value = change.get('value') if isinstance(change.get('value'), dict) else {}
            if obj == 'page' and change.get('field') == 'feed':
                if value.get('item') != 'comment' or value.get('verb') not in ('add', 'edited'):
                    continue
                comment_id = str(value.get('comment_id') or '')
                sender = str((value.get('from') if isinstance(value.get('from'), dict) else {}).get('id', ''))
                if not comment_id or not sender or sender == entry_id:
                    continue  # our own Page comments never open conversations
                out.append(('c:' + comment_id, 'comment',
                            {'from': sender, 'name': (value.get('from') or {}).get('name', ''),
                             'id': 'comment:' + comment_id, 'comment_id': comment_id,
                             'post_id': str(value.get('post_id') or ''), 'at': ch._ts(value.get('created_time')),
                             'type': 'comment', 'text': value.get('message') or '', 'attachments': []}))
            elif obj == 'instagram' and change.get('field') == 'comments':
                comment_id = str(value.get('id') or '')
                sender = str((value.get('from') if isinstance(value.get('from'), dict) else {}).get('id', ''))
                if not comment_id or not sender or sender == entry_id:
                    continue
                out.append(('c:' + comment_id, 'comment',
                            {'from': sender, 'name': (value.get('from') or {}).get('username', ''),
                             'id': 'comment:' + comment_id, 'comment_id': comment_id,
                             'post_id': str((value.get('media') if isinstance(value.get('media'), dict) else {}).get('id') or ''), 'at': None,
                             'type': 'comment', 'text': value.get('text') or '', 'attachments': []}))
    return out


def _resolve_identity(db, account, master_key, contact):
    """PSID/IGSID -> display name, best effort. Identity is the scoped id; name is decoration."""
    if contact.display_name:
        return
    try:
        token = platform.vault_get(account, master_key).get('page_access_token', '')
        if not token:
            return
        fields = 'name,username' if account.channel == 'instagram' else 'first_name,last_name'
        data = _call(db, 'GET', contact.external_id, token=token, params={'fields': fields})
    except MessengerError:
        return
    name = (data.get('username') or data.get('name') or
            ' '.join(p for p in (data.get('first_name'), data.get('last_name')) if p)).strip()
    if name:
        contact.display_name = name[:200]


def file_events(db, account, master_key):
    """File stored events for this account (DMs via channels.py, comments annotated for private reply)."""
    done = 0
    events = list(db.scalars(select(CoreChannelEvent).where(
        CoreChannelEvent.account_id == account.id, CoreChannelEvent.state == 'new').order_by(CoreChannelEvent.id)))
    for event in events:
        try:
            if event.kind == 'comment':
                ticket_id = ch._file_message(db, account, event, master_key)
                message = db.scalar(select(CoreMessage).where(
                    CoreMessage.mail_message_id == f'{account.channel}:{event.payload["id"]}'[:255]))
                if message is not None:
                    message.preferences = {**(message.preferences or {}),
                                           'comment_id': event.payload.get('comment_id'),
                                           'comment_post_id': event.payload.get('post_id'),
                                           'source': 'comment'}
                event.ticket_id, event.state = ticket_id, 'filed'
            elif event.kind == 'message':
                event.ticket_id, event.state = ch._file_message(db, account, event, master_key), 'filed'
            else:
                ticket_id = ch._file_status(db, account, event)
                if ticket_id is not None:
                    event.ticket_id, event.state = ticket_id, 'filed'
                elif event.attempts >= 10:
                    event.state, event.reason = 'ignored', 'no message with this id'
            if event.state == 'filed':
                done += 1
                _set_connection(account, last_event_at=ch._iso(utcnow()))
                if event.kind in ('message', 'comment'):
                    test = dict(_connection(account).get('test') or {})
                    if not test.get('inbound_at'):
                        test['inbound_at'] = ch._iso(utcnow())
                        _set_connection(account, test=test)
                    _refresh_status(account)
            event.attempts += 1
            db.commit()
        except Exception as error:  # kept for replay; never log message text
            db.rollback()
            event = db.get(CoreChannelEvent, event.id)
            event.attempts += 1
            if event.attempts >= 5:
                event.state = 'failed'
            event.reason = type(error).__name__[:200]
            db.commit()
            log.exception('messenger_file_failed event=%s', event.id)
    # Name resolution for contacts created by this batch.
    for contact in db.scalars(select(CoreChannelContact).where(
            CoreChannelContact.account_id == account.id, CoreChannelContact.display_name == '')):
        _resolve_identity(db, account, master_key, contact)
    db.commit()
    return done


def receive(db, account, master_key, raw, signature, payload=None):
    """Webhook gateway slice: signature verify -> idempotent store -> file. Returns stored count.
    E1: retry/backoff + dead-letter/replay + delivery log live in the platform gateway."""
    status = _connection(account).get('status')
    if status == 'disconnected' or (not status and not account.active):
        return 0  # acknowledged so Meta does not retry; nothing kept (vault already revoked)
    # connected_not_live still files: the inbound test is how it goes live.
    if not platform.verify_signature(account, master_key, raw, signature):
        raise MessengerError('Bad signature.', code='bad_signature', status=401)
    if payload is None:
        try:
            payload = json.loads(raw)
        except ValueError:
            raise MessengerError('Not JSON.', code='bad_json', status=400) from None
    if not isinstance(payload, dict):
        raise MessengerError('Bad webhook payload.', code='bad_payload', status=400)
    # One callback serves the Page and its linked Instagram account.
    targets = [(account, payload)]
    linked_id = _connection(account).get('linked_account_id')
    linked = db.get(CoreChannelAccount, linked_id) if linked_id else None
    if payload.get('object') == 'instagram' and linked is not None and linked.channel == 'instagram':
        targets = [(linked, payload)]
    elif payload.get('object') == 'page' and account.channel == 'instagram' and linked is not None:
        targets = [(linked, payload)]
    stored = 0
    for target, body in targets:
        events = ch.parse(target, body) + parse_extra(target, body)
        stored += platform.store_events(db, target, events)
        db.commit()  # kept before filing: a filing failure never loses a message
        if events:
            file_events(db, target, master_key)
    return stored


# ------------------------------------------------------------------ routes

class StartIn(BaseModel):
    model_config = {'extra': 'forbid'}
    group_id: int = Field(gt=0, strict=True)
    comments_enabled: bool = True
    reconnect_account_id: int | None = None


class ConnectIn(BaseModel):
    model_config = {'extra': 'forbid'}
    selection_id: str = Field(min_length=8, max_length=200)
    page_id: str = Field(pattern=r'^[0-9]{3,40}$')
    include_instagram: bool = True


class ManualIn(BaseModel):
    """Advanced fallback only. The token is masked in the UI and vaulted; never returned."""
    model_config = {'extra': 'forbid'}
    group_id: int = Field(gt=0, strict=True)
    page_id: str = Field(default='', max_length=40)
    page_access_token: str = Field(default='', max_length=1000)
    app_secret: str = Field(default='', max_length=200)
    comments_enabled: bool = True


class TestMessageIn(BaseModel):
    model_config = {'extra': 'forbid'}
    recipient_id: str = Field(pattern=r'^[0-9]{3,40}$')
    text: str = Field(default='Priyo Helpdesk test message. If you can read this, Messenger replies work.',
                      min_length=1, max_length=2000)


class PrivateReplyIn(BaseModel):
    model_config = {'extra': 'forbid'}
    comment_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=2000)


class ConversationPrivateReplyIn(BaseModel):
    model_config = {'extra': 'forbid'}
    text: str = Field(min_length=1, max_length=2000)


def _actor(request, db):
    from .auth import _signed_in
    try:
        user, _ = _signed_in(request, db)
        return f'{user.firstname} {user.lastname}'.strip() or str(user.id)
    except Exception:
        return ''


def _origin(request):
    return request.app.state.config.public_origin


def _accounts(db):
    return list(db.scalars(select(CoreChannelAccount).where(
        CoreChannelAccount.channel.in_(('messenger', 'instagram'))).order_by(CoreChannelAccount.id)))


def _get_account(db, account_id):
    account = db.get(CoreChannelAccount, account_id)
    if account is None or account.channel not in ('messenger', 'instagram'):
        raise HTTPException(404, 'Not found')
    return account


@router.get('/status')
def status(request: Request):
    _admin(request)
    app = MetaApp.from_config(request.app.state.config)
    with request.app.state.sessions() as db:
        return {'configured': app.configured, 'login_for_business': bool(app.login_config_id),
                'scopes': SCOPES, 'secret_key_configured': bool(_key(request.app.state.config)),
                'connections': [platform.record(a) for a in _accounts(db)],
                'blocker': '' if app.configured else
                'The Priyo Meta app is not configured on this server (BRIDGE_META_APP_ID / '
                'BRIDGE_META_APP_SECRET). Facebook cannot be connected until an administrator sets it up '
                'and Meta approves the app for Messenger and Instagram messaging.'}


@router.post('/start', dependencies=[Depends(mutation)])
def start(body: StartIn, request: Request):
    _admin(request)
    try:
        app = MetaApp.from_config(request.app.state.config).require()
        master = _key(request.app.state.config)
        if not master:
            raise MessengerError('Secret storage is not switched on for this workspace yet.',
                                 'Ask an administrator to set BRIDGE_CORE_SECRET_KEY on the server.',
                                 code='no_secret_key', status=503)
        with request.app.state.sessions() as db:
            if db.get(CoreGroup, body.group_id) is None:
                raise MessengerError('Choose a department for new conversations.', code='bad_group')
            actor = _actor(request, db)
            if body.reconnect_account_id:
                _get_account(db, body.reconnect_account_id)
            version = tunables.get(db, 'meta_graph_version')
        state = _make_state(master, {'group_id': body.group_id, 'comments': body.comments_enabled,
                                     'reconnect_id': body.reconnect_account_id, 'actor': actor})
        return {'authorize_url': authorize_url(app, _origin(request), state, version)}
    except MessengerError as error:
        raise _http_error(error) from None


@router.get('/oauth/callback')
def oauth_callback(request: Request, code: str = '', state: str = '', error: str = ''):
    """Meta redirects the popup here. Page tokens stay server-side in a one-time selection."""
    _admin(request)
    master = _key(request.app.state.config)
    origin = _origin(request)
    try:
        app = MetaApp.from_config(request.app.state.config).require()
        if error or not code:
            raise MessengerError('Facebook sign-in was cancelled or refused. Nothing was connected.',
                                 'Try Connect Facebook again and approve every permission.',
                                 code='oauth_refused', status=400)
        payload = _read_state(master, state)
        with request.app.state.sessions() as db:
            user_token = exchange_code(db, app, origin, code)
            pages = list_pages(db, user_token)
        if not pages:
            raise MessengerError('No Facebook Page was found for this account.',
                                 'Sign in with an account that is an admin of the Priyo Page.',
                                 code='no_pages', status=422)
        selection_id = secrets.token_urlsafe(24)
        _pending[selection_id] = {'pages': pages, 'group_id': payload['group_id'],
                                  'comments': payload.get('comments', True),
                                  'reconnect_id': payload.get('reconnect_id'),
                                  'actor': payload.get('actor', ''), 'expires': time.time() + _PENDING_TTL}
        message = {'type': 'priyo-messenger-selection', 'selection_id': selection_id}
    except MessengerError as err:
        message = {'type': 'priyo-messenger-error', 'message': err.message, 'fix': err.fix}
    body = ('<!doctype html><title>Facebook connect</title><p>You can close this window.</p>'
            f'<script>window.opener&&window.opener.postMessage({json.dumps(message)},'
            f'{json.dumps(origin)});window.close()</script>')
    return HTMLResponse(body)


def _selection(selection_id):
    pending = _pending.get(selection_id)
    if not pending or pending['expires'] < time.time():
        _pending.pop(selection_id, None)
        raise MessengerError('This Page list has expired.',
                             'Start again with Connect Facebook.', code='selection_expired', status=410)
    return pending


@router.get('/pending/{selection_id}')
def pending(selection_id: str, request: Request):
    _admin(request)
    try:
        chosen = _selection(selection_id)
    except MessengerError as error:
        raise _http_error(error) from None
    return {'pages': public_pages(chosen['pages']), 'comments_enabled': chosen['comments'],
            'reconnect_account_id': chosen['reconnect_id']}


@router.post('/connect', dependencies=[Depends(mutation)])
def connect(body: ConnectIn, request: Request):
    _admin(request)
    try:
        app = MetaApp.from_config(request.app.state.config).require()
        chosen = _selection(body.selection_id)
        page = next((p for p in chosen['pages'] if p['page_id'] == body.page_id), None)
        if page is None:
            raise MessengerError('Pick one of the Pages from the list.',
                                 'If your Page is missing, sign in with a Page admin account.',
                                 code='page_not_in_list')
        with request.app.state.sessions() as db:
            account, ig_account, steps = connect_page(
                db, app, _key(request.app.state.config), _origin(request), page=page,
                group_id=chosen['group_id'], comments=chosen['comments'],
                include_instagram=body.include_instagram, actor=chosen['actor'],
                reconnect_id=chosen['reconnect_id'])
            record, ig_record = platform.record(account), platform.record(ig_account) if ig_account else None
        _pending.pop(body.selection_id, None)  # one-time: tokens leave memory with the selection
        return {'connection': record, 'instagram_connection': ig_record, 'steps': steps,
                'notice': 'Connected, but not live yet: send the Page a DM and a test reply. '
                          'It becomes live when both work.'}
    except MessengerError as error:
        raise _http_error(error) from None


@router.post('/manual/test', dependencies=[Depends(mutation)])
def manual_test(body: ManualIn, request: Request):
    """Advanced fallback test-connection: field errors, nothing saved, token never echoed."""
    _admin(request)
    errors = {}
    if not body.page_id.isdigit():
        errors['page_id'] = 'Enter the numeric Facebook Page ID.'
    if not body.page_access_token or any(c.isspace() for c in body.page_access_token):
        errors['page_access_token'] = 'Paste the Page access token (one value, no spaces).'
    if errors:
        raise _http_error(MessengerError('Check the highlighted fields.', code='field_errors',
                                         field_errors=errors))
    try:
        with request.app.state.sessions() as db:
            me = _call(db, 'GET', 'me', token=body.page_access_token, params={'fields': 'id,name'})
        if str(me.get('id')) != body.page_id:
            raise _http_error(MessengerError(
                'That token belongs to a different Page.', code='wrong_page',
                field_errors={'page_access_token': 'This token is for another Page. '
                                                   'Use the token of the Page ID above.'}))
        return {'ok': True, 'detail': f'Token works for {me.get("name") or "the Page"}.'}
    except MessengerError as error:
        if error.code == 'token_expired':
            error.field_errors = {'page_access_token': 'Meta rejected this token. Generate a new Page token.'}
        raise _http_error(error) from None


@router.post('/manual', dependencies=[Depends(mutation)])
def manual_connect(body: ManualIn, request: Request):
    """Advanced fallback save. Demoted in the UI; Connect Facebook is the primary path."""
    _admin(request)
    manual_test(body, request)
    app = MetaApp.from_config(request.app.state.config)
    app_secret = body.app_secret.strip() or app.app_secret
    if not app_secret:
        raise _http_error(MessengerError(
            'The Meta app secret is needed to verify webhooks.', code='field_errors',
            field_errors={'app_secret': 'Enter the app secret, or set BRIDGE_META_APP_SECRET on the server.'}))
    try:
        with request.app.state.sessions() as db:
            if db.get(CoreGroup, body.group_id) is None:
                raise MessengerError('Choose a department for new conversations.', code='bad_group')
            me = _call(db, 'GET', 'me', token=body.page_access_token, params={'fields': 'id,name'})
            page = {'page_id': body.page_id, 'page_name': me.get('name') or 'Facebook Page',
                    'page_token': body.page_access_token, 'tasks': [], 'instagram': None}
            effective = MetaApp(app.app_id or '0', app_secret, app.login_config_id)
            account, _, steps = connect_page(
                db, effective, _key(request.app.state.config), _origin(request), page=page,
                group_id=body.group_id, comments=body.comments_enabled, include_instagram=False,
                actor=_actor(request, db))
            _set_connection(account, connected_via='manual_advanced')
            platform.audit(account, 'connected_manual_advanced', _actor(request, db))
            db.commit()
            return {'connection': platform.record(account), 'steps': steps}
    except MessengerError as error:
        raise _http_error(error) from None



@router.post('/{account_id}/test', dependencies=[Depends(mutation)])
def test(account_id: int, request: Request):
    _admin(request)
    with request.app.state.sessions() as db:
        account = _get_account(db, account_id)
        result = test_connection(db, MetaApp.from_config(request.app.state.config), account, _key(request.app.state.config),
                                 _actor(request, db))
        return {**result, 'connection': platform.record(account)}


@router.post('/{account_id}/test-message', dependencies=[Depends(mutation)])
def test_message(account_id: int, body: TestMessageIn, request: Request):
    """Outbound half of the not-live gate. Recipient must have messaged the Page (24h window)."""
    _admin(request)
    try:
        with request.app.state.sessions() as db:
            account = _get_account(db, account_id)
            contact = db.scalar(select(CoreChannelContact).where(
                CoreChannelContact.account_id == account.id,
                CoreChannelContact.external_id == body.recipient_id))
            message_id = send_message(db, account, _key(request.app.state.config),
                                      body.recipient_id, body.text, contact=contact,
                                      allow_not_live=True)
            test_state = dict(_connection(account).get('test') or {})
            test_state['outbound_at'] = ch._iso(utcnow())
            _set_connection(account, test=test_state, last_error='')
            _refresh_status(account)
            platform.audit(account, 'test_message', _actor(request, db))
            db.commit()
            return {'ok': True, 'message_id': message_id, 'connection': platform.record(account)}
    except MessengerError as error:
        raise _http_error(error) from None


@router.post('/{account_id}/private-reply', dependencies=[Depends(mutation)])
def private_reply_route(account_id: int, body: PrivateReplyIn, request: Request):
    _admin(request)
    try:
        with request.app.state.sessions() as db:
            account = _get_account(db, account_id)
            message_id = private_reply(db, account, _key(request.app.state.config),
                                       body.comment_id, body.text)
            db.commit()  # private-reply state recorded; a second one is refused
            return {'ok': True, 'message_id': message_id}
    except MessengerError as error:
        raise _http_error(error) from None


@router.post('/{account_id}/disconnect', dependencies=[Depends(mutation)])
def disconnect_route(account_id: int, request: Request):
    _admin(request)
    with request.app.state.sessions() as db:
        account = _get_account(db, account_id)
        steps = disconnect(db, MetaApp.from_config(request.app.state.config), account, _key(request.app.state.config),
                           _actor(request, db))
        return {'steps': steps, 'connection': platform.record(account),
                'notice': 'Disconnected. New Messenger and Instagram messages will not arrive here.'}



# ------------------------------------------------------------------ thread private reply

def _comment_origin(db, ticket):
    """(account, contact, comment_message) when this ticket came from a
    Page/Instagram comment that can still be answered privately."""
    account, contact = ch.conversation_of(db, ticket)
    if account is None or account.channel not in ('messenger', 'instagram'):
        return None, None, None
    messages = list(db.scalars(select(CoreMessage).where(
        CoreMessage.ticket_id == ticket.id, CoreMessage.kind == 'customer')
        .order_by(CoreMessage.id.desc()).limit(50)))
    comment = next((m for m in messages if (m.preferences or {}).get('comment_id')), None)
    return account, contact, comment


def _private_reply_state(db, ticket):
    account, _contact, comment = _comment_origin(db, ticket)
    if account is None or comment is None:
        return {'available': False, 'reason': 'This conversation did not start from a comment.'}
    if not _is_live(account):
        return {'available': False,
                'reason': 'The %s connection is not live yet. Finish its inbound and '
                          'outbound tests in Setup › Channels first.' % account.name}
    created = comment.created_at
    if created is not None and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    expires = created + timedelta(days=PRIVATE_REPLY_DAYS) if created else None
    if expires is not None and utcnow() > expires:
        return {'available': False,
                'reason': 'Private replies are only allowed within 7 days of the comment.'}
    if _private_reply_recorded(db, account, comment.preferences.get('comment_id')):
        return {'available': False, 'already_replied': True, 'channel': account.channel,
                'account_id': account.id, 'comment_at': ch._iso(created),
                'expires_at': ch._iso(expires),
                'reason': 'A private reply was already sent to this comment. Meta allows '
                          'only one private reply per comment.'}
    return {'available': True, 'channel': account.channel, 'account_id': account.id,
            'comment_at': ch._iso(created), 'expires_at': ch._iso(expires),
            'already_replied': False}


@router.get('/conversations/{ticket_id}/private-reply')
def private_reply_availability(ticket_id: int, request: Request):
    """Composer state: can the agent answer this comment privately?"""
    with request.app.state.sessions() as db:
        _user, ticket = _agent_ticket(request, db, ticket_id)
        return _private_reply_state(db, ticket)


@router.post('/conversations/{ticket_id}/private-reply', dependencies=[Depends(mutation)])
def conversation_private_reply(ticket_id: int, body: ConversationPrivateReplyIn, request: Request):
    """Send the private reply from the thread. Direct send (Meta confirms
    with a message id); the reply is recorded in the thread as sent —
    queued is never claimed, and an uncertain answer is not retried."""
    config = request.app.state.config
    try:
        with request.app.state.sessions() as db:
            user, ticket = _agent_ticket(request, db, ticket_id, write=True)
            state = _private_reply_state(db, ticket)
            if not state['available']:
                raise HTTPException(409, state['reason'])
            account, contact, comment = _comment_origin(db, ticket)
            comment_at = comment.created_at
            if comment_at is not None and comment_at.tzinfo is None:
                comment_at = comment_at.replace(tzinfo=timezone.utc)
            message_id = private_reply(db, account, _key(config),
                                       comment.preferences['comment_id'], body.text,
                                       comment_at=comment_at)
            message = CoreMessage(
                ticket_id=ticket.id, kind='reply',
                channel=ch.KINDS[account.channel]['type'], author_id=user.id,
                subject='', body=body.text, content_type='text/plain', body_text=body.text,
                sender=account.name[:254], to=contact.display_name or contact.external_id,
                cc='', bcc='', delivery='sent',
                mail_message_id=f'{account.channel}:{message_id}'[:255], in_reply_to='',
                preferences={'channel_account_id': account.id, 'channel_contact_id': contact.id,
                             f'{account.channel}_delivery_status': 'sent',
                             f'{account.channel}_provider_message_id': message_id,
                             'private_reply': True,
                             'comment_id': comment.preferences['comment_id']})
            db.add(message)
            ticket.updated_at = utcnow()
            ticket.last_contact_agent_at = ticket.updated_at
            if ticket.first_response_at is None:
                ticket.first_response_at = ticket.updated_at
            db.commit()
            return {'ok': True, 'message_id': message.id, 'provider_message_id': message_id,
                    'state': 'sent',
                    'detail': 'Private reply sent. Meta accepted it; delivery receipts appear in the thread.'}
    except MessengerError as error:
        raise _http_error(error) from None


# ------------------------------------------------------------------ public webhook

@hooks.get('/{key}')
def verify_hook(key: str, request: Request):
    params = request.query_params
    given = params.get('hub.verify_token') or ''
    ok = False
    if key == SHARED_HOOK_KEY:
        app = MetaApp.from_config(request.app.state.config)
        candidates = [_shared_verify_token(app)] if app.app_secret else []
        with request.app.state.sessions() as db:
            for row in _accounts(db):
                subscription = (row.settings or {}).get('subscription') or {}
                if subscription.get('verify_token'):
                    candidates.append(subscription['verify_token'])
        ok = bool(given) and any(hmac.compare_digest(given, c) for c in candidates)
    else:
        with request.app.state.sessions() as db:
            account = db.scalar(select(CoreChannelAccount).where(CoreChannelAccount.webhook_key == key))
            token = (account.settings or {}).get('verify_token') if account else None
        ok = bool(token) and given == token
    if params.get('hub.mode') != 'subscribe' or not ok:
        raise HTTPException(403, 'Forbidden')
    return PlainTextResponse(params.get('hub.challenge', '')[:200])


def _shared_targets(db, payload):
    """Route a shared-callback delivery to its Page/Instagram connection(s).

    Meta batches by app, so one delivery can carry entries for several
    Pages; each entry goes to its own connection, never the first one."""
    # Shape-tolerant routing (sibling audit): this runs before the
    # per-Page signature check, so malformed shapes must be skipped /
    # refused plainly, never an AttributeError 500 for an
    # unauthenticated caller.
    if not isinstance(payload, dict):
        raise MessengerError('Bad webhook payload.', code='bad_payload', status=400)
    obj = payload.get('object')
    grouped = {}
    entries = payload.get('entry')
    for entry in (entries if isinstance(entries, list) else []):
        if not isinstance(entry, dict):
            continue
        entry_id = str(entry.get('id', ''))
        if obj == 'instagram':
            account = _find_account(db, 'instagram', 'instagram_account_id', entry_id)
        else:
            account = _find_account(db, 'messenger', 'page_id', entry_id)
        if account is None:
            continue  # unknown/disconnected Page: acknowledged, nothing kept
        grouped.setdefault(account.id, (account, []))[1].append(entry)
    return [(account, {'object': obj, 'entry': entries})
            for account, entries in grouped.values()]


@hooks.post('/{key}')
async def receive_hook(key: str, request: Request):
    config = request.app.state.config
    if config.core_backend != 'local' or not key or len(key) > 64:
        raise HTTPException(404, 'Not found')
    raw = await request.body()
    if len(raw) > MAX_HOOK_BODY:
        raise HTTPException(413, 'Too large')
    with request.app.state.sessions() as db:
        try:
            if key == SHARED_HOOK_KEY:
                try:
                    payload = json.loads(raw)
                except ValueError:
                    raise HTTPException(400, 'Not JSON') from None
                stored = 0
                for account, part in _shared_targets(db, payload):
                    stored += receive(db, account, _key(config), raw,
                                      request.headers.get('x-hub-signature-256', ''),
                                      payload=part)
            else:
                account = db.scalar(select(CoreChannelAccount).where(
                    CoreChannelAccount.webhook_key == key))
                if account is None or account.channel not in ('messenger', 'instagram'):
                    raise HTTPException(404, 'Not found')
                stored = receive(db, account, _key(config), raw,
                                 request.headers.get('x-hub-signature-256', ''))
        except MessengerError as error:
            raise HTTPException(error.status, error.message) from None
    return {'ok': True, 'stored': stored}
