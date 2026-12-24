"""Wave 2 integration: E2 providers on the E1 platform, background
maintenance, and desk-reply routing through a live email connection.

* ``register_email_providers`` registers ``Provider`` hooks for SendGrid
  and custom SMTP (verify / handle / send_test / disconnect / reconnect),
  delegating to E2's functions. SendGrid Event Webhook + Inbound Parse
  therefore file through the gateway (retry / dead-letter / replay).
* ``channel_maintenance`` is the timer/tick body: renew Gmail watches /
  Graph subscriptions and process the webhook retry queue. Each phase is
  caught and logged; it never raises into the tick.
* ``live_email_connection`` + ``send_via_connection`` route an agent's
  email reply through the department's live connection (Google/Microsoft
  ``send_reply``, SendGrid/SMTP ``send_email``). Queued is not delivered:
  a provider accept is ``sent`` (transport accepted), an ambiguous send is
  ``uncertain`` and is never auto-retried.
"""
import logging
import secrets as _secrets

from . import channel_platform as platform
from . import email_oauth, sendgrid, smtp_advanced
from .channel_platform import PlatformError, Provider
from .email_platform_adapter import PlatformAdapter, public_connection

log = logging.getLogger('priyo.core.channel_integration')

EMAIL_KINDS = ('google', 'microsoft', 'sendgrid', 'smtp')  # forwarding cannot send alone


# ------------------------------------------------------------------ providers

def _settings(conn):
    return ((conn.get('meta') or {}).get('_e2') or {}).get('settings') or {}


def _sendgrid_verify(headers, raw, conn, secrets_dict, ctx):
    headers = {str(k).lower(): v for k, v in (headers or {}).items()}
    settings = _settings(conn)
    if headers.get('x-priyo-inbound-token') is not None:
        # Inbound Parse: the URL token is the signature.
        return bool(settings.get('inbound_enabled')) and _secrets.compare_digest(
            headers['x-priyo-inbound-token'], settings.get('inbound_token') or '')
    return sendgrid.verify_event_signature(
        settings.get('webhook_public_key', ''),
        headers.get('x-twilio-email-event-webhook-signature', ''),
        headers.get('x-twilio-email-event-webhook-timestamp', ''), raw)


def _sendgrid_handle(db, conn, payload, ctx):
    adapter = PlatformAdapter()
    record = adapter.get(db, conn['id'])
    if record is None:
        raise PlatformError('Unknown SendGrid connection.', code='unknown_connection')
    if (payload or {}).get('_sendgrid') == 'inbound':
        return sendgrid.file_inbound(adapter, db, record, payload.get('fields') or {})
    events = (payload or {}).get('events')
    if events is None and isinstance(payload, list):
        events = payload
    applied, duplicates = sendgrid.apply_events(adapter, db, record, events or [])
    return {'applied': applied, 'duplicates': duplicates}


def _mark_outbound_test(adapter, db, record, entry):
    record.setdefault('tests', {})['outbound_passed_at'] = entry['at']
    adapter.save(db, record)


def _sendgrid_send_test(db, conn, secrets_dict, to, code, ctx):
    adapter = PlatformAdapter()
    record = adapter.get(db, conn['id'])
    transport = ctx.transports.get('sendgrid') or sendgrid._default_transport
    entry = sendgrid.send_email(
        adapter, db, record, ctx.master_key, to=to,
        subject='Priyo Helpdesk test %s' % code,
        body='This is a test email from Priyo Helpdesk via SendGrid. '
             'If you received it, outbound sending works.',
        transport=transport, purpose='test')
    if entry['state'] != 'transport_accepted':
        raise PlatformError(entry['detail'] or 'SendGrid did not accept the test email.',
                            'Check the SendGrid connection card, then send the test again.',
                            'test_failed')
    _mark_outbound_test(adapter, db, record, entry)
    return {'provider_id': entry.get('provider_message_id')}


def _smtp_send_test(db, conn, secrets_dict, to, code, ctx):
    adapter = PlatformAdapter()
    record = adapter.get(db, conn['id'])
    connect = ctx.transports.get('smtp') or smtp_advanced.connect_smtp
    entry = smtp_advanced.send_email(
        adapter, db, record, ctx.master_key, to=to,
        subject='Priyo Helpdesk test %s' % code,
        body='This is a test email from Priyo Helpdesk via your custom SMTP server. '
             'If you received it, outbound sending works.',
        connect=connect, purpose='test')
    if entry['state'] != 'transport_accepted':
        raise PlatformError(entry['detail'] or 'The mail server did not accept the test email.',
                            'Use Test connection on the SMTP (Advanced) card, then send the test again.',
                            'test_failed')
    _mark_outbound_test(adapter, db, record, entry)
    return {'provider_id': entry.get('provider_message_id')}


def _reconnect(kind):
    def reconnect(db, conn, ctx):
        adapter = PlatformAdapter()
        record = adapter.get(db, conn['id'])
        if record is not None:
            record['disconnected'] = False
            record['tests'] = {}
            adapter.audit(db, record, 'reconnect_started', None)
            adapter.save(db, record)
            db.commit()
            return {'ok': True, 'connection': public_connection(record),
                    'detail': 'Reconnect started. Send a test email to go live again.'}
        return {'ok': True, 'detail': 'Send a test email to go live again.'}
    return reconnect


