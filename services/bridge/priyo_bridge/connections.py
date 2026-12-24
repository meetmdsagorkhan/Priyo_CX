"""Connection manager (Increment 12): per-channel connect / disconnect /
health / status.

One stored record per channel (``WorkspaceRecord`` kind
``channel_connection``, id ``conn-<channel>``). A record holds
configuration only — never a secret value. If a live provider needs a
secret, the record holds ``secret_ref``: the *name* of the secret in
the operator secret store (an environment-variable-style name such as
``WHATSAPP_ACCESS_TOKEN``). A value that does not look like a
reference name is rejected, so a pasted token can never land in the
record or in code.

Connection states:

* ``not_connected`` — nothing configured (default for every channel).
* ``connected_test`` — connected on the in-memory ``test-fake``
  transport. No provider was contacted; nothing here is live.
* ``via_native`` — Zammad 7.3.0 owns the channel. The bridge records
  the fact; it cannot confirm native health.
* ``pending_live`` — a live connection was requested but no live
  provider call was made and no live qualification exists. The
  channel stays disabled until the user supplies credentials and a
  live qualification run passes.
* ``disabled`` — an operator disconnected the channel.

Health is operator-visible only: ``ok`` (test transport answering),
``degraded`` (connected but the last check reported a problem),
``down`` (configured and failing), ``unknown`` (not connected, native
— the bridge cannot check it — or pending live). Health never claims
a live provider is reachable.

Increment 23: ``require_test_connected`` is the shared gate for
Social (``social.py``) and the IM hub (``im_hub.py``). A brand account
may only link, and a post / IM reply may only send, while the channel
is ``connected_test`` and enabled. A live request still lands on
``pending_live`` (disabled) and is refused here.
"""
import re
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .channel_registry import CHANNELS, inventory_summary
from .db import WorkspaceRecord
from .domain import StrictModel
from .native import manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/connections')

CONNECTION_KIND = 'channel_connection'
# Statuses a connection record may hold.
CONNECTION_STATUSES = ('not_connected', 'connected_test', 'via_native', 'pending_live', 'disabled', 'error')
HEALTH_STATUSES = ('ok', 'degraded', 'down', 'unknown')
TRANSPORTS = ('test-fake', 'native', 'live')

# A secret reference is a name, never a value: starts with a letter,
# letters/digits/underscore only, 3-120 chars. Real tokens contain
# other characters or fail this shape, so they are rejected here.
SECRET_REF_PATTERN = re.compile(r'^[A-Za-z][A-Za-z0-9_]{2,119}$')


class LiveNotQualified(Exception):
    """A live connection was requested. No live provider call exists yet."""


def connection_record_id(channel):
    return 'conn-%s' % channel


def default_connection(channel):
    """The unconfigured record for a channel, from the registry."""
    entry = CHANNELS[channel]
    return {
        'channel': channel,
        'label': entry['label'],
        'status': 'not_connected',
        'health': 'unknown',
        'health_reason': 'Not connected. No provider has been contacted.',
        'transport': entry['transport'],
        'live_qualified': False,
        'account_label': None,
        'secret_ref': None,
        'webhook_configured': False,
        'enabled': False,
    }


