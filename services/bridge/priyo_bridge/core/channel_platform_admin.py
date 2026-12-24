"""Setup › Channels platform routes (Wave 2, E1) + public provider hooks.

Admin (local core, administrators only):
  GET  /cx/core/channel-platform                     cards + setup state
  POST /cx/core/channel-platform/oauth/{kind}/start  -> {auth_url}
  POST /cx/core/channel-platform/forwarding          -> card + secret shown once
  POST /cx/core/channel-platform/{id}/test           send test message to me
  POST /cx/core/channel-platform/{id}/verify         forwarding verification ticket flow
  POST /cx/core/channel-platform/{id}/disconnect     revoke + unsubscribe
  POST /cx/core/channel-platform/{id}/reconnect      OAuth URL / new forwarding secret
  POST /cx/core/channel-platform/{id}/reply          outbound reply via the mailbox
  GET  /cx/core/channel-platform/{id}/dns            SPF/DKIM/DMARC status
  GET  /cx/core/channel-platform/{id}/delivery-log
  GET  /cx/core/channel-platform/webhooks/dead       dead letters
  POST /cx/core/channel-platform/webhooks/{event}/replay
  POST /cx/core/channel-platform/maintenance/renew   Gmail watch / Graph subscription renewal

Public (provider-signed, no session):
  GET  /cx/channel-platform/oauth/{kind}/callback            OAuth return (state-bound)
  POST /cx/channel-platform/hooks/google-pubsub              Pub/Sub push (JWT verified)
  POST /cx/channel-platform/hooks/microsoft/{connection_id}  Graph notifications (clientState)
  POST /cx/channel-platform/hooks/forwarding/{connection_id} inbound parse webhook (HMAC)
  POST /cx/channel-platform/hooks/platform/{kind}/{connection_id}  generic gateway for E2/E3/E4

Secrets are never returned (the forwarding signing secret is shown once,
like the API channel secret). OAuth client credentials come from the
environment only.
"""
import base64
import hashlib
import json
import logging
import secrets as _secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import WorkspaceRecord, utcnow
from ..native import mutation
from . import channel_platform as platform
from . import email_oauth
from .auth import _local, _signed_in
from .directory import has_permission, permissions_of
from .mail_admin import _key
from .models import CoreGroup

log = logging.getLogger('priyo.core.channel_platform_admin')

router = APIRouter(prefix='/cx/core/channel-platform')
hooks = APIRouter(prefix='/cx/channel-platform')

OAUTH_STATE = 'chan_oauth'


class StartIn(BaseModel):
    model_config = {'extra': 'forbid'}
    group_id: int = Field(gt=0, strict=True)
    connection_id: str | None = None


class ForwardingIn(BaseModel):
    model_config = {'extra': 'forbid'}
    group_id: int = Field(gt=0, strict=True)
    from_address: str = Field(default='', max_length=254)


class ReplyIn(BaseModel):
    model_config = {'extra': 'forbid'}
    to: str = Field(min_length=3, max_length=254)
    subject: str = Field(default='', max_length=250)
    body: str = Field(min_length=1, max_length=100_000)
    in_reply_to: str = Field(default='', max_length=255)
    references: str = Field(default='', max_length=1000)
    thread_id: str | None = None


def _admin_user(request):
    config = _local(request)
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        if not has_permission(permissions_of(db, user.id), 'admin'):
            raise HTTPException(403, 'Only administrators manage channels.')
        return config, user


def _ctx(request):
    config = request.app.state.config
    return platform.PlatformContext(
        master_key=_key(config), config=config,
        transports=getattr(request.app.state, 'channel_transports', {}),
        dns_resolver=getattr(request.app.state, 'channel_dns_resolver', None))


def _origin(request):
    return request.app.state.config.public_origin.rstrip('/')


def _fail(error):
    return HTTPException(422, {'message': error.message, 'fix': error.fix, 'code': error.code})


def _connection_or_404(db, connection_id):
    conn = platform.get_connection(db, connection_id)
    if conn is None:
        raise HTTPException(404, 'Not found')
    return conn


# ------------------------------------------------------------------ admin: cards