def _disconnect(db, conn, secrets_dict, ctx):
    # No remote revoke exists for a restricted SendGrid key / SMTP password
    # from here; the platform drops the vault and stops the flow.
    return None


def register_email_providers():
    platform.register_provider(Provider(
        'sendgrid', verify=_sendgrid_verify, handle=_sendgrid_handle,
        send_test=_sendgrid_send_test, disconnect=_disconnect,
        reconnect=_reconnect('sendgrid')))
    platform.register_provider(Provider(
        'smtp', send_test=_smtp_send_test, disconnect=_disconnect,
        reconnect=_reconnect('smtp')))


register_email_providers()


# ------------------------------------------------------------------ background

def make_ctx(config, master_key='', transports=None, dns_resolver=None):
    if not master_key and getattr(config, 'core_secret_key', None):
        master_key = config.core_secret_key.get_secret_value()
    return platform.PlatformContext(master_key=master_key or '', config=config,
                                    transports=transports or {}, dns_resolver=dns_resolver)


def channel_maintenance(sessions, config, *, master_key='', transports=None,
                        dns_resolver=None, renew=True):
    """One maintenance round: watch/subscription renewal + webhook retry
    queue. Failures are logged per phase and never crash the tick."""
    ctx = make_ctx(config, master_key, transports, dns_resolver)
    result = {}
    if renew:
        try:
            with sessions() as db:
                result['renewed'] = email_oauth.renew_watches(db, ctx).get('renewed', [])
        except Exception:  # noqa: BLE001 - a failed phase must not stop the tick
            log.exception('channel_maintenance_renew_failed')
            result['renewed'] = {'error': 'failed'}
    try:
        with sessions() as db:
            processed = platform.process_due(db, ctx)
        result['webhooks'] = {'processed': len(processed),
                              'dead': sum(1 for r in processed if r.get('state') == 'dead')}
    except Exception:  # noqa: BLE001
        log.exception('channel_maintenance_webhooks_failed')
        result['webhooks'] = {'error': 'failed'}
    return result


# ------------------------------------------------------------------ desk reply routing

def live_email_connection(db, group_id=None):
    """The department's live sending connection, else any live one (the
    legacy mailbox fallback rule). Google/Microsoft first, then SendGrid,
    then SMTP (Advanced). Forwarding alone cannot send."""
    live = [c for c in platform.list_connections(db)
            if c['kind'] in EMAIL_KINDS and c['status'] in ('connected', 'degraded')]
    if not live:
        return None
    live.sort(key=lambda c: (EMAIL_KINDS.index(c['kind']), c['created_at']))
    if group_id is not None:
        for conn in live:
            if conn['group_id'] == group_id:
                return conn
    return live[0]


def send_via_connection(db, ctx, conn, *, to, subject, body, in_reply_to='', references=''):
    """Send one reply through a live connection.

    Returns (outcome, code, provider_id) with outcome in
    sent|retry|failed|uncertain, matching core.mail's outbox outcomes:
    ``sent`` means the provider accepted it (not delivered), ``uncertain``
    means it may have gone out and must never auto-retry.
    """
    kind = conn['kind']
    try:
        if kind in ('google', 'microsoft'):
            result = email_oauth.send_reply(db, ctx, conn, to, subject, body,
                                            in_reply_to, references)
            return 'sent', '', result.get('provider_id')
        adapter = PlatformAdapter()
        record = adapter.get(db, conn['id'])
        if record is None:
            return 'failed', 'unknown_connection', None
        if kind == 'sendgrid':
            transport = ctx.transports.get('sendgrid') or sendgrid._default_transport
            entry = sendgrid.send_email(adapter, db, record, ctx.master_key, to=to,
                                        subject=subject, body=body, transport=transport)
        else:  # smtp
            connect = ctx.transports.get('smtp') or smtp_advanced.connect_smtp
            entry = smtp_advanced.send_email(adapter, db, record, ctx.master_key, to=to,
                                             subject=subject, body=body, connect=connect)
    except PlatformError as error:
        if error.code == 'provider_unreachable':
            return 'uncertain', error.code, None  # may have been accepted
        if error.code in ('disconnected', 'no_send', 'no_sending_mailbox', 'unknown_connection'):
            return 'failed', error.code, None
        return 'retry', error.code, None
    except Exception:  # noqa: BLE001 - unknown failure mid-send: never resend by itself
        log.exception('channel_reply_send_error kind=%s', kind)
        return 'uncertain', 'unexpected_error', None
    state = entry.get('state')
    if state == 'transport_accepted':
        return 'sent', '', entry.get('provider_message_id')
    if state == 'unknown':
        return 'uncertain', 'provider_no_answer', entry.get('provider_message_id')
    if state == 'suppressed':
        return 'failed', 'suppressed', None
    if state == 'disconnected':
        # Disconnect stops sending (gap-fix F1): plain refusal, no retry.
        return 'failed', 'disconnected', None
    return 'retry', 'provider_refused', entry.get('provider_message_id')
