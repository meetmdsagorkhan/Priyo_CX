"""Channel platform (Wave 2, E1): the contract E2/E3/E4 build against.

One connection record per connected account/Page/number, an encrypted
token vault, an audit log, a webhook gateway (signature verification,
idempotency, retry queue with backoff, dead-letter + replay, per-message
delivery log) and honest test mode: a connection is ``not_live`` until an
inbound *and* an outbound test pass, then ``connected``.

Storage note for the coordinator: records live in ``workspace_records``
(JSON) so Wave 2 needs no schema-revision bump while four engineers work
in parallel. Secrets are never in the connection record: the vault row
holds AES-GCM ciphertext (``core.security`` + BRIDGE_CORE_SECRET_KEY),
base64-wrapped for JSON. No API returns a secret value; logs never carry
one. A later migration can lift these rows into typed tables unchanged.

Provider contract (E2 SendGrid/SMTP, E3 WhatsApp, E4 Messenger/Instagram):
register a :class:`Provider` with ``register_provider`` —

* ``verify(headers, raw, connection, secrets) -> bool`` signature check
* ``handle(db, connection, payload, ctx) -> dict`` file one webhook payload
* ``send_test(db, connection, secrets, to, code, ctx) -> dict`` outbound test
* ``disconnect(db, connection, secrets, ctx) -> None`` revoke + unsubscribe
* optional ``reconnect(db, connection, ctx) -> dict`` (e.g. an OAuth URL)

``ctx`` is a :class:`PlatformContext` (master key, config, transports).
Handlers raise :class:`RetryableError` for transient failures; anything
else counts as a failed attempt too, and after ``MAX_ATTEMPTS`` the event
is dead-lettered for replay from Setup.
"""
import base64
import hashlib
import hmac
import json
import logging
import secrets as _secrets
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select

from ..db import WorkspaceRecord, utcnow
from .security import decrypt, encrypt

log = logging.getLogger('priyo.core.channel_platform')

KINDS = ('google', 'microsoft', 'forwarding', 'sendgrid', 'smtp', 'whatsapp', 'messenger', 'instagram')
STATUSES = ('connected', 'degraded', 'disconnected', 'not_live')
MAX_ATTEMPTS = 5
VAULT_PURPOSE = 'core.channel_vault'

CONN, VAULT, AUDIT, HOOK, DELIVERY = 'chan_conn', 'chan_vault', 'chan_audit', 'chan_hook', 'chan_deliv'


class PlatformError(Exception):
    """Plain-language failure with the fix the admin should take."""

    def __init__(self, message, fix='', code='platform_error'):
        super().__init__(message)
        self.message, self.fix, self.code = message, fix, code


class SignatureError(PlatformError):
    def __init__(self, provider):
        super().__init__('The %s webhook signature did not verify, so the message was rejected.' % provider,
                         'Check the signing secret in the provider dashboard matches the one shown when this connection was created.',
                         'bad_signature')


class RetryableError(Exception):
    pass


@dataclass
class PlatformContext:
    master_key: str = ''
    config: object = None
    transports: dict = field(default_factory=dict)  # kind -> transport (fakes in tests)
    dns_resolver: object = None  # callable(name) -> list[str] TXT records


@dataclass
class Provider:
    kind: str
    verify: object = None        # (headers, raw, connection, secrets, ctx) -> bool
    handle: object = None        # (db, connection, payload, ctx) -> dict
    send_test: object = None     # (db, connection, secrets, to, code, ctx) -> dict
    disconnect: object = None    # (db, connection, secrets, ctx) -> None
    reconnect: object = None     # (db, connection, ctx) -> dict


PROVIDERS = {}


def register_provider(provider):
    PROVIDERS[provider.kind] = provider
    return provider


def _iso(value):
    return value.isoformat().replace('+00:00', 'Z') if value else None


def _new_id(prefix):
    return prefix + _secrets.token_hex(10)  # <= 32 chars, the workspace_records id width


# ------------------------------------------------------------------ records

def _put(db, kind, row_id, data, author_id=0):
    row = db.get(WorkspaceRecord, row_id)
    if row is None:
        row = WorkspaceRecord(id=row_id, kind=kind, group_id=0, ticket_id=None, author_id=author_id, data=data)
        db.add(row)
    else:
        row.data = data
        row.updated_at = utcnow()
    db.flush()
    return row


def _rows(db, kind):
    return list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == kind)))