@router.get('')
def list_cards(request: Request):
    config, _ = _admin_user(request)
    ctx = _ctx(request)
    with request.app.state.sessions() as db:
        items = [platform.card(c) for c in platform.list_connections(db)]
        dead = platform.dead_letters(db)
    return {'items': items, 'kinds': list(platform.KINDS), 'dead_letters': dead,
            'secret_key_configured': bool(_key(config)),
            'oauth': {'google_configured': email_oauth.oauth_configured(ctx, 'google'),
                      'microsoft_configured': email_oauth.oauth_configured(ctx, 'microsoft')},
            'forwarding_domain': email_oauth._cfg(config, 'channel_forwarding_domain') or None,
            'forwarding_configured': bool(email_oauth._cfg(config, 'channel_forwarding_domain')),
            'forwarding_fix': ('' if email_oauth._cfg(config, 'channel_forwarding_domain') else
                               'Forwarding is not set up on this server yet. An administrator sets '
                               'BRIDGE_CHANNEL_FORWARDING_DOMAIN to the inbound mail domain.'),
            'webhook_base': _origin(request) + '/cx/channel-platform/hooks'}


@router.post('/oauth/{kind}/start', dependencies=[Depends(mutation)])
def oauth_start(kind: str, body: StartIn, request: Request):
    if kind not in ('google', 'microsoft'):
        raise HTTPException(404, 'Not found')
    config, user = _admin_user(request)
    ctx = _ctx(request)
    if not email_oauth.oauth_configured(ctx, kind):
        raise HTTPException(422, {'message': '%s sign-in is not set up on this server yet.' % kind.title(),
                                  'fix': 'An administrator sets BRIDGE_%s_OAUTH_CLIENT_ID and BRIDGE_%s_OAUTH_CLIENT_SECRET, then try again.'
                                         % (kind.upper(), kind.upper()), 'code': 'oauth_not_configured'})
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        if body.connection_id:
            _connection_or_404(db, body.connection_id)
        state = _secrets.token_urlsafe(32)
        verifier, challenge = email_oauth.pkce_pair()
        state_id = 'co-' + hashlib.sha256(state.encode()).hexdigest()[:20]
        from .security import encrypt
        blob = encrypt(_key(config), verifier, 'core.channel_oauth') if _key(config) else b''
        row = WorkspaceRecord(id=state_id, kind=OAUTH_STATE, group_id=0, ticket_id=None, author_id=user.id, data={
            'kind': kind, 'group_id': body.group_id, 'actor_id': user.id,
            'connection_id': body.connection_id,
            'verifier': base64.b64encode(blob).decode() if blob else verifier,
            'verifier_encrypted': bool(blob),
            'expires_at': (utcnow() + timedelta(minutes=15)).isoformat()})
        db.add(row)
        db.commit()
    redirect_uri = _origin(request) + '/cx/channel-platform/oauth/%s/callback' % kind
    return {'auth_url': email_oauth.build_auth_url(ctx, kind, state, challenge, redirect_uri)}


@router.post('/forwarding', status_code=201, dependencies=[Depends(mutation)])
def create_forwarding(body: ForwardingIn, request: Request):
    _, user = _admin_user(request)
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        try:
            card, signing_secret = email_oauth.create_forwarding(
                db, _ctx(request), body.group_id, user.id, body.from_address)
        except platform.PlatformError as error:
            raise _fail(error) from None
    return {**card, 'signing_secret': signing_secret,
            'webhook_url': _origin(request) + '/cx/channel-platform/hooks/forwarding/' + card['id']}


@router.post('/{connection_id}/test', dependencies=[Depends(mutation)])
def test_connection(connection_id: str, request: Request):
    _, user = _admin_user(request)
    if not user.email:
        raise HTTPException(422, 'Your account has no email address to send the test to.')
    with request.app.state.sessions() as db:
        _connection_or_404(db, connection_id)
        try:
            return platform.send_test_message(db, _ctx(request), connection_id, user.email, user.id)
        except platform.PlatformError as error:
            raise _fail(error) from None


