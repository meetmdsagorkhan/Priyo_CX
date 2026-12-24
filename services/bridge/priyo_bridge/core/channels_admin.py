"""Setup › Channels for the local core, and the public webhook receiver.

* ``/cx/core/channels`` (administrators): connection types and their fields, connections,
  connection check, webhook registration, switching on and off.
* ``/cx/core/config`` (administrators): the tunable settings in ``core/config.py``.
* ``/cx/channels/hooks/{key}`` (public, signed by the provider): messages and statuses in.

All of it answers 404 unless BRIDGE_CORE_BACKEND=local. Secrets go in once and are stored
encrypted; no route returns them.
"""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..db import utcnow
from ..native import mutation
from . import channels as ch
from . import config as tunables
from .mail_admin import _admin, _key
from .models import CoreChannelAccount, CoreChannelContact, CoreChannelEvent, CoreGroup

log = logging.getLogger('priyo.core.channels')

router = APIRouter(prefix='/cx/core')
hooks = APIRouter(prefix='/cx/channels/hooks')

MAX_HOOK_BODY = 1_000_000


class ConnectionIn(BaseModel):
    model_config = {'extra': 'forbid'}
    channel: str = Field(pattern='^(whatsapp|messenger|instagram|telegram|api)$')
    name: str = Field(min_length=1, max_length=120)
    group_id: int = Field(gt=0, strict=True)
    settings: dict = Field(default_factory=dict)
    secrets: dict = Field(default_factory=dict)


class ConnectionUpdate(BaseModel):
    model_config = {'extra': 'forbid'}
    name: str | None = Field(default=None, min_length=1, max_length=120)
    group_id: int | None = Field(default=None, gt=0, strict=True)
    settings: dict | None = None
    secrets: dict | None = None
    active: bool | None = None


class SettingIn(BaseModel):
    model_config = {'extra': 'forbid'}
    value: bool | int | str | list[int]


def _origin(request):
    return request.app.state.config.public_origin


def _json(request, db, account):
    return ch.account_json(account, _origin(request), _key(request.app.state.config))


def _get(db, account_id):
    account = db.get(CoreChannelAccount, account_id)
    if account is None:
        raise HTTPException(404, 'Not found')
    return account


@router.get('/channels')
def list_channels(request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(CoreChannelAccount).order_by(CoreChannelAccount.channel, CoreChannelAccount.id)))
        waiting = dict(db.execute(select(CoreChannelEvent.account_id, func.count()).where(CoreChannelEvent.state.in_(('new', 'failed')))
                                  .group_by(CoreChannelEvent.account_id)).all())
        items = [{**_json(request, db, row), 'events_waiting': waiting.get(row.id, 0)} for row in rows]
    return {'kinds': ch.kinds_json(), 'items': items, 'secret_key_configured': bool(_key(config)),
            'webhook_base': _origin(request).rstrip('/') + ch.HOOK_PATH}