def create_connection(db, kind, identity, group_id, connected_by, meta=None):
    if kind not in KINDS:
        raise PlatformError('Unknown channel kind: %s.' % kind, code='unknown_kind')
    now = _iso(utcnow())
    data = {
        'id': _new_id('cc-'), 'kind': kind, 'status': 'not_live', 'identity': identity,
        'group_id': group_id, 'connected_by': connected_by, 'connected_at': now,
        'last_event_at': None, 'last_error': None, 'health': 'unknown',
        'test': {'inbound': False, 'outbound': False, 'inbound_at': None, 'outbound_at': None},
        'meta': meta or {}, 'created_at': now, 'updated_at': now,
    }
    _put(db, CONN, data['id'], data, author_id=connected_by or 0)
    audit(db, data['id'], 'connect', connected_by, {'kind': kind, 'identity': identity})
    return data


def get_connection(db, connection_id):
    row = db.get(WorkspaceRecord, connection_id or '')
    return dict(row.data) if row is not None and row.kind == CONN else None


def list_connections(db):
    items = [dict(r.data) for r in _rows(db, CONN)]
    return sorted(items, key=lambda c: (c['kind'], c['created_at']))


def save_connection(db, data):
    data = dict(data)
    data['updated_at'] = _iso(utcnow())
    data['health'] = health_of(data)
    _put(db, CONN, data['id'], data, author_id=data.get('connected_by') or 0)
    return data


# A live-blocker keeps a connection not_live even after its tests pass
# (e.g. Google without a Pub/Sub watch: sending works, but no future
# inbound will arrive, so claiming live would be a lie). Providers set
# meta['live_blocker'] = {code, message, fix}; watch_status
# 'not_configured' is honoured directly so older records are gated too.
WATCH_BLOCKER = {
    'code': 'watch_not_configured',
    'message': 'New-mail alerts are not switched on for this mailbox yet, so new mail will not arrive by itself.',
    'fix': 'An administrator sets BRIDGE_GOOGLE_PUBSUB_TOPIC, then use Reconnect.',
}


def live_blocker(conn):
    meta = conn.get('meta') or {}
    blocker = meta.get('live_blocker')
    if isinstance(blocker, dict) and blocker.get('code'):
        return blocker
    if meta.get('watch_status') == 'not_configured':
        return WATCH_BLOCKER
    return None


def health_of(conn):
    if conn['status'] == 'connected':
        return 'ok'
    if conn['status'] == 'degraded':
        return 'degraded'
    if conn['status'] == 'not_live':
        return 'degraded' if live_blocker(conn) else 'unknown'
    return 'down' if conn.get('last_error') else 'unknown'


def _refresh_status(conn):
    """not_live until the required tests pass; degraded when an error is
    recorded on a live connection; disconnected is terminal until reconnect.

    Inbound is required by default (Google/Microsoft/forwarding). An
    outbound-only connection (SendGrid without Inbound Parse, custom SMTP)
    sets meta['inbound_required']=False and goes live on its outbound test
    alone; SendGrid with Inbound Parse enabled keeps both tests required
    (Wave 2 integration decision)."""
    if conn['status'] == 'disconnected':
        return conn
    blocker = live_blocker(conn)
    if blocker:
        # Tests passing is not enough: never connected/live while a
        # blocker (e.g. no Pub/Sub watch) means inbound cannot arrive.
        conn['status'] = 'not_live'
        if not conn.get('last_error'):
            conn['last_error'] = blocker
        return conn
    test = conn['test']
    inbound_required = (conn.get('meta') or {}).get('inbound_required', True)
    if test['outbound'] and (test['inbound'] or not inbound_required):
        conn['status'] = 'degraded' if conn.get('last_error') else 'connected'
    else:
        conn['status'] = 'not_live'
    return conn


def record_error(db, conn, error):
    if isinstance(error, PlatformError):
        conn['last_error'] = {'code': error.code, 'message': error.message, 'fix': error.fix}
    else:
        conn['last_error'] = {'code': 'provider_error',
                              'message': 'The provider reported a problem with this connection.',
                              'fix': 'Use Reconnect, then send a test message.'}
    return save_connection(db, _refresh_status(conn))


def clear_error(db, conn):
    # Clearing a transient error must not clear a live-blocker: the card
    # keeps the plain reason it cannot go live (gap-fix F1, Google watch).
    conn['last_error'] = live_blocker(conn)
    return save_connection(db, _refresh_status(conn))


def touch_event(db, conn):
    conn['last_event_at'] = _iso(utcnow())
    return save_connection(db, conn)


def mark_test(db, conn, direction):
    assert direction in ('inbound', 'outbound')
    conn['test'][direction] = True
    conn['test'][direction + '_at'] = _iso(utcnow())
    conn['last_event_at'] = conn['test'][direction + '_at']
    return save_connection(db, _refresh_status(conn))


