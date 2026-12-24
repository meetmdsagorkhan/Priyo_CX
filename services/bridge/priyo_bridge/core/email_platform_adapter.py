"""Adapter between E2 email providers (SendGrid, Advanced SMTP) and the
E1 channel platform (Wave 2 integration).

Storage is the platform's, not a parallel table:

* connection record — ``channel_platform`` ``chan_conn`` rows; kind
  ``smtp_advanced`` maps to platform kind ``smtp`` and E2's old status word
  ``live`` maps to platform ``connected`` (``degraded`` when a live
  connection carries a last error);
* secret — the platform token vault (AES-GCM, masked hint only, rotate /
  revoke); the API key / SMTP password never sits in the connection record;
* audit — platform audit rows; delivery log — platform delivery rows
  (mirrored; the card's per-message list, suppressions, seen event ids,
  retry state and test timestamps are provider state kept in the
  connection record's ``meta['_e2']``, like Google's thread map).

Live gate (integration decision): an outbound-only SendGrid connection
goes live on its test send; with Inbound Parse enabled both the outbound
and the inbound test are required (``meta['inbound_required']``). Custom
SMTP is outbound-only and goes live on its test send.

Provider code (sendgrid.py / smtp_advanced.py) talks only to this adapter
interface. ``app.state.email_platform_adapter`` may override it in tests.
"""
import secrets as _secrets
from typing import Protocol

from ..db import utcnow
from . import channel_platform as platform

KIND_MAP = {'sendgrid': 'sendgrid', 'smtp_advanced': 'smtp', 'smtp': 'smtp'}
MAX_AUDIT = 100
MAX_DELIVERIES = 200
MAX_SEEN_EVENTS = 1000
NO_AUTH = 'no-auth'  # sentinel: SMTP relay with no sign-in (handshake proved it)


def _now_iso():
    return utcnow().isoformat().replace('+00:00', 'Z')


def masked_hint(secret):
    """What the UI may show: never the secret, only that one is stored."""
    if not secret:
        return None
    return '••••' + secret[-4:] if len(secret) > 8 else '••••'


def compute_status(record):
    """Honest state in platform words: connected only after the required
    tests pass (outbound always; inbound when inbound is enabled)."""
    if record.get('disconnected'):
        return 'disconnected'
    if not record.get('secret_blob'):
        return 'not_live'
    tests = record.get('tests') or {}
    if not tests.get('outbound_passed_at'):
        return 'not_live'
    if record.get('settings', {}).get('inbound_enabled') and not tests.get('inbound_passed_at'):
        return 'not_live'
    return 'degraded' if record.get('last_error') else 'connected'


def compute_health(record):
    status = compute_status(record)
    if status == 'connected':
        return 'ok'
    if status == 'degraded':
        return 'degraded'
    if status == 'disconnected':
        return 'unknown'
    return 'down' if record.get('last_error') else 'unknown'


def public_connection(record):
    """The connection-card shape. Secret material never leaves here."""
    settings = {k: v for k, v in (record.get('settings') or {}).items() if k != 'inbound_token'}
    return {
        'id': record['id'], 'kind': KIND_MAP.get(record['kind'], record['kind']),
        'status': compute_status(record),
        'identity': record.get('identity', ''), 'group_id': record.get('group_id'),
        'settings': settings, 'secret_hint': record.get('secret_hint'),
        'has_secret': bool(record.get('secret_blob')),
        'last_event': record.get('last_event'), 'last_error': record.get('last_error', ''),
        'health': compute_health(record), 'tests': record.get('tests') or {},
        'suppressions': record.get('suppressions') or [],
        'deliveries': (record.get('deliveries') or [])[-50:],
        'retry': record.get('retry') or {'count': 0, 'next_retry_at': None},
        'audit': (record.get('audit') or [])[-20:],
        'created_at': record.get('created_at'), 'updated_at': record.get('updated_at'),
    }