@router.post('/channels', status_code=201, dependencies=[Depends(mutation)])
def create_channel(body: ConnectionIn, request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        # Idempotent save (D59): retrying the same connection (same
        # channel, name and department) updates it instead of duplicating.
        account = db.scalars(select(CoreChannelAccount).where(
            CoreChannelAccount.channel == body.channel,
            CoreChannelAccount.name == body.name.strip(),
            CoreChannelAccount.group_id == body.group_id)).first()
        if account is None:
            account = ch.new_account(body.channel, body.name.strip(), body.group_id)
        given = dict(body.secrets)
        made = None
        if body.channel == 'api' and not given.get('signing_secret') and _key(config):
            import secrets as _secrets
            made = given['signing_secret'] = 'apisec_' + _secrets.token_urlsafe(32)  # shown once, below
        try:
            account.settings = ch.clean_settings(body.channel, body.settings, existing=account.settings, partial=True)
            ch.write_secrets(account, _key(config), given)
        except ch.ChannelError as error:
            raise HTTPException(422, str(error)) from None
        db.add(account)
        db.commit()
        out = _json(request, db, account)
        return {**out, 'generated_secret': made} if made else out


@router.post('/channels/check', dependencies=[Depends(mutation)])
def check_unsaved_channel(body: ConnectionIn, request: Request):
    """Pre-save test connection (D57): ask the provider with the form's
    settings and secrets; save nothing."""
    config = _admin(request)
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        account = ch.new_account(body.channel, body.name.strip(), body.group_id)
        try:
            account.settings = ch.clean_settings(body.channel, body.settings,
                                                 existing=account.settings, partial=True)
            ch.write_secrets(account, _key(config), dict(body.secrets))
            return ch.check(db, account, _key(config))
        except ch.ChannelError as error:
            raise HTTPException(422, str(error)) from None



def _missing_tests(account):
    """Wave 2 gate: WhatsApp/Messenger/Instagram cannot be switched on
    through the legacy route until inbound + outbound tests pass (the
    panels own those tests). Returns the missing test names."""
    settings = account.settings or {}
    if account.channel == 'whatsapp':
        tests = settings.get('wa_tests') or {}
        inbound = bool(tests.get('inbound')) or bool(
            account.last_inbound_at and settings.get('connected_at')
            and account.last_inbound_at.isoformat().replace('+00:00', 'Z') >= settings['connected_at'])
        return [name for name, done in (('inbound test', inbound),
                                        ('outbound test', bool(tests.get('outbound')))) if not done]
    if account.channel in ('messenger', 'instagram'):
        test = (settings.get('connection') or {}).get('test') or {}
        return [name for name, done in (('inbound test', bool(test.get('inbound_at'))),
                                        ('outbound test', bool(test.get('outbound_at')))) if not done]
    return []

@router.put('/channels/{account_id}', dependencies=[Depends(mutation)])
def update_channel(account_id: int, body: ConnectionUpdate, request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        account = _get(db, account_id)
        if body.active and not account.active:
            # Gate before mutating anything: a refused switch-on saves nothing.
            missing = _missing_tests(account)
            if missing:
                raise HTTPException(422, 'Not live yet — still needed: ' + ', '.join(missing) +
                                    '. Finish the tests on its card in Setup › Channels, then switch it on.')
        try:
            if body.settings is not None:
                account.settings = ch.clean_settings(account.channel, body.settings, existing=account.settings, partial=True)
            if body.secrets:
                ch.write_secrets(account, _key(config), body.secrets)
        except ch.ChannelError as error:
            raise HTTPException(422, str(error)) from None
        if body.name is not None:
            account.name = body.name.strip()
        if body.group_id is not None:
            if db.get(CoreGroup, body.group_id) is None:
                raise HTTPException(422, 'Unknown department.')
            account.group_id = body.group_id
        if body.active is not None:
            if body.active:
                try:
                    gaps = ch.missing(account, _key(config))
                except ch.ChannelError:
                    raise HTTPException(422, 'The saved secrets cannot be read with this server\'s key. Enter them again.') from None
                if gaps:
                    raise HTTPException(422, 'Enter these before switching on: ' + ', '.join(gaps) + '.')
            account.active = body.active
        account.updated_at = utcnow()
        db.commit()
        return _json(request, db, account)


@router.post('/channels/{account_id}/check', dependencies=[Depends(mutation)])
def check_channel(account_id: int, request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        account = _get(db, account_id)
        try:
            result = ch.check(db, account, _key(config))
        except ch.ChannelError:
            result = {'ok': False, 'code': 'secret_unreadable', 'detail': 'The saved secrets cannot be read. Enter them again.'}
        account.last_check, account.last_check_at = result, utcnow()
        if result['ok'] and account.last_error.startswith('The provider rejected'):
            account.last_error = ''
        db.commit()
        return {**result, 'connection': _json(request, db, account)}


@router.post('/channels/{account_id}/register-webhook', dependencies=[Depends(mutation)])
def register(account_id: int, request: Request):
    config = _admin(request)
    with request.app.state.sessions() as db:
        account = _get(db, account_id)
        gaps = ch.missing(account, _key(config))
        if gaps:
            raise HTTPException(422, 'Enter these first: ' + ', '.join(gaps) + '.')
        url = _origin(request).rstrip('/') + ch.HOOK_PATH + account.webhook_key
        steps = ch.register_webhook(db, account, _key(config), url)
        account.updated_at = utcnow()
        db.commit()
        return {'steps': steps, 'ok': all(step['ok'] for step in steps), 'connection': _json(request, db, account)}


@router.post('/channels/{account_id}/delete', dependencies=[Depends(mutation)])
def delete_channel(account_id: int, request: Request):
    _admin(request)
    with request.app.state.sessions() as db:
        account = _get(db, account_id)
        used = db.scalar(select(func.count()).select_from(CoreChannelContact).where(CoreChannelContact.account_id == account.id))
        if used:
            raise HTTPException(409, 'This connection already has conversations. Switch it off instead; its history stays.')
        for event in db.scalars(select(CoreChannelEvent).where(CoreChannelEvent.account_id == account.id)):
            db.delete(event)
        from . import inboxes
        inboxes.forget(db, 'channel', account.id)
        db.delete(account)
        db.commit()
    return {'deleted': account_id}


@router.post('/channels/{account_id}/retry-events', dependencies=[Depends(mutation)])
def retry_events(account_id: int, request: Request):
    """Put failed messages of this connection back in line for filing (after fixing the cause)."""
    config = _admin(request)
    with request.app.state.sessions() as db:
        _get(db, account_id)
        rows = list(db.scalars(select(CoreChannelEvent).where(CoreChannelEvent.account_id == account_id, CoreChannelEvent.state == 'failed')))
        for row in rows:
            row.state, row.attempts, row.reason = 'new', 0, ''
        db.commit()
    ch.file_pending(request.app.state.sessions, _key(config), account_id=account_id)
    return {'requeued': len(rows)}


@router.get('/config')
def get_config(request: Request):
    _admin(request)
    with request.app.state.sessions() as db:
        return {'items': tunables.view(db)}


@router.put('/config/{key}', dependencies=[Depends(mutation)])
def put_config(key: str, body: SettingIn, request: Request):
    _admin(request)
    if key not in tunables.BY_KEY:
        raise HTTPException(404, 'Not found')
    with request.app.state.sessions() as db:
        try:
            value = tunables.put(db, key, body.value)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        db.commit()
    return {'key': key, 'value': value}


@router.post('/config/{key}/reset', dependencies=[Depends(mutation)])
def reset_config(key: str, request: Request):
    _admin(request)
    if key not in tunables.BY_KEY:
        raise HTTPException(404, 'Not found')
    from .models import CoreSetting
    with request.app.state.sessions() as db:
        row = db.get(CoreSetting, key)
        if row is not None:
            db.delete(row)
        db.commit()
    return {'key': key, 'value': tunables.BY_KEY[key]['default']}


# ------------------------------------------------------------------ public webhooks

def _hook_account(request, key):
    config = request.app.state.config
    if config.core_backend != 'local' or not key or len(key) > 64:
        raise HTTPException(404, 'Not found')
    with request.app.state.sessions() as db:
        account = db.scalar(select(CoreChannelAccount).where(CoreChannelAccount.webhook_key == key))
        if account is None:
            raise HTTPException(404, 'Not found')
        db.expunge(account)
    return config, account


@hooks.get('/{key}')
def verify_hook(key: str, request: Request):
    """Meta's subscription check: echo hub.challenge when the verify token matches."""
    _, account = _hook_account(request, key)
    params = request.query_params
    token = account.settings.get('verify_token')
    if (ch.KINDS[account.channel]['webhook'] != 'meta' or params.get('hub.mode') != 'subscribe' or not token
            or params.get('hub.verify_token') != token):
        raise HTTPException(403, 'Forbidden')
    return PlainTextResponse(params.get('hub.challenge', '')[:200])


@hooks.post('/{key}')
async def receive_hook(key: str, request: Request):
    config, account = _hook_account(request, key)
    master = _key(config)
    raw = await request.body()
    if len(raw) > MAX_HOOK_BODY:
        raise HTTPException(413, 'Too large')
    try:
        if ch.KINDS[account.channel]['webhook'] == 'meta':
            good = ch.verify_meta(account, master, raw, request.headers.get('x-hub-signature-256', ''))
        elif account.channel == 'api':
            good = ch.verify_api(account, master, raw, request.headers.get('x-priyo-signature', ''), request.headers.get('x-priyo-timestamp', ''))
        else:
            good = ch.verify_telegram(account, master, request.headers.get('x-telegram-bot-api-secret-token', ''))
    except ch.ChannelError:
        raise HTTPException(503, 'Not configured') from None
    if not good:
        raise HTTPException(401, 'Bad signature')
    if not account.active:
        if account.channel == 'api':  # your own system should know: nothing was kept
            raise HTTPException(409, 'This API channel is switched off in Setup › Channels. Nothing was kept.')
        return {'ok': True, 'stored': 0}  # switched off: acknowledged so the provider does not retry, nothing kept
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, 'Not JSON') from None
    events = ch.parse(account, payload)
    if account.channel == 'api' and not events:
        raise HTTPException(422, 'Expected {"contact": {"id": ...}, "message": {"id": ..., "text": ...}}.')
    with request.app.state.sessions() as db:
        stored = ch.store_events(db, account, events)
        db.commit()  # kept before filing: a filing failure never loses a message
    if stored:
        try:
            ch.file_pending(request.app.state.sessions, master, account_id=account.id)
        except Exception:  # the worker files what is left
            log.exception('core_channel_inline_file_failed account=%s', account.id)
    return {'ok': True, 'stored': stored}