def card(conn):
    """The Setup card view. Never carries a secret."""
    # Secret hygiene: test codes and verification state are internal;
    # they never ride on the card payload (gap-fix F1).
    meta = {k: v for k, v in (conn.get('meta') or {}).items()
            if not k.startswith('_') and k not in ('test_code', 'verification_pending', 'live_blocker')}
    return {
        'id': conn['id'], 'kind': conn['kind'], 'status': conn['status'],
        'identity': conn['identity'], 'group_id': conn['group_id'],
        'connected_by': conn['connected_by'], 'connected_at': conn['connected_at'],
        'last_event_at': conn['last_event_at'], 'last_error': conn['last_error'],
        'health': health_of(conn), 'test': conn['test'], 'meta': meta,
        'live': conn['status'] in ('connected', 'degraded'),
    }


# ------------------------------------------------------------------ vault

def vault_store(db, master_key, connection_id, secrets_dict):
    """Replace the connection's secrets (rotate = store again)."""
    if not master_key:
        raise PlatformError('Secret storage is not switched on for this workspace.',
                            'Ask an administrator to set BRIDGE_CORE_SECRET_KEY, then reconnect.', 'no_secret_key')
    blob = encrypt(master_key, json.dumps(secrets_dict), VAULT_PURPOSE)
    _put(db, VAULT, 'cv-' + connection_id[3:], {
        'connection_id': connection_id, 'blob': base64.b64encode(blob).decode('ascii'),
        'keys': sorted(secrets_dict), 'updated_at': _iso(utcnow())})


def vault_update(db, master_key, connection_id, patch):
    current = vault_read(db, master_key, connection_id) or {}
    current.update(patch)
    vault_store(db, master_key, connection_id, current)
    return current


def vault_read(db, master_key, connection_id):
    row = db.get(WorkspaceRecord, 'cv-' + (connection_id or '')[3:])
    if row is None or row.kind != VAULT:
        return None
    try:
        return json.loads(decrypt(master_key, base64.b64decode(row.data['blob']), VAULT_PURPOSE))
    except (ValueError, KeyError):
        raise PlatformError('The saved tokens for this connection cannot be read with this server\'s key.',
                            'Use Reconnect to sign in again.', 'secret_unreadable') from None


def vault_revoke(db, connection_id):
    row = db.get(WorkspaceRecord, 'cv-' + (connection_id or '')[3:])
    if row is not None:
        db.delete(row)
        db.flush()


def vault_keys(db, connection_id):
    row = db.get(WorkspaceRecord, 'cv-' + (connection_id or '')[3:])
    return list(row.data.get('keys', [])) if row is not None and row.kind == VAULT else []


# ------------------------------------------------------------------ audit + delivery log

def audit(db, connection_id, action, actor_id, detail=None):
    _put(db, AUDIT, _new_id('ca-'), {
        'connection_id': connection_id, 'action': action, 'actor_id': actor_id,
        'detail': detail or {}, 'at': _iso(utcnow())}, author_id=actor_id or 0)


def audit_log(db, connection_id=None, limit=50):
    items = [dict(r.data) for r in _rows(db, AUDIT)
             if connection_id is None or r.data.get('connection_id') == connection_id]
    return sorted(items, key=lambda a: a['at'], reverse=True)[:limit]


def log_delivery(db, connection_id, direction, state, detail='', provider_id=None):
    _put(db, DELIVERY, _new_id('cd-'), {
        'connection_id': connection_id, 'direction': direction, 'state': state,
        'detail': str(detail)[:300], 'provider_id': provider_id, 'at': _iso(utcnow())})


def delivery_log(db, connection_id, limit=50):
    items = [dict(r.data) for r in _rows(db, DELIVERY) if r.data.get('connection_id') == connection_id]
    return sorted(items, key=lambda d: d['at'], reverse=True)[:limit]


# ------------------------------------------------------------------ webhook gateway