@router.post('/{connection_id}/verify', dependencies=[Depends(mutation)])
def verify_forwarding(connection_id: str, request: Request):
    """Forwarding verification ticket flow: arm a code; when a forwarded
    message carrying it arrives, a verification ticket opens and the
    inbound test passes."""
    _, user = _admin_user(request)
    with request.app.state.sessions() as db:
        conn = _connection_or_404(db, connection_id)
        if conn['kind'] != 'forwarding':
            raise HTTPException(422, 'Verification tickets are for forwarding addresses.')
        code = _secrets.token_hex(4)
        conn['meta'] = {**(conn.get('meta') or {}), 'test_code': code, 'verification_pending': True}
        platform.save_connection(db, conn)
        platform.audit(db, connection_id, 'verify_start', user.id, {})
        db.commit()
        address = (conn.get('meta') or {}).get('forwarding_address', '')
    return {'ok': True, 'code': code, 'forwarding_address': address,
            'instructions': 'Send or forward an email to %s with subject “Priyo verification %s”. '
                            'A verification ticket will open here and this connection can go live.' % (address, code)}


@router.post('/{connection_id}/disconnect', dependencies=[Depends(mutation)])
def disconnect(connection_id: str, request: Request):
    _, user = _admin_user(request)
    with request.app.state.sessions() as db:
        _connection_or_404(db, connection_id)
        return platform.disconnect(db, _ctx(request), connection_id, user.id)


@router.post('/{connection_id}/reconnect', dependencies=[Depends(mutation)])
def reconnect(connection_id: str, request: Request):
    config, user = _admin_user(request)
    with request.app.state.sessions() as db:
        conn = _connection_or_404(db, connection_id)
        if conn['kind'] in ('google', 'microsoft'):
            return oauth_start(conn['kind'], StartIn(group_id=conn['group_id'], connection_id=connection_id), request)
        if conn['kind'] == 'forwarding':
            signing_secret = 'fwdsec_' + _secrets.token_urlsafe(32)
            platform.vault_store(db, _key(config), connection_id, {'signing_secret': signing_secret})
            conn['status'] = 'not_live'
            conn['last_error'] = None
            # Reconnect must retest, like Google/Microsoft (gap-fix F1).
            conn['test'] = {'inbound': False, 'outbound': False,
                            'inbound_at': None, 'outbound_at': None}
            conn['meta'] = {k: v for k, v in (conn.get('meta') or {}).items()
                            if k not in ('test_code', 'verification_pending')}
            platform.save_connection(db, conn)
            platform.audit(db, connection_id, 'reconnect', user.id, {'kind': 'forwarding'})
            db.commit()
            return {**platform.card(platform.get_connection(db, connection_id)),
                    'signing_secret': signing_secret,
                    'webhook_url': _origin(request) + '/cx/channel-platform/hooks/forwarding/' + connection_id}
        provider = platform.PROVIDERS.get(conn['kind'])
        if provider is not None and provider.reconnect is not None:
            return provider.reconnect(db, conn, _ctx(request))
        raise HTTPException(422, 'Reconnect is not available for %s yet.' % conn['kind'])


@router.post('/{connection_id}/reply', dependencies=[Depends(mutation)])
def reply(connection_id: str, body: ReplyIn, request: Request):
    _admin_user(request)
    with request.app.state.sessions() as db:
        conn = _connection_or_404(db, connection_id)
        # Live gate (gap-fix final): a Google mailbox whose Pub/Sub watch
        # is missing is degraded/not-live — new mail cannot arrive, so a
        # real reply must refuse plainly instead of sending from a card
        # that honestly says not live. The outbound *test* send stays
        # allowed (send_test_message), as that is how sending is proved.
        blocker = platform.live_blocker(conn) if conn['kind'] == 'google' else None
        if blocker:
            raise HTTPException(422, {'message': 'This mailbox is not live yet, so replies '
                                                 'cannot be sent from it. ' + blocker['message'],
                                      'fix': blocker['fix'], 'code': blocker['code']})
        try:
            return email_oauth.send_reply(db, _ctx(request), conn, body.to, body.subject, body.body,
                                          body.in_reply_to, body.references, body.thread_id)
        except platform.PlatformError as error:
            raise _fail(error) from None