def connect_decision(channel, transport, account_label=None, secret_ref=None, webhook_configured=False):
    """Pure connect decision. Returns the stored record dict.

    ``live`` transport always raises :class:`LiveNotQualified`: the
    caller stores the request as ``pending_live`` (disabled) instead
    of claiming a connection. ``native`` is allowed only for channels
    Zammad owns. ``test-fake`` is allowed only for channels with a
    bridge adapter.
    """
    if channel not in CHANNELS:
        raise ValueError('Unknown channel: %r.' % (channel,))
    entry = CHANNELS[channel]
    if secret_ref is not None and not SECRET_REF_PATTERN.match(secret_ref):
        raise ValueError('The secret name must be the name of a secret in the operator secret store (e.g. WHATSAPP_ACCESS_TOKEN), never a secret value.')
    if transport == 'live':
        raise LiveNotQualified(
            'Live %s is not connected: no live provider call exists and no live qualification has run. '
            'Supply the credentials listed in docs/CHANNEL_MATRIX.md and a live qualification will be scheduled.' % entry['label'])
    if transport == 'native':
        if entry['transport'] != 'native':
            raise ValueError('%s has no Priyo Helpdesk transport. Use test-fake, or supply live credentials.' % entry['label'])
        return {**default_connection(channel), 'status': 'via_native', 'health': 'unknown',
                'health_reason': 'Priyo Helpdesk owns this channel; the bridge cannot confirm native health. Check Channels in Priyo Helpdesk admin.',
                'transport': 'native', 'account_label': account_label, 'secret_ref': secret_ref,
                'webhook_configured': webhook_configured, 'enabled': True}
    if transport == 'test-fake':
        from .channel_registry import ADAPTER_CHANNELS
        if channel not in ADAPTER_CHANNELS:
            raise ValueError('%s has no test transport adapter. Live connection is not implemented.' % entry['label'])
        return {**default_connection(channel), 'status': 'connected_test', 'health': 'ok',
                'health_reason': 'Test transport only. The in-memory fake transport answered; no live provider was contacted.',
                'transport': 'test-fake', 'account_label': account_label, 'secret_ref': secret_ref,
                'webhook_configured': webhook_configured, 'enabled': True}
    raise ValueError('Unknown transport: %r.' % (transport,))


def health_for(record, now=None):
    """Health snapshot for one stored (or default) connection record."""
    moment = now or datetime.now(timezone.utc)
    return {
        'channel': record['channel'],
        'label': record['label'],
        'status': record['status'],
        'health': record['health'],
        'health_reason': record['health_reason'],
        'transport': record['transport'],
        'live_qualified': record['live_qualified'],
        'enabled': record['enabled'],
        'account_label': record['account_label'],
        'webhook_configured': record['webhook_configured'],
        'checked_at': moment.isoformat().replace('+00:00', 'Z'),
    }


def load_connections(db):
    """All stored connection records, keyed by channel."""
    rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == CONNECTION_KIND)))
    return {row.data['channel']: row for row in rows}


def connection_view(channel, stored_row=None):
    record = dict(stored_row.data) if stored_row is not None else default_connection(channel)
    return health_for(record)


def require_test_connected(db, channel):
    """Return the stored connection record for a channel connected on
    the test transport, or raise ValueError.

    Shared gate for Social (``social.py``) and the IM hub
    (``im_hub.py``): a brand account may only link, and a post or IM
    reply may only send, while the channel is ``connected_test`` and
    enabled. Anything else — not connected, native, pending live,
    disabled — is refused before any send is attempted, so a missing
    or unqualified connection can never look like a sent message.
    """
    if channel not in CHANNELS:
        raise ValueError('Unknown channel: %r.' % (channel,))
    row = db.get(WorkspaceRecord, connection_record_id(channel))
    record = dict(row.data) if row is not None else default_connection(channel)
    if record.get('status') != 'connected_test' or not record.get('enabled'):
        raise ValueError(
            'Channel %s is not connected on the test transport (status: %s). '
            'Connect it on test-fake before linking an account or sending.' % (
                channel, record.get('status')))
    return record


class ConnectionConnect(StrictModel):
    transport: str = Field(pattern='^(test-fake|native|live)$')
    account_label: str | None = Field(default=None, min_length=2, max_length=120)
    # Name of the secret in the operator secret store, e.g. WHATSAPP_ACCESS_TOKEN. Never a secret value.
    secret_ref: str | None = Field(default=None, max_length=120)
    webhook_configured: bool = False


def _save(db, channel, record, author_id):
    row_id = connection_record_id(channel)
    row = db.get(WorkspaceRecord, row_id)
    if row is None:
        row = WorkspaceRecord(id=row_id, kind=CONNECTION_KIND, group_id=0, ticket_id=None, author_id=author_id, data=record)
        db.add(row)
    else:
        row.data = record
        row.author_id = author_id
    db.commit()
    return row