def hmac_verify(secret, raw, signature, prefix='sha256='):
    if not secret or not signature:
        return False
    expected = prefix + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def receive_webhook(db, ctx, provider_kind, connection_id, raw, headers, idempotency_key, payload=None):
    """Verify, dedupe, store, then file. Returns a result dict.

    Duplicate deliveries (same provider + idempotency key) are acknowledged
    without re-filing. A bad signature raises SignatureError and stores
    nothing.
    """
    provider = PROVIDERS.get(provider_kind)
    if provider is None or provider.handle is None:
        raise PlatformError('No handler is registered for %s webhooks yet.' % provider_kind, code='no_handler')
    conn = get_connection(db, connection_id)
    if conn is None:
        raise PlatformError('Unknown connection.', code='unknown_connection')
    if conn['status'] == 'disconnected':
        return {'ok': True, 'stored': 0, 'ignored': 'disconnected'}
    secrets_dict = vault_read(db, ctx.master_key, connection_id) or {}
    if provider.verify is not None and not provider.verify(headers, raw, conn, secrets_dict, ctx):
        raise SignatureError(provider_kind)
    if payload is None:
        try:
            payload = json.loads(raw or b'{}')
        except ValueError:
            raise PlatformError('The webhook body was not JSON.', code='bad_payload') from None
    key = str(idempotency_key or hashlib.sha256(raw or b'').hexdigest())[:200]
    for row in _rows(db, HOOK):
        if row.data.get('provider') == provider_kind and row.data.get('idempotency_key') == key \
                and row.data.get('connection_id') == connection_id:
            return {'ok': True, 'stored': 0, 'duplicate': True, 'event_id': row.id, 'state': row.data['state']}
    event = {
        'id': _new_id('ch-'), 'provider': provider_kind, 'connection_id': connection_id,
        'idempotency_key': key, 'payload': payload, 'state': 'queued', 'attempts': 0,
        'next_attempt_at': _iso(utcnow()), 'last_error': '', 'created_at': _iso(utcnow()),
        'log': [{'at': _iso(utcnow()), 'state': 'queued', 'detail': ''}],
    }
    _put(db, HOOK, event['id'], event)
    db.commit()  # kept before filing: a filing failure never loses a message
    return process_event(db, ctx, event['id'])


def _backoff_seconds(attempts):
    return min(30 * (2 ** attempts), 3600)


def process_event(db, ctx, event_id):
    row = db.get(WorkspaceRecord, event_id)
    if row is None or row.kind != HOOK:
        raise PlatformError('Unknown webhook event.', code='unknown_event')
    event = dict(row.data)
    if event['state'] == 'done':
        return {'ok': True, 'stored': 0, 'duplicate': True, 'event_id': event_id, 'state': 'done'}
    provider = PROVIDERS[event['provider']]
    conn = get_connection(db, event['connection_id'])
    event['attempts'] += 1
    try:
        result = provider.handle(db, conn, event['payload'], ctx) or {}
    except Exception as error:  # filing failure: retry with backoff, then dead-letter
        db.rollback()
        row = db.get(WorkspaceRecord, event_id)
        event = dict(row.data)
        event['attempts'] = event.get('attempts', 0) + 1
        event['last_error'] = type(error).__name__
        if event['attempts'] >= MAX_ATTEMPTS:
            event['state'] = 'dead'
        else:
            event['state'] = 'queued'
            event['next_attempt_at'] = _iso(utcnow() + timedelta(seconds=_backoff_seconds(event['attempts'])))
        event['log'] = event.get('log', []) + [{'at': _iso(utcnow()), 'state': event['state'], 'detail': event['last_error']}]
        _put(db, HOOK, event_id, event)
        db.commit()
        log.warning('channel_webhook_failed provider=%s event=%s attempts=%s state=%s',
                    event['provider'], event_id, event['attempts'], event['state'])
        return {'ok': event['state'] != 'dead', 'stored': 1, 'event_id': event_id,
                'state': event['state'], 'attempts': event['attempts']}
    event['state'] = 'done'
    event['last_error'] = ''
    # Filed payloads (e.g. an inbound email body) are not kept after filing;
    # dead letters keep theirs so replay can re-file them.
    event['payload'] = {'_filed': True}
    event['log'] = event.get('log', []) + [{'at': _iso(utcnow()), 'state': 'done', 'detail': ''}]
    _put(db, HOOK, event_id, event)
    if conn is not None:
        touch_event(db, get_connection(db, conn['id']))
    db.commit()
    return {'ok': True, 'stored': 1, 'event_id': event_id, 'state': 'done', 'result': result}


def process_due(db, ctx, now=None):
    now = now or utcnow()
    due = [r.id for r in _rows(db, HOOK)
           if r.data.get('state') == 'queued' and (r.data.get('next_attempt_at') or '') <= _iso(now)]
    return [process_event(db, ctx, event_id) for event_id in due]


def dead_letters(db, limit=50):
    items = []
    for row in _rows(db, HOOK):
        if row.data.get('state') == 'dead':
            items.append({k: row.data.get(k) for k in
                          ('id', 'provider', 'connection_id', 'attempts', 'last_error', 'created_at', 'log')})
    return sorted(items, key=lambda e: e['created_at'], reverse=True)[:limit]


