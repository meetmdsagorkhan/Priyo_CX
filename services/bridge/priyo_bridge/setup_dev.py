"""Setup — Developer space (Increment 26, GAP-MAP §16i).

Generic OAuth connections store, custom-function definitions, webhook
admin, mobile config and the installed-extensions list.

Boundaries, stated plainly:
* Connections here are GENERIC third-party API connections (the Zoho
  Connections equivalent). Channel connections live in inc-12's
  connections.py and are not duplicated — this store holds a different
  record kind and a different purpose.
* Functions are DEFINITIONS ONLY. Code is stored as text and never
  executed by the bridge — there is no Deluge/serverless runtime, and
  the test-run endpoint refuses with 501. Scheduled execution belongs
  to inc-25's Schedules.
* Outgoing webhooks (round 2.9) are really sent, by the worker, only when
  Setup › Channels › Advanced › Webhooks is switched on (webhooks_out.py).
  A test ping is queued like any delivery and shows in the delivery log;
  it is never sent from the web request.
* Extensions here list what is INSTALLED (the register/toggle store
  from migrations.py). The marketplace browse/install surface is
  inc-27's registry — this module does not duplicate it.
* There is no API credit/usage metering here: the bridge API exists,
  but no OAuth app management, credit dashboard or usage alerts are
  built. That stays an honest PARTIAL.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp
from .setup_common import (
    SECRET_REF_RE, create_named, get_named, get_singleton, list_kind,
    put_singleton, soft_delete, update_named,
)

router = APIRouter(prefix='/cx/desk/setup/dev')

WEBHOOK_EVENTS = ['ticket.created', 'ticket.updated', 'ticket.resolved', 'ticket.closed',
                  'customer.created', 'comment.added', 'sla.breached', 'article.published']
INBOUND_CHANNELS = ['email', 'whatsapp', 'messenger', 'instagram', 'telegram', 'sms',
                    'facebook', 'phone', 'webform']


class GenericConnectionPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    provider: str = Field(min_length=2, max_length=80)
    auth_type: str = Field(default='oauth2', pattern='^(oauth2|api_key|basic|none)$')
    base_url: str = Field(default='', max_length=300)
    scopes: list[str] = Field(default_factory=list, max_length=50)
    secret_ref: str = Field(default='', max_length=120)


class FunctionPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    trigger: str = Field(default='manual', pattern='^(manual|ticket_created|ticket_updated|scheduled)$')
    description: str = Field(default='', max_length=500)
    code: str = Field(default='', max_length=20000)
    active: bool = True


class WebhookSubscriptionPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    url: str = Field(min_length=10, max_length=500)
    events: list[str] = Field(default_factory=list, max_length=20)
    secret_ref: str = Field(default='', max_length=120)
    active: bool = True
    include_text: bool = False  # round 2.9: message text in comment.added (off: ids only)


class MobilePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    app_name: str = Field(default='Priyo CX', max_length=80)
    deep_link_scheme: str = Field(default='priyo', max_length=40)
    push_provider: str = Field(default='none', pattern='^(none|fcm|apns)$')
    android_package: str = Field(default='', max_length=120)
    ios_bundle_id: str = Field(default='', max_length=120)
    enabled: bool = False


def _check_secret_ref(secret_ref):
    if secret_ref and not SECRET_REF_RE.fullmatch(secret_ref):
        raise HTTPException(422, 'The secret name must name a secret in the operator secret store '
                                 '(e.g. WHATSAPP_ACCESS_TOKEN) — never paste a secret value.')


# --- Generic connections ------------------------------------------------------

@router.get('/connections')
def list_generic_connections(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_generic_connections', group_id),
                'note': 'Generic third-party API connections. Channel connections live under /cx/connections (inc-12).'}


@router.post('/connections', status_code=201, dependencies=[Depends(mutation)])
def create_generic_connection(payload: GenericConnectionPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _check_secret_ref(payload.secret_ref)
    if payload.base_url and not payload.base_url.startswith('https://'):
        raise HTTPException(422, 'base_url must be an https:// URL.')
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['status'] = 'not_connected'
        return create_named(db, 'setup_generic_connections', payload.group_id, user, payload.name,
                            data, 'setup.generic_connection_created')


@router.put('/connections/{conn_id}', dependencies=[Depends(mutation)])
def update_generic_connection(conn_id: str, payload: GenericConnectionPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _check_secret_ref(payload.secret_ref)
    if payload.base_url and not payload.base_url.startswith('https://'):
        raise HTTPException(422, 'base_url must be an https:// URL.')
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_generic_connections', conn_id, payload.group_id, user)
        data = payload.model_dump(exclude={'group_id'})
        data['status'] = (row.data or {}).get('status', 'not_connected')
        return update_named(db, 'setup_generic_connections', conn_id, payload.group_id, user,
                            data, 'setup.generic_connection_updated')


class GenericConnectPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    mode: str = Field(default='test', pattern='^(test|live)$')


@router.post('/connections/{conn_id}/connect', dependencies=[Depends(mutation)])
def connect_generic(conn_id: str, payload: GenericConnectPayload, request: Request, user=Depends(manager)):
    """Connect a generic connection. ``live`` is refused with 501 — live
    qualification needs operator-supplied credentials and an approved
    destination, exactly like inc-12 channel connections."""
    group_id = payload.group_id
    mode = payload.mode
    user.group(group_id, write=True)
    if mode == 'live':
        raise HTTPException(501, 'Live connection is not available. Record the credential name and '
                                 'qualify it with the operator first.')
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_generic_connections', conn_id, group_id, user)
        data = dict(row.data or {})
        data['status'] = 'connected_test'
        return update_named(db, 'setup_generic_connections', conn_id, group_id, user,
                            data, 'setup.generic_connection_connected_test')


@router.post('/connections/{conn_id}/disconnect', dependencies=[Depends(mutation)])
def disconnect_generic(conn_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_generic_connections', conn_id, group_id, user)
        data = dict(row.data or {})
        data['status'] = 'disabled'
        return update_named(db, 'setup_generic_connections', conn_id, group_id, user,
                            data, 'setup.generic_connection_disconnected')


@router.post('/connections/{conn_id}/delete', dependencies=[Depends(mutation)])
def delete_generic_connection(conn_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_generic_connections', conn_id, group_id, user,
                           'setup.generic_connection_deleted')


# --- Functions (definitions only — never executed) ------------------------------

@router.get('/functions')
def list_functions(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_functions', group_id),
                'note': 'Function definitions only. The bridge never executes stored code; '
                        'scheduled runs belong to the automation increment.'}


@router.post('/functions', status_code=201, dependencies=[Depends(mutation)])
def create_function(payload: FunctionPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['version'] = 1
        return create_named(db, 'setup_functions', payload.group_id, user, payload.name,
                            data, 'setup.function_created')


@router.put('/functions/{function_id}', dependencies=[Depends(mutation)])
def update_function(function_id: str, payload: FunctionPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_functions', function_id, payload.group_id, user)
        data = payload.model_dump(exclude={'group_id'})
        data['version'] = int((row.data or {}).get('version', 1)) + 1
        return update_named(db, 'setup_functions', function_id, payload.group_id, user,
                            data, 'setup.function_updated')


class DevGroupPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)


@router.post('/functions/{function_id}/test-run', dependencies=[Depends(mutation)])
def test_run_function(function_id: str, payload: DevGroupPayload, request: Request, user=Depends(manager)):
    """Refused by design: there is no function runtime to run against."""
    group_id = payload.group_id
    user.group(group_id, write=True)
    with request.app.state.sessions() as db:
        get_named(db, 'setup_functions', function_id, group_id, user)
    raise HTTPException(501, 'Functions are definitions only — no runtime exists to execute them. '
                             'Execution is the automation increment\'s work, not this page\'s.')


@router.post('/functions/{function_id}/delete', dependencies=[Depends(mutation)])
def delete_function(function_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_functions', function_id, group_id, user, 'setup.function_deleted')


# --- Webhooks -------------------------------------------------------------------

def _webhooks_state(request, db):
    from . import webhooks_out
    local = request.app.state.config.core_backend == 'local'
    return {'sent_events': list(webhooks_out.SENT_EVENTS), 'local_core': local,
            'switched_on': bool(local and webhooks_out.enabled(db)),
            'secret_key_configured': bool(_master_key(request))}


def _master_key(request):
    config = request.app.state.config
    return config.core_secret_key.get_secret_value() if getattr(config, 'core_secret_key', None) else ''


def _check_webhook(payload):
    _check_secret_ref(payload.secret_ref)
    if not payload.url.startswith('https://'):
        raise HTTPException(422, 'Webhook URLs must be https://.')
    for event in payload.events:
        if event not in WEBHOOK_EVENTS:
            raise HTTPException(422, f'Unknown webhook event: {event}.')


@router.get('/webhooks/subscriptions')
def list_webhook_subscriptions(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    from .webhooks_out import public_view
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': [public_view(i) for i in list_kind(db, 'setup_webhook_subscriptions', group_id)],
                'events': WEBHOOK_EVENTS, **_webhooks_state(request, db)}


@router.post('/webhooks/subscriptions', status_code=201, dependencies=[Depends(mutation)])
def create_webhook_subscription(payload: WebhookSubscriptionPayload, request: Request, user=Depends(manager)):
    from .webhooks_out import new_secret, public_view
    user.group(payload.group_id, write=True)
    _check_webhook(payload)
    plain, stored = new_secret(_master_key(request))
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['deliveries'] = 0
        if stored:
            data['signing_secret_enc'] = stored
        created = create_named(db, 'setup_webhook_subscriptions', payload.group_id, user, payload.name,
                               data, 'setup.webhook_subscription_created')
    return {**public_view(created), 'signing_secret': plain}  # shown this once


@router.put('/webhooks/subscriptions/{sub_id}', dependencies=[Depends(mutation)])
def update_webhook_subscription(sub_id: str, payload: WebhookSubscriptionPayload, request: Request, user=Depends(manager)):
    from .webhooks_out import public_view
    user.group(payload.group_id, write=True)
    _check_webhook(payload)
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_webhook_subscriptions', sub_id, payload.group_id, user, write=True)
        data = {**(row.data or {}), **payload.model_dump(exclude={'group_id'})}
        return public_view(update_named(db, 'setup_webhook_subscriptions', sub_id, payload.group_id, user, data,
                                        'setup.webhook_subscription_updated'))


@router.post('/webhooks/subscriptions/{sub_id}/secret', dependencies=[Depends(mutation)])
def new_webhook_secret(sub_id: str, payload: DevGroupPayload, request: Request, user=Depends(manager)):
    """A new signing secret, shown once; the old one stops working at once."""
    from .webhooks_out import new_secret
    user.group(payload.group_id, write=True)
    plain, stored = new_secret(_master_key(request))
    if not stored:
        raise HTTPException(409, 'The server has no core secret key (BRIDGE_CORE_SECRET_KEY), so no signing secret can be stored.')
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_webhook_subscriptions', sub_id, payload.group_id, user, write=True)
        update_named(db, 'setup_webhook_subscriptions', sub_id, payload.group_id, user,
                     {**(row.data or {}), 'signing_secret_enc': stored}, 'setup.webhook_secret_replaced')
    return {'subscription_id': sub_id, 'signing_secret': plain}


@router.get('/webhooks/subscriptions/{sub_id}/deliveries')
def webhook_deliveries(sub_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    from .webhooks_out import deliveries
    user.group(group_id)
    with request.app.state.sessions() as db:
        get_named(db, 'setup_webhook_subscriptions', sub_id, group_id, user)
        return {'items': deliveries(db, sub_id)}


@router.post('/webhooks/deliveries/{delivery_id}/resend', dependencies=[Depends(mutation)])
def resend_webhook_delivery(delivery_id: str, payload: DevGroupPayload, request: Request, user=Depends(manager)):
    from .webhooks_out import DELIVERY, enabled, resend
    from .workspace import audit
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, delivery_id)
        if row is None or row.kind != DELIVERY or row.group_id != payload.group_id:
            raise HTTPException(404, 'Delivery not found.')
        if (row.data or {}).get('status') not in ('failed', 'uncertain'):
            raise HTTPException(409, 'Only a failed or uncertain delivery can be sent again.')
        if not enabled(db):
            raise HTTPException(409, 'Webhooks are switched off (Setup › Channels › Advanced › Webhooks).')
        resend(db, row)
        audit(db, row, user, 'setup.webhook_delivery_resent', {'delivery_id': delivery_id})
    return {'delivery_id': delivery_id, 'status': 'queued'}


@router.post('/webhooks/subscriptions/{sub_id}/test', dependencies=[Depends(mutation)])
def test_webhook_subscription(sub_id: str, payload: DevGroupPayload, request: Request, user=Depends(manager)):
    group_id = payload.group_id
    """Queue a ping (event "ping"); the worker sends it and the delivery log shows the answer.

    Without the helpdesk switch, or outside the local core, nothing is queued and the answer says why.
    Queued is not delivered: the result is only in the delivery log.
    """
    from .webhooks_out import enabled, queue_ping
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = get_named(db, 'setup_webhook_subscriptions', sub_id, group_id, user)
        data = row.data or {}
        if request.app.state.config.core_backend != 'local':
            reason = 'Webhooks are sent only by Priyo\'s own core.'
        elif not enabled(db):
            reason = 'Webhooks are switched off (Setup › Channels › Advanced › Webhooks).'
        elif not data.get('active'):
            reason = 'This subscription is switched off.'
        elif not data.get('signing_secret_enc'):
            reason = 'This subscription has no signing secret yet: create one first.'
        else:
            reason = ''
        delivery_id = None if reason else queue_ping(db, row)
    return {'subscription_id': sub_id, 'url': data.get('url'), 'events': data.get('events'),
            'test': 'refused' if reason else 'queued', 'delivered': False, 'delivery_id': delivery_id,
            'note': reason or 'A ping was queued. Its answer appears in the delivery log within a few seconds.'}


@router.post('/webhooks/subscriptions/{sub_id}/delete', dependencies=[Depends(mutation)])
def delete_webhook_subscription(sub_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_webhook_subscriptions', sub_id, group_id, user,
                           'setup.webhook_subscription_deleted')


@router.get('/webhooks/inbound')
def list_inbound_webhooks(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """Inbound receivers: one HMAC-verified endpoint per channel.

    The receiver itself is webhooks.py (signature + dedup). This page
    documents the receivers and shows recent inbound webhook audit
    entries; it does not create a new receiver.
    """
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'webhook_event')
            .order_by(WorkspaceRecord.created_at.desc()).limit(20)))
    return {'receivers': [{'channel': channel, 'endpoint': f'/cx/webhooks/{channel}',
                           'verification': 'HMAC-SHA256/SHA1 + dedup'} for channel in INBOUND_CHANNELS],
            'recent_events': [{'id': r.id, 'data': r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


# --- Mobile ----------------------------------------------------------------------

@router.get('/mobile')
def get_mobile(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_mobile', group_id)
    return saved['data'] if saved else {
        'app_name': 'Priyo CX', 'deep_link_scheme': 'priyo', 'push_provider': 'none',
        'android_package': '', 'ios_bundle_id': '', 'enabled': False}


@router.put('/mobile', dependencies=[Depends(mutation)])
def put_mobile(payload: MobilePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.enabled and payload.push_provider == 'none':
        raise HTTPException(422, 'Enable push by choosing a push provider first (FCM or APNs).')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_mobile', payload.group_id, user,
                              payload.model_dump(exclude={'group_id'}), 'setup.mobile_updated')
    return saved['data']


# --- Extensions (installed list; marketplace is inc-27) ---------------------------

@router.get('/extensions')
def list_extensions(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'integration_apps')))
    items = [{'id': r.id, 'data': r.data, 'created_at': timestamp(r.created_at)} for r in rows]
    return {'items': items,
            'note': 'Installed extensions only — the register/toggle store from migrations.py. '
                    'Browsing and installing new extensions is the ecosystem increment\'s marketplace.'}