@router.get('/{connection_id}/dns')
def dns_status(connection_id: str, request: Request):
    _admin_user(request)
    ctx = _ctx(request)
    with request.app.state.sessions() as db:
        conn = _connection_or_404(db, connection_id)
    return email_oauth.check_domain_auth(conn['identity'], ctx.dns_resolver)


@router.get('/{connection_id}/delivery-log')
def delivery_log(connection_id: str, request: Request):
    _admin_user(request)
    with request.app.state.sessions() as db:
        _connection_or_404(db, connection_id)
        return {'items': platform.delivery_log(db, connection_id),
                'audit': platform.audit_log(db, connection_id)}


@router.get('/webhooks/dead')
def dead(request: Request):
    _admin_user(request)
    with request.app.state.sessions() as db:
        return {'items': platform.dead_letters(db)}


@router.post('/webhooks/{event_id}/replay', dependencies=[Depends(mutation)])
def replay(event_id: str, request: Request):
    _, user = _admin_user(request)
    with request.app.state.sessions() as db:
        try:
            return platform.replay(db, _ctx(request), event_id, user.id)
        except platform.PlatformError as error:
            raise _fail(error) from None


@router.post('/maintenance/renew', dependencies=[Depends(mutation)])
def renew(request: Request):
    _admin_user(request)
    with request.app.state.sessions() as db:
        return email_oauth.renew_watches(db, _ctx(request))


# ------------------------------------------------------------------ public: OAuth callback

@hooks.get('/oauth/{kind}/callback')
def oauth_callback(kind: str, request: Request, code: str = '', state: str = '', error: str = ''):
    config = _local(request)
    back = _origin(request) + '/priyo/workspace/#setup/channels'
    if kind not in ('google', 'microsoft') or error or not code or not state:
        return RedirectResponse(back + '?channel_error=' + (error or 'missing_code'), status_code=303)
    state_id = 'co-' + hashlib.sha256(state.encode()).hexdigest()[:20]
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, state_id)
        if row is None or row.kind != OAUTH_STATE or row.data.get('kind') != kind \
                or row.data.get('expires_at', '') < utcnow().isoformat():
            return RedirectResponse(back + '?channel_error=expired_state', status_code=303)
        saved = dict(row.data)
        db.delete(row)
        db.commit()
        verifier = saved['verifier']
        if saved.get('verifier_encrypted'):
            from .security import decrypt
            verifier = decrypt(_key(config), base64.b64decode(verifier), 'core.channel_oauth')
        redirect_uri = _origin(request) + '/cx/channel-platform/oauth/%s/callback' % kind
        notification_url = _origin(request) + '/cx/channel-platform/hooks/microsoft/pending'
        try:
            card = email_oauth.exchange_and_connect(
                db, _ctx(request), kind, code, verifier, redirect_uri, saved['group_id'],
                saved['actor_id'], saved.get('connection_id'), notification_url)
        except platform.PlatformError as platform_error:
            return RedirectResponse(back + '?channel_error=' + platform_error.code, status_code=303)
    return RedirectResponse(back + '?connected=' + card['id'], status_code=303)


# ------------------------------------------------------------------ public: provider hooks

def _local_or_404(request):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Not found')


@hooks.post('/hooks/google-pubsub')
async def google_pubsub(request: Request):
    _local_or_404(request)
    ctx = _ctx(request)
    audience = email_oauth._cfg(request.app.state.config, 'google_pubsub_audience') \
        or _origin(request) + '/cx/channel-platform/hooks/google-pubsub'
    token = request.headers.get('authorization', '').removeprefix('Bearer ').strip()
    if email_oauth.verify_pubsub_jwt(ctx, token, audience) is None:
        raise HTTPException(401, 'Bad signature')
    raw = await request.body()
    try:
        envelope = json.loads(raw)
        # Shape first (gap-fix final): a non-object envelope/message/data
        # is a plain 400, never an AttributeError 500.
        if not isinstance(envelope, dict) or not isinstance(envelope.get('message'), dict) \
                or not isinstance(envelope['message'].get('data'), str):
            raise ValueError('bad envelope shape')
        data = json.loads(base64.b64decode(envelope['message']['data'], validate=True))
        if not isinstance(data, dict):
            raise ValueError('bad envelope data shape')
        message_id = envelope['message'].get('messageId') or envelope['message'].get('message_id')
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, 'Bad Pub/Sub envelope') from None
    with request.app.state.sessions() as db:
        conn = next((c for c in platform.list_connections(db)
                     if c['kind'] == 'google' and c['identity'].lower() == str(data.get('emailAddress', '')).lower()), None)
        if conn is None:
            return {'ok': True, 'stored': 0, 'ignored': 'unknown mailbox'}
        return platform.receive_webhook(db, ctx, 'google', conn['id'], raw, dict(request.headers),
                                        message_id, payload=data)