@router.get('')
def list_connections(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        stored = load_connections(db)
    return {'items': [connection_view(channel, stored.get(channel)) for channel in CHANNELS],
            'summary': inventory_summary()}


@router.get('/health')
def health_report(request: Request, user=Depends(manager)):
    """Operator health report for every channel. No live provider is contacted."""
    with request.app.state.sessions() as db:
        stored = load_connections(db)
    items = [connection_view(channel, stored.get(channel)) for channel in CHANNELS]
    counts = {}
    for item in items:
        counts[item['health']] = counts.get(item['health'], 0) + 1
    return {
        'generated_at': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'summary': {**inventory_summary(), 'health_counts': counts},
        'live_connected': [item['channel'] for item in items if item['live_qualified']],
        'items': items,
    }


@router.get('/{channel}')
def get_connection(channel: str, request: Request, user=Depends(manager)):
    if channel not in CHANNELS:
        raise HTTPException(404, 'Unknown channel: %s.' % channel)
    with request.app.state.sessions() as db:
        stored = load_connections(db)
    return connection_view(channel, stored.get(channel))


@router.post('/{channel}/connect', dependencies=[Depends(manager), Depends(mutation)])
def connect_channel(channel: str, payload: ConnectionConnect, request: Request, user=Depends(manager)):
    if channel not in CHANNELS:
        raise HTTPException(404, 'Unknown channel: %s.' % channel)
    try:
        record = connect_decision(channel, payload.transport, payload.account_label, payload.secret_ref, payload.webhook_configured)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except LiveNotQualified as error:
        # Record the request as pending_live (disabled) — never as connected.
        record = {**default_connection(channel), 'status': 'pending_live', 'health': 'unknown',
                  'health_reason': 'Live connection requested but not qualified. No provider was contacted.',
                  'transport': 'live', 'account_label': payload.account_label, 'secret_ref': payload.secret_ref,
                  'webhook_configured': payload.webhook_configured, 'enabled': False}
        with request.app.state.sessions() as db:
            _save(db, channel, record, user.id)
        raise HTTPException(501, str(error)) from None
    with request.app.state.sessions() as db:
        _save(db, channel, record, user.id)
    return health_for(record)


@router.post('/{channel}/disconnect', dependencies=[Depends(manager), Depends(mutation)])
def disconnect_channel(channel: str, request: Request, user=Depends(manager)):
    if channel not in CHANNELS:
        raise HTTPException(404, 'Unknown channel: %s.' % channel)
    with request.app.state.sessions() as db:
        stored = load_connections(db)
        record = dict(stored[channel].data) if channel in stored else default_connection(channel)
        record.update({'status': 'disabled', 'health': 'unknown',
                       'health_reason': 'Disconnected by an operator. No provider is contacted.',
                       'enabled': False})
        _save(db, channel, record, user.id)
    return health_for(record)


@router.post('/{channel}/check', dependencies=[Depends(manager), Depends(mutation)])
def check_channel(channel: str, request: Request, user=Depends(manager)):
    """Re-check one channel's health. Only the test transport can be
    checked by the bridge (it answers in memory); native and pending
    channels report ``unknown`` with the reason — the bridge never
    claims a live check it did not perform."""
    if channel not in CHANNELS:
        raise HTTPException(404, 'Unknown channel: %s.' % channel)
    with request.app.state.sessions() as db:
        stored = load_connections(db)
    record = dict(stored[channel].data) if channel in stored else default_connection(channel)
    if record['status'] == 'connected_test':
        record['health'] = 'ok'
        record['health_reason'] = 'Test transport only. The in-memory fake transport answered; no live provider was contacted.'
    elif record['status'] == 'via_native':
        record['health'] = 'unknown'
        record['health_reason'] = 'Priyo Helpdesk owns this channel; the bridge cannot confirm native health. Check Channels in Priyo Helpdesk admin.'
    elif record['status'] == 'pending_live':
        record['health'] = 'unknown'
        record['health_reason'] = 'Live connection requested but not qualified. No provider was contacted.'
    else:
        record['health'] = 'unknown'
        record['health_reason'] = 'Not connected. No provider is contacted.'
    with request.app.state.sessions() as db:
        _save(db, channel, record, user.id)
    return health_for(record)