def replay(db, ctx, event_id, actor_id=None):
    row = db.get(WorkspaceRecord, event_id or '')
    if row is None or row.kind != HOOK:
        raise PlatformError('Unknown webhook event.', code='unknown_event')
    event = dict(row.data)
    event.update({'state': 'queued', 'attempts': 0, 'next_attempt_at': _iso(utcnow()), 'last_error': ''})
    event['log'] = event.get('log', []) + [{'at': _iso(utcnow()), 'state': 'replayed', 'detail': ''}]
    _put(db, HOOK, event_id, event)
    audit(db, event['connection_id'], 'webhook_replay', actor_id, {'event_id': event_id})
    db.commit()
    return process_event(db, ctx, event_id)


# ------------------------------------------------------------------ test / disconnect

def send_test_message(db, ctx, connection_id, to, actor_id):
    """“Send test message to me.” Marks the outbound test only on a real
    provider accept; the inbound test passes when the reply/forward of
    that message (carrying the test code) is filed, or on any real
    inbound message."""
    conn = get_connection(db, connection_id)
    if conn is None:
        raise PlatformError('Unknown connection.', code='unknown_connection')
    if conn['status'] == 'disconnected':
        raise PlatformError('This connection is disconnected.', 'Use Reconnect first.', 'disconnected')
    provider = PROVIDERS.get(conn['kind'])
    if provider is None or provider.send_test is None:
        raise PlatformError('Test messages are not available for %s yet.' % conn['kind'], code='no_test')
    code = _secrets.token_hex(4)
    conn['meta'] = {**(conn.get('meta') or {}), 'test_code': code}
    save_connection(db, conn)
    db.commit()
    secrets_dict = vault_read(db, ctx.master_key, connection_id) or {}
    try:
        result = provider.send_test(db, get_connection(db, connection_id), secrets_dict, to, code, ctx) or {}
    except PlatformError as error:
        record_error(db, get_connection(db, connection_id), error)
        log_delivery(db, connection_id, 'outbound', 'failed', error.code)
        audit(db, connection_id, 'test', actor_id, {'direction': 'outbound', 'ok': False, 'code': error.code})
        db.commit()
        raise
    mark_test(db, get_connection(db, connection_id), 'outbound')
    clear_error(db, get_connection(db, connection_id))
    log_delivery(db, connection_id, 'outbound', 'sent', 'test message', result.get('provider_id'))
    audit(db, connection_id, 'test', actor_id, {'direction': 'outbound', 'ok': True})
    db.commit()
    return {'ok': True, 'code': code, 'connection': card(get_connection(db, connection_id)), **result}


def note_inbound(db, conn, subject='', body=''):
    """A real inbound message was filed. Passes the inbound test; a test
    code in the text means it was our own test coming back."""
    code = (conn.get('meta') or {}).get('test_code') or ''
    is_test = bool(code) and code in (subject or '') + (body or '')
    mark_test(db, get_connection(db, conn['id']), 'inbound')
    log_delivery(db, conn['id'], 'inbound', 'filed', 'test message' if is_test else 'message')
    return is_test


def disconnect(db, ctx, connection_id, actor_id):
    """Revoke the token, unsubscribe webhooks, drop the vault, stop flow."""
    conn = get_connection(db, connection_id)
    if conn is None:
        raise PlatformError('Unknown connection.', code='unknown_connection')
    provider = PROVIDERS.get(conn['kind'])
    secrets_dict = {}
    try:
        secrets_dict = vault_read(db, ctx.master_key, connection_id) or {}
    except PlatformError:
        secrets_dict = {}
    provider_error = ''
    if provider is not None and provider.disconnect is not None:
        try:
            provider.disconnect(db, conn, secrets_dict, ctx)
        except Exception as error:  # local disconnect must still happen
            provider_error = type(error).__name__
            log.warning('channel_disconnect_provider_failed kind=%s error=%s', conn['kind'], provider_error)
    vault_revoke(db, connection_id)
    conn = get_connection(db, connection_id)
    conn['status'] = 'disconnected'
    conn['test'] = {'inbound': False, 'outbound': False, 'inbound_at': None, 'outbound_at': None}
    conn['meta'] = {k: v for k, v in (conn.get('meta') or {}).items()
                    if k not in ('test_code', 'verification_pending')}
    save_connection(db, conn)
    audit(db, connection_id, 'disconnect', actor_id, {'provider_error': provider_error})
    db.commit()
    return card(get_connection(db, connection_id))