class EmailPlatformAdapter(Protocol):
    """The only surface E2 provider code uses."""

    def create(self, db, *, kind, identity, group_id, settings, secret, master_key, actor_id): ...
    def get(self, db, connection_id): ...
    def list(self, db, kind): ...
    def save(self, db, record): ...
    def vault_get(self, db, record, master_key): ...
    def vault_rotate(self, db, record, new_secret, master_key, actor_id): ...
    def vault_revoke(self, db, record, actor_id): ...
    def audit(self, db, record, action, actor_id, detail=''): ...
    def claim_event(self, record, event_id): ...
    def log_delivery(self, db, record, entry): ...


class PlatformAdapter:
    """E2 records on E1 connection / vault / audit / delivery-log storage."""

    def _record(self, db, conn):
        state = dict((conn.get('meta') or {}).get('_e2') or {})
        has_secret = 'secret' in platform.vault_keys(db, conn['id'])
        last_error = conn.get('last_error') or {}
        return {
            'id': conn['id'], 'kind': conn['kind'], 'identity': conn['identity'],
            'group_id': conn['group_id'], 'settings': state.get('settings') or {},
            'secret_blob': 'vault' if has_secret else (NO_AUTH if state.get('no_auth') else None),
            'secret_hint': state.get('secret_hint'),
            'disconnected': conn['status'] == 'disconnected',
            'last_event': state.get('last_event'),
            'last_error': last_error.get('message', '') if isinstance(last_error, dict) else str(last_error),
            'tests': state.get('tests') or {}, 'suppressions': state.get('suppressions') or [],
            'deliveries': state.get('deliveries') or [],
            'seen_events': state.get('seen_events') or [],
            'retry': state.get('retry') or {'count': 0, 'next_retry_at': None},
            'audit': [{'action': a['action'], 'actor_id': a['actor_id'],
                       'detail': (a.get('detail') or {}).get('detail', ''), 'at': a['at']}
                      for a in reversed(platform.audit_log(db, conn['id'], limit=MAX_AUDIT))],
            'created_at': conn.get('created_at'), 'updated_at': conn.get('updated_at'),
        }

    def create(self, db, *, kind, identity, group_id, settings, secret, master_key, actor_id):
        platform_kind = KIND_MAP[kind]
        if secret and not master_key:
            raise ValueError('Secret storage is not switched on (BRIDGE_CORE_SECRET_KEY).')
        inbound_required = bool(settings.get('inbound_enabled')) if platform_kind == 'sendgrid' else False
        conn = platform.create_connection(db, platform_kind, identity, group_id, actor_id, {
            'inbound_required': inbound_required,
            '_e2': {'settings': settings, 'secret_hint': masked_hint(secret),
                    'last_event': None, 'tests': {}, 'suppressions': [], 'deliveries': [],
                    'seen_events': [], 'retry': {'count': 0, 'next_retry_at': None},
                    'no_auth': False},
        })
        if secret:
            platform.vault_store(db, master_key, conn['id'], {'secret': secret})
        platform.audit(db, conn['id'], 'created', actor_id, {'detail': platform_kind})
        db.flush()
        return self._record(db, platform.get_connection(db, conn['id']))

    def get(self, db, connection_id):
        conn = platform.get_connection(db, connection_id or '')
        if conn is None or conn['kind'] not in ('sendgrid', 'smtp') or '_e2' not in (conn.get('meta') or {}):
            return None
        return self._record(db, conn)

    def list(self, db, kind):
        platform_kind = KIND_MAP[kind]
        return [self._record(db, conn) for conn in platform.list_connections(db)
                if conn['kind'] == platform_kind and '_e2' in (conn.get('meta') or {})]

    def save(self, db, record):
        conn = platform.get_connection(db, record['id'])
        if conn is None:
            raise KeyError(record['id'])
        tests = record.get('tests') or {}
        meta = dict(conn.get('meta') or {})
        meta['_e2'] = {
            'settings': record.get('settings') or {}, 'secret_hint': record.get('secret_hint'),
            'last_event': record.get('last_event'), 'tests': tests,
            'suppressions': record.get('suppressions') or [],
            'deliveries': (record.get('deliveries') or [])[-MAX_DELIVERIES:],
            'seen_events': (record.get('seen_events') or [])[-MAX_SEEN_EVENTS:],
            'retry': record.get('retry') or {'count': 0, 'next_retry_at': None},
            'no_auth': record.get('secret_blob') == NO_AUTH,
        }
        meta['inbound_required'] = bool((record.get('settings') or {}).get('inbound_enabled')) \
            if conn['kind'] == 'sendgrid' else False
        conn['meta'] = meta
        conn['identity'] = record.get('identity', conn['identity'])
        conn['group_id'] = record.get('group_id', conn['group_id'])
        conn['test'] = {'inbound': bool(tests.get('inbound_passed_at')),
                        'outbound': bool(tests.get('outbound_passed_at')),
                        'inbound_at': tests.get('inbound_passed_at'),
                        'outbound_at': tests.get('outbound_passed_at')}
        conn['last_error'] = ({'code': 'provider_error', 'message': record['last_error'],
                               'fix': 'Check the connection card, then send a test email.'}
                              if record.get('last_error') else None)
        last_event = record.get('last_event') or {}
        if last_event.get('at'):
            conn['last_event_at'] = last_event['at']
        conn['status'] = compute_status(record)
        record['updated_at'] = _now_iso()
        platform.save_connection(db, conn)
        db.flush()

    # -- vault ---------------------------------------------------------
    def vault_get(self, db, record, master_key):
        if record.get('secret_blob') == NO_AUTH:
            return ''
        secrets = platform.vault_read(db, master_key, record['id']) or {}
        return secrets.get('secret')

    def vault_rotate(self, db, record, new_secret, master_key, actor_id):
        if not master_key:
            raise ValueError('Secret storage is not switched on (BRIDGE_CORE_SECRET_KEY).')
        platform.vault_store(db, master_key, record['id'], {'secret': new_secret})
        record['secret_blob'] = 'vault'
        record['secret_hint'] = masked_hint(new_secret)
        record['tests'] = {}
        # Rotating a secret never silently un-disconnects (gap-fix F1):
        # only an explicit reconnect + test brings the connection back.
        record['last_error'] = ''
        self.audit(db, record, 'secret_rotated', actor_id)
        self.save(db, record)

    def vault_revoke(self, db, record, actor_id):
        platform.vault_revoke(db, record['id'])
        record['secret_blob'] = None
        record['secret_hint'] = None
        record['tests'] = {}
        self.audit(db, record, 'secret_revoked', actor_id)
        self.save(db, record)

    # -- audit / idempotency / delivery log ----------------------------
    def audit(self, db, record, action, actor_id, detail=''):
        platform.audit(db, record['id'], action, actor_id, {'detail': str(detail)[:200]})
        record.setdefault('audit', []).append(
            {'action': action, 'actor_id': actor_id, 'detail': detail, 'at': _now_iso()})
        record['audit'] = record['audit'][-MAX_AUDIT:]
        db.flush()

    def claim_event(self, record, event_id):
        """True first time an event id is seen (webhook idempotency)."""
        seen = record.setdefault('seen_events', [])
        if event_id in seen:
            return False
        seen.append(event_id)
        record['seen_events'] = seen[-MAX_SEEN_EVENTS:]
        return True

    def log_delivery(self, db, record, entry):
        entry.setdefault('id', _secrets.token_hex(8))
        entry.setdefault('at', _now_iso())
        record.setdefault('deliveries', []).append(entry)
        record['deliveries'] = record['deliveries'][-MAX_DELIVERIES:]
        platform.log_delivery(db, record['id'], 'outbound', entry.get('state', ''),
                              entry.get('detail', ''), entry.get('provider_message_id'))
        return entry


def get_adapter(request):
    return getattr(request.app.state, 'email_platform_adapter', None) or PlatformAdapter()