@hooks.post('/hooks/microsoft/{connection_id}')
async def microsoft_hook(connection_id: str, request: Request):
    _local_or_404(request)
    validation = request.query_params.get('validationToken')
    if validation:
        return PlainTextResponse(validation[:200])
    raw = await request.body()
    try:
        payload = json.loads(raw or b'{}')
    except ValueError:
        raise HTTPException(400, 'Not JSON') from None
    # Shape first (gap-fix final): {"value":"x"} / 123 / ["x"] / [null]
    # crashed here with an unhandled AttributeError (500) before the
    # clientState verification ran. Malformed shape is a plain 400 and
    # files nothing; a well-shaped but unauthenticated notification is
    # still the verifier's 401 (including the empty list).
    value = payload.get('value') if isinstance(payload, dict) else None
    if not isinstance(value, list) or any(
            not isinstance(item, dict)
            or ('resourceData' in item and item['resourceData'] is not None
                and not isinstance(item['resourceData'], dict))
            for item in value):
        raise HTTPException(400, 'Bad notification')
    first = (value or [{}])[0]
    key = '%s:%s:%s' % (first.get('subscriptionId', ''), (first.get('resourceData') or {}).get('id', ''),
                        first.get('changeType', ''))
    with request.app.state.sessions() as db:
        try:
            return platform.receive_webhook(db, _ctx(request), 'microsoft', connection_id, raw,
                                            dict(request.headers), key, payload=payload)
        except platform.SignatureError:
            raise HTTPException(401, 'Bad signature') from None
        except platform.PlatformError as error:
            raise _fail(error) from None


@hooks.post('/hooks/forwarding/{connection_id}')
async def forwarding_hook(connection_id: str, request: Request):
    _local_or_404(request)
    raw = await request.body()
    if len(raw) > 1_000_000:
        raise HTTPException(413, 'Too large')
    try:
        payload = json.loads(raw or b'{}')
    except ValueError:
        raise HTTPException(400, 'Not JSON') from None
    # Shape first (sibling audit): a non-object payload, or non-text
    # fields, is a plain 400 — never an AttributeError 500 in the hook
    # or the filer. Signature verification still runs in the gateway.
    if not isinstance(payload, dict) or any(
            key in payload and payload[key] is not None and not isinstance(payload[key], str)
            for key in ('from', 'from_name', 'subject', 'body', 'message_id',
                        'in_reply_to', 'references', 'to')):
        raise HTTPException(400, 'Bad forwarding payload')
    key = payload.get('message_id') or hashlib.sha256(raw).hexdigest()
    with request.app.state.sessions() as db:
        try:
            return platform.receive_webhook(db, _ctx(request), 'forwarding', connection_id, raw,
                                            dict(request.headers), key, payload=payload)
        except platform.SignatureError:
            raise HTTPException(401, 'Bad signature') from None
        except platform.PlatformError as error:
            raise _fail(error) from None


@hooks.post('/hooks/platform/{kind}/{connection_id}')
async def generic_hook(kind: str, connection_id: str, request: Request):
    """Gateway entry for E2/E3/E4 providers that register a Provider."""
    _local_or_404(request)
    raw = await request.body()
    if len(raw) > 1_000_000:
        raise HTTPException(413, 'Too large')
    key = request.headers.get('x-idempotency-key') or hashlib.sha256(raw).hexdigest()
    with request.app.state.sessions() as db:
        try:
            return platform.receive_webhook(db, _ctx(request), kind, connection_id, raw,
                                            dict(request.headers), key)
        except platform.SignatureError:
            raise HTTPException(401, 'Bad signature') from None
        except platform.PlatformError as error:
            raise _fail(error) from None
